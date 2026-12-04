"""When the funder corrects a member's card, the console takes the
correction — not just the database.

WHAT THIS IS ABOUT.

`member_standing` corrects the patient's record from what the funder actually
answered: the dependant code they know the member under, and the membership
number with the glued suffix taken off. 958 of this pharmacy's 3,950 patients
are held as "2015582351-00", which their platform matches nobody on. Both
columns are written and committed.

THE CONSOLE WAS NEVER TOLD. `Dispense.tsx` fills `aidMember` and `aidDep`
from the patient object the page is holding, which is not re-fetched after a
claim, and `aidTouched` freezes them against a re-fill the moment anybody
edits one. So the database was corrected and the screen went on sending the
old card on every claim, enrolment and FINGERPRINT VERIFICATION afterwards.

Reported from the counter:

  "first mutual has rejected the patient's fingerprint for no stated reason,
   please use index finger or wipe your sensor." i keep getting this error
   when i try getting a fingerprint of a patient i just finished doing
   another claim for [whether rejected or not], it only work the in the
   following try when i go back to the dispensary console, remove the
   patient, search them and agin and go back to the [pay and dispense] modal

The vault is asked about a beneficiary the finger does not belong to. It
holds a print for that member, so it refuses with every score null, and that
is the one branch of `claiming_router` that prints "Try the other index
finger, and wipe the sensor". Nothing is wrong with the finger or the sensor.

And the workaround names the cause: re-adding a patient changes NOTHING at
First Mutual. It re-fetches the record and resets `aidTouched`. The fault was
always on this side.

WHAT IS GUARDED.

1. The renumber is REPORTED, not just written. It was computed into a local
   called `renumbered`, used to build a sentence, and dropped on the way out.
2. Both correction fields are on the schema, so the client can see them.
3. Every return path carries both keys, because a missing key and "nothing
   was corrected" must not be two different shapes - the module's own rule,
   stated where `member` is built.
4. The console reads BOTH and assigns the card from them.
5. Taking the correction ends the claim event, because a print matched
   against the old card is not evidence about the new one.

THE PLANT: drop `membership_number_corrected` from the answered payload,
which is the state the bug was found in - the column corrected, the console
never told.

    python -E qa/a-funders-correction-reaches-the-console.py [--plant]
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
STANDING = ROOT / "backend" / "app" / "services" / "member_standing.py"
SCHEMA = ROOT / "backend" / "app" / "schemas.py"
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
TYPES = ROOT / "frontend" / "src" / "components" / "MemberStanding.tsx"

FIELDS = ("dependant_code_corrected", "membership_number_corrected")

PLANT_FROM = '        "membership_number_corrected": renumbered,\n'
PLANT_TO = ""


def main() -> int:
    bad: list[str] = []
    standing = STANDING.read_text(encoding="utf-8")
    schema = SCHEMA.read_text(encoding="utf-8")
    console = CONSOLE.read_text(encoding="utf-8")
    types = TYPES.read_text(encoding="utf-8")

    # ---- 1. the renumber is reported, not only written ------------------
    if "patient.medical_aid_number = answered_number" not in standing:
        bad.append("member_standing no longer corrects the membership number "
                   "from the funder's answer; this guard is about a fix that "
                   "has moved or gone.")
    elif '"membership_number_corrected": renumbered' not in standing:
        bad.append(
            "the renumbering is written to the column and not reported. The "
            "console fills the card from its own patient object, so the "
            "database is corrected and the screen goes on sending the old "
            "number on every claim, enrolment and fingerprint verification.")

    # ---- 2. on the schema, or no client can see it ----------------------
    for field in FIELDS:
        if f"{field}: str" not in schema:
            bad.append(f"{field} is not on the MemberStanding schema, so it "
                       "is dropped on the way out whatever the service puts "
                       "in the dict.")

    # ---- 3. every return path carries both ------------------------------
    #
    # A MISSING KEY AND "NOTHING WAS CORRECTED" MUST NOT BE TWO SHAPES. The
    # module states that rule itself where `member` is built, and a screen
    # that has to ask `in` before `==` eventually forgets to.
    blank = standing[standing.index("def _blank"):]
    blank = blank[:blank.index("\ndef ")] if "\ndef " in blank[10:] else blank
    for field in FIELDS:
        if f'"{field}"' not in blank:
            bad.append(f"the blank answer does not carry {field}, so a "
                       "refusal and a correction are different shapes.")

    # ---- 4. the console reads them --------------------------------------
    for field in FIELDS:
        if field not in console:
            bad.append(
                f"Dispense.tsx never reads {field}. It is published, typed, "
                "and acted on by nothing - which is exactly the state the "
                "fingerprint bug was found in.")
        if field not in types:
            bad.append(f"{field} is not on the Standing type, so the console "
                       "cannot read it without casting round the compiler.")

    taking = re.search(
        r"membership_number_corrected.*?\}, \[asked\.standing", console, re.S)
    if not taking:
        bad.append("nothing in Dispense.tsx reacts to the funder's answer, "
                   "so the correction is read and then ignored.")
    else:
        block = taking.group(0)
        for setter, what in (("setAidMember", "the membership number"),
                             ("setAidDep", "the dependant code")):
            if setter not in block:
                bad.append(f"the console does not put {what} right when the "
                           f"funder corrects it ({setter}).")
        # ---- 5. and the print taken against the old card goes -----------
        if "theClaimEventIsOver" not in block:
            bad.append(
                "the card is corrected and the print taken against the OLD "
                "card is kept. It was matched against a beneficiary this "
                "screen no longer claims for, so it is not evidence about "
                "the one it does.")

    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\nFAILED: {len(bad)} problem(s).")
        return 1
    print("  a card the funder disowns is corrected on the screen too.")
    print("  both corrections are reported, typed, read and acted on.")
    print("\nok")
    return 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        original = STANDING.read_text(encoding="utf-8")
        if PLANT_FROM not in original:
            print("the plant's anchor is no longer in the source; "
                  "the guard cannot prove itself.")
            raise SystemExit(2)
        try:
            STANDING.write_text(original.replace(PLANT_FROM, PLANT_TO, 1),
                                encoding="utf-8")
            code = main()
        finally:
            STANDING.write_text(original, encoding="utf-8")
        if code == 0:
            print("\nTHE PLANT PASSED, so the guard proves nothing.")
            raise SystemExit(1)
        print("\nthe plant was caught, as it must be.")
        raise SystemExit(0)
    raise SystemExit(main())
