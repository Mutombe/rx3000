# -*- coding: utf-8 -*-
"""The patient app shows a person their own pharmacies and nobody else's.

WHY THIS IS THE GUARD THAT MATTERS

Everything else in the patient app is a convenience. This is the one property
that, if it breaks, hands one person another person's medical record: their
scripts, their chronic conditions, where they live and when the driver is
coming.

It can break quietly. The system's whole defence is `tenancy`, which narrows
every query to one pharmacy, and the patient app is the ONE place that
deliberately steps outside it, because a person signs in once and deals with
several pharmacies. `services/patient_app.py` answers that with a loop rather
than a widened query, so that the dangerous query is never written down. This
checks the loop actually loops, and that the two estate wide reads it does
need refuse an account that has proved nothing.

The classic way this fails is not exotic. It is a missing `account_id` on one
filter, which in development looks like nothing at all because there is one
account on the machine. That is what `--plant` puts back.

HERMETIC ON PURPOSE

Builds its own database in memory, with two pharmacies, two people and one
handset each, and throws it away. It touches no real patient, which is the
only acceptable way to test a thing like this.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from sqlalchemy import create_engine                        # noqa: E402
from sqlalchemy.orm import sessionmaker                     # noqa: E402

from app import tenancy                                     # noqa: E402
from app.database import Base                               # noqa: E402
from app.models import (Patient, PatientAccount,            # noqa: E402
                        PatientLink, Pharmacy)
from app.services import patient_app                        # noqa: E402

#: One handset, on the books of both pharmacies. The other person is on the
#: books of the second only, and must never appear.
MINE = "+263772123456"
THEIRS = "+263772987654"


def a_world():
    """Two pharmacies, two people, nothing shared but the schema."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    tenancy.install(Session)
    db = Session()
    tenancy.stamp(db)

    with tenancy.unscoped():
        one = Pharmacy(name="Alpha Pharmacy")
        two = Pharmacy(name="Beta Pharmacy")
        db.add_all([one, two])
        db.commit()

        # The same handset, written differently at each counter, which is the
        # ordinary case and the reason phone_number.same exists.
        db.add_all([
            Patient(pharmacy_id=one.id, first_name="Nomsa",
                    last_name="Khumalo", phone="0772 123 456"),
            Patient(pharmacy_id=two.id, first_name="Nomsa",
                    last_name="Khumalo", phone="+263772123456"),
            # Somebody else entirely, at Beta.
            Patient(pharmacy_id=two.id, first_name="Tendai",
                    last_name="Moyo", phone="0772987654"),
        ])
        db.commit()
    return db, one.id, two.id


def verified(db, phone: str) -> PatientAccount:
    from datetime import datetime

    account = patient_app.account_for(db, phone)
    account.verified_at = datetime.utcnow()
    db.commit()
    return account


def faults() -> list[str]:
    bad: list[str] = []
    db, alpha, beta = a_world()

    mine = verified(db, MINE)
    theirs = verified(db, THEIRS)

    # ---- an account that has proved nothing discovers nothing -------------
    unproved = patient_app.account_for(db, "0771000000")
    if patient_app.pharmacies_holding(db, unproved):
        bad.append("an account that has not proved its handset was told "
                   "which pharmacies hold a number")
    try:
        patient_app.claim(db, unproved, beta)
        bad.append("an account that has not proved its handset was allowed "
                   "to claim a patient record")
    except PermissionError:
        pass

    # ---- discovery finds both of mine, and says nothing about anyone ------
    held = patient_app.pharmacies_holding(db, mine)
    names = sorted(h["name"] for h in held)
    if names != ["Alpha Pharmacy", "Beta Pharmacy"]:
        bad.append(f"discovery should find both pharmacies, found {names}")
    for entry in held:
        for leak in ("first_name", "last_name", "name_on_record", "scripts"):
            if leak in entry:
                bad.append(f"discovery leaked {leak!r}, which needs a link")

    # ---- link ONE pharmacy only ------------------------------------------
    made = patient_app.claim(db, mine, alpha)
    if made != 1:
        bad.append(f"claiming Alpha should link one record, linked {made}")

    seen = patient_app.everything(db, mine)
    shops = [p["pharmacy"] for p in seen["pharmacies"]]
    if shops != ["Alpha Pharmacy"]:
        bad.append(f"after linking Alpha only, the app showed {shops}")
    blob = repr(seen)
    if "Tendai" in blob or "Moyo" in blob:
        bad.append("another person's record appeared in the aggregate")
    if "Beta" in str(shops):
        bad.append("an unlinked pharmacy appeared in the aggregate")

    # ---- a second person's account is entirely separate -------------------
    patient_app.claim(db, theirs, beta)
    other = patient_app.everything(db, theirs)
    if any("Khumalo" in repr(p) for p in other["pharmacies"]):
        bad.append("one account's aggregate carried another account's patient")

    # ---- the loop puts the tenant back the way it found it ----------------
    tenancy.set_current_pharmacy(beta)
    patient_app.everything(db, mine)
    if tenancy.current_pharmacy_id() != beta:
        bad.append(f"the aggregate left the current pharmacy as "
                   f"{tenancy.current_pharmacy_id()}, not {beta} as it found "
                   f"it, so whatever runs next is scoped to the wrong shop")
    tenancy.set_current_pharmacy(None)

    # ---- revoking takes it away ------------------------------------------
    link = patient_app.live_links(db, mine)[0]
    patient_app.revoke(db, mine, link.id)
    if patient_app.everything(db, mine)["pharmacies"]:
        bad.append("a revoked link still showed its pharmacy")
    if db.query(PatientLink).filter(PatientLink.id == link.id).first() is None:
        bad.append("revoking DELETED the link; it should be marked, so that "
                   "who could see this record in March has an answer")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  the patient app shows an account its linked pharmacies "
              "and nothing else: discovery refuses an unproved handset, the "
              "aggregate carries no unlinked shop and no other person, and "
              "the loop leaves the tenant as it found it")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with the patient app seam\n")
    for line in bad:
        print("  " + line)
    print("\n  This is the property that, broken, hands one person another")
    print("  person's medical record. It fails quietly on a machine with")
    print("  one account on it.")
    return 1


def plant() -> int:
    """Drop the owner filter off the link lookup, the way a tired hand would."""
    original = patient_app.live_links

    def leaky(db, account):
        # The account_id filter, gone. On a developer's machine with one
        # account this behaves identically and ships.
        return (db.query(PatientLink)
                .filter(PatientLink.revoked_at.is_(None))
                .order_by(PatientLink.linked_at.asc()).all())

    patient_app.live_links = leaky
    try:
        bad = faults()
    finally:
        patient_app.live_links = original
    if not bad:
        print("FAIL  the owner filter was removed from the link lookup and "
              "this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
