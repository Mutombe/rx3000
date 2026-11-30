"""A MEMBER IS LOOKED UP BY NUMBER AND SUFFIX. THE NAME IS NEVER A KEY.

Reported, about a pharmacist at the counter:

  "i just saw in the pharmacy that if the user gets the patient name slightly
   wrong, even if wrong in this case means having small letter instead of
   Snakecase, WTF man, i thought you said the api just want the member number
   and correct suffix"

THEY ARE RIGHT, AND THEIR SPECIFICATION SAYS SO TWICE. Section 2.3 marks
`firstName` and `lastName` Required: N. Section 3.2 defines the MEMBER_NUMBER
look-up key as "match against funder membership number + suffix". And their
own canonical sample for this call sends:

    "lookupBy": "MEMBER_NUMBER",
    "memberNumber": "{{MEMBER_NUMBER}}",
    "memberSuffix": "{{SUFFIX}}",
    "firstName": null,
    "lastName": null,

WHY IT MATTERS MORE THAN IT LOOKS. A name sent as a criterion cannot improve
an answer and can only remove one. The number either names a beneficiary or
it does not; adding "and they must also be spelled the way this pharmacy
spelled them, years ago, possibly with the given names in the other order"
can only turn a found member into no member - and their platform reports that
as "no beneficiary", which at a counter reads as a dead card.

AND THE CHECK IT WOULD HAVE REPLACED IS WORSE THAN THE ONE WE HAVE.
`is_the_same_person` compares what they ANSWER against the patient on file,
word by word and upper-cased, and it exists for a reason nothing else covers:
a wrong dependant code does not fail, it answers truthfully about somebody
else (`a-wrong-suffix-answers-as-someone-else`). That comparison can say "this
is a different person" with both names in front of it. A name sent as a key
gets "nobody", with nothing to compare and nothing to tell the counter.

So: nothing about the patient's name may reach the wire, and the comparison
on the way back must not care about case.

Run:   python -E qa/a-name-is-never-a-lookup-key.py
Plant: --plant puts the name back into the request body, which is the state
       this is here to prevent.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "lookup-key-guard.db"
if SCRATCH.exists():
    try:
        SCRATCH.unlink()
    except OSError:
        pass
# A GUARD GETS ITS OWN DATABASE, set before the app is imported.
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

PLANTING = "--plant" in sys.argv
said: list[str] = []


def ok(m: str) -> None:
    said.append("ok    " + m)


def fail(m: str) -> None:
    said.append("FAIL  " + m)


def report() -> int:
    from app.services import nexus_member

    # ---- 1. the body that goes on the wire ----------------------------
    body = nexus_member.request(
        {"policy_number": "00401663905", "dependent_code": "02",
         # Put every spelling of a name this product uses into the member
         # dict, because the question is not "does the caller pass one" but
         # "could one ever get through".
         "national_id": "", "first_name": "SIMBARASHE",
         "last_name": "MUTOMBE", "firstName": "SIMBARASHE",
         "lastName": "MUTOMBE", "surname": "MUTOMBE"},
        practice_number="270822",
        funder_code="PSMAZW", fund_code="PSMAZW",
        system_identifier="RX5000", auth_key="k" * 43,
        test_indicator="N")
    member = body.get("member") or {}

    if member.get("firstName") is not None:
        fail(f"the first name went on the wire as {member['firstName']!r}")
    else:
        ok("no first name goes on the wire")
    if member.get("lastName") is not None:
        fail(f"the last name went on the wire as {member['lastName']!r}")
    else:
        ok("no last name goes on the wire")

    # NOTHING ANYWHERE IN THE BODY, not just in the member object. A name
    # sent as a criterion under some other key would narrow the answer
    # exactly as badly and would not be caught by looking at two fields.
    import json
    flat = json.dumps(body).upper()
    for word in ("SIMBARASHE", "MUTOMBE"):
        if word in flat:
            fail(f"{word} appears somewhere in the request body")
    if not [l for l in said if l.startswith("FAIL")]:
        ok("and the name appears nowhere else in the body either")

    # ---- 2. the key is the number and the suffix ----------------------
    if member.get("memberNumber") != "00401663905":
        fail(f"the membership number is {member.get('memberNumber')!r}")
    elif member.get("memberSuffix") != "02":
        fail(f"the suffix is {member.get('memberSuffix')!r}")
    else:
        ok("the number and the suffix are what is sent, which is their key")

    # ---- 3. and the comparison coming back ignores case ---------------
    # THE OTHER HALF OF THE REPORT. Taking the name off the wire is only
    # right if the name is still checked where it is safe to check it.
    same = nexus_member.is_the_same_person(
        {"first_name": "SIMBARASHE", "surname": "MUTOMBE"},
        {"first_name": "simbarashe", "last_name": "mutombe"})
    if same is not True:
        fail(f"a lower-case spelling of the same person read as {same!r}")
    else:
        ok("a lower-case spelling is still the same person")

    other = nexus_member.is_the_same_person(
        {"first_name": "TENDAI", "surname": "MUTOMBE"},
        {"first_name": "Simbarashe", "last_name": "Mutombe"})
    if other is not False:
        fail(f"a different beneficiary on the same surname read as {other!r}")
    else:
        ok("and a different person on the same surname is still caught")

    for line in said:
        print(line)
    bad = [l for l in said if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(said)} checks failed.")
        return 1
    print(f"All {len(said)} checks passed: a member is looked up by number "
          f"and suffix, and the name is only ever compared to their answer.")
    return 0


def plant() -> int:
    """Put the name back into the request, and re-check in a fresh process."""
    target = ROOT / "backend" / "app" / "services" / "nexus_member.py"
    was = target.read_text(encoding="utf-8")
    good = """            "firstName": None,
            "lastName": None,"""
    if good not in was:
        print("PLANT COULD NOT BE SET: the member object in "
              "`nexus_member.request` has changed shape.")
        return 2
    hurt = was.replace(good, """            "firstName": str(member.get("first_name") or "").strip() or None,
            "lastName": str(member.get("last_name") or "").strip() or None,""", 1)
    target.write_text(hurt, encoding="utf-8")
    try:
        env = dict(os.environ)
        # The planted module is cached and would outlive the restore.
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env,
                              cwd=str(ROOT))
        print(((done.stdout or "") + (done.stderr or "")).strip())
        if done.returncode == 0:
            print("\nPLANT NOT NOTICED: the patient's name was put back into "
                  "the lookup key and every check still passed.")
            return 1
        print("\nPlant noticed.")
        return 0
    finally:
        target.write_text(was, encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(plant() if PLANTING else report())
