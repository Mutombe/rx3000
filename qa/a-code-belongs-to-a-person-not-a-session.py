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
    # READ LOOSELY ON PURPOSE. This matched the exact text of the guard
    # clause, so adding a second condition to it - `|| !usePassword`, which
    # stops a roster being fetched for a path that cannot use one - read as
    # the fetch having been removed. What matters is the first condition:
    # there must be a `spec` and no roster yet.
    fetch = re.search(r"if \(!(\w+) \|\| roster[^)]*\) return", ui)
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
    # ANCHORED ON THE COMPARISON, NOT ON THE SENTENCE. Shortening the
    # refusal - asked for from the counter - must not read as the rule being
    # deleted.
    if not re.search(r"def set_pin[\s\S]*?verify_pin\(pin, other\.pin_hash",
                     pins):
        bad.append("pins.set_pin does not refuse a code somebody else "
                   "already holds. A shared code names the wrong person in "
                   "the audit trail and nobody doubts it.")

    # THE REFUSAL SAYS WHAT ACTUALLY HAPPENED, and what that is has changed.
    #
    # This used to require the sentence "...who is signed in here...". That
    # sentence was shown for a code matching NOBODY, because the prompt
    # pre-selects whoever is signed in - so it named the wrong person, spent
    # their attempts, and told a colleague with a good code it was bad. At
    # RX5000 Pharmacy Central one of fifteen active staff holds a code, so
    # every colleague code typed there landed on it.
    #
    # Reported from the counter: "if the code i put belongs to none it should
    # say". So the two cases are now told apart, and both must be present.
    svc = SERVICE.read_text(encoding="utf-8", errors="replace")
    if "Nobody here uses that code" not in svc:
        bad.append("A code nobody here holds is not said to be nobody's. It "
                   "falls back to blaming whoever is signed in, which names "
                   "the wrong person and spends their attempts.")
    if "terminals.code_refused" not in svc:
        bad.append("A code nobody holds counts against no one at all. It "
                   "belongs on the machine - `pins.whose` names that control "
                   "- or the till can be searched for a live code for free.")
    if "Checked against you" not in svc:
        bad.append("A code that is not the NAMED person's no longer says it "
                   "was asked of somebody else, so a good code still reads "
                   "as a broken one on the path where a name was chosen.")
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
