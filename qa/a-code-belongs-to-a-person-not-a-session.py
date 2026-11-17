"""A colleague's code works on a till somebody else is signed in at.

WHAT WENT WRONG. The step-up prompt fetched the roster of people who may
approve only when the action carried `self_approval=False` - four of twenty.
For the other sixteen it sent no name, so the server fell back to
`approver = actor` and checked the typed code against the SESSION account.
Vanessa signed in, Anesu types his own code, "wrong code" - and the code was
perfectly good, it was being asked of the wrong person.

`self_approval` governs whether the person at the till MAY approve their own
act. It never governed whose code the prompt may check. A till is shared: who
is signed in is a fact about the morning, not about who is standing there now.

AND A CODE THAT NAMES SOMEBODY HAS TO BE THEIRS ALONE. Nothing stopped two
staff sharing four digits, which breaks the one thing the code is for. The
trail would name whichever account the screen happened to be asking about and
nobody would doubt it.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
STEPUP = ROOT / "frontend" / "src" / "components" / "StepUp.tsx"
PINS = ROOT / "backend" / "app" / "services" / "pins.py"
SERVICE = ROOT / "backend" / "app" / "services" / "stepup.py"


def faults() -> list[str]:
    bad: list[str] = []
    ui = STEPUP.read_text(encoding="utf-8", errors="replace")

    # The roster is fetched for every protected action, not only the ones
    # needing a second person.
    fetch = re.search(r"useEffect\(\(\) => \{\s*\n\s*if \(!(\w+) \|\| roster\)",
                      ui)
    if fetch is None:
        bad.append("StepUp no longer guards the roster fetch the way this "
                   "guard reads it; check the fetch still runs for every "
                   "protected action and re-point this guard.")
    elif fetch.group(1) != "spec":
        bad.append(f"The roster is fetched only when `{fetch.group(1)}` is "
                   f"true. It must be fetched whenever there is a `spec`: "
                   f"gating it on a second person being REQUIRED is what made "
                   f"a colleague's code read as wrong.")

    # And it is rendered for every protected action.
    if "{needsSecondPerson && (\n          roster === null" in ui:
        bad.append("The roster is rendered only when a second person is "
                   "required, so on a self-approvable action there is no way "
                   "to say who is standing at the till.")

    # Preselecting the signed-in person must not fight the "Somebody else"
    # button, which clears the selection.
    if "preselected" not in ui:
        bad.append("Nothing records that the signed-in person has already "
                   "been preselected, so an effect that preselects whenever "
                   "the choice is empty will undo 'Somebody else'.")

    # Two people cannot hold one code.
    pins = PINS.read_text(encoding="utf-8", errors="replace")
    if "already uses those four digits" not in pins:
        bad.append("pins.set_pin does not refuse a code somebody else "
                   "already holds. A shared code names the wrong person in "
                   "the audit trail and nobody doubts it.")

    # The refusal says whose code was tried.
    svc = SERVICE.read_text(encoding="utf-8", errors="replace")
    if "who is" not in svc or "signed in here" not in svc:
        bad.append("A refused code does not say which account it was checked "
                   "against, so a good code reads as a broken one.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a colleague's code works at any till, and no two share one")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Put the fault back and prove this notices."""
    was = STEPUP.read_text(encoding="utf-8", errors="replace")
    try:
        STEPUP.write_text(
            was.replace("if (!spec || roster) return;",
                        "if (!needsSecondPerson || roster) return;", 1),
            encoding="utf-8")
        # A fresh process: this one has already read the file.
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        STEPUP.write_text(was, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
