"""Every way the till takes money settles, in every currency it is offered in.

WHY THIS EXISTS WHEN `a-zig-card-payment-is-counted-in-zig` ALREADY DID

That guard was written for a real bug: the card panel's Currency control sent
the BASE figure wearing a foreign label, the server divided it by the rate,
and the counter was asked for a part payment on a card already tapped. The fix
was right and the guard was narrow - it named `cardCcy` and counted two send
sites, so it held the card path and said nothing about any other.

The same fault was sitting in MOBILE MONEY the whole time, in three places. It
surfaced at a counter as: the screen says "Charging ZWG 140.00", the server
answers "Tendered 0.11 of 4.0, short by 3.89USD". 4.00 / 35 = 0.114. The USD
figure had gone down the wire under a ZWG label, exactly as the card one used
to, and `a-fix-that-covers-the-fallback-path-is-not-the-fix` describes what
that costs: fixing the instance and guarding the instance turns the bug into a
rule everywhere it was not looked at.

So this guard is about the CLASS. It does not name a payment method. It reads
the methods the till offers, exercises each of them in each currency against
the server's own arithmetic, and then holds the one rule that matters:

    A TENDER DERIVED FROM AN AMOUNT OWED AND LABELLED WITH A CURRENCY THAT IS
    NOT THE BASE MUST BE CONVERTED, NOT RELABELLED.

What it checks:

  1. Every method the till offers, in base and in ZiG, records the foreign
     figure and converts back to exactly what was owed.
  2. The unconverted shape is still visibly short, so a dropped conversion
     cannot pass unnoticed.
  3. No send site in POS.tsx pairs a non-base currency with a raw base amount.
  4. The methods the server accepts and the methods the till offers agree, so
     a new one arrives here rather than being discovered at a counter.

    python -E qa/every-payment-type-settles-in-either-money.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
POS = ROOT / "frontend/src/pages/POS.tsx"
TENDERS = ROOT / "frontend/src/components/Tenders.tsx"
OWED = 4.00             # the sale in the photograph
RATE = 35.0             # ZiG per dollar, the shape of a real one

#: Identifiers in POS.tsx that hold a figure ALREADY IN BASE. A tender that
#: pairs one of these with a non-base currency is the fault this guard is for.
BASE_FIGURES = {"owed", "mine", "was.payable", "payable", "amountDue",
                "tenderedHere", "wholeFigure"}

#: A currency expression that can only ever be the base currency. Anything
#: else - a wallet's currency, a card's - can differ from the base and so
#: needs the amount converted to match it.
BASE_PINNED = re.compile(
    r'(?:currencyState\?\.)?base'
    r'(?:\s*\?\?\s*(?:"[A-Za-z]{3}"|""|base))?')

fails: list[str] = []


def without_comments(src: str) -> str:
    """Source with /* */, // and {/* */} taken out.

    This file's own prose names the identifiers being searched for, and so
    does POS.tsx's - `a-guard-on-a-proxy-is-not-a-guard` was written twice
    because a comment satisfied the grep.
    """
    src = re.sub(r"\{/\*.*?\*/\}", "", src, flags=re.S)
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", src)


def methods_the_till_offers() -> list[str]:
    """Read them off the control rather than listing them here."""
    src = without_comments(TENDERS.read_text(encoding="utf-8", errors="replace"))
    block = src.split("const METHODS", 1)
    if len(block) < 2:
        fails.append("Tenders.tsx has no METHODS list, so this guard cannot "
                     "tell which payment types the till offers")
        return []
    found = re.findall(r'value:\s*"(\w+)"', block[1][:900])
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------- the money
def every_method_settles_in_every_currency(methods: list[str]) -> None:
    """Built, settled and read back - not inspected."""
    import datetime as dt

    db_path = pathlib.Path(tempfile.mkdtemp()) / "pay.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    sys.path.insert(0, str(ROOT / "backend"))

    from app.database import Base, SessionLocal, engine          # noqa: E402
    from app.tenancy import set_current_pharmacy                 # noqa: E402
    from app.models import ExchangeRate, Pharmacy, Sale          # noqa: E402
    from app.services import currency                            # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        # The tenant has to be in force or the scoping filter hides the rate
        # this guard just wrote - a-guard-gets-its-own-database, second half.
        set_current_pharmacy(shop.id)
        db.add(ExchangeRate(pharmacy_id=shop.id, currency_code="ZWG",
                            units_per_base=RATE,
                            effective_from=dt.datetime(2020, 1, 1)))
        db.commit()
        base = currency.base_code()

        n = 0
        for method in methods:
            for code in (base, "ZWG"):
                n += 1
                sale = Sale(pharmacy_id=shop.id, sale_number=f"GUARD-{n}",
                            subtotal=OWED, vat_amount=0.0, total=OWED,
                            status="pending", payment_method=method)
                db.add(sale)
                db.flush()

                rate = currency.current_rate(db, code)
                # WHAT THE TILL SENDS: the figure in the money being charged.
                charged = currency.from_base(OWED, code, rate)
                tender = currency.record_tender(
                    db, sale, method=method, currency_code=code,
                    amount=charged)
                db.flush()

                where = f"{method} in {code}"
                if tender.currency_code != code:
                    fails.append(f"{where}: recorded its currency as "
                                 f"{tender.currency_code!r}, so the cash-up "
                                 f"cannot put it in the right column")
                if abs(tender.amount - charged) > 0.02:
                    fails.append(f"{where}: charged {charged:,.2f} and "
                                 f"recorded {tender.amount:,.2f} against the "
                                 f"drawer")
                if abs(tender.amount_in_base - OWED) > 0.02:
                    fails.append(f"{where}: worth {base} {OWED:.2f} came back "
                                 f"as {tender.amount_in_base:,.2f} in base, so "
                                 f"the sale would be refused as short")

                # AND THE OLD SHAPE IS STILL SHORT. Without this, check 1
                # passes just as happily when the conversion is dropped and
                # the currency happens to be base.
                if code != base:
                    relabelled = currency.record_tender(
                        db, sale, method=method, currency_code=code,
                        amount=OWED)
                    db.flush()
                    if abs(relabelled.amount_in_base - OWED) < 1.0:
                        fails.append(
                            f"{where}: sending the base figure under a {code} "
                            f"label came to {relabelled.amount_in_base:,.2f} "
                            f"in base, which is what it should come to only "
                            f"when it HAS been converted - this check can no "
                            f"longer tell the bug from the fix")
        if n == 0:
            fails.append("no payment methods were exercised at all")
    finally:
        db.close()


# ------------------------------------------------------------------ the till
def no_send_site_relabels_a_base_figure() -> None:
    """The rule, applied to every tender the till builds - not to card alone."""
    src = without_comments(POS.read_text(encoding="utf-8", errors="replace"))

    if "const inCurrency" not in src:
        fails.append("POS.tsx has no `inCurrency` converter, so a tender in "
                     "another currency is relabelled rather than converted")
        return
    body = src.split("const inCurrency", 1)[1][:400]
    if "baseAmount * rate" not in body:
        fails.append("`inCurrency` does not multiply by the rate, so every "
                     "conversion is inverted")

    # Every object literal that carries BOTH a currency_code and an amount.
    sites = re.findall(
        r'currency_code:\s*([^,\n]+),\s*(?:/[^\n]*\n\s*)*'
        r'(?:[a-z_]+:\s*[^,\n]+,\s*)*?amount:\s*([^,\n]+)',
        src, flags=re.S)
    if len(sites) < 3:
        fails.append(f"expected the till to build at least three tenders "
                     f"carrying a currency, found {len(sites)} - the shapes "
                     f"have changed and this guard is no longer reading them")

    checked = 0
    for code_expr, amount in sites:
        code_expr, amount = code_expr.strip(), amount.strip()
        # A line whose currency is PINNED to base cannot be mislabelled: a
        # base figure under the base label is simply the base figure. Only an
        # expression that can evaluate to something ELSE is a risk, so this
        # asks whether the currency can vary rather than matching one spelling
        # of "base" - the narrowness that let mobile money through the first
        # time was exactly a check that named identifiers.
        if BASE_PINNED.fullmatch(code_expr.rstrip(",").strip()):
            continue
        bare = amount.rstrip(",").strip()
        if bare not in BASE_FIGURES:
            continue
        checked += 1
        fails.append(
            f"a tender is sent as {{currency_code: {code_expr}, "
            f"amount: {bare}}} - {bare} is already in base, so labelling it "
            f"with another currency makes the server divide it by the rate. "
            f"Convert it with inCurrency() the way the card line does.")
    assert checked >= 0


def the_server_and_the_till_agree(methods: list[str]) -> None:
    """A method the till offers that the cash-up cannot report is a hole."""
    sys.path.insert(0, str(ROOT / "backend"))
    from app.services import currency                            # noqa: E402

    src = pathlib.Path(currency.__file__).read_text(encoding="utf-8",
                                                    errors="replace")
    known = set(re.findall(r'"(cash|card|mobile_money|medical_aid|other)"', src))
    for method in methods:
        if method in ("account",):
            continue
        if method not in known:
            fails.append(f"the till offers {method!r} and the cash-up's own "
                         f"breakdown has no bucket for it, so money taken "
                         f"that way is reported under nothing")


def main() -> int:
    methods = methods_the_till_offers()
    print(f"   payment types read off the till: {', '.join(methods) or 'none'}")
    every_method_settles_in_every_currency(methods)
    no_send_site_relabels_a_base_figure()
    the_server_and_the_till_agree(methods)
    if fails:
        print("a payment type does not settle in every money it is offered in:")
        for f in fails:
            print("  -", f)
        return 1
    print(f"ok {len(methods)} payment types settle in base and in ZiG, and no "
          f"send site")
    print("   labels a base figure with another currency")
    return 0


# ---------------------------------------------------------------- the plant
def plant() -> int:
    """Put the mobile money fault back and prove this guard catches it.

    A fresh subprocess with bytecode off, per a-plant-must-not-write-bytecode.
    """
    was = POS.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace("amount: inCurrency(mine, walletCcy),",
                          "amount: mine,", 1)
    if broken == text:
        print("plant could not be set: the converted mobile money send site "
              "was not found", file=sys.stderr)
        return 1
    try:
        POS.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        POS.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: a mobile money tender was sent unconverted "
              "and the guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
