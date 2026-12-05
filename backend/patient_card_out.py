"""Write a patient's details out to a text file, and say what deleting them
would actually cost.

    cd backend
    python -E patient_card_out.py "Vanessa Tokonyai"

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`zig_swipe_remote.py` and `check_remote.py`, before `app.config` is imported.

WHY THIS EXISTS. Asked for directly: "GET VANESSA TOKONYAI PATIENT DETAILS,
PUT THEM IN TXT AND GIVE THE FILE TO ME, DELETE A PATIENT, IN THE CARE XPRESS
PROD, AND I WILL TEST OUR NEWFOUND EFFICIENCY BY ADDING HER AGAIN".

IT READS AND IT WRITES A FILE. IT DELETES NOTHING, deliberately, and this is
not me being careful on somebody else's behalf - it is that the second half of
that request does not do what it is meant to do, and the counts below are the
argument:

  * THE TEST DOES NOT NEED HER DELETED. The whole point of what was just
    built is that it runs BEFORE a patient is saved. Open the add-patient
    modal, type her name and her membership number, press "Work out the
    code" - the funder is asked, the dependant code fills itself, and nothing
    is written to the database at all. That is the feature under test, tested
    completely, with her record untouched. Press Cancel afterwards.

  * RE-ADDING HER IS NOT AN UNDO. A new patient row is a new id. Her
    prescriptions, dispensings, sales, claims and any fingerprint enrolment
    hang off the old one. This script counts them so the number is in front
    of whoever decides, rather than discovered afterwards.

  * AND IT IS THE LIVE CLIENT'S DATA. Care Xpress is read-only in every other
    piece of work in this repo for exactly this reason.

If after reading the counts the deletion is still wanted, that is a decision
to be taken with the numbers visible, and the delete should be written then -
scoped to one patient id, with the dependent rows named explicitly rather than
left to a cascade nobody has read.
"""
from __future__ import annotations

import os
import pathlib
import sys
from datetime import datetime


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from app import models as m                                    # noqa: E402
from app.database import SessionLocal                          # noqa: E402

#: Every field the add-patient form asks for, in the order it asks for them,
#: so re-typing the card is reading down one column rather than hunting.
THE_FORM = (
    ("first_name", "First name"),
    ("last_name", "Last name"),
    ("id_number", "ID number"),
    ("date_of_birth", "Date of birth"),
    ("phone", "Phone"),
    ("email", "Email"),
    ("address", "Address"),
    ("allergies", "Allergies"),
    ("chronic_conditions", "Chronic conditions"),
    ("medical_aid_number", "Member number"),
    ("dependent_code", "Dep."),
    ("caregiver_name", "Caregiver name"),
    ("caregiver_phone", "Caregiver phone"),
    ("caregiver_relationship", "Caregiver relationship"),
    ("contact_caregiver_first", "Contact caregiver first"),
)

#: What hangs off a patient id. Counted, not deleted. `(model, column, label)`.
#: Taken from the models themselves, not from memory: four of the eight names
#: written here first did not exist, and a count of zero against a table that
#: is not there reads exactly like a count of zero against a table that is.
WHAT_HANGS_OFF = (
    ("Prescription", "patient_id", "prescriptions"),
    ("Sale", "patient_id", "sales"),
    ("OTCSale", "patient_id", "over-the-counter sales"),
    ("Claim", "patient_id", "claims"),
    ("BiometricVerification", "patient_id", "fingerprint checks"),
    ("Authorisation", "patient_id", "authorisations"),
    ("ScriptDocument", "patient_id", "filed documents"),
    ("DispenseAttempt", "patient_id", "dispensing attempts"),
    ("RepeatRequest", "patient_id", "repeat requests"),
    ("OwedItem", "patient_id", "items owed to her"),
    ("LayBy", "patient_id", "lay-bys"),
    ("RegisterEntry", "patient_id", "controlled-drug register entries"),
    ("PatientMessage", "patient_id", "messages to her"),
    ("Message", "patient_id", "messages"),
    ("Contact", "patient_id", "contacts"),
    ("Waybill", "patient_id", "waybills"),
    ("Ticket", "patient_id", "tickets"),
    ("PatientLink", "patient_id", "links to other records"),
    ("PrescriptionCapture", "patient_id", "captured prescriptions"),
    ("SampleMovement", "patient_id", "sample movements"),
    ("PriceGroupMember", "patient_id", "price-group memberships"),
)


