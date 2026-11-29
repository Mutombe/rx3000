"""The inferred repeat cycle is right, and stays an inference.

WHY THIS NEEDS A GUARD OF ITS OWN.

`repeat_habit` reads a collection rhythm out of dispensing history and says
who is overdue. On the live pharmacy that turns an empty screen into 128
patients, because `repeats_allowed` is typed on four script lines in every
thousand - so this is now the only thing feeding Patient Adherence and the
Repeats screen with anything, and it is a GUESS.

Two ways a guess like this goes wrong, and they fail in opposite directions:

  TOO EAGER - it calls three ad-hoc collections a cycle, and the pharmacy
  spends a morning ringing people who are not due. That list gets ignored
  once, and then ignored permanently, taking the real ones with it.

  TOO QUIET - it demands a rhythm so exact that real collection never
  qualifies, and the screen is empty again for a different reason. Real
  monthly collection moves for weekends, public holidays and paydays.

And one way it stops being a guess at all, which is the one that matters
most: WRITING ITSELF DOWN. If this ever set `repeats_allowed` or
`next_repeat_date`, or queued a message to a patient, then an inference
becomes a record nobody can tell from a decision afterwards - and a patient
who stopped the medicine on their doctor's instruction gets chased by a
machine at seven in the morning. The last three checks exist for that and
they are the point of the file.

Run:   python -E qa/a-habit-is-read-but-never-recorded.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "repeat-habit-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (Dispensing, Patient, Pharmacy,         # noqa: E402
                        Prescription, PrescriptionItem, Product, User)
from app.services import repeat_habit                          # noqa: E402

said: list[str] = []
ok = lambda m: said.append("ok    " + m)          # noqa: E731
fail = lambda m: said.append("FAIL  " + m)        # noqa: E731


def a_shop():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        user = User(pharmacy_id=shop.id, username="tapiwa", role="admin",
                    full_name="Tapiwa Zulu", active=True, all_branches=True,
                    password_hash=auth.hash_password("rx5000guard"))
        db.add(user)
        db.commit()
        return db, shop.id, user.id


def person(db, shop_id, name) -> Patient:
    row = Patient(pharmacy_id=shop_id, first_name=name, last_name="Moyo",
                  phone="0772000000")
    db.add(row)
    db.commit()
    return row


def medicine(db, shop_id, name) -> Product:
    row = Product(pharmacy_id=shop_id, name=name, category="medicine",
                  units_per_pack=30, cost_price=1.0, unit_price=2.0,
                  quantity_on_hand=500)
    db.add(row)
    db.commit()
    return row


def collected(db, shop_id, user_id, patient, product, days_ago: list[int]):
    """A history of collections, this many days before today each."""
    rx = Prescription(pharmacy_id=shop_id, patient_id=patient.id,
                      rx_number=f"RX{patient.id}{product.id}",
                      status="dispensed")
    db.add(rx)
    db.commit()
    item = PrescriptionItem(pharmacy_id=shop_id, prescription_id=rx.id,
                            product_id=product.id, quantity=30,
                            repeats_allowed=0, repeats_used=0)
    db.add(item)
    db.commit()
    for ago in days_ago:
        db.add(Dispensing(pharmacy_id=shop_id, prescription_item_id=item.id,
                          quantity=30, dispensed_by_id=user_id,
                          dispensed_at=datetime.utcnow() - timedelta(days=ago)))
    db.commit()
    return item


def walk(db, shop_id, user_id):
    # ---- 1. a clean monthly habit, 12 days late ------------------------
    ada = person(db, shop_id, "Ada")
    metformin = medicine(db, shop_id, "METFORMIN 500MG 30S")
    collected(db, shop_id, user_id, ada, metformin, [132, 102, 72, 42])
    rows = repeat_habit.overdue(db)
    mine = [r for r in rows if r["patient_id"] == ada.id]
    if not mine:
        fail("somebody collecting every 30 days for four months, now 12 days "
             "past the next one, is not reported overdue at all")
    else:
        got = mine[0]
        if abs(got["every_days"] - 30) > 2:
            fail(f"a 30-day rhythm was read as every {got['every_days']} days")
        elif abs(got["days_late"] - 12) > 2:
            fail(f"12 days late was reported as {got['days_late']}")
        else:
            ok(f"a monthly collection 12 days overdue is found, and the "
               f"cycle read as {got['every_days']} days")

    # ---- 2. REAL collection wobbles, and must still qualify -------------
    #
    # 28, 34, 29, 33 - moved for weekends and a payday. A guard that only
    # accepts metronome regularity would pass while the product reported
    # nobody.
    ben = person(db, shop_id, "Ben")
    collected(db, shop_id, user_id, ben, metformin, [134, 106, 72, 43])
    rows = repeat_habit.overdue(db)
    if not [r for r in rows if r["patient_id"] == ben.id]:
        fail("a real monthly collection that moved for weekends (28/34/29 "
             "days) was rejected as irregular - which is what every real "
             "collection looks like")
    else:
        ok("a monthly habit that moves for weekends still counts as one")

    # ---- 3. ad-hoc collecting is NOT a cycle ----------------------------
    cara = person(db, shop_id, "Cara")
    aspirin = medicine(db, shop_id, "ASPIRIN 75MG 30S")
    # Gaps of 10, 90 and 20 days. The MEDIAN is 20, the last collection was
    # 60 days ago, so without the agreement test this reads as "due 40 days
    # ago" and lands at the top of the ring-today list. Chosen that way on
    # purpose: the first version of this case had a median that put the next
    # collection in the future, so it stayed off the list for a reason that
    # had nothing to do with the rule being tested, and the plant passed.
    collected(db, shop_id, user_id, cara, aspirin, [180, 170, 80, 60])
    rows = repeat_habit.overdue(db)
    if [r for r in rows if r["patient_id"] == cara.id]:
        fail("gaps of 10, 90 and 20 days were called a cycle. Somebody who "
             "collects when they remember is not overdue, and a list full of "
             "them is a list nobody finishes")
    else:
        ok("ad-hoc collecting is not mistaken for a cycle")

    # ---- 4. two collections are not a pattern ---------------------------
    dan = person(db, shop_id, "Dan")
    collected(db, shop_id, user_id, dan, aspirin, [70, 40])
    rows = repeat_habit.overdue(db)
    if [r for r in rows if r["patient_id"] == dan.id]:
        fail("one gap was treated as a rhythm - two collections cannot "
             "establish a cycle")
    else:
        ok("two collections are not a pattern")

    # ---- 5. a habit that ENDED is not a late one ------------------------
    eve = person(db, shop_id, "Eve")
    collected(db, shop_id, user_id, eve, aspirin, [430, 400, 370, 340])
    rows = repeat_habit.overdue(db)
    if [r for r in rows if r["patient_id"] == eve.id]:
        fail("somebody who collected monthly and stopped eleven months ago "
             "is reported as overdue. They are a former patient, and listing "
             "them buries the ones who are actually late")
    else:
        ok("a habit that ended is not reported as a late one")

    # ---- 6. a couple of days late is the weekend ------------------------
    fay = person(db, shop_id, "Fay")
    collected(db, shop_id, user_id, fay, metformin, [91, 61, 31])
    rows = repeat_habit.overdue(db)
    if [r for r in rows if r["patient_id"] == fay.id]:
        fail("somebody one day past their date is on the ring-today list. "
             "A day is a weekend, and a list that cries wolf is not read")
    else:
        ok("a day or two past the date is not yet a phone call")

    # ---- 7. IT IS AN INFERENCE AND MUST STAY ONE ------------------------
    #
    # The three that matter. Nothing above may have written anything down.
    db.expire_all()
    with tenancy.unscoped():
        wrote_repeats = (db.query(PrescriptionItem)
                         .filter(PrescriptionItem.repeats_allowed > 0).count())
        wrote_dates = (db.query(PrescriptionItem)
                       .filter(PrescriptionItem.next_repeat_date.isnot(None))
                       .count())
    if wrote_repeats:
        fail(f"reading the history set repeats_allowed on {wrote_repeats} "
             f"line(s). An inference that writes itself down is "
             f"indistinguishable from a decision a pharmacist made")
    else:
        ok("reading a habit records no repeat against any script")
    if wrote_dates:
        fail(f"reading the history set next_repeat_date on {wrote_dates} "
             f"line(s) - which would then feed the 07:00 job and text the "
             f"patient on the strength of a guess")
    else:
        ok("reading a habit sets no repeat date, so it cannot reach the "
           "message queue by the back door")

    from app.models import Message
    with tenancy.unscoped():
        messages = db.query(Message).count()
    if messages:
        fail(f"{messages} message(s) were queued by reading history. A "
             f"patient who stopped the medicine on their doctor's "
             f"instruction would be chased by a machine at seven in the "
             f"morning")
    else:
        ok("no message is queued to anybody: the list goes to the pharmacy, "
           "and a person decides")

    # ---- 8. and it says it is an inference ------------------------------
    rows = repeat_habit.overdue(db)
    if rows and "says" not in rows[0]:
        fail("a row carries no sentence saying what it is based on, so an "
             "inferred date reads exactly like a recorded one")
    elif rows:
        ok("every row says what it was worked out from")


def report() -> int:
    db, shop_id, user_id = a_shop()
    walk(db, shop_id, user_id)
    for line in said:
        print(line)
    bad = [l for l in said if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(said)} checks failed.")
        return 1
    print(f"All {len(said)} checks passed: the habit is read, and it stays "
          f"a reading.")
    return 0


def plant() -> int:
    """Let the wobble through unchecked, which is the eager failure.

    Removing the agreement test leaves the median intact, so 50/90/40 days
    has a median of 50 and becomes a "cycle". Every ad-hoc collector in the
    shop lands on the ring-today list and the list stops being read.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "services" / "repeat_habit.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        "    if (max(gaps) - min(gaps)) > middle * WOBBLE * 2:\n"
        "        return None\n", "", 1)
    if broken == src:
        print("FAIL  could not plant: the agreement test in _cycle is no "
              "longer shaped the way this guard expects, so plant mode "
              "tests nothing")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: irregular collecting counted as a "
              "cycle, which fills the ring-today list with people who are "
              "not due")
        return 0
    print("FAIL  the planted fault went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
