# -*- coding: utf-8 -*-
"""A dispensing that was refused leaves a trail, and the estimate says its basis.

TWO FAULTS, BOTH OF THEM SILENT, BOTH REPORTED FROM THE COUNTER

ONE. A dispensing that the server refused left no record of any kind. There
are some thirty refusals inside the dispense endpoint - a spent repeat, a pack
that is not that medicine, a hold, a scheme with no member number, a shelf
with less on it than the script asks for - and each one put a sentence on one
screen and left nothing behind. The script went back on the worklist looking
exactly like one nobody had opened; the next dispenser repeated the attempt in
front of the same patient; and "what keeps failing here, and on what" could
not be answered from this database at all.

So each refusal is kept with the words the dispenser read and the lines they
had ticked, it is closed when the same script does go out, and the rail says
which scripts are carrying one. This guard checks all three, and checks that
the trail survives the refusal rolling the request's transaction back - which
is the part that would quietly keep only the failures nobody cares about.

TWO. The shortfall the Pay & dispense dialog showed was worked out from two
house constants - medicine at full cover, everything else at four fifths -
whoever the scheme was and whatever had been agreed with it. It was printed in
bold as an "estimated shortfall", and a dispenser reads a bold figure out loud
to the patient in front of them. The estimate reads the scheme's own recorded
terms now, and where the pharmacy has recorded none it says so instead of
answering with arithmetic: `basis` is "terms" or "unknown", and the screen
prints a figure only for the first.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED. `app.config` reads this
# once at import and `app.database` builds its engine from it, so a guard that
# writes says where before the first import or it writes to whatever the
# developer's own `.env` points at. `dispense_attempts.record` opens its own
# `SessionLocal`, which is the whole point of it and also the reason this
# cannot be faked with a local engine: the row has to land in the same
# database the rest of the guard reads.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "refused-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from app import tenancy                                       # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (DispenseAttempt, Doctor, MedicalAid,   # noqa: E402
                        Patient, Pharmacy, Prescription,
                        PrescriptionItem, Product, User)
from app.services import claims_engine, dispense_attempts      # noqa: E402

passed = failed = 0


def check(said: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")
    return ok


Base.metadata.create_all(bind=engine)
# `job_session`, because the rows below are tenant rows: a bare `SessionLocal`
# writes them with no pharmacy, and then the service's own stamped session
# cannot see the script it is being asked about. Which is the fault this house
# has already paid for once, and the reason the helper exists.
db = job_session()
with tenancy.unscoped():
    shop = Pharmacy(name="Guard Pharmacy")
    db.add(shop)
    db.commit()
tenancy.set_current_pharmacy(shop.id)

user = User(username="guard", full_name="Guard Pharmacist", role="pharmacist",
            password_hash="x")
scheme_with_terms = MedicalAid(name="Terms Health", scheme_code="TRM",
                               levy_percent=10.0)
scheme_bare = MedicalAid(name="Nothing Recorded Health", scheme_code="NRH")
db.add_all([user, scheme_with_terms, scheme_bare])
db.commit()

doctor = Doctor(name="Dr Guard")
product = Product(name="Amoxil 500mg caps", unit_price=20.0, pack_size="1",
                  quantity_on_hand=100, category="medicine")
patient = Patient(first_name="Tendai", last_name="Guard",
                  medical_aid_id=scheme_with_terms.id,
                  medical_aid_number="MEM-1")
db.add_all([doctor, product, patient])
db.commit()

rx = Prescription(patient_id=patient.id, doctor_id=doctor.id,
                  rx_number="RX-GUARD-1", status="active")
db.add(rx)
db.commit()
line = PrescriptionItem(prescription_id=rx.id, product_id=product.id,
                        quantity=10, dosage_instructions="One daily")
db.add(line)
db.commit()

print("A dispensing that did not go through")

# --- the trail ------------------------------------------------------------
dispense_attempts.record(
    rx_id=rx.id, item_ids=[line.id], user=user,
    detail="Alliance Health requires the pharmacy's AHFoZ number.",
    status_code=400)

rows = dispense_attempts.rows(db)
check("a refusal is kept", len(rows) == 1, f"{len(rows)} rows")
one = rows[0] if rows else {}
check("in the words the dispenser read",
      one.get("reason", "").startswith("Alliance Health requires"),
      f"reason is {one.get('reason')!r}")
check("with the script it was about", one.get("rx_number") == "RX-GUARD-1")
check("with the lines that were ticked",
      one.get("item_ids") == [line.id] and "Amoxil" in one.get("lines", ""),
      f"{one.get('item_ids')} / {one.get('lines')!r}")
check("and named as a refusal rather than a fault",
      one.get("kind") == "refused")

# A DICT DETAIL, which is what the message guard raises. It arrives here while
# another error is on its way up, so it may never raise on its way past.
dispense_attempts.record(
    rx_id=rx.id, item_ids=[line.id], user=user,
    detail={"error_code": "MESSAGE_UNACKNOWLEDGED",
            "message": "Acknowledge the allergy warning first."},
    status_code=409)
rows = dispense_attempts.rows(db)
check("a refusal raised as a dict keeps its sentence, not its repr",
      any(r["reason"] == "Acknowledge the allergy warning first." for r in rows),
      str([r["reason"] for r in rows]))

dispense_attempts.record(rx_id=rx.id, item_ids=[line.id], user=user,
                         detail="ZeroDivisionError: division by zero",
                         status_code=500)
rows = dispense_attempts.rows(db)
check("a fault is told apart from a refusal",
      sorted({r["kind"] for r in rows}) == ["fault", "refused"],
      str(sorted({r["kind"] for r in rows})))

check("the rail counts what is outstanding on the script",
      dispense_attempts.open_for(db, [rx.id]).get(rx.id) == 3,
      str(dispense_attempts.open_for(db, [rx.id])))

# --- IT SURVIVES THE ROLLBACK, which is the point of its own session -------
#
# A refusal has usually left rows half-built on the request's transaction, and
# the endpoint rolls that back before re-raising. A trail written on the
# request's session would go with it, keeping precisely the failures that cost
# nothing and none of the ones that did.
db.rollback()
check("and it is still there after the request's transaction is rolled back",
      len(dispense_attempts.rows(db)) == 3,
      f"{len(dispense_attempts.rows(db))} rows survived")

# --- closing it off --------------------------------------------------------
dispense_attempts.settle(db, rx_id=rx.id, sale_id=None)
db.commit()
check("the medicine going out closes them",
      dispense_attempts.rows(db) == [] and not dispense_attempts.open_for(db, [rx.id]),
      str(dispense_attempts.rows(db)))
check("and they are still readable when the closed ones are asked for",
      len(dispense_attempts.rows(db, outstanding_only=False)) == 3)
check("each closed row says when the script did go out",
      all(r["settled_at"] for r in
          dispense_attempts.rows(db, outstanding_only=False)))

kept = db.query(DispenseAttempt).count()
check("nothing is deleted on the way through", kept == 3, f"{kept} rows")

# --- the estimate's basis --------------------------------------------------
print("\nWhat the Pay & dispense dialog is allowed to say")

lines = [(product, 10)]
told = claims_engine.estimate(db, patient, lines)
check("a scheme with recorded terms gives a figure, and says that is why",
      told.get("basis") == "terms" and told["patient_pays"] > 0.005,
      str(told))
check("and the figure is the scheme's own levy, not a house constant",
      # 10 units at 20.00 a pack of 1 is 200.00; the scheme's levy is 10%.
      abs(told["patient_pays"] - 20.0) < 0.011 and abs(told["scheme_pays"] - 180.0) < 0.011,
      str(told))

patient.medical_aid_id = scheme_bare.id
db.commit()
db.refresh(patient)
blank = claims_engine.estimate(db, patient, lines)
check("a scheme with NO recorded terms says so instead of guessing",
      blank.get("basis") == "unknown", str(blank))
check("and says it in words a dispenser can repeat to the patient",
      "claim decides" in (blank.get("why") or "").lower(),
      f"why is {blank.get('why')!r}")
check("with the whole bill as the patient's, which is what the till asks for "
      "if the claim is refused outright",
      abs(blank["patient_pays"] - blank["total"]) < 0.005, str(blank))
check("and what the funder is ASKED for either way, which is always known",
      abs((blank.get("claimed") or 0) - 200.0) < 0.011, str(blank))

# THE CHECK IS SENSITIVE TO THE FAULT. The old answer for a scheme with no
# terms was the house rule: a medicine line covered in full, so nothing for
# the patient at all. If that is what came back now, the dialog would be
# printing "Fully covered. Nothing to collect." about a scheme nobody here
# knows anything about.
#
# `_apply_rule` and its two constants are GONE, so the comparison is against
# what they would have said rather than against a call: a medicine line at
# 200.00, covered at MEDICINE_COVER = 1.0, approved 200.00 and nothing for the
# patient. The constants were deleted on 24 October 2026 because the claim
# engine was still using them after the estimate had stopped - filing claims
# `approved` for 381.89 of stock no funder had agreed to pay for.
check("the same check, measured against what the old house rule would have "
      "said, sees the difference",
      blank["scheme_pays"] == 0.0,
      f"the old rule would have approved 200.00 of 200.00; the estimate says "
      f"{blank['scheme_pays']}")
check("and the house constants it came from are gone for good",
      not hasattr(claims_engine, "MEDICINE_COVER")
      and not hasattr(claims_engine, "_apply_rule"),
      "a house cover constant is back in claims_engine")

db.close()
print(f"\n  {passed} passed, {failed} failed")
if failed:
    print("\nA refused dispensing is being forgotten, or the dialog is quoting "
          "a figure with nothing behind it.")
    sys.exit(1)
print("\nA refusal is kept with the words that were read, closed when the "
      "script goes out, and the estimate says whose terms it is quoting.")
sys.exit(0)
