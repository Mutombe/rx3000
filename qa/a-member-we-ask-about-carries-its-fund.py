"""A member we ask the funder about carries the fund the funder named.

WHAT WAS REPORTED

    "for example Vanessa here, you matched her with ZWG funder and yet she
     told me that she is USD and when we dispensed the funder that replied
     has USD which means there is something you're doing funder selection
     thats now working properly or consistently"

    "and sometimes these mismatches ripple effects which make fingerprint
     scanning a gamble, because this error keeps comes up ... which i
     believe is cause of wrong funder, [THATS MY GUESS]"

The guess was right, and the funder said so in their own words. On the
accepted claim their message 401 reads "do not submit a paper claim to FMH
Gold USD for this claim", while our screen called it FIRST MUTUAL HEALTH
ZWG. Her record holds both facts: medical aid FIRST MUTUAL HEALTH ZWG, and
`funder_fund_code` FMGUZW, which `whose_fund_is_this.py` resolves to FMH
GOLD USD, currency USD.

THE CAUSE, WHICH IS NOT THE MISSING FIELD

Four places built a stand-in for a member by hand, as a `SimpleNamespace`
with whatever fields that author needed:

    verify a print       claiming_router
    enrol a print        claiming_router
    who is this          claiming_router
    estimate a claim     prescriptions_router

ONE of the four carried `funder_fund_code`. The other three did not, and
omitting it is not neutral: `named_fund` reads it with
`getattr(patient, ..., "")`, so an object that never had the field is
indistinguishable from a membership the funder has not placed yet. Routing
falls through to the aid's own links - a different fund, and on this
register often a different currency.

So the fault was not a missing keyword. It was that a routable member was
RE-TYPED at each site, and every new routing fact had to be remembered in
four places, where forgetting it fails silently and reroutes rather than
raising. `claim_switch.a_member` now derives the stand-in FROM the record,
so a fact can only be lost by being overridden on purpose.

WHY A WRONG FUND READS AS A BAD FINGER

Their vault holds the print under the fund it was enrolled against. Asked
under a different fund of the same society, it holds a print for the member
and matches nothing, and refuses WITH EVERY SCORE NULL - the one branch
that prints "try the other index finger, and wipe the sensor". Nothing is
wrong with the finger, and the counter is sent to wipe a clean sensor.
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
           / f"rx-member-fund-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app.database import Base, engine                          # noqa: E402
from app.services import claim_switch                          # noqa: E402

Base.metadata.create_all(engine)

#: The routers that may not hand-roll a member. Each builds one for a funder
#: call, so each is a place the fund can be dropped.
ROUTERS = ("backend/app/routers/claiming_router.py",
           "backend/app/routers/prescriptions_router.py")

HAND_ROLLED = re.compile(r"SimpleNamespace\([^)]*medical_aid", re.S)


class Held:
    """A saved patient, as the record holds her."""
    id = 112000
    pharmacy_id = 5
    medical_aid_id = 31
    medical_aid = None
    medical_aid_number = "14305110"
    dependent_code = "01"
    first_name = "VANESSA"
    last_name = "TOKONYAI"
    date_of_birth = None
    national_id = ""
    id_number = "63-1234567-X-00"
    funder_fund_code = "FMGUZW"
    funder_fund_seen_at = None
    biometric_enrolment = "ENROLLED"


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    held = Held()

    # ---- 1. THE FUND SURVIVES THE STAND-IN ---------------------------
    asking = claim_switch.a_member(
        held, medical_aid_id=18, medical_aid=None,
        medical_aid_number="14305110", dependent_code="01")
    say(asking.funder_fund_code == "FMGUZW",
        f"a member asked about carries the fund the funder named "
        f"(got {asking.funder_fund_code!r}, record holds 'FMGUZW')")
    say(asking.medical_aid_id == 18,
        "and what the question changes is still overridden")

    # ---- 2. EVERY FACT ROUTING READS IS PRESENT ----------------------
    missing = [f for f in claim_switch.MEMBER_FACTS
               if not hasattr(asking, f)]
    say(not missing,
        f"every fact routing reads is on the stand-in "
        f"(missing {missing or 'none'})")

    # ---- 3. BLANKING STAYS POSSIBLE, BUT ON PURPOSE ------------------
    #
    # "Who is this" asks about somebody else, so the patient's own national
    # id would make it a question about nobody.
    other = claim_switch.a_member(held, national_id="", id_number="",
                                  first_name="", last_name="")
    say(other.national_id == "" and other.last_name == "",
        "a fact can still be blanked, by saying so")
    say(other.funder_fund_code == "FMGUZW",
        "and blanking one fact does not drop the others")

    # ---- 4. NO PATIENT AT ALL IS STRINGS, NOT None -------------------
    nobody = claim_switch.a_member(None, medical_aid_id=31)
    say(nobody.medical_aid_number == "" and nobody.funder_fund_code == "",
        "a stand-in built from no record carries empty strings, not None")
    say(nobody.dependent_code == "",
        "including the dependant code, which is `.strip()`ed downstream")

    # ---- 5. A TYPO RAISES RATHER THAN ROUTING SOMEWHERE ELSE ---------
    try:
        claim_switch.a_member(held, funder_fundcode="FMGUZW")
    except TypeError:
        say(True, "a misspelt fact raises here, instead of being ignored "
                  "and routed on the aid's links")
    else:
        say(False, "a misspelt fact was accepted silently")

    # ---- 6. AND NOBODY HAND-ROLLS ONE AGAIN --------------------------
    #
    # THE CAUSE, NOT THE SYMPTOM. Carrying the fund at four call sites is
    # a fix that lasts until the fifth is written.
    for rel in ROUTERS:
        text = (ROOT / rel).read_text(encoding="utf-8")
        hits = HAND_ROLLED.findall(text)
        say(not hits,
            f"{rel.split('/')[-1]} builds no member by hand "
            f"({len(hits)} found; use claim_switch.a_member)")

    return wrong


PLANTS = {
    "dropfund": ("backend/app/services/claim_switch.py",
                 '    facts = {k: getattr(patient, k, None) '
                 'for k in MEMBER_FACTS}',
                 '    facts = {k: (None if k == "funder_fund_code"\n'
                 '                 else getattr(patient, k, None))\n'
                 '             for k in MEMBER_FACTS}'),
    "handroll": ("backend/app/routers/claiming_router.py",
                 "    asking = claim_switch.a_member(\n        held,\n"
                 "        medical_aid_id=scheme.id, medical_aid=scheme,\n"
                 "        medical_aid_number=member, "
                 "dependent_code=suffix or \"00\",",
                 "    from types import SimpleNamespace\n"
                 "    asking = SimpleNamespace(\n"
                 "        medical_aid_id=scheme.id, medical_aid=scheme,\n"
                 "        medical_aid_number=member, "
                 "dependent_code=suffix or \"00\","),
    "quiettypo": ("backend/app/services/claim_switch.py",
                  "    unknown = set(said) - set(MEMBER_FACTS)\n"
                  "    if unknown:",
                  "    unknown = set()\n"
                  "    if unknown:"),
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
        print(f"\nFAIL a member can reach the funder without the fund the "
              f"funder named ({len(wrong)} wrong)")
        return 1
    print("\nok   a member we ask about carries the fund the funder named, "
          "and no router builds one by hand")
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
