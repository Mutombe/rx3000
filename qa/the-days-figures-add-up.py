"""The day's headline figures reconcile against the sales they are drawn from.

    "Are these numbers correct bro, in perfomance, I need to understand how
    you're calculating them so that we dont lie."

A dashboard is read by somebody who will repeat what it says. So every figure
on `TheDaysWork` is checked here against the rows underneath it, by a second
route that does not share the service's query - because a figure checked
against itself is not checked at all.

TWO FAULTS THIS WAS WRITTEN FOR, both found on real data for 19 November 2026.

  MONEY RECORDED ON THE SALE WAS NOT COUNTED AS TAKEN. "Taken at the till"
  summed `SaleTender.amount_in_base` and nothing else. A sale may instead
  carry its settlement on itself, in `amount_tendered` and `change_due`, and
  32 sales in one November at one pharmacy did - ordinary cash and card
  counter sales, every one marked paid. They were worth 254.25 and none of it
  reached the headline. The screen led with 305.49 taken against 663.49
  invoiced, 100.00 of that difference being sales it could not see. Somebody
  counting the drawer against that figure finds a surplus and goes looking for
  a till error that does not exist.

  A WALK-IN WAS A SUBTRACTION. The hint read `customers - patients_named`,
  which is a count of SALES less a count of PEOPLE, so every regular who came
  back twice was reported once as named and once as a stranger.

THE RULE BEING ENFORCED is that the three money figures close:

    invoiced - collected - still to collect = what the medical aids carry

and that the customer counts close:

    customers = named sales + walk-ins

Neither can be satisfied by accident, and a plant that breaks either is caught
by arithmetic rather than by wording.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-daysfigures.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                  # noqa: E402
from app.database import Base, SessionLocal, engine               # noqa: E402
from app.services import dispensary_performance as perf           # noqa: E402

Base.metadata.create_all(engine)

#: Close enough for money that has been through two roundings.
PENNY = 0.011


def build(db, when: date) -> dict:
    """A day with one of every awkward sale on it.

    Every figure below is arithmetic this file does itself, so the service has
    to agree with a second opinion rather than with its own query.
    """
    ph = models.Pharmacy(name="Guard Pharmacy")
    db.add(ph)
    db.flush()
    tenancy.set_current_pharmacy(ph.id)

    at = models.Branch(name="Main", code="MAIN", pharmacy_id=ph.id)
    db.add(at)
    db.flush()

    who = models.Patient(first_name="Tendai", last_name="Moyo",
                         pharmacy_id=ph.id)
    db.add(who)
    db.flush()

    import datetime as _dt
    stamp = _dt.datetime.combine(when, _dt.time(11, 30))

    def sale(total, *, status="paid", patient=None, tender=None,
             on_itself=None, change=0.0):
        row = models.Sale(sale_number=f"INV{len(made) + 1:05d}", total=total,
                          status=status, created_at=stamp, branch_id=at.id,
                          pharmacy_id=ph.id, patient_id=patient,
                          subtotal=total, payment_method="cash",
                          currency_code="USD",
                          amount_tendered=on_itself, change_due=change)
        db.add(row)
        db.flush()
        if tender is not None:
            db.add(models.SaleTender(sale_id=row.id, amount=tender,
                                     amount_in_base=tender, method="cash",
                                     currency_code="USD", rate_used=1.0,
                                     pharmacy_id=ph.id))
        made.append(row)
        return row

    made: list = []
    # 1. An ordinary settled sale, money on a tender row.
    sale(40.00, tender=40.00, patient=who.id)
    # 2. THE SAME CUSTOMER AGAIN. The old hint called this one a walk-in.
    sale(10.00, tender=10.00, patient=who.id)
    # 3. A walk-in whose money is on the SALE, with change given back. This
    #    is the shape that went uncounted: 20 handed over, 5 back, 15 taken.
    sale(15.00, on_itself=20.00, change=5.00)
    # 4. A walk-in settled on a tender row.
    sale(12.00, tender=12.00)
    # 5. Part settled - the patient paid 2 of 22 and a fund carries the rest.
    sale(22.00, status="pending", tender=2.00, patient=who.id)
    # 6. Nothing paid at all.
    sale(8.00, status="pending")
    # 7. NOT A SALE. Void and credited must not reach any figure here.
    sale(99.00, status="void", tender=99.00)
    sale(77.00, status="credited", tender=77.00)
    db.commit()

    return {
        # 40 + 10 + 15 + 12 + 2 = 79
        "collected": 79.00,
        # 40 + 10 + 15 + 12 + 22 + 8 = 107
        "invoiced": 107.00,
        # 22 raised less 2 taken, and 8 raised less nothing = 28, on 2 sales
        "still_to_collect": 28.00,
        "still_to_collect_count": 2,
        "customers": 6,
        "named_sales": 3,
        "walk_ins": 3,
        "patients_named": 1,
    }


def run() -> list[str]:
    wrong: list[str] = []
    when = date.today() - timedelta(days=1)
    db = SessionLocal()
    try:
        want = build(db, when)
        said = perf.the_day(db, when, when)

        for key, expect in want.items():
            got = said.get(key)
            if got is None:
                wrong.append(f"the day's figures carry no {key!r} at all.")
                continue
            if isinstance(expect, float):
                if abs(float(got) - expect) > PENNY:
                    wrong.append(
                        f"{key} came back {got} and the sales on the day add "
                        f"to {expect:.2f}.")
            elif int(got) != expect:
                wrong.append(
                    f"{key} came back {got} and counting the sales gives "
                    f"{expect}.")

        # ---- THE MONEY CLOSES ------------------------------------------
        #
        # Whatever the three figures are, the only thing that may sit between
        # them is what a medical aid carries. On this day no fund carries
        # anything, so they close exactly - and a figure that silently drops
        # a settled sale shows up here as money nobody is owed and nobody
        # took.
        left = round(float(said["invoiced"]) - float(said["collected"])
                     - float(said["still_to_collect"]), 2)
        if abs(left) > PENNY:
            wrong.append(
                f"{said['invoiced']:.2f} was invoiced, {said['collected']:.2f} "
                f"was taken and {said['still_to_collect']:.2f} is owed, which "
                f"leaves {left:.2f} belonging to nobody. On a day with no "
                f"claim on it those three have to close.")

        # ---- AND THE PEOPLE COUNT CLOSES --------------------------------
        if int(said["named_sales"]) + int(said["walk_ins"]) \
                != int(said["customers"]):
            wrong.append(
                f"{said['customers']} customers served, reported as "
                f"{said['named_sales']} named and {said['walk_ins']} walk-in, "
                f"which add to "
                f"{int(said['named_sales']) + int(said['walk_ins'])}. The two "
                f"halves of a tile have to add to its headline.")

        # A named patient who came back is ONE person and TWO sales, and the
        # distinction is the bug: `patients_named` must never be subtracted
        # from a count of sales.
        if int(said["patients_named"]) >= int(said["named_sales"]):
            wrong.append(
                f"{said['patients_named']} named people against "
                f"{said['named_sales']} named sales - this day was built with "
                f"one patient buying twice, so the two must differ. If they "
                f"are being counted the same way, somebody will subtract one "
                f"from the other again.")
    finally:
        db.close()
    return wrong


def plant() -> int:
    """The old behaviour: takings are tender rows and nothing else."""
    src = ROOT / "backend/app/services/dispensary_performance.py"
    was = src.read_text(encoding="utf-8", newline="")
    good = "    collected += float(tenderless.scalar() or 0)"
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good.strip())
        return 1
    broken = was.replace(good, "    collected += 0.0", 1)
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        mine = pathlib.Path(tempfile.gettempdir()) / "rx-daysfigures-plant.db"
        if mine.exists():
            mine.unlink()
        # A fresh process that writes no bytecode: a planted module cached by
        # the child outlives the restore below and fails the next honest run.
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(__file__)],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "RX_GUARD_DB": str(mine),
                 "DATABASE_URL": f"sqlite:///{mine.as_posix()}",
                 "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - a settled sale that recorded its money "
                  "on itself was dropped from the takings and this passed:")
            print((done.stdout or done.stderr)[-700:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        src.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    complaints = run()
    if complaints:
        print(f"\nFAIL  {len(complaints)} thing(s) the day's figures cannot "
              f"defend\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   the money closes, the customer counts add to their headline, "
          "and money recorded on a sale is money taken")
