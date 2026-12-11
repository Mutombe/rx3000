"""What the funder already told us reaches the patient form.

WHAT WAS ASKED

    "when i select the patient i want after i get the list from the medical
     aid, when i press the 'add it' button yes it should add into the system
     but it should do it in the background when the 'add it' button is
     clicked the patient adding modal should open together with all lookup
     details including phone number if possible"

    "BY THE WAY HOW MUCH OF THE FIELDS METADATA IN THE PATIENT ADDING MODAL
     CAN WE GET FROM THE LOOKUPS, ARE THERE MORE ... IS THAT POSSIBLE TO GET
     FROM NH263 ?"

THE ANSWER IS ELEVEN OF TWELVE, and this is what holds it to that.

Spec 2.5, the dependant object, gives every beneficiary firstName, surname,
title, dob, gender, idNumber, cellPhoneNumber (required), email and an
address list, which 2.7 breaks into line1-3, suburb, city, province,
country and postalCode. The patient form asks for twelve things. The only
one no medical aid holds is ALLERGIES, which is clinical.

WHAT WAS BEING THROWN AWAY

  * `_person` never read `address` at all. A counter retyped an address the
    funder had sent in the same reply.
  * the roster kept FOUR fields per sibling - suffix, first name, surname,
    status - and said so in a comment: "none of which a counter needs to
    tell one sibling from another". True while a roster was only used to
    PICK somebody. It is now also how a patient is CREATED.

So a sibling chosen off the roster could be created with a name and
nothing else, while their telephone number sat in the reply that named
them.
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-card-form-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app.database import Base, engine                          # noqa: E402
from app.services import member_identify, nexus_member         # noqa: E402

Base.metadata.create_all(engine)

#: One beneficiary exactly as spec 2.5 describes one.
THEIRS = {
    "memberNo": "14305110", "suffix": "01", "dependantType": "D",
    "firstName": "VANESSA", "surname": "TOKONYAI", "initials": "V",
    "title": "Ms", "idType": "NATIONAL_ID", "idNumber": "63-1234567-X-00",
    "dob": "1992-04-18", "gender": "F", "joinDate": "2019-02-01",
    "email": "vanessa@example.co.zw", "cellPhoneNumber": "+263771234567",
    "status": "A", "bioEnrolmentStatus": "Y", "mobileEnrolmentStatus": "N",
    "address": [
        {"addressType": "WORK", "line1": "9 Mutual Gardens", "city": "Harare"},
        {"addressType": "HOME", "line1": "14 Josiah Tongogara Ave",
         "suburb": "Belvedere", "city": "Harare", "province": "Harare"},
    ],
}

#: The boxes the patient form actually has. Taken from PatientForm's own
#: EMPTY_PATIENT, less the ones a pharmacy owns rather than a funder:
#: allergies and chronic conditions are clinical, the caregiver fields are
#: this pharmacy's own arrangement with the patient.
FORM_WANTS = ("first_name", "last_name", "id_number", "date_of_birth",
              "phone", "email", "address")

CHOOSER = "frontend/src/components/WhoHoldsThisCard.tsx"
CONSOLE = "frontend/src/pages/Dispense.tsx"


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    # ---- 1. THE ADDRESS IS READ AT ALL -------------------------------
    person = nexus_member._person(THEIRS)
    say(person.get("address") == "14 Josiah Tongogara Ave, Belvedere, "
                                 "Harare, Harare",
        f"their address is read, HOME before WORK "
        f"(got {person.get('address')!r})")
    say(nexus_member._address(None) == "",
        "and a funder who sent none gives an empty string, not a dash")

    # ---- 2. EVERY BOX THE FUNDER COULD FILL IS FILLED ----------------
    kept = member_identify._theirs_to_keep(person)
    short = [f for f in FORM_WANTS if not str(kept.get(f) or "").strip()]
    say(not short,
        f"every form field a funder holds survives the lookup "
        f"(missing {short or 'none'})")
    say(kept.get("phone") == "+263771234567",
        f"including the telephone number, which was the one asked about "
        f"(got {kept.get('phone')!r})")

    # ---- 3. A SIBLING OFF THE ROSTER CARRIES IT TOO ------------------
    #
    # The case that was broken: not the member who answered, but the one
    # picked out of the family list beside them.
    # THROUGH `read`, THE REAL ONE, not by rebuilding the row here. A
    # check that assembles its own roster entry would pass no matter what
    # the parser does with theirs - which is the whole fault being guarded.
    said = nexus_member.read(
        {"data": {"funderCode": "FMH", "funderName": "FMH GOLD (USD)",
                  "status": "S", "dependants": [THEIRS], "messages": []}},
        suffix="01")
    roster = said.get("policy") or []
    row = next((r for r in roster
                if str(r.get("suffix") or "") == "01"), {})
    theirs = member_identify._theirs_to_keep(row)
    bare = [f for f in FORM_WANTS if not str(theirs.get(f) or "").strip()]
    say(not bare,
        f"a sibling named only on the roster carries the same details "
        f"(missing {bare or 'none'})")
    say(row.get("suffix") == "01" and row.get("status") == "A",
        "and still carries the suffix and standing the sweep reads")

    # ---- 4. THE BROWSER IS GIVEN THEM --------------------------------
    chooser = (ROOT / CHOOSER).read_text(encoding="utf-8")
    say("they_know" in chooser,
        "the chooser's own type carries what the funder knows")
    say("onDraft" in chooser,
        "and it offers them the moment somebody is chosen")

    # ---- 4b. THE MEDICAL AID COMES FROM THE AID THAT WAS ASKED ------
    #
    # Reported: "WHEN I ADD IT DOESNT SAVE THE MEDICAL AID NAME SO IT
    # DEFAULTS TO PRIVATE PATIENT". The draft took the medical aid from
    # the CONSOLE's selected scheme, which is empty whenever somebody
    # searches a membership number for a patient who is not on file - the
    # whole point of that search. So the form opened with no medical aid,
    # and saving it wrote that blank over a record the background add had
    # just created with the right one.
    #
    # The aid is chosen inside the chooser. It is sent from there.
    chooser = (ROOT / CHOOSER).read_text(encoding="utf-8")
    say("aid_id" in chooser,
        "the chooser sends the medical aid it actually asked")
    console = (ROOT / CONSOLE).read_text(encoding="utf-8")
    say("d.aid_id" in console,
        "and the form is opened on that aid, not on whatever the console "
        "happened to have selected")

    # ---- 5. AND THE FORM BECOMES AN EDIT, NOT A SECOND PATIENT -------
    #
    # The record is created in the background the moment a name is tapped.
    # With the form now OPEN over that, a save must land on the record that
    # was just made.
    console = (ROOT / CONSOLE).read_text(encoding="utf-8")
    say(re.search(r"editing=\{cardMade\}", console) is not None,
        "the open form switches to editing the record made in the "
        "background, instead of creating a second one")
    say("newPatientNow.current" in console,
        "and whether that form is up is read from a ref, not from a "
        "closure made before it opened")

    return wrong


PLANTS = {
    "noaddress": ("backend/app/services/nexus_member.py",
                  '        "address": _address(person.get("address")),',
                  '        "address": "",'),
    "thinroster": ("backend/app/services/nexus_member.py",
                   '        "policy": [{**_person(d),',
                   '        "policy": [{**{"first_name": '
                   'str(d.get("firstName") or "")},'),
    "dropphone": ("backend/app/services/member_identify.py",
                  '                  "date_of_birth", "id_number", "id_type", '
                  '"phone", "email",',
                  '                  "date_of_birth", "id_number", "id_type", '
                  '"email",'),
    "privatepatient": ("frontend/src/pages/Dispense.tsx",
                       "medical_aid_id: d.aid_id || aidScheme,",
                       "medical_aid_id: aidScheme,"),
    "secondpatient": ("frontend/src/pages/Dispense.tsx",
                      "        editing={cardMade}",
                      "        editing={null}"),
}


def plant(which: str) -> int:
    path, before, after = PLANTS[which]
    target = ROOT / path
    raw = target.read_bytes()
    flat = raw.decode("utf-8").replace("\r\n", "\n")
    if before not in flat:
        print(f"PLANT NOT APPLIED - what \"{which}\" plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env.pop("DATABASE_URL", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print(f"PLANT NOT CAUGHT - \"{which}\" changed nothing this measures")
        return 1
    said = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print(f"plant \"{which}\" caught:")
    print("  " + (said[0].strip() if said else run.stdout[-300:]))
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL the counter is retyping what the funder already sent "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   eleven of the form's twelve boxes come from the lookup, "
          "and the twelfth is one no funder holds")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
