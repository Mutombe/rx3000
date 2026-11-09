"""A funder's own words, once parsed, reach a screen.

WHAT WENT WRONG

Every call this pharmacy makes to NH263 comes back with their own text on it -
`messages[].description` on a member lookup, `message` on a biometric verify,
four informational messages per file on a document upload. Each of those was
parsed, used to decide a colour or a sentence, and dropped.

`nexus_biometric.read` is the clearest case. It built

    "their_message": said,

on both the match and the refusal path, and it had done since the call was
written. Nothing in `frontend/src` ever read the key. So the one screen that
proves NH263's section 4 VERIFY was called showed "First Mutual matched this
print, 97%" - this product's sentence about their answer - and their vault's
actual words existed in a dictionary nobody rendered. A conformance test is
answered with what their platform returned; a paraphrase of it proves nothing
about the call that was made.

THE RULE

A key or attribute this software names `their_*` is a promise that the text
belongs to somebody else. Having made that promise, the software must either
put it in front of a person or say here, in writing, why this one stays on
the server. An entry in `SERVER_SIDE` is that saying-so: it costs a line and
a reason, which is the point - the fault above was silent.

Run: python -E qa/a-funders-own-words-reach-a-screen.py   (no API, no browser)
     python -E qa/a-funders-own-words-reach-a-screen.py --plant
"""
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend" / "app"
FRONTEND = ROOT / "frontend" / "src"

#: The ones that are deliberately never drawn, and why. A name may only sit
#: here because showing it would be wrong - never because nobody got round to
#: it. Each line is read by whoever adds the next one.
SERVER_SIDE = {
    "their_said": (
        "An in-memory handoff from claim_documents.deliver to "
        "script_documents._tell_the_switch, which turns it into the sentence "
        "the upload actually returns. It is shown - under another name, one "
        "function later."),
    "their_reply": (
        "Their whole raw body, written to the switch log for debugging. A "
        "screen that printed an entire NH263 envelope at a counter would be "
        "showing a person a thing no person can read."),
    "their_sha": (
        "The digest of the file their store holds, compared against ours. It "
        "is a check, not a message: what a screen says is whether the two "
        "agree."),
    "their_quantity": (
        "A supplier's own count on a goods receipt, compared against the "
        "order. The screen shows the comparison, which is the fact."),
    "their_status": (
        "NH263's one-word call outcome - SUCCESS, FAILED - beside "
        "their_message, which carries the sentence. The word without the "
        "sentence is a status code at a counter."),
}

#: Where a name is allowed to be read. A key is reachable if any of these
#: mention it: a screen, or the schema a screen is typed from.
READERS = [FRONTEND]

KEY = re.compile(r'"(their_[a-z_]+)"')
ATTR = re.compile(r'\.(their_[a-z_]+)\b')


def produced() -> dict:
    """Every `their_*` name the backend builds, and where it first appears."""
    found = {}
    for path in sorted(BACKEND.rglob("*.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in (KEY, ATTR):
            for name in pattern.findall(text):
                found.setdefault(name, path.relative_to(ROOT).as_posix())
    return found


def read_by_a_screen(name: str) -> bool:
    for where in READERS:
        for path in where.rglob("*"):
            if path.suffix not in (".ts", ".tsx"):
                continue
            if name in path.read_text(encoding="utf-8", errors="replace"):
                return True
    return False


#: The layer every member and biometric answer is rebuilt in on its way out.
#: `gateway` does not pass their replies through - it picks fields off them
#: one at a time into a dict of its own - so a name the adapter produces and
#: `gateway` never mentions is a name that stops there.
FORWARDER = BACKEND / "services" / "gateway.py"

#: The adapters whose output `gateway` rebuilds.
ADAPTERS = ("nexus_member.py", "nexus_biometric.py", "nexus_documents.py")


def forwarded(hide: str = "") -> list:
    """Names an adapter builds that the layer above it never mentions.

    WHY THIS IS A SEPARATE CHECK. `their_message` reached a screen, was read
    by a screen, and was still invisible on every lookup their platform
    answered: `gateway.eligibility` builds its `member_standing` reply field
    by field, and that field was not among them. The check below passed the
    whole time, because the name did reach a screen - by another path, on a
    refusal. A name that is produced must also be carried.
    """
    text = FORWARDER.read_text(encoding="utf-8", errors="replace")
    bad = []
    for path in sorted(BACKEND.rglob("*.py")):
        if path.name not in ADAPTERS:
            continue
        source = path.read_text(encoding="utf-8", errors="replace")
        for name in sorted(set(KEY.findall(source))):
            if name in SERVER_SIDE:
                continue
            if name == hide or name not in text:
                bad.append(f"{name} is built in {path.name} and "
                           f"{FORWARDER.name} never mentions it, so it stops "
                           f"at the layer above")
    return bad


def check(hide: str = "") -> list:
    """The names nobody draws and nobody has excused. `hide` plants a fault."""
    bad = []
    for name, where in sorted(produced().items()):
        if name in SERVER_SIDE:
            continue
        if name == hide or not read_by_a_screen(name):
            bad.append(f"{name} is built in {where} and no screen reads it, "
                       f"and it is not in SERVER_SIDE with a reason")
    return bad


if __name__ == "__main__":
    names = produced()
    excused = sum(1 for n in names if n in SERVER_SIDE)
    faults = check()
    print(f"  {'FAIL' if faults else 'ok  '} {len(names)} their_* name(s), "
          f"{len(names) - excused} drawn on a screen, {excused} excused in "
          f"writing")

    # THE CHECK IS NOT VACUOUS. Take one away from the screens and it must say
    # so, or it is proving nothing about the fault it was written for.
    planted = check(hide="their_message")
    if not any("their_message" in line for line in planted):
        print("\nFAIL  their_message was hidden from every screen and this "
              "reported nothing, so it cannot see the fault it exists for")
        raise SystemExit(1)
    print("  ok   planted fault caught: " + planted[0])

    # AND THAT WHAT IS BUILT IS ALSO CARRIED. See `forwarded`.
    stops = forwarded()
    print(f"  {'FAIL' if stops else 'ok  '} every their_* an adapter builds "
          f"is mentioned by {FORWARDER.name}")
    planted_stop = forwarded(hide="their_message")
    if not any("their_message" in line for line in planted_stop):
        print()
        print("FAIL  their_message was hidden from the forwarding layer and "
              "this reported nothing, so it cannot see the fault it exists for")
        raise SystemExit(1)
    print("  ok   planted fault caught: " + planted_stop[0])

    if "--plant" in sys.argv:
        raise SystemExit(0)

    if stops:
        print()
        print(f"FAIL  {len(stops)} funder message(s) built and not carried")
        print()
        for line in stops:
            print("  " + line)
        raise SystemExit(1)

    if faults:
        print(f"\nFAIL  {len(faults)} funder message(s) parsed and never shown\n")
        for line in faults:
            print("  " + line)
        raise SystemExit(1)
    print("\nok    every word this software calls theirs reaches a screen, or "
          "says why not")