def _say(value) -> str:
    if value is None or str(value).strip() == "":
        # NEVER A DASH. A blank cell says what is missing, in words.
        return "(not on her record)"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value).strip()


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    wanted = " ".join(argv[1:]).strip()
    parts = wanted.split()

    db = SessionLocal()
    try:
        q = db.query(m.Patient)
        if len(parts) >= 2:
            q = q.filter(m.Patient.first_name.ilike(f"%{parts[0]}%"),
                         m.Patient.last_name.ilike(f"%{parts[-1]}%"))
        else:
            q = q.filter(m.Patient.last_name.ilike(f"%{wanted}%"))
        people = q.order_by(m.Patient.id).all()

        # AND THE OTHER WAY ROUND, because records on both sides disagree
        # about which field is which far more often than about the names.
        if not people and len(parts) >= 2:
            people = (db.query(m.Patient)
                        .filter(m.Patient.first_name.ilike(f"%{parts[-1]}%"),
                                m.Patient.last_name.ilike(f"%{parts[0]}%"))
                        .order_by(m.Patient.id).all())
            if people:
                print("Found with the two names the other way round.\n")

        if not people:
            print(f"Nobody on file matches {wanted!r}.")
            return 1
        if len(people) > 1:
            print(f"{len(people)} people match {wanted!r}. Naming one of "
                  f"these exactly will pick it:\n")
            for p in people:
                print(f"  #{p.id}  {p.first_name} {p.last_name}  "
                      f"pharmacy {p.pharmacy_id}  "
                      f"member {p.medical_aid_number or '(none)'}")
            return 1

        her = people[0]
        scheme = (db.get(m.MedicalAid, her.medical_aid_id)
                  if her.medical_aid_id else None)
        shop = (db.get(m.Pharmacy, her.pharmacy_id)
                if getattr(her, "pharmacy_id", None) else None)

        lines: list[str] = []
        lines.append(f"{her.first_name} {her.last_name}")
        lines.append("=" * len(f"{her.first_name} {her.last_name}"))
        lines.append("")
        lines.append(f"Read from production on "
                     f"{datetime.now():%d %B %Y at %H:%M}.")
        lines.append(f"Patient #{her.id} at "
                     f"{getattr(shop, 'name', None) or f'pharmacy {her.pharmacy_id}'}.")
        lines.append("")
        lines.append("THE ADD-PATIENT FORM, FIELD BY FIELD")
        lines.append("-" * 38)
        width = max(len(label) for _, label in THE_FORM)
        for field, label in THE_FORM:
            lines.append(f"  {label:<{width}}  {_say(getattr(her, field, None))}")
        lines.append(f"  {'Medical aid':<{width}}  "
                     + (f"{scheme.name}" if scheme else "(private, no scheme)"))
        lines.append("")
        lines.append("WHAT THE FUNDER HAS ALREADY TOLD US ABOUT HER")
        lines.append("-" * 46)
        lines.append("  Leave these alone when re-typing her: they are the "
                     "funder's own")
        lines.append("  answers and the system fills them in by itself.")
        lines.append("")
        for field, label in (("funder_fund_code", "Fund they answer on"),
                             ("funder_fund_seen_at", "When that was asked"),
                             ("biometric_enrolment", "Fingerprint on file with them")):
            lines.append(f"  {label:<32}  {_say(getattr(her, field, None))}")
        lines.append("")
        lines.append("WHAT IS ATTACHED TO PATIENT #%d" % her.id)
        lines.append("-" * 38)
        lines.append("  Re-adding her makes a NEW patient id. None of this "
                     "follows her across.")
        lines.append("")
        total = 0
        for model_name, column, label in WHAT_HANGS_OFF:
            model = getattr(m, model_name, None)
            if model is None or not hasattr(model, column):
                lines.append(f"  {label:<34}  NOT COUNTED - no such table in "
                             f"this build, so this line is not a zero")
                continue
            try:
                n = (db.query(model)
                       .filter(getattr(model, column) == her.id).count())
            except Exception as could_not:                     # noqa: BLE001
                lines.append(f"  {label:<34}  could not be counted: "
                             f"{type(could_not).__name__}")
                continue
            total += n
            lines.append(f"  {label:<34}  {n}")
        lines.append("")
        lines.append(f"  {total} record(s) in total hang off this patient id.")
        lines.append("")
        lines.append("HOW TO TEST THE NEW LOOKUP WITHOUT DELETING HER")
        lines.append("-" * 48)
        lines.append("  Open the add-patient modal, type her first and last")
        lines.append("  name and her member number above, then press \"Work "
                     "out the")
        lines.append("  code\". The funder is asked and the dependant code "
                     "fills")
        lines.append("  itself. Nothing is written until Save, so press "
                     "Cancel and")
        lines.append("  her record is untouched.")
        lines.append("")

        out = (pathlib.Path(__file__).resolve().parents[1]
               / f"{her.first_name}_{her.last_name}_patient_card.txt".replace(" ", "_"))
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines))
        print(f"\nWritten to {out}")
        print("\nNOTHING WAS DELETED AND NOTHING WAS CHANGED.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
