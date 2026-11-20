"""A card payment in ZiG is recorded in ZiG, for the amount that was swiped.

WHAT WENT WRONG, AND WHY IT LOOKED LIKE A TENDERING PROBLEM

The till's card panel has a Currency control. It was added without the
arithmetic behind it: choosing ZiG sent the BASE figure with a foreign label
tied to it -

    {"method": "card", "currency_code": "ZWG", "amount": 83.00}

- where 83.00 was the USD owed. The server converts a tender into base at the
rate on file, so 83 ZiG came back as about three dollars, the sale was eighty
dollars short, and the counter was asked to key a TENDERED AMOUNT and mark a
part payment, on a card the customer had already tapped.

The way past it was to leave the currency box blank, which records the payment
in base currency. That is the second half of the same fault: a ZiG swipe
appears in the history and on the receipt as USD, and the cash-up cannot see
it in the ZiG column it belongs in.

WHAT THIS GUARD HOLDS

  1. The server's own arithmetic: a tender recorded in a foreign currency
     carries the foreign figure and converts back to exactly what was owed.
  2. The old shape is still refused, so the test cannot pass by accident if
     the conversion is dropped again - the unconverted figure IS short.
  3. Both places the till sends a card tender convert before sending.
  4. A card line with no bank named no longer blocks the settle dialog, and a
     card line held up by its CURRENCY still says so.

Checks 1 and 2 build rows and read the answer. Checks 3 and 4 read source
with comments stripped first, because this file's own prose names the very
identifiers being searched for.

    python -E qa/a-zig-card-payment-is-counted-in-zig.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
POS = ROOT / "frontend/src/pages/POS.tsx"
SETTLE = ROOT / "frontend/src/components/SettleSale.tsx"
OWED = 83.00
RATE = 26.5775          # ZiG per dollar, the shape of a real one

fails: list[str] = []


def without_comments(src: str) -> str:
    """Source with /* */, // and {/* */} taken out.

    A guard that greps for an identifier is satisfied by a COMMENT naming it,
    which is how a-guard-on-a-proxy-is-not-a-guard got written twice.
    """
    src = re.sub(r"\{/\*.*?\*/\}", "", src, flags=re.S)
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", src)


# ---------------------------------------------------------------- the money
def the_server_counts_a_foreign_tender_correctly() -> None:
    """Built, settled, and read back - not inspected."""
    import datetime as dt

    db_path = pathlib.Path(tempfile.mkdtemp()) / "zig.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    sys.path.insert(0, str(ROOT / "backend"))

    from app.database import Base, SessionLocal, engine          # noqa: E402
    from app.tenancy import set_current_pharmacy                 # noqa: E402
    from app.models import (ExchangeRate, Pharmacy, Sale)        # noqa: E402
    from app.services import currency                           # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        # THE TENANT HAS TO BE IN FORCE or the scoping filter matches
        # nothing and the rate this guard just wrote is invisible to it -
        # the a-guard-gets-its-own-database lesson, in its other half.
        set_current_pharmacy(shop.id)
        db.add(ExchangeRate(pharmacy_id=shop.id, currency_code="ZWG",
                            units_per_base=RATE,
                            effective_from=dt.datetime(2020, 1, 1)))
        sale = Sale(pharmacy_id=shop.id, sale_number="GUARD-1",
                    subtotal=OWED, vat_amount=0.0, total=OWED,
                    status="pending", payment_method="card")
        db.add(sale)
        db.commit()

        # WHAT THE TILL SENDS NOW: the figure in the money that was swiped.
        swiped = currency.from_base(OWED, "ZWG", RATE)
        if not 2200 < swiped < 2210:
            fails.append(f"from_base({OWED}, ZWG, {RATE}) gave {swiped}, which "
                         f"is not a ZiG figure for eighty-three dollars - the "
                         f"rate is being applied the wrong way round")
            return
        good = currency.record_tender(
            db, sale, method="card", currency_code="ZWG", amount=swiped)
        db.flush()
        if good.currency_code != "ZWG":
            fails.append(f"a ZiG swipe recorded its currency as "
                         f"{good.currency_code!r}, so the cash-up cannot put "
                         f"it in the ZiG column")
        if abs(good.amount - swiped) > 0.02:
            fails.append(f"a ZiG swipe of {swiped:,.2f} recorded "
                         f"{good.amount:,.2f} against the drawer")
        if abs(good.amount_in_base - OWED) > 0.02:
            fails.append(f"a ZiG swipe worth USD {OWED:.2f} came back as "
                         f"{good.amount_in_base:,.2f} in base, so the sale "
                         f"would not settle")

        # AND THE OLD SHAPE IS STILL SHORT, which is what makes check 1 mean
        # something: if the conversion is dropped the figures diverge loudly.
        db.query(type(good)).filter_by(id=good.id).delete()
        db.flush()
        relabelled = currency.record_tender(
            db, sale, method="card", currency_code="ZWG", amount=OWED)
        db.flush()
        if abs(relabelled.amount_in_base - OWED) < 1.0:
            fails.append(f"sending the base figure with a ZWG label on it "
                         f"came to {relabelled.amount_in_base:,.2f} in base, "
                         f"which is what it should come to only when it HAS "
                         f"been converted - this check can no longer tell the "
                         f"bug from the fix")
    finally:
        db.close()


# ------------------------------------------------------------------ the till
def the_till_converts_before_it_sends() -> None:
    src = without_comments(POS.read_text(encoding="utf-8", errors="replace"))

    if "const inCurrency" not in src:
        fails.append("POS.tsx has no `inCurrency` converter, so a card tender "
                     "in another currency is being relabelled, not converted")
        return

    # The direction, read off the code rather than trusted: foreign units per
    # base unit means going OUT multiplies.
    body = src.split("const inCurrency", 1)[1][:400]
    if "baseAmount * rate" not in body:
        fails.append("`inCurrency` does not multiply by the rate, so the "
                     "conversion is inverted - a ZiG swipe would be recorded "
                     "as about a fortieth of the bill")

    sends = re.findall(r'method:\s*"card",\s*currency_code:\s*cardCcy,'
                       r'(.{0,160}?)amount:\s*([^,\n]+)', src, flags=re.S)
    if len(sends) != 2:
        fails.append(f"expected the till to send a card tender from two "
                     f"places (a fresh sale and a bag already on the till), "
                     f"found {len(sends)}")
    for _, amount in sends:
        if "inCurrency" not in amount:
            fails.append(f"a card tender is sent with amount `{amount.strip()}`, "
                         f"which is the base figure wearing another currency's "
                         f"label - the fault this guard exists for")

    # And the press is refused before the server has to.
    problem = src.split("function tenderProblem", 1)
    if len(problem) < 2 or "rateFor(code)" not in problem[1][:1400]:
        fails.append("`tenderProblem` does not check that the chosen card "
                     "currency has a rate, so picking one without a rate "
                     "still fails at the server after the customer has paid")


# ------------------------------------------------------------ the settle box
def naming_the_bank_is_asked_not_required() -> None:
    src = without_comments(SETTLE.read_text(encoding="utf-8", errors="replace"))
    if 'l.method === "card" && !l.scheme' in src:
        fails.append("the settle dialog still refuses a card line with no "
                     "bank named, so a payment already taken on the machine "
                     "cannot be recorded")
    if 'incomplete.method === "card"' in src:
        fails.append("the settle dialog still has a card arm in its message, "
                     "which now catches a card line held up by its CURRENCY "
                     "and tells the cashier to name a bank instead")
    if "no exchange rate on file for" not in src.lower():
        fails.append("the settle dialog no longer says that a currency has no "
                     "rate, which is the one thing that can still hold a "
                     "line up")


def main() -> int:
    the_server_counts_a_foreign_tender_correctly()
    the_till_converts_before_it_sends()
    naming_the_bank_is_asked_not_required()
    if fails:
        print("a ZiG card payment is not counted in ZiG:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok a card payment in ZiG is recorded in ZiG, for the amount "
          "swiped, and")
    print("   the counter is told before the press when it cannot be")
    return 0


# ---------------------------------------------------------------- the plant
def plant() -> int:
    """Put the fault back and prove the checks above catch it.

    In a fresh subprocess with bytecode off, per a-plant-must-not-write-
    bytecode: a planted module that gets cached outlives the restore and the
    next honest run fails on correct source.
    """
    was = POS.read_bytes()
    text = was.decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    broken = text.replace("amount: inCurrency(owed, cardCcy),",
                          "amount: owed,", 1)
    if broken == text:
        print("plant could not be set: the converted send site was not found "
              "with the newline this file uses", file=sys.stderr)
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
        print("PLANT NOT CAUGHT: the bag's card tender was sent unconverted "
              "and the guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    assert nl
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
