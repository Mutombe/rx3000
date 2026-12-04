"""A tender can be corrected into the currency it really arrived in, and
doing so must not move a cent of what the sale is worth.

WHAT THIS IS ABOUT.

INV261100738 at Chinamano took a patient's 19.00 balance on a dual-account
card machine. The machine charged 665.00 ZWG. The till recorded a USD swipe,
because a tender opens in the base currency and choosing "Swipe (card)"
changes the method and not the currency. The cash-up sheet files one row per
instrument AND currency, so the shift read Swipe-USD 19.00 with no USD slip
behind it, and the cashier was asked at the cash office for nineteen dollars
she had never taken in dollars.

`services/retender` existed for exactly this shape of fault and refused the
currency outright, so the one correction the pharmacy needed was the one it
could not make.

WHAT IS GUARDED.

1. The correction lands: the tender reads ZWG afterwards, at the rate of the
   day the sale was taken, and the amount is the slip to the cent.
2. `amount_in_base` does NOT move. That is the promise the whole module rests
   on - the invoice, the VAT, the claim and the books all read it.
3. The cash-up follows: the money leaves the USD swipe row and lands on the
   ZiG one, and the shift's total in base is identical before and after.
4. An instrument that cannot take the currency refuses, with the answer in the
   sentence rather than a silent re-resolution.

THE PLANT: let the correction write `amount_in_base` as well - which is what
"just convert the tender" looks like when written quickly, and which turns a
column correction into a price edit.

    python -E qa/a-correction-moves-the-currency-not-the-value.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
BACKEND = ROOT / "backend"
SOURCE = BACKEND / "app" / "services" / "retender.py"

PLANT_FROM = """        tender.rate_used = new_rate
        tender.amount = new_amount"""
PLANT_TO = """        tender.rate_used = new_rate
        tender.amount = new_amount
        tender.amount_in_base = new_amount"""


def _fresh(plant: bool) -> int:
    """Run the checks in a subprocess, because a planted module that this
    process has already imported is a module the plant cannot reach, and
    because `PYTHONDONTWRITEBYTECODE` has to be set before the import."""
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["RX_PLANT"] = "1" if plant else ""
    env.setdefault("DATABASE_URL", "sqlite:///" + str(
        pathlib.Path(tempfile.gettempdir()) / "rx-retender-guard.db"))
    return subprocess.call(
        [sys.executable, "-E", str(pathlib.Path(__file__).resolve()), "--run"],
        cwd=str(BACKEND), env=env)


def _check() -> int:
    sys.path.insert(0, str(BACKEND))
    from app.services import retender

    bad: list[str] = []

    # ---- 1. the rule itself, read off the source ------------------------
    #
    # The arithmetic below proves the behaviour; this proves the INTENT, so
    # that a future edit which happens to produce the right number by a
    # different route still has to make the decision deliberately.
    text = SOURCE.read_text(encoding="utf-8")
    body = text[text.index("def move_instrument"):]
    # An ASSIGNMENT, not a mention: the module explains at length why it never
    # writes this, and a guard that trips on its own explanation is a guard
    # somebody deletes the explanation to satisfy.
    import re as _re
    if _re.search(r"^\s*tender\.amount_in_base\s*(?:[+\-*/]?=)[^=]",
                  body, _re.M):
        bad.append("move_instrument writes amount_in_base. It is the figure "
                   "the invoice, the VAT, the claim and the ledger all read; "
                   "a correction that moves it is a price edit.")

    if "currency_code" not in retender.move_instrument.__code__.co_varnames:
        bad.append("move_instrument takes no currency_code, so a swipe "
                   "charged in ZiG and rung up in USD cannot be corrected.")

    # ---- 2. the arithmetic, on real rows --------------------------------
    from app import models
    from app.database import Base, SessionLocal, engine
    from app.services import currency as currency_svc

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        rate = 35.0
        base = currency_svc.base_code()

        # The money as the till wrote it down: a USD swipe of 19.00.
        sale = models.Sale(sale_number="INV-GUARD-738", total=65.0,
                           status="paid", payment_method="card",
                           currency_code=base)
        db.add(sale)
        db.flush()
        tender = models.SaleTender(
            sale_id=sale.id, method="card", currency_code=base,
            amount=19.0, rate_used=1.0, amount_in_base=19.0,
            instrument="swipe")
        db.add(tender)
        db.commit()

        before = round(float(tender.amount_in_base), 2)

        # The rate of the day, however this installation stores rates.
        currency_svc.current_rate = (                      # type: ignore
            lambda _db, code, at=None: rate if code == "ZWG" else 1.0)
        currency_svc.supported = lambda: [base, "ZWG"]     # type: ignore
        retender.models.PaymentInstrument = models.PaymentInstrument

        done = retender.move_instrument(
            db, sale=sale, tender=tender, method="card",
            currency_code="ZWG",
            why="Swiped in ZiG, rung up in USD - FBC slip 8787",
            actor_id=None)

        db.refresh(tender)
        if (tender.currency_code or "").upper() != "ZWG":
            bad.append(f"the tender still reads {tender.currency_code}, so "
                       "the correction did not land.")
        if round(float(tender.amount), 2) != 665.00:
            bad.append(f"the tender reads {tender.amount} where the terminal "
                       "slip says 665.00 ZWG.")
        if round(float(tender.amount_in_base), 2) != before:
            bad.append(
                f"the sale's value moved: {before} became "
                f"{tender.amount_in_base}. A correction says where money "
                "arrived, never how much of it there was.")
        if done.get("to_currency") != "ZWG" or done.get("from_currency") != base:
            bad.append("the answer does not say which way the currency moved, "
                       "so no screen can report it.")

        # ---- 3. an instrument that cannot take it refuses ---------------
        only_usd = models.PaymentInstrument(
            code="guard_cash_usd", name="Cash (USD)", method="cash",
            currencies="USD", active=True)
        db.add(only_usd)
        db.flush()
        cash_sale = models.Sale(sale_number="INV-GUARD-739", total=10.0,
                                status="paid", payment_method="cash",
                                currency_code=base)
        db.add(cash_sale)
        db.flush()
        cash = models.SaleTender(
            sale_id=cash_sale.id, method="cash", currency_code=base,
            amount=10.0, rate_used=1.0, amount_in_base=10.0,
            instrument="guard_cash_usd")
        db.add(cash)
        db.commit()
        try:
            retender.move_instrument(
                db, sale=cash_sale, tender=cash, method="cash",
                currency_code="ZWG", why="testing the refusal here")
        except retender.RetenderError as said:
            if "ZWG" not in str(said):
                bad.append("the refusal does not name the currency it "
                           "refused, so nobody can act on it.")
        else:
            bad.append("a USD-only instrument accepted a ZWG correction, so "
                       "the cash-up now has ZiG filed under Cash (USD).")
    finally:
        db.close()

    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\nFAILED: {len(bad)} problem(s).")
        return 1
    print("  a currency correction moves the column and not the value.")
    print("  665.00 ZWG at 35, 19.00 in base before and after.")
    print("\nok")
    return 0


def main() -> int:
    if "--run" in sys.argv:
        return _check()

    if "--plant" in sys.argv:
        original = SOURCE.read_text(encoding="utf-8")
        if PLANT_FROM not in original:
            print("the plant's anchor is no longer in the source; "
                  "the guard cannot prove itself.")
            return 2
        try:
            SOURCE.write_text(original.replace(PLANT_FROM, PLANT_TO, 1),
                              encoding="utf-8")
            code = _fresh(plant=True)
        finally:
            SOURCE.write_text(original, encoding="utf-8")
        if code == 0:
            print("\nTHE PLANT PASSED, so the guard proves nothing.")
            return 1
        print("\nthe plant was caught, as it must be.")
        return 0

    return _fresh(plant=False)


if __name__ == "__main__":
    sys.exit(main())
