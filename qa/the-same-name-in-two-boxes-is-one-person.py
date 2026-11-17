"""Which box a name was typed into is not a fact about the patient.

THE REFUSAL THIS STOPS

A card printed MUZVIDZIWA EMMAH is typed in the order it is printed. The
record then holds the right two names the wrong way round, and
`is_the_same_person` compared MUZVIDZIWA against EMMAH, found no agreement,
and returned False - which raises the loudest refusal this product makes:

    "<funder> answered about somebody else, Emmah Muzvidziwa, so this is not
     a finding about this patient. The membership number needs re-reading
     from their card before anybody is told their cover is not in force."

Naming, as the somebody else, the patient's own two names. NH263 match on the
membership number and the dependant code; they never looked at a name. The
disagreement was entirely ours, and it stopped a claim.

WHAT MUST NOT REGRESS WITH IT

The function exists because a wrong dependant code does not fail - the funder
answers truthfully about whoever that code belongs to. Emmah and Gwatiringa
are both MUZVIDZIWA on one policy, and telling them apart is the whole job.
So a swap is only believed when BOTH ways round agree: crossed over,
GWATIRINGA still does not match MUZVIDZIWA.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

THEM = {"first_name": "EMMAH", "last_name": "MUZVIDZIWA"}

#: ours, what is_the_same_person must say, whether it is a swap, and why.
CASES = [
    ({"first_name": "EMMAH", "last_name": "MUZVIDZIWA"}, True, False,
     "typed the way the card reads"),
    ({"first_name": "MUZVIDZIWA", "last_name": "EMMAH"}, True, True,
     "THE FAULT: the same two names, in the other two boxes"),
    ({"first_name": "MUZVIDZIWA", "last_name": "EMMA"}, True, True,
     "swapped, and EMMA for EMMAH, which is one person"),
    ({"first_name": "GWATIRINGA", "last_name": "MUZVIDZIWA"}, False, False,
     "A DIFFERENT BENEFICIARY on the same surname - the reason this "
     "function exists, and it must still refuse"),
    ({"first_name": "MUZVIDZIWA", "last_name": "GWATIRINGA"}, False, False,
     "that different beneficiary, also typed the other way round"),
    ({"first_name": "TENDAI", "last_name": "CHIKWANDA"}, False, False,
     "nobody in common"),
    ({"first_name": "E", "last_name": "MUZVIDZIWA"}, True, False,
     "an initial is dropped, so the surname carries it and nothing is "
     "swapped"),
]


def faults() -> list[str]:
    from app.services import nexus_member
    bad: list[str] = []

    for ours, expect_same, expect_swap, why in CASES:
        got = nexus_member.is_the_same_person(THEM, ours)
        if got is not expect_same:
            bad.append(f"{ours['first_name']} {ours['last_name']}: the lookup "
                       f"says same={got!r} and it is {expect_same!r} - {why}.")
        swapped = nexus_member.names_are_swapped(THEM, ours)
        if swapped is not expect_swap:
            bad.append(f"{ours['first_name']} {ours['last_name']}: swapped="
                       f"{swapped!r} and it is {expect_swap!r} - {why}.")

    # A swap is put right rather than merely tolerated, where the funder's
    # answer is the evidence of which way round it goes.
    standing = (ROOT / "backend" / "app" / "services"
                / "member_standing.py").read_text(encoding="utf-8",
                                                  errors="replace")
    if "names_are_swapped" not in standing:
        bad.append("A swap is seen past but never corrected, so the record "
                   "goes on reading the wrong way round on the label, on the "
                   "claim and in next month's search for the patient.")
    else:
        at = standing.index("names_are_swapped(")
        near = standing[max(0, at - 1200):at + 1200]
        if "conformance()" not in near:
            bad.append("The name correction is not held back on the "
                       "conformance estate, where their platform answers "
                       "real membership numbers with generated people.")
        if "patient.last_name, patient.first_name" not in near:
            bad.append("The correction does not simply exchange the two "
                       "values already on the record. Copying their spelling "
                       "in lets a funder's answer overwrite a real name.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a swapped name is one person, a different beneficiary is "
              "not, and the record is put right")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Refuse a swap again, and prove this notices.

    Re-run in a subprocess: this one has already imported the module, so
    rewriting the file here would test nothing.
    """
    target = ROOT / "backend" / "app" / "services" / "nexus_member.py"
    was = target.read_text(encoding="utf-8", errors="replace")
    try:
        target.write_text(was.replace(
            "if (shares(our_first, their_last) and shares(our_last, their_first)):",
            "if False:", 1), encoding="utf-8")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        target.write_text(was, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
