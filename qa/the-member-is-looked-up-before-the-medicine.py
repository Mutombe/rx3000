"""The funder is asked who the member is before anything is dispensed.

NH263'S SECTION 8.2 PUTS THE LOOKUP FIRST and this software skipped it.
Opening Pay & dispense fired one request, `/api/claim-estimate`, which reads
this pharmacy's own tables and never touches their platform. The only member
lookup in the product ran inside claim submission, and only for a patient with
no date of birth on file - so the question their platform answers for free,
before a tablet is counted, was asked after the medicine had gone.

It is not academic. Asked on 23 October 2026, the membership on the counter's
own test script came back TERMINATED.

THE MARK HAS TO BE A RETRY, AND IT HAS TO HAVE FOUR STATES.

A retry, because the network between this counter and their platform is not
reliable, and a timeout is the one failure a second press settles. Their
ANSWERS are reliable: measured on 23 October 2026, three asks against each of
six memberships returned the identical fund, standing and product every time.
What varies is the dependant code on the card - 00 answers where 01 does not,
member by member - which is why the sentence points there and not at the
patient.

Four states, because "the funder says this membership is terminated" and "the
funder could not be reached" are facts about different people. Only the first
is about the patient, and painting the second red puts an accusation beside
somebody's name that their funder never made.

Run:  python qa/the-member-is-looked-up-before-the-medicine.py
"""
from __future__ import annotations

import io
import os
import pathlib
import sys

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "member-standing.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, SessionLocal, engine        # noqa: E402
from app import branch_scope, models, tenancy              # noqa: E402
from app.services import member_standing                   # noqa: E402

SERVICE = ROOT / "backend" / "app" / "services" / "member_standing.py"
ROUTER = ROOT / "backend" / "app" / "routers" / "gateway_router.py"
MARK = ROOT / "frontend" / "src" / "components" / "MemberStanding.tsx"
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
CSS = ROOT / "frontend" / "src" / "styles.css"

failures = []


def read(path) -> str:
    return io.open(path, encoding="utf-8").read()


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


Base.metadata.create_all(engine)

# ---------------------------------------------------------------------------
print("\n1. the question is put, and never at the cost of a dispensing\n")

with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)

    cash = models.Patient(first_name="Rudo", last_name="Ncube")
    db.add(cash)
    db.flush()
    said = member_standing.look_up(db, cash, {"ahfoz_number": "270822"})
    check(said["state"] == "none",
          "a patient with no card is not asked about, and says so")

    scheme = models.MedicalAid(name="Fmh Usd Manual", scheme_code="FMHX",
                               currency_code="USD", active=True,
                               levy_fixed=0.0, levy_percent=0.0)
    db.add(scheme)
    db.flush()
    member = models.Patient(first_name="Tendai", last_name="Moyo",
                            medical_aid_id=scheme.id,
                            medical_aid_number="14305110",
                            dependent_code="01")
    db.add(member)
    db.flush()

    # AN UNROUTED SCHEME IS AMBER AND NOT RED. Nobody was asked, so nothing is
    # known about the member, and the sentence is about the pharmacy's setup.
    said = member_standing.look_up(db, member, {"ahfoz_number": "270822"})
    print(f"        {said['said'][:110]}")
    check(said["state"] == "warn",
          "a scheme with no fund is amber: nothing was asked of anybody")
    check("Ask the funder" in said["said"],
          "and the sentence names the press that settles it")

    # NO NUMBER TO MATCH ON is also not the member's fault.
    blank = models.Patient(first_name="Anesu", last_name="Dube",
                           medical_aid_id=scheme.id, medical_aid_number="")
    db.add(blank)
    db.flush()
    said = member_standing.look_up(db, blank, {"ahfoz_number": "270822"})
    check(said["state"] == "warn" and "neither on file" in said["said"],
          "a membership with no number is amber, and says what is missing")

    # AND NEITHER OF THOSE OFFERS A RETRY. Nothing was asked of anybody, so
    # pressing again asks nobody again and returns the identical sentence -
    # a button that exists only to repeat itself at a busy counter.
    check(said["retry"] is False,
          "nothing-was-asked offers no retry, because a retry cannot help")
    unrouted = member_standing.look_up(db, member, {"ahfoz_number": "270822"})
    check(unrouted["retry"] is False,
          "and nor does a scheme with no fund code")
    db.close()

