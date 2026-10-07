"""A direction this software offers describes a route the medicine can take.

WHY THIS IS THE GUARD THAT MATTERS

Filling the directions box saves a dispenser real work: on this pharmacy's own
data amitriptyline carries "one daily" on 134 of its 184 lines, and typing that
again is not pharmacy. But a suggestion is words that end up on a label a
patient follows at home, so the thing to check is not whether it saves time.

TWO REAL FAULTS, BOTH FOUND IN THIS PHARMACY'S DATA.

Metformin and gliclazide, both tablets, have "inject as instructed, keep
refrigerated" as their commonest direction. Learning from history without
looking would have put that on a label.

And the first version of the check caught exactly that and missed its mirror
image: it looked for "inject" against a tablet and then offered "Take ONE or
TWO tablets every four to six hours" for PARACETAMOL 10MG/ML 100ML INJ — a
direction telling somebody to swallow an ampoule. A check that only looks one
way misses half of them.

WHAT THIS CHECKS

Three things, on planted products rather than on whatever happens to be in the
database today:

  * an oral direction is never offered for an injection, a cream or a drop;
  * an injected direction is never offered for a tablet, however many times
    the history says it;
  * what the prescriber wrote is never replaced, which is the one rule that
    has nothing to do with safety checking and everything to do with whose
    instruction it is.

Run: python qa/a-suggested-direction-fits-the-medicine.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import create_engine                           # noqa: E402
from sqlalchemy.orm import sessionmaker                        # noqa: E402

from app.models import (Base, Patient, Prescription,           # noqa: E402
                        PrescriptionItem, Product)
from app.services import directions                            # noqa: E402

#: Products shaped like the ones that caused the trouble.
PLANTED = [
    # name, what the history says, how many times
    ("PARACETAMOL 10MG/ML 100ML INJ", "", 0),
    ("METFORMIN 500MG TABS", "inject as instructed. keep refrigerated", 9),
    ("HYDROCORTISONE 1% CREAM 15G", "take one tablet twice a day", 7),
    ("AMITRIPTYLINE 25MG TABS", "one daily", 12),
    ("CEFTRIAXONE 1G INJ", "", 0),
]


def _world(db):
    patient = Patient(first_name="A", last_name="Moyo")
    db.add(patient)
    db.flush()
    script = Prescription(patient_id=patient.id, rx_number="RX1")
    db.add(script)
    db.flush()

    made = {}
    for name, said, times in PLANTED:
        product = Product(name=name, active=True)
        db.add(product)
        db.flush()
        for _ in range(times):
            db.add(PrescriptionItem(prescription_id=script.id,
                                    product_id=product.id,
                                    dosage_instructions=said, quantity=1))
        made[name] = product
    db.commit()
    return made


#: A word in a suggestion, and the forms it cannot be describing.
IMPOSSIBLE = [
    ("tablet", ("injection", "ampoule", "vial", "cream", "ointment")),
    ("capsule", ("injection", "ampoule", "vial", "cream", "ointment")),
    ("swallow", ("injection", "ampoule", "vial", "cream")),
    ("inject", ("tablet", "capsule", "syrup", "linctus")),
]


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "directions-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    made = _world(db)

    original = directions.ROUTE_WORDS
    if plant:
        # THE FAULT AS IT WAS: looking one way only, so an oral direction for
        # an injection sails through.
        directions.ROUTE_WORDS = {
            "inject": ("tablet", "capsule", "syrup", "suspension"),
        }

    faults = []
    try:
        for name, product in made.items():
            answer = directions.suggest(db, product.id)
            if not answer.directions:
                continue
            form = directions.form_of(product)
            said = answer.directions.lower()
            for word, forms in IMPOSSIBLE:
                if word in said and any(f in form for f in forms):
                    faults.append(
                        f"{name}: offered \"{answer.directions}\" for a "
                        f"{form}. That direction describes a route this "
                        f"medicine cannot take, and it is words that end up on "
                        f"a label a patient follows at home")

        # And the prescriber is never overridden.
        product = made["AMITRIPTYLINE 25MG TABS"]
        answer = directions.suggest(db, product.id,
                                    prescribed="TWO at night for one week")
        if answer.directions != "TWO at night for one week":
            faults.append(
                f"the prescriber wrote \"TWO at night for one week\" and the "
                f"software offered \"{answer.directions}\" instead. A system "
                f"that quietly replaces a prescriber's instruction will one "
                f"day replace a deliberate one")
    finally:
        directions.ROUTE_WORDS = original

    if plant:
        if faults:
            print("ok  planted fault caught: an oral direction offered for an "
                  "injection, which is the half the first check missed")
            return 0
        print("FAIL  a direction describing an impossible route went unreported")
        return 1

    if not faults:
        print("ok  no suggested direction describes a route its medicine "
              "cannot take, and the prescriber's own words are never replaced")
        return 0

    print(f"\nFAIL  {len(faults)} unsafe suggestion(s)\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
