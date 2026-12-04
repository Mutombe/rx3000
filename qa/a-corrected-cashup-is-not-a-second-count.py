"""A committed cash-up can be reconciled again when the SYSTEM was wrong,
and there must be no way to use that to count the drawer a second time.

WHAT THIS IS ABOUT.

`submit_cashup` refuses a second count - counting again once the variance is
known is the one thing a blind count exists to prevent - and its refusal has
always said "ask a manager to record a correction instead". There was no such
thing anywhere in the product, so the sentence named a door that did not
exist, and a drawer reconciled against wrong system figures could not be put
right at all.

Isheanesu's run on 28 November 2026 is the case: a 665.00 ZWG swipe recorded
as a USD swipe of 19.00, so the sheet asked her for nineteen dollars nobody
had taken in dollars. Nothing she counted was wrong. The thing she was
counted against was.

WHAT IS GUARDED.

1. The correction takes NO figures. Only a reason - so a manager cannot reach
   a friendlier variance by entering a friendlier count.
2. The counted side survives it untouched, to the cent.
3. The system side is worked out afresh, so a corrected tender moves the
   variance.
4. The original reconciliation is KEPT, not overwritten.
5. A reason too short to mean anything is refused.

THE PLANT: let the correction take a `counted` mapping and pass it through.
That is the obvious shape - it is what `reconcile` takes - and it silently
turns the one legitimate re-reconciliation into an unlimited recount.

    python -E qa/a-corrected-cashup-is-not-a-second-count.py [--plant]
"""
from __future__ import annotations

import inspect
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
BACKEND = ROOT / "backend"
SOURCE = BACKEND / "app" / "services" / "cashup.py"

PLANT_FROM = """    db: Session, shift: Shift, *, why: str, actor_id: int | None = None,
) -> dict:"""
PLANT_TO = """    db: Session, shift: Shift, *, why: str, actor_id: int | None = None,
    counted: dict | None = None,
) -> dict:"""
PLANT_FROM_2 = """    result = reconcile(db, shift, counted)
    for carried in ("currency", "till_no", "run_number"):"""
PLANT_TO_2 = """    result = reconcile(db, shift, dict(counted or {}) or counted)
    for carried in ("currency", "till_no", "run_number"):"""


def _fresh(plant: bool) -> int:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # ITS OWN DATABASE, EMPTY EVERY TIME. A guard that builds the same rows
    # into a file left behind by its last run fails on a unique constraint and
    # reports it as a product fault - see `a-guard-gets-its-own-database`.
    scratch = pathlib.Path(tempfile.gettempdir()) / "rx-recount-guard.db"
    scratch.unlink(missing_ok=True)
    env["DATABASE_URL"] = "sqlite:///" + str(scratch)
    return subprocess.call(
        [sys.executable, "-E", str(pathlib.Path(__file__).resolve()), "--run"],
        cwd=str(BACKEND), env=env)


