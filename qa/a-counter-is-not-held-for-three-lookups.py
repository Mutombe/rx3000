"""The member mark settles inside a counter's patience, not the switch's.

Three facts, each one a thing that went wrong first:

  1  A MEMBER LOOKUP HAS ITS OWN, SHORTER CEILING than a claim. A claim is held
     for sixty seconds because abandoning one leaves money in doubt. A lookup
     files nothing, so the only thing a long wait buys is a later answer.

  2  THE WALK OVER DEPENDANT CODES IS ON A CLOCK. A blank under the code on
     file is answered by asking again under two more, and three calls that each
     came back inside their own ceiling still added up to minutes.

  3  WHAT IS SAID AT THE END NAMES ONLY THE CODES THAT WERE ASKED. The sentence
     used to list all three from the plan rather than the ones actually put to
     them, which sends a pharmacist to check a card against work nobody did.

And one more, about the drawer: an answer the funder gave may be shown again
for a short while, but a failure may not - the whole point of the mark is that
pressing it asks again.

RUN IT AS:  python -E qa/a-counter-is-not-held-for-three-lookups.py
from inside `backend/`.
"""
import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path.cwd()))

# A SCRATCH DATABASE, SET BEFORE THE APP IS IMPORTED.
os.environ["DATABASE_URL"] = (
    "sqlite:///" + str(Path(os.environ.get("TEMP", ".")) / "counter-guard.sqlite"))

from app.services import gateway, member_standing   # noqa: E402

faults: list[str] = []


def check(ok: bool, said: str) -> None:
    print(("  ok   " if ok else "  FAULT ") + said)
    if not ok:
        faults.append(said)


print("1. a lookup is not held as long as a claim")
check(gateway.LOOKUP_TIMEOUT_SECONDS < gateway.SWITCH_TIMEOUT_SECONDS,
      f"one call waits {gateway.LOOKUP_TIMEOUT_SECONDS}s, a claim "
      f"{gateway.SWITCH_TIMEOUT_SECONDS}s")
# MEASURED NOW, WHERE IT USED TO BE BORROWED.
#
# This band was 20-30 because the value was 25, and `gateway` says plainly
# where 25 came from: "borrowed from the claims figure because it is the
# only figure they have published", and "version 1.4 sets no time at all
# against a member lookup". It was never a measurement of a lookup.
#
# On 6 December 2026, against their production estate: an answer takes
# 0.9s and a refusal 2.6-2.8s. The slowest real answer seen all day was
# 2.8s. A ten-second ceiling is more than three times that.
#
# What the old band actually bought was sixty-five seconds of a counter
# standing still when their platform stopped answering - one six-code
# sweep was measured at SEVENTY-EIGHT seconds having recorded no gateway
# rows at all, which is time spent entirely on calls nobody answered.
#
# The floor stays, because a ceiling under the slowest real answer would
# cut off work that was about to succeed. It is now set from that
# measurement rather than from their claims clause, and
# SWITCH_LOOKUP_TIMEOUT still raises it for a slower estate.
check(8 <= gateway.LOOKUP_TIMEOUT_SECONDS <= 30,
      f"and no shorter than three times the slowest answer their estate "
      f"has actually given (2.8s), measured "
      f"({gateway.LOOKUP_TIMEOUT_SECONDS}s)")

print("1b. and the split is by what the call leaves behind, not by its name")
# WHICH CALLS GET WHICH CEILING, because this is the thing that drifts back.
#
# The short one belongs to questions: a member lookup and a print
# verification file nothing, reverse nothing, and can simply be asked again,
# so the only thing a long wait buys is a later answer - with somebody at the
# counter and, for the print, a finger on the reader.
#
# The long one belongs to anything that leaves a mark at their end. A claim
# abandoned early is still adjudicating. An enrolment abandoned early may have
# put prints in their vault that this pharmacy does not know about, and their
# platform refuses a second enrolment for the same person. A document upload
# has filed a document or it has not.
gate = Path("app/services/gateway.py").read_text(encoding="utf-8")


def ceiling_on(call: str) -> str:
    """The ceiling on a call, which may be argued three lines below it."""
    lines = gate.splitlines()
    for n, line in enumerate(lines):
        if call not in line:
            continue
        for following in lines[n:n + 6]:
            if "timeout=" in following:
                return following.split("timeout=")[1].split(")")[0].strip(" ,")
    return "(not found)"


