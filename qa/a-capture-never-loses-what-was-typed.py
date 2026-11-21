# -*- coding: utf-8 -*-
"""A photograph may offer itself to a console. It may never take it over.

WHY THIS GUARD EXISTS

Capture is a REMOTE action on somebody else's screen. A person standing at the
end of a counter with a phone presses Capture, and a desktop six feet away
leaves whatever page it was on and goes to the dispensing console. The person
who pressed it cannot see that screen, and the person at that screen did not
ask for it.

That is the requested feature, and it is also why one rule carries the whole
design: a capture ADDS, and never replaces. A dispenser halfway through a
script, with a patient named and four lines typed, must not lose any of it
because a colleague photographed the next patient's paper. The first time that
happens the feature is switched off for good, and losing it would be the right
decision.

WHAT THIS GUARD IS, AND WHAT IT IS NOT

It reads `Dispense.tsx`. It is a source guard, deliberately and with its eyes
open: the rule lives in a React page, and the alternative - a harness around
one extracted function - is exactly the trap this project has already fallen
into. A field-only harness agreed with five wrong fixes in a row while a row
above the field was eating the keystroke. A guard that re-implemented this
merge in Python would prove the re-implementation merges correctly.

So it asserts the mechanisms that make the rule true, each of which is a
visible, falsifiable line of code:

  * the reading is taken automatically ONLY into an empty console;
  * the lines are appended through a functional updater that spreads what is
    already there - never `setItems(<the reading>)`;
  * a patient already named wins, through a functional updater;
  * a prescriber already chosen wins, the same way;
  * the skeletons that stand in for a reading are drawn only on an empty
    console, so they can never cover work in progress;
  * and the "read off a photograph" mark is cleared in `updateItem`, the one
    place a cell is written, rather than in ten cells that can each forget.

Run: python qa/a-capture-never-loses-what-was-typed.py [--plant]
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"


def body_of(src: str, opener: str) -> str:
    """The text of one function, from its opening brace to its matching one.

    Brace matching rather than a regex over the whole file, because every
    assertion below is about what happens INSIDE one function and a pattern
    that matched anywhere in eleven thousand lines would be satisfied by some
    other function doing the right thing.
    """
    at = src.find(opener)
    if at < 0:
        return ""
    start = src.find("{", at)
    if start < 0:
        return ""
    depth = 0
    for i in range(start, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[start:i + 1]
    return ""


def faults() -> list[str]:
    bad: list[str] = []
    if not PAGE.exists():
        return [f"{PAGE.name} is not where this guard expects it, so none of "
                "the rules below are being checked"]
    src = PAGE.read_text(encoding="utf-8")

    take = body_of(src, "function takeTheShot(")
    watch = body_of(src, "async function watchShot(")
    update = body_of(src, "const updateItem = ")
    if not take:
        bad.append("`takeTheShot` is gone, so a reading reaches the console "
                   "by some route this guard knows nothing about")
    if not watch:
        bad.append("`watchShot` is gone, so nothing here knows when a reading "
                   "is taken automatically")

    # ------------------------------------------------------------------
    # 1. AUTOMATIC ONLY INTO AN EMPTY CONSOLE. The headline.
    # ------------------------------------------------------------------
    if watch:
        auto = [line.strip() for line in watch.splitlines()
                if "takeTheShot(" in line]
        if not auto:
            bad.append("nothing in `watchShot` ever takes a finished reading, "
                       "so a photograph fills nothing and the feature is dead")
        for line in auto:
            # The call has to be guarded on the same line or the line before:
            # written as a bare statement it fills whatever is on the table.
            if "items.length === 0" not in line or "!patient" not in line:
                bad.append("a finished reading is taken in `watchShot` "
                           f"without checking the console is empty: {line!r}. "
                           "That is a photograph replacing a script somebody "
                           "is typing.")

    # ------------------------------------------------------------------
    # 2. THE LINES ARE APPENDED, NOT ASSIGNED.
    # ------------------------------------------------------------------
    if take:
        writes = re.findall(r"setItems\(([^\n]*)", take)
        if not writes:
            bad.append("`takeTheShot` writes no lines at all")
        for first in writes:
            if "(all)" not in first and "(was)" not in first:
                bad.append("`takeTheShot` writes the lines without a "
                           f"functional updater: setItems({first.strip()}…). "
                           "The values in scope are the ones from before "
                           "'Start a new script with it' cleared them.")
        if "[...all," not in take and "...all]" not in take:
            bad.append("`takeTheShot` does not spread the lines that are "
                       "already on the table, so taking a reading throws away "
                       "whatever was typed")
        # A duplicate medicine must not arrive twice: the table keys one row
        # per product and two rows for one product is a double dispensing.
        if "already" not in take or "has(" not in take:
            bad.append("`takeTheShot` does not check which medicines are "
                       "already on the table, so putting a reading onto a "
                       "script can add the same medicine twice")

    # ------------------------------------------------------------------
    # 3. A PATIENT ALREADY NAMED WINS. 4. SO DOES A PRESCRIBER.
    # ------------------------------------------------------------------
    if take:
        patient_write = re.search(r"setPatient\((\(was\))?", take)
        if not patient_write or not patient_write.group(1):
            bad.append("`takeTheShot` sets the patient without a functional "
                       "updater, so a reading can replace the person standing "
                       "at the counter")
        elif "if (was) return was" not in take:
            bad.append("`takeTheShot` does not keep a patient who is already "
                       "named, so a photograph of the next patient's script "
                       "re-points this one")
        doctor_write = re.search(r"setDoctorId\(\(was\)", take)
        if not doctor_write:
            bad.append("`takeTheShot` sets the prescriber without a "
                       "functional updater, so a reading can replace a "
                       "prescriber somebody chose")
        elif 'was === ""' not in take:
            bad.append("`takeTheShot` does not keep a prescriber who is "
                       "already chosen")

    # ------------------------------------------------------------------
    # 5. THE SKELETONS NEVER COVER WORK IN PROGRESS.
    # ------------------------------------------------------------------
    waiting = re.search(r"const shotReading = ([^;]+);", src)
    if not waiting:
        bad.append("`shotReading` is gone, so this guard cannot say where the "
                   "waiting state is drawn")
    else:
        rule = waiting.group(1)
        if "!patient" not in rule or "items.length === 0" not in rule:
            bad.append("the waiting state is not gated on an empty console "
                       f"({rule.strip()!r}), so skeletons can be drawn over a "
                       "script somebody is working on")

    # ------------------------------------------------------------------
    # 6. THE MARK IS CLEARED WHERE A CELL IS WRITTEN.
    # ------------------------------------------------------------------
    if not update:
        bad.append("`updateItem` is gone, so nothing clears the photograph "
                   "mark when a dispenser checks a line")
    elif "fromShot: false" not in update:
        bad.append("`updateItem` does not clear `fromShot`, so a line goes on "
                   "saying it was read off a camera and never checked after a "
                   "pharmacist has checked it")
    marks = len(re.findall(r"it\.fromShot", src))
    if marks < 1:
        bad.append("nothing on a row says it was read off a photograph, so a "
                   "proposal is drawn exactly like something that was typed")

    # ------------------------------------------------------------------
    # 7. AND THE LINES CARRY NEITHER `item_id` NOR `fromRx`, the same rule
    #    `?like=` keeps: a line that remembers another script writes back to
    #    it, and a photograph is a new script every time.
    # ------------------------------------------------------------------
    if take:
        # `item_id:` with the colon, not the bare word: the comment above the
        # line builder says why it is absent, and a guard that matched the
        # explanation would be failing on its own documentation.
        if re.search(r"\bitem_id\s*:", take):
            bad.append("a line built from a photograph carries an `item_id`, "
                       "so it can write back to a script it is not")
        if re.search(r"setFromRx\((?!null)", take):
            bad.append("`takeTheShot` points the console at an existing "
                       "script")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a finished reading fills only an empty console; its lines "
              "are appended through a functional updater and never assigned; "
              "a patient and a prescriber already chosen both win; the "
              "skeletons are drawn only on an empty console; and the "
              "photograph mark is cleared where a cell is written")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) a photograph could take from a "
          "dispenser\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Fill the console whenever a reading finishes.

    The version anybody would write first, and it is perfect on an empty
    counter: photograph a script, the console fills, everybody is pleased. On
    a busy counter it is a colleague's phone deleting a half-typed script with
    a patient waiting at the till.
    """
    src = PAGE.read_text(encoding="utf-8")
    anchor = "        if (!patient && items.length === 0) takeTheShot(said);"
    if anchor not in src:
        print("FAIL  could not plant: `watchShot` no longer guards the "
              "automatic take where this guard expects, so plant mode is "
              "testing nothing")
        return 1
    broken = src.replace(anchor, "        takeTheShot(said);", 1)
    PAGE.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        PAGE.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: a finished reading filled the "
              "console whatever was on it")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
