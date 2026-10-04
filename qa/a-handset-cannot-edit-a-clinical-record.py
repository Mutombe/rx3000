# -*- coding: utf-8 -*-
"""A patient proposes a correction. Only a person at the pharmacy makes one.

THE RULE, AND WHY IT IS A RULE

`Patient.address` and `Patient.phone` sit on a clinical record. A handset left
face up on a table in a waiting room is not where a clinical record gets
edited, and the obvious implementation, letting the app PUT its own details,
puts an unattended device inside one.

The phone number is worse than the address and is treated as worse. It is the
identity the whole account was proved against, so an app that could change it
would be an app that could re-point somebody's account at another handset:
take a phone off a table, change the number, and every future code goes
somewhere else.

So the app writes a PROPOSAL and nothing else. A pharmacist applies it from a
staff session with a person behind it, and the row is the audit of who changed
what. This checks the proposal really does not touch the record, that applying
it does, and that refusing one makes the pharmacy say why.

AND THE ACCOUNT IS NOT MOVED EITHER WAY. Applying a phone correction changes
the PHARMACY'S record. The account still has to prove whatever number it holds
the way it always did.
"""
from __future__ import annotations

import os
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from sqlalchemy import create_engine                        # noqa: E402
from sqlalchemy.orm import sessionmaker                     # noqa: E402

from app import tenancy                                     # noqa: E402
from app.database import Base                               # noqa: E402
from app.models import Patient, Pharmacy, User              # noqa: E402
from app.services import (patient_app, patient_messages,    # noqa: E402
                          push)

WAS = "14 Samora Machel, Harare"
WANTS = "9 Chinamano Corner, Harare"
OLD_NUMBER = "+263772123456"


def a_world():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    tenancy.install(Session)
    db = Session()
    tenancy.stamp(db)
    with tenancy.unscoped():
        shop = Pharmacy(name="Alpha")
        db.add(shop)
        db.commit()
        patient = Patient(pharmacy_id=shop.id, first_name="Nomsa",
                          last_name="Khumalo", phone=OLD_NUMBER, address=WAS)
        staff = User(pharmacy_id=shop.id, username="alphastaff",
                     password_hash="x", full_name="A Pharmacist",
                     role="pharmacist")
        db.add_all([patient, staff])
        db.commit()
    return db, shop.id, patient.id, staff.id


def faults() -> list[str]:
    bad: list[str] = []
    db, shop, patient_id, staff_id = a_world()
    account = patient_app.account_for(db, OLD_NUMBER)
    account.verified_at = datetime.utcnow()
    db.commit()
    patient_app.claim(db, account, shop)
    link = patient_app.live_links(db, account)[0]

    push.register(db, kind="account", subject_id=account.id,
                  token="ExponentPushToken[mine]")
    went: list[dict] = []
    posted = push._post
    push._post = lambda ms: (went.extend(ms), [{"status": "ok"} for _ in ms])[1]

    try:
        tenancy.set_current_pharmacy(shop)

        # ---- proposing changes NOTHING ----------------------------------
        row = patient_messages.propose(db, link=link, field="address",
                                       value=WANTS)
        patient = db.get(Patient, patient_id)
        db.refresh(patient)
        if patient.address != WAS:
            bad.append(f"proposing a change EDITED the record: the address is "
                       f"already {patient.address!r}. A handset must not write "
                       f"to a clinical record.")

        # ---- a field nobody may correct is refused -----------------------
        for field in ("allergies", "date_of_birth", "medical_aid_number"):
            try:
                patient_messages.propose(db, link=link, field=field, value="x")
                bad.append(f"{field!r} was accepted as a correction; only "
                           f"{sorted(patient_messages.FIELDS)} may be")
            except patient_messages.CannotSay:
                pass

        # ---- a bad number is refused before anybody is troubled ----------
        try:
            patient_messages.propose(db, link=link, field="phone",
                                     value="0242701234")
            bad.append("a landline was accepted as a new mobile number")
        except patient_messages.CannotSay:
            pass

        # ---- the pharmacy sees it, with the OLD value beside the new -----
        seen = patient_messages.waiting(db)
        if len(seen) != 1:
            bad.append(f"the pharmacy sees {len(seen)} message(s), not 1")
        elif seen[0]["current"] != WAS:
            bad.append("the pharmacy was shown the proposal without the value "
                       "it would replace, so there is nothing to compare")

        # ---- refusing must carry a reason --------------------------------
        try:
            patient_messages.apply(db, message_id=row.id, user_id=staff_id,
                                   accept=False, note="")
            bad.append("a correction was refused with no reason, which leaves "
                       "the patient wondering whether it was done")
        except ValueError:
            pass

        # ---- applying it DOES change the record --------------------------
        went.clear()
        patient_messages.apply(db, message_id=row.id, user_id=staff_id,
                               accept=True)
        db.refresh(patient)
        if patient.address != WANTS:
            bad.append(f"the pharmacy applied the change and the record still "
                       f"says {patient.address!r}")
        if not went:
            bad.append("the change was applied and the patient was not told")

        # ---- and the ACCOUNT's own number is untouched --------------------
        phone_row = patient_messages.propose(db, link=link, field="phone",
                                             value="0772999888")
        patient_messages.apply(db, message_id=phone_row.id, user_id=staff_id,
                               accept=True)
        db.refresh(account)
        if account.phone != OLD_NUMBER:
            bad.append(f"applying a phone correction moved the ACCOUNT to "
                       f"{account.phone}. The account proved the number it "
                       f"holds and must go on proving it; otherwise a handset "
                       f"on a table can be re-pointed.")
    finally:
        push._post = posted
        tenancy.set_current_pharmacy(None)
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a handset proposes and never edits: the record is "
              "unchanged until a pharmacist applies it, only the address and "
              "number may be corrected, a refusal carries a reason, and "
              "applying one does not move the account")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with correcting a record\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Let the proposal write straight through, which is the obvious build."""
    original = patient_messages.propose

    def eager(db, *, link, field, value, body=""):
        row = original(db, link=link, field=field, value=value, body=body)
        patient = db.get(Patient, link.patient_id)
        setattr(patient, field, value)      # the line that must not exist
        db.commit()
        return row

    patient_messages.propose = eager
    try:
        bad = faults()
    finally:
        patient_messages.propose = original
    if not bad:
        print("FAIL  the app was made to edit the record directly and this "
              "said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
