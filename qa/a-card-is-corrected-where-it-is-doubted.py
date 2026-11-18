"""The medical-aid panel can correct the record it is casting doubt on.

    python qa/a-card-is-corrected-where-it-is-doubted.py
    python qa/a-card-is-corrected-where-it-is-doubted.py --plant

WHAT THIS IS ABOUT

The dispensary's medical-aid panel shows two records side by side: what the
funder answered about this membership, and what this pharmacy holds. Its whole
purpose is that the two can disagree - and when a funder refuses a membership
that is perfectly in force, the three commonest reasons are all on OUR side: a
digit out in the member number, a dependant code belonging to somebody else on
the policy, and a sibling scheme.

The panel could show all three and change none of them. The dispenser had to
leave for the full patient form, which closes the panel and the comparison with
it, and then come back and ask again. So the screen that FINDS the fault was
the one screen that could not fix it.

Now the three facts are double-clicked and typed over where they are read, the
same gesture as the patient card - and `useMemberStanding` keys on the scheme
and the member number, so a corrected one asks the funder again by itself.

WHAT IS CHECKED

  * one gesture, not two. Both screens take their cells from
    `usePatientCover`, so neither can grow a field the other has not got, and
    neither can forget `payloadOf` - a PUT to `/api/patients/{id}` replaces,
    so a body built by hand clears every field it leaves out.
  * the panel offers all three. A panel that can correct the member number and
    not the dependant code sends somebody to the form for the one that is
    wrong, which is the whole journey this removed.
  * the funder's own record is NOT editable. Typing over their answer would
    make the screen agree with itself and prove nothing.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
HOOK = SRC / "components" / "patientCover.tsx"
CARD = SRC / "components" / "PatientCardModal.tsx"
BENCH = SRC / "pages" / "Dispense.tsx"
THEIRS = SRC / "components" / "MemberStanding.tsx"


def faults() -> list[str]:
    bad: list[str] = []

    if not HOOK.exists():
        return ["`components/patientCover.tsx` is gone. The cover gesture has "
                "no shared home, so the card and the dispensary are two "
                "hand-written copies of one save."]
    hook = HOOK.read_text(encoding="utf-8", errors="replace")
    card = CARD.read_text(encoding="utf-8", errors="replace")
    bench = BENCH.read_text(encoding="utf-8", errors="replace")
    theirs = THEIRS.read_text(encoding="utf-8", errors="replace")

    # THE WHOLE RECORD, OR THE REST OF IT IS CLEARED.
    if "payloadOf(draftOf(patient))" not in hook:
        bad.append("The cover save does not send the patient through "
                   "`payloadOf(draftOf(...))`. `PUT /api/patients/{id}` "
                   "replaces rather than patches, so a hand-built body blanks "
                   "every field it leaves out.")

    for field in ("medical_aid_id", "medical_aid_number", "dependent_code",
                  "first_name", "last_name", "date_of_birth", "id_number"):
        if field not in hook:
            bad.append(f"`{field}` is not one of the facts the cover hook can "
                       f"change, so one of them is still a trip to the full "
                       f"form.")

    # NO NATIVE CALENDAR, ANYWHERE. The house rule is one control, one height,
    # and a `type="date"` input is styled by the operating system rather than
    # by this product - a different height from everything beside it and a
    # keyboard path of its own.
    if 'type="date"' in hook:
        bad.append("The cover hook opens a native date input. `DateField` is "
                   "the product's own control and the only one that matches "
                   "the height of the fields beside it.")
    if "DateField" not in hook:
        bad.append("The date of birth is not taken through `DateField`, so "
                   "either it cannot be corrected here or it is being asked "
                   "for with something else.")

    # ONE GESTURE. Neither screen may write its own.
    for name, text in (("the patient card", card), ("the dispensary", bench)):
        if "usePatientCover" not in text:
            bad.append(f"{name.capitalize()} does not use `usePatientCover`, "
                       f"so there are two cover gestures and the one nobody "
                       f"is looking at is the one that drifts.")
        if re.search(r'api\.put<Patient>\(`/api/patients/\$\{[^}]+\}`'
                     r'[\s\S]{0,400}medical_aid', text):
            bad.append(f"{name.capitalize()} writes its own cover PUT. That "
                       f"is the second copy this hook exists to remove.")

    # THE PANEL OFFERS ALL THREE. Read inside the medical-aid pane only, so a
    # reference anywhere else on this very long page cannot answer for it.
    # The window is the panel's own `<section>`, found by its end rather than
    # by a character count. It was 2000 characters, which fitted a panel of
    # three rows and silently stopped reaching the last rows when it grew to
    # six - a guard that passes because it is looking at the wrong half of a
    # file is worse than no guard.
    panel = ""
    if "What we hold" in bench:
        at = bench.index("What we hold")
        end = bench.find("</section>", at)
        panel = bench[at:end if end > at else at + 6000]
    if not panel:
        bad.append("The medical-aid panel has no record of ours in it at all. "
                   "The funder's answer is shown with nothing to compare it "
                   "against and nothing to correct.")
    else:
        # SIX, NOT THREE, AND THEY ARE THE FUNDER'S OWN ROWS.
        #
        # Their panel answers with Name, Date of birth, Identity number,
        # Dependant code, Membership and Fingerprint. The last two are answers
        # about the membership and only they can give them. The other four are
        # facts a person at this pharmacy typed, and when their reply
        # disagrees it is usually ours that is wrong - a surname off a
        # different card, a date of birth keyed as this year, an identity
        # number with a transposed pair. A panel that can correct the member
        # number but not the surname still sends somebody to the form for the
        # one that is actually wrong, which is the journey this removed.
        for cell, what in (("cover.scheme", "the scheme"),
                           ("cover.memberNumber", "the member number"),
                           ("cover.dependant", "the dependant code"),
                           ("cover.name", "the name"),
                           ("cover.dateOfBirth", "the date of birth"),
                           ("cover.idNumber", "the identity number")):
            if cell not in panel:
                bad.append(f"The medical-aid panel does not offer {what}. A "
                           f"panel that can correct two of the three sends "
                           f"somebody to the form for the one that is wrong.")

    # AND THEIRS STAYS THEIRS.
    if "pt-typeable" in theirs or "usePatientCover" in theirs:
        bad.append("The funder's own record has been made editable. Its value "
                   "is that it can disagree with ours; typing over their "
                   "answer makes the screen agree with itself.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   the medical-aid panel corrects the record it doubts, with "
              "the patient card's own gesture")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Take the panel's own record back out, and prove this notices."""
    # In bytes, so the page goes back exactly as it was rather than with every
    # CRLF in it flattened.
    was = BENCH.read_bytes()
    broken = was.replace(b"<dt>Member no.</dt>", b"<dt>Member number</dt>", 1)
    broken = broken.replace(b"{cover.memberNumber}", b"{patient.medical_aid_number}", 1)
    if broken == was:
        print("PLANT could not find the panel's member number.")
        return 1
    try:
        BENCH.write_bytes(broken)
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        BENCH.write_bytes(was)


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
