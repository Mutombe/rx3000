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

from app import models as m, tenancy                           # noqa: E402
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


def _write_card(db, her, shops) -> int:
    """Write her card out. Split from `main` because `--id` reaches it
    without a search, and the alternative was a second copy of it."""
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


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    # `--id N` NAMES ONE RECORD AND SKIPS THE SEARCH ENTIRELY, because once
    # several shops have answered, picking by name again is picking by the
    # same ambiguity that produced the list.
    by_id = 0
    by_rx = ""
    by_member = ""
    rest = list(argv[1:])
    if "--member" in rest:
        at = rest.index("--member")
        if at + 1 >= len(rest):
            print("--member needs the number from the card.")
            return 2
        by_member = rest[at + 1].strip()
        rest = rest[:at] + rest[at + 2:]
    if "--rx" in rest:
        at = rest.index("--rx")
        if at + 1 >= len(rest):
            print("--rx needs a script number, as the console prints it.")
            return 2
        by_rx = rest[at + 1].strip()
        rest = rest[:at] + rest[at + 2:]
    if "--id" in rest:
        at = rest.index("--id")
        try:
            by_id = int(rest[at + 1])
        except (IndexError, ValueError):
            print("--id needs a patient number, as the list above prints it.")
            return 2
        rest = rest[:at] + rest[at + 2:]

    wanted = " ".join(rest).strip()
    parts = wanted.split()
    if not by_id and not by_rx and not by_member and not parts:
        print(__doc__)
        return 2

    db = SessionLocal()
    try:
        # SCOPED, OR THIS ANSWERS ABOUT NOBODY AT ALL.
        #
        # `patients` is a tenant table. A session with no pharmacy set sees
        # ZERO rows of it - measured, 0 of 180 on the local file - so the
        # first version of this script printed "Nobody on file matches
        # 'Vanessa Tokonyai'" while looking at an empty view. It would have
        # said that about every patient in the database. That is worse than
        # no answer, because it reads as a fact about her.
        #
        # The shops are walked one at a time rather than guessed at: a
        # patient at Chinamano is invisible from a session scoped to
        # Lobengula, and "which branch is she at" is not something the person
        # asking should have to know first. See `a-probe-must-run-scoped`.
        shops = [(s.id, s.name) for s in
                 db.query(m.Pharmacy).order_by(m.Pharmacy.id).all()]
        if not shops:
            print("No pharmacies on file, so there is nowhere to search.")
            return 1

        # A SEARCH THAT SAYS "NOBODY" BECAUSE OF A SPELLING IS THE BUG.
        #
        # Said about the counter, and it is just as true of a script: "we
        # dont want the user to get lookup rejections for stupid things like
        # wrong suffix or mispelled name". The first version of this asked
        # for both names to contain what was typed and reported nobody on
        # file for "Vanessa Tokonyai" - which says nothing about whether she
        # is there, only that those two substrings are not.
        #
        # So it widens, step by step, and stops at the first step that finds
        # anybody: both names, then the two the other way round, then either
        # term against either field, then the first four letters of each.
        # Every step after the first SAYS which one answered, because "found
        # by the first four letters" is a different claim from "found".
        def _hunt() -> tuple[list, str]:
            P = m.Patient
            if len(parts) >= 2:
                both = (db.query(P)
                          .filter(P.first_name.ilike(f"%{parts[0]}%"),
                                  P.last_name.ilike(f"%{parts[-1]}%"))
                          .order_by(P.id).all())
                if both:
                    return both, ""
                swapped = (db.query(P)
                             .filter(P.first_name.ilike(f"%{parts[-1]}%"),
                                     P.last_name.ilike(f"%{parts[0]}%"))
                             .order_by(P.id).all())
                if swapped:
                    return swapped, "with the two names the other way round"
            # EITHER TERM AGAINST EITHER FIELD. A middle name on one side, a
            # maiden name on the other, or a surname typed into the wrong
            # box - none of which is a reason to answer nobody.
            from sqlalchemy import or_
            loose = (db.query(P)
                       .filter(or_(*[c.ilike(f"%{t}%")
                                     for t in parts
                                     for c in (P.first_name, P.last_name)]))
                       .order_by(P.id).all())
            if loose:
                return loose, "on one of those names rather than both"
            # AND THE STEM, for a spelling that differs at the end -
            # Tokonyai against Tokonyayi, which is the commonest shape of
            # this and the one a substring match cannot cross.
            stems = [t[:4] for t in parts if len(t) >= 4]
            if stems:
                near = (db.query(P)
                          .filter(or_(*[c.ilike(f"{st}%")
                                        for st in stems
                                        for c in (P.first_name, P.last_name)]))
                          .order_by(P.id).limit(40).all())
                if near:
                    return near, ("by the first four letters only, so read "
                                  "the names below before trusting any of them")
            return [], ""

        if by_member:
            # BY THE NUMBER ON THE CARD, which is the one key that does not
            # depend on how somebody spelled a name or which box they typed
            # it into.
            hits = []
            for shop_id, shop_name in shops:
                tenancy.set_current_pharmacy(shop_id)
                for found in (db.query(m.Patient)
                                .filter(m.Patient.medical_aid_number
                                        == by_member).all()):
                    hits.append((shop_name, found))
            if not hits:
                print(f"No patient at any of the {len(shops)} pharmacies "
                      f"carries membership number {by_member!r}.")
                return 1
            if len(hits) > 1:
                print(f"{len(hits)} patients carry {by_member!r}:\n")
                for shop_name, found in hits:
                    print(f"  --id {found.id:<8} {found.first_name} "
                          f"{found.last_name}  at {shop_name}")
                return 1
            shop_name, her = hits[0]
            print(f"Membership {by_member} is patient #{her.id} at "
                  f"{shop_name}.\n")
            return _write_card(db, her, shops)

        if by_rx:
            # BY THE SCRIPT NUMBER ON THE SCREEN, because that is what
            # somebody reading a console has in front of them. A name can be
            # on file at several shops and spelled two ways; an Rx number is
            # one prescription and one patient.
            for shop_id, _ in shops:
                tenancy.set_current_pharmacy(shop_id)
                script = (db.query(m.Prescription)
                            .filter(m.Prescription.rx_number == by_rx).first())
                if script is not None:
                    break
            else:
                print(f"No script {by_rx!r} at any of the "
                      f"{len(shops)} pharmacies on file.")
                return 1
            her = db.get(m.Patient, script.patient_id)
            if her is None:
                print(f"Script {by_rx} names patient #{script.patient_id}, "
                      f"and no such patient is readable. That is a fault "
                      f"worth reporting, not a missing record.")
                return 1
            shop_now = db.get(m.Pharmacy, her.pharmacy_id)
            print(f"Script {by_rx} is patient #{her.id} at "
                  f"{getattr(shop_now, 'name', None) or her.pharmacy_id}.\n")
            return _write_card(db, her, shops)

        if by_id:
            # SCOPED TO HER OWN SHOP, read off the row. A patient fetched
            # under the wrong pharmacy comes back as None, which would read
            # as "no such patient" rather than "wrong shop".
            for shop_id, _ in shops:
                tenancy.set_current_pharmacy(shop_id)
                her = db.get(m.Patient, by_id)
                if her is not None:
                    break
            else:
                print(f"No patient #{by_id} at any of the "
                      f"{len(shops)} pharmacies on file.")
                return 1
            shop_now = db.get(m.Pharmacy, her.pharmacy_id)
            print(f"Patient #{by_id} at "
                  f"{getattr(shop_now, 'name', None) or her.pharmacy_id}.\n")
            return _write_card(db, her, shops)

        # EVERY SHOP, NOT THE FIRST THAT ANSWERS.
        #
        # This broke out of the loop on the first match and so reported
        # Vanessa Tokonyai at RX5000 Pharmacy Central - correctly, and
        # uselessly, because she is ALSO a patient at Chinamano and that is
        # the record that was being asked about. A search that stops early
        # does not say "here is one of several": it says "here she is", and
        # the next thing done with that id is done to the wrong person.
        #
        # A name can be on file at several shops, the same person or not, and
        # deciding which is not this script's business. It finds all of them
        # and says where each one is.
        found_at: list[tuple[str, str, object]] = []
        for shop_id, shop_name in shops:
            tenancy.set_current_pharmacy(shop_id)
            hits, note = _hunt()
            for person in hits:
                found_at.append((shop_name, note, person))

        people = [p for _, _, p in found_at]
        if len(found_at) > 1:
            print(f"{len(found_at)} records match {wanted!r}, at "
                  f"{len({s for s, _, _ in found_at})} shop(s). Nothing is "
                  f"written until one is named.\n")
            for shop_name, note, person in found_at:
                print(f"  --id {person.id:<8} {person.first_name} "
                      f"{person.last_name}")
                print(f"      at {shop_name}, member "
                      f"{person.medical_aid_number or '(none)'}"
                      f"{', ' + note if note else ''}")
            print(f"\nName the one you mean:")
            print(f"    python -E patient_card_out.py --id "
                  f"{found_at[0][2].id}")
            return 1

        if found_at:
            shop_name, how, _ = found_at[0]
            tenancy.set_current_pharmacy(found_at[0][2].pharmacy_id)
            print(f"At {shop_name}" + (f", found {how}" if how else "") + ".\n")

        if not people:
            print(f"Nobody is anything like {wanted!r} at any of the "
                  f"{len(shops)} pharmacies on file.")
            print("Tried: both names, the two reversed, either name on its "
                  "own, and the first four letters of each, at each shop.")
            print("\nIf she is definitely there, the name on the record may "
                  "differ from the card. Try one word:")
            print(f"    python -E patient_card_out.py {parts[-1]}")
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
        return _write_card(db, people[0], shops)
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