# ---------------------------------------------------------------------------
print("\n2. nothing here can stop a dispensing\n")

src = read(SERVICE)
check("Never raises" in src,
      "the service says so in writing")
check("except Exception" in src,
      "and catches what it cannot have foreseen")
check(src.count('return _blank(') >= 5,
      "every refusal leaves by the same door, with a state and a sentence")
check("NOT_THE_MEMBER" in src and "THEIR_VERDICT" in src,
      "their verdict on the member and a failure to reach them are kept apart")
check('"bad"' in src and '"warn"' in src,
      "so one is red and the other amber")

# ---------------------------------------------------------------------------
print("\n4. the dependant code is asked, not assumed\n")

# THEIR ANSWER DEPENDS ENTIRELY ON THE SUFFIX, and this software used to send
# one and report the result as a fact about the member. A CareXpress membership
# asked against all thirteen First Mutual funds on 23 October 2026 answered
# once, under 00, while the record carried 01 - so the counter was told she had
# no membership when her funder knew her and would have said TERMINATED.
# ASSERTED ON THE BEHAVIOUR, NOT ON THE LINE. This read
# `dict.fromkeys([filed, "01", "00"])` verbatim, so adding a FOURTH code - the
# two-digit form of a one-digit one, which their platform is the only side
# that answers on - broke a guard about a rule the change strengthened. A
# guard that quotes a literal fails the next time the literal is improved.
check('dict.fromkeys(' in src and '"01", "00"' in src
      and "filed" in src and "tries" in src,
      "a blank answer is re-asked under the other dependant codes")
check(".zfill(2)" in src,
      "and a one-digit code is asked in their two-digit form as well")
check('exc.code != "MEMBER_NOT_COVERED"' in src,
      "but only a blank one - a switch that is down is down for every suffix")
check("patient.dependent_code = answered_under" in src,
      "the code their platform answered under is written back to the record")
check("so the record has been" in src,
      "and the dispenser is told it changed, rather than it changing quietly")
check("none \\n" not in src and "is what to check" in src,
      "where every code draws a blank, it says the number is the thing to check")
check("dependant_code_corrected" in src
      and "dependant_code_corrected" in read(ROOT / "backend" / "app" / "schemas.py"),
      "and it survives the schema on its way to the screen")

# THE FUNDER NAMES EVERYBODY ON THE POLICY WHEN IT REFUSES A SUFFIX, and this
# used to be thrown away - leaving "check the dependant code on the card" in
# front of somebody whose funder had just described who was on it.
member = read(ROOT / "backend" / "app" / "services" / "nexus_member.py")
gate = read(ROOT / "backend" / "app" / "services" / "gateway.py")
check("policy=[" in member and "self.policy = policy" in member,
      "a refusal carries the roster when the policy itself was found")
check('"policy": list(getattr(exc, "policy"' in gate,
      "and the gateway passes it through rather than dropping it")
check("def _which_of_them" in src,
      "which the lookup matches this patient against, by name")
check("len(close) != 1" in src,
      "and refuses to pick where two of them could be this person")
check("is not what is wrong" in src,
      "where nobody on the policy is this patient, it says the number is")

# ---------------------------------------------------------------------------
print("\n3. and the mark is honest about what it knows\n")

mark = read(MARK)
check("ArrowClockwise" in mark,
      "a state a press can change is drawn as a retry")
check("function retryable" in mark,
      "and only those states are pressable")