def _check() -> int:
    sys.path.insert(0, str(BACKEND))
    import json
    from datetime import datetime

    from app import models
    from app.database import Base, SessionLocal, engine
    from app.services import cashup

    bad: list[str] = []

    # ---- 1. it cannot be handed a count ---------------------------------
    takes = set(inspect.signature(
        cashup.recount_against_corrected_system).parameters)
    for forbidden in ("counted", "coinage", "cash", "counted_cash"):
        if forbidden in takes:
            bad.append(
                f"the correction accepts '{forbidden}'. A path that can be "
                "handed a count IS a second count, whatever it is called, "
                "and the blind count is spent the first time somebody uses "
                "it on their own drawer.")

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # ---- a committed run, counted against a USD swipe ---------------
        # The sheet files a tender under its instrument only where the
        # pharmacy has that instrument; an unknown code is shown under its
        # family instead. So the shop has a card machine, as a real one does.
        db.add(models.PaymentInstrument(
            code="swipe", name="Swipe (card)", method="card",
            currencies="USD,ZWG", active=True))
        who = models.User(username="guard-counter", full_name="Guard",
                          password_hash="x", role="cashier")
        db.add(who)
        db.flush()
        shift = models.Shift(status="closed", opening_float=0.0,
                             user_id=who.id)
        db.add(shift)
        db.flush()
        sale = models.Sale(sale_number="INV-RECOUNT-738", total=19.0,
                           status="paid", payment_method="card",
                           shift_id=shift.id, currency_code="USD")
        db.add(sale)
        db.flush()
        tender = models.SaleTender(
            sale_id=sale.id, method="card", currency_code="USD",
            amount=19.0, rate_used=1.0, amount_in_base=19.0,
            instrument="swipe", shift_id=shift.id)
        db.add(tender)
        db.commit()

        # SHE TICKED THE SWIPE OFF THE TERMINAL'S BATCH, which is the
        # real shape: the sheet offered one card row and she agreed with it.
        first = cashup.reconcile(db, shift, {"swipe:USD": 19.0, "cash": 0.0})
        shift.counted_at = datetime.utcnow()
        cashup.store(shift, first, {}, "")
        db.commit()

        committed_variance = first["variance"]
        committed_counted = first["counted_cash"]

        # ---- the system is corrected: the swipe was in ZiG --------------
        # Exactly what `retender` does, and the reason this path exists.
        tender.currency_code = "ZWG"
        tender.rate_used = 35.0
        tender.amount = 665.0
        db.commit()

        # ---- 2. a reason that says nothing is refused -------------------
        try:
            cashup.recount_against_corrected_system(db, shift, why="oops")
        except cashup.CountError:
            pass
        else:
            bad.append("a four-letter reason was accepted, so a correction "
                       "cannot be told from a mistake six weeks later.")

        after = cashup.recount_against_corrected_system(
            db, shift, why="The swipe was charged in ZiG, FBC slip 8787",
            actor_id=1)
        db.commit()

        # ---- 3. the count is not re-entered, and no total grows ---------
        #
        # A TICK MAY TRAVEL WITH ITS MONEY ACROSS A CURRENCY OF ONE
        # INSTRUMENT - that is `_the_count_follows_the_money`, and it is why
        # this does not assert row-for-row equality. What may never change is
        # the SIZE of what was counted: in total, and per instrument. A
        # drawer that was short must still be short by exactly as much.
        if round(after["counted_cash"], 2) != round(committed_counted, 2):
            bad.append(
                f"the counted cash moved from {committed_counted} to "
                f"{after['counted_cash']}. A correction restates what the "
                "count was measured against, never how much was counted.")
        if round(sum(l["counted"] for l in after["lines"]), 2) != round(
                sum(l["counted"] for l in first["lines"]), 2):
            bad.append("the total counted changed, so a correction can make "
                       "a drawer less short than it was.")
        by_instrument = {}
        for rows, sign in ((first["lines"], 1), (after["lines"], -1)):
            for line in rows:
                code = line["instrument"] or line["method"]
                by_instrument[code] = round(
                    by_instrument.get(code, 0.0) + sign * line["counted"], 2)
        for code, drift in by_instrument.items():
            if abs(drift) >= 0.005:
                bad.append(
                    f"the count on {code} changed by {drift:.2f}. A tick may "
                    "move between the currencies of ONE instrument, never "
                    "into or out of it.")

        # ---- 4. the system side followed the correction -----------------
        moved = {(l["instrument"], l["currency"]): l["system"]
                 for l in after["lines"]}
        if round(moved.get(("swipe", "USD"), 0.0), 2) != 0.0:
            bad.append("the USD swipe row still carries the money, so the "
                       "correction did not reach the sheet.")
        if round(moved.get(("swipe", "ZWG"), 0.0), 2) != 19.0:
            bad.append(
                "the ZiG swipe row does not carry 19.00 in base, so the "
                f"money landed nowhere readable: {moved}")

        # ---- 4b. AND THE TICK WENT WITH IT ------------------------------
        #
        # The point of the whole exercise. Leave her 19.00 on the USD row
        # and the corrected sheet reads -19.00 on ZiG and +19.00 on USD -
        # two variances on a run that is not out by a cent, which accuses
        # the counter twice for somebody else's mistake.
        ticks = {(l["instrument"], l["currency"]): l["counted"]
                 for l in after["lines"]}
        if round(ticks.get(("swipe", "ZWG"), 0.0), 2) != 19.0:
            bad.append(
                "the count did not follow the money onto the ZiG row: "
                f"{ticks}. The sheet now shows two variances where the run "
                "is not out at all.")
        if round(ticks.get(("swipe", "USD"), 0.0), 2) != 0.0:
            bad.append("the USD swipe row still carries the tick as well, so "
                       "the same 19.00 is counted twice.")
        for line in after["lines"]:
            if line["instrument"] == "swipe" and abs(line["difference"]) >= 0.005:
                bad.append(
                    f"{line['label']} {line['currency']} is out by "
                    f"{line['difference']:.2f} after the correction, and "
                    "nothing about that card payment was ever wrong.")

        # ---- 5. the original is kept ------------------------------------
        kept = json.loads(shift.cashup_json or "{}")
        fixes = kept.get("corrections") or []
        if not fixes:
            bad.append("no correction was recorded, so the sheet cannot say "
                       "it was corrected or what it said before.")
        elif round(float(fixes[0]["was"]["variance"] or 0), 2) != round(
                committed_variance, 2):
            bad.append(
                "the correction does not carry the variance that was "
                "committed on the night, so the original is gone.")
        if not (fixes and (fixes[0].get("why") or "").strip()):
            bad.append("the correction carries no reason.")
    finally:
        db.close()

    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\nFAILED: {len(bad)} problem(s).")
        return 1
    print("  a correction takes a reason and no figures.")
    print("  the count survives it to the cent; the system side moves.")
    print("  what was committed on the night is still on the record.")
    print("\nok")
    return 0


def main() -> int:
    if "--run" in sys.argv:
        return _check()

    if "--plant" in sys.argv:
        original = SOURCE.read_text(encoding="utf-8")
        if PLANT_FROM not in original or PLANT_FROM_2 not in original:
            print("the plant's anchors are no longer in the source; "
                  "the guard cannot prove itself.")
            return 2
        try:
            SOURCE.write_text(
                original.replace(PLANT_FROM, PLANT_TO, 1)
                        .replace(PLANT_FROM_2, PLANT_TO_2, 1),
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