for call, wanted in (("nexus_member.ask", "LOOKUP_TIMEOUT_SECONDS"),
                     ("nexus_biometric.ask", "LOOKUP_TIMEOUT_SECONDS"),
                     ("nexus_biometric.enrol", "SWITCH_TIMEOUT_SECONDS"),
                     ("nexus_documents.send", "SWITCH_TIMEOUT_SECONDS"),
                     ("nexus.call(self.CLAIM_PATH", "SWITCH_TIMEOUT_SECONDS")):
    got = ceiling_on(call)
    check(got == wanted, f"{call} waits {got}")

print("2. the whole enquiry is bounded, not just one call of it")
check(gateway.LOOKUP_BUDGET_SECONDS >= gateway.LOOKUP_TIMEOUT_SECONDS,
      f"the budget ({gateway.LOOKUP_BUDGET_SECONDS}s) is at least one call")
check(gateway.LOOKUP_BUDGET_SECONDS
      < gateway.LOOKUP_TIMEOUT_SECONDS * 3,
      f"and less than three of them ({gateway.LOOKUP_BUDGET_SECONDS}s against "
      f"{gateway.LOOKUP_TIMEOUT_SECONDS * 3}s)")

src = Path("app/services/member_standing.py").read_text(encoding="utf-8")
print("3. the walk reads the clock, and the sentence reads the walk")
check("LOOKUP_BUDGET_SECONDS" in src,
      "the suffix walk consults the budget")
check("for s in asked" in src,
      "the sentence names the codes that were asked, not the ones planned")
check("for s in tries" not in src.split("elif out_of_time")[-1].split("return")[0]
      or "left = [s for s in tries if s not in asked]" in src,
      "and where it names unasked codes, it names them as unasked")

print("4. an answer may be held; a failure may not")
member_standing.forget_standing()


class Patient:
    pharmacy_id = 13
    medical_aid_id = 14
    medical_aid_number = "118705931"
    dependent_code = "02"


key = member_standing._hold_key(Patient)
check(key is not None, "a membership makes a key")
check(member_standing._recall(key) is None, "and nothing is held to begin with")

member_standing._remember(key, {"state": "bad", "said": "Terminated."})
held = member_standing._recall(key)
check(held is not None and held["state"] == "bad",
      "an answer the funder gave is held")

member_standing.forget_standing()
check(member_standing._recall(key) is None, "and can be dropped")

# The guard for the thing that matters most: `look_up` must not put a warn in
# the drawer. Checked on the source rather than by running a lookup, because
# running one needs their platform and this has to pass without it.
front = src.split("def look_up(")[1].split("def _ask_the_funder")[0]
check('answer.get("state") in ("ok", "bad")' in front,
      "only ok and bad are remembered, never warn")
check("fresh" in front and "if key is not None" in front,
      "and a press asks for a fresh one")

no_key = member_standing._hold_key(type("P", (), {
    "pharmacy_id": 13, "medical_aid_id": None,
    "medical_aid_number": "", "dependent_code": ""})())
check(no_key is None, "a patient with no card makes no key")

print("5. the drawer cannot grow into a leak")
member_standing.forget_standing()
for n in range(member_standing._HOLD_AT_MOST + 40):
    member_standing._remember((13, 14, str(n), "00"), {"state": "ok"})
check(len(member_standing._held) <= member_standing._HOLD_AT_MOST,
      f"{len(member_standing._held)} held, ceiling "
      f"{member_standing._HOLD_AT_MOST}")

print("6. a held answer goes stale")
member_standing.forget_standing()
was, member_standing.HOLD_AN_ANSWER_FOR = member_standing.HOLD_AN_ANSWER_FOR, 0
member_standing._remember(key, {"state": "ok"})
check(member_standing._recall(key) is None,
      "nothing is held when the hold is turned off")
member_standing.HOLD_AN_ANSWER_FOR = was
member_standing.forget_standing()
member_standing._held[key] = (time.monotonic() - (was + 5), {"state": "ok"})
check(member_standing._recall(key) is None,
      f"and an answer older than {was}s is not shown again")

print()
if faults:
    print(f"{len(faults)} fault(s):")
    for fault in faults:
        print(f"  - {fault}")
    raise SystemExit(1)
print("A member mark settles inside a counter's patience.")