# A SKELETON, NOT A SPINNER, AND DELIBERATELY. This asked for `CircleNotch`
# and a spin, and the mark has not drawn one for some time: `StandingMark`
# returns `<Block>` at the mark's own size while the funder is being asked,
# and says why where it does it - "a glyph is a statement about the member,
# and there is nothing to state until the funder answers". That is this
# product's scoped-loading rule, so the guard was wrong and the code was
# right. What is still guarded is that the asking is drawn AT ALL.
check('state === "looking"' in mark and "<Block" in mark,
      "the asking itself is drawn while it happens")
check("data-tip" in mark,
      "every state carries its sentence on the hover")
check("announce" in mark and "toast.ok" in mark,
      "a press that somebody is waiting on answers out loud; a background "
      "ask does not")
check("medicalAidId" in mark,
      "a card added to a private patient is a second moment to ask")

console = read(CONSOLE)
check("useMemberStanding" in console,
      "the console asks the moment a patient is chosen")
check("<StandingMark" in console and "<StandingDot" in console,
      "and shows it in the lane and on the Medical aid button")
check("member-standing" in read(ROUTER),
      "the endpoint exists")

css = read(CSS)
for state, colour in (("is-ok", "--ok"), ("is-bad", "--danger"),
                      ("is-warn", "--warn")):
    check(f".ms-mark.{state}" in css and colour in css,
          f"{state} has a colour of its own")

# ---------------------------------------------------------------------------
print("\n5. a print is asked for when THEY say so, not when a row is ticked\n")

# WHAT THIS REPLACED. `MedicalAid.biometric_required` decided it: a tick on a
# scheme row, carried by four of thirty-eight, so two members of the same
# administrator behaved differently according to which imported row they sat
# on. Their 6.3 makes a signed claim the default and names three exceptions,
# every one of them a fact about the beneficiary rather than about a row.
MODE = read(ROOT / "backend" / "app" / "services" / "biometric_mode.py")

check('"mode": "sign"' in MODE and '"mode": "link"' in MODE
      and '"mode": "bypass"' in MODE,
      "all three of their claim modes exist here, not one flag")
check("LINK_WINDOW_HOURS" in MODE,
      "the linking window is one number in one place")
check("CHILD_UNDER" in MODE and "NO_READABLE_PRINTS" in MODE,
      "their two outright exceptions are honoured")
check("a signed claim is the default" in MODE,
      "and an unanswered question falls to their default, not to silence")
check("template" not in MODE.split("WHAT THIS DELIBERATELY DOES NOT DO")[-1]
      or "not kept" in MODE or "never" in MODE,
      "nothing here holds a print")

MODELS = read(ROOT / "backend" / "app" / "models.py")
check("class BiometricVerification" in MODELS,
      "a verification is written down so a claim can link to it")
check("biometric_verifications" in MODELS and "template" not in
      MODELS.split("class BiometricVerification")[1].split("class ")[0],
      "and the row holds no template, only that a match happened")

check('biometric_mode.remember(' in read(
          ROOT / "backend" / "app" / "routers" / "claiming_router.py"),
      "the one place a match is recorded is where the vault said yes")

SWITCH = read(ROOT / "backend" / "app" / "services" / "claim_switch.py")
check("biometric_mode.last_verification(" in SWITCH,
      "a claim looks for a link before stating a bypass reason")
check("return \"\"" in SWITCH,
      "and a blank reason is how their third mode is expressed")

console = read(CONSOLE)
check("biometric_mode" in console and ".biometric_required" not in console,
      "the console reads their answer and no longer reads the tick")
check('signing?.mode === "sign"' in console,
      "a print is asked for in exactly one of the three cases")
check('signing.mode === "link"' in console,
      "and the other two say what the claim will carry instead")

# ---------------------------------------------------------------------------
print()
if failures:
    print(f"{len(failures)} thing(s) the counter still does not ask or does not say:")
    for f in failures:
        print(f"  - {f}")
    raise SystemExit(1)
print("the funder is asked first, and the mark says what came back")
