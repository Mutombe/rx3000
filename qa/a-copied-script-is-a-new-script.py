"""The same medicines for somebody else, and nothing written back.

A household brings in four scripts for the same chronic regimen. A prescriber
sends the same three lines for a mother and her son. A patient is registered
twice and it is the second record that has to be claimed. The medicines, the
doses, the directions, the diagnoses and the prescriber are identical, and all
of it was keyed again from a script that was open on the screen a moment ago.

`/dispense?like=` copies the LINES of a script onto a fresh capture. What makes
that safe rather than a hole is everything it must NOT carry:

  NO `item_id`. The ids on those lines belong to the script being copied. A
  capture holding them writes its dispensings, its prices and its claim
  overrides back into somebody else's script, under somebody else's name.

  NO `fromRx`. That is what says "this screen is working on script 29257". Left
  set, pressing Dispense supplies the original script - the medicine goes out
  against the wrong patient's record and their repeats are consumed.

  NO PATIENT. Choosing a different one is the entire point. A copy that
  silently arrives with the first patient already filled in is a copy made for
  the wrong person by somebody who thought they were being helped.

And the two things that go with it:

  THE NUMBER CAN BE TAKEN. Every screen that prints an Rx number offers a way
  to put it on the clipboard, rather than asking somebody to retype eleven
  monospace characters in which a 0 and an O look alike.

  ALTERING WHAT IS ALREADY NAMED DOES NOT ASK AGAIN. Opened on a script, the
  alter dialog draws no search. Its own notes record what a search there cost
  once: whatever number was typed, the screen opened whatever had been
  captured last, and the correction was applied to the wrong prescription with
  a reason and a name attached.

Run:  python qa/a-copied-script-is-a-new-script.py [--plant]
"""
from __future__ import annotations

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "frontend", "src")

DISPENSE = os.path.join(SRC, "pages", "Dispense.tsx")
ALTER = os.path.join(SRC, "components", "AlterScript.tsx")
COPY = os.path.join(SRC, "components", "CopyNumber.tsx")

# Where an Rx or script number is printed and therefore has to be takeable.
PRINTS_A_NUMBER = [
    (os.path.join(SRC, "pages", "Dispense.tsx"), "the dispensary console"),
    (os.path.join(SRC, "pages", "Scripts.tsx"), "the scripts list"),
    (os.path.join(SRC, "pages", "DispensingHistory.tsx"), "dispensing history"),
    (os.path.join(SRC, "pages", "PrescriptionDetail.tsx"), "the script's own page"),
]


def read(path: str) -> str:
    return io.open(path, encoding="utf-8").read()


def the_copy_effect(body: str) -> str:
    """The `?like=` effect alone, so a match elsewhere in a 7,600 line page
    cannot stand in for one inside it."""
    start = body.find('params.get("like")')
    if start < 0:
        return ""
    end = body.find("}, [params]);", start)
    return body[start:end] if end > start else body[start:]


def faults() -> list[str]:
    said: list[str] = []

    dispense = read(DISPENSE)
    effect = the_copy_effect(dispense)
    if not effect:
        return ["The dispensary does not answer `?like=` at all, so there is "
                "no way to put the same lines on a script for somebody else."]

    # ---- 1. nothing is written back to the script it came from ----------
    if "item_id" in effect:
        said.append(
            "The copied lines carry `item_id`. Those ids belong to the script "
            "being copied, so this capture would write its prices, its claim "
            "overrides and its dispensings back into somebody else's script.")

    if "setFromRx(null)" not in effect:
        said.append(
            "The copy does not clear `fromRx`, which is what says the screen "
            "is working on a particular script. Left set, pressing Dispense "
            "supplies the ORIGINAL script: the medicine goes out against the "
            "wrong patient and their repeats are consumed.")

    if re.search(r"\bsetPatient\(", effect):
        said.append(
            "The copy fills the patient in. Choosing a different one is the "
            "whole point of copying a script, and a patient already filled in "
            "is the first one, not the one this is for.")

    # It has to say what it did and what is still wanted: lines appear on a
    # screen that was empty, from a script that is no longer on view.
    if "toast.ok(" not in effect:
        said.append(
            "The copy says nothing. Lines appear on a screen that was empty a "
            "moment ago, with no patient and no explanation of where they "
            "came from.")

    # ---- 2. the number can be taken ------------------------------------
    for path, where in PRINTS_A_NUMBER:
        # The use, not the import: a page can import it and draw nothing.
        # A record page hands the number to its frame instead of drawing the
        # button itself, so that the gutter belongs to the whole identity
        # block and the name does not get pushed off its own left edge.
        body = read(path)
        if "<CopyNumber" not in body and "copy={{" not in body:
            said.append(
                "%s prints an Rx number and offers no way to take it, so it "
                "is retyped by eye - eleven monospace characters in which a 0 "
                "and an O look alike." % where.capitalize())

    taker = read(COPY)
    if "return null" not in taker:
        said.append(
            "CopyNumber draws something even when there is no number. A "
            "disabled button beside \"New script\" is an affordance for "
            "something that does not exist yet, in every row of every table.")
    if "e.stopPropagation()" not in taker:
        said.append(
            "Taking a number does not stop the click, so copying from a table "
            "row also navigates away from the table.")

    # ---- 3. altering what is already named does not ask again -----------
    alter = read(ALTER)
    if "rxId" not in alter:
        said.append(
            "The alter dialog cannot be opened on a script. Reached from a "
            "dispensing or from the script's own page it asks you to find, by "
            "number, the script you are already looking at.")
    elif not re.search(r"\{!only && \(", alter):
        said.append(
            "The alter dialog still draws its search when the script is "
            "already known. Its own notes record what that cost once: the "
            "lookup silently returned the most recent script in the pharmacy, "
            "so a correction was applied to the wrong prescription with a "
            "reason and a name attached.")

    return said


def report(said: list[str]) -> int:
    if said:
        print("a copied script is not a new script:\n")
        for one in said:
            print(" -", one)
        return 1
    print("a copied script carries the lines and nothing that writes back")
    print("every screen that prints a number lets you take it")
    print("altering a script that is already named asks nothing")
    return 0


def plant() -> int:
    """Break each half in turn and insist the guard sees it."""
    ok = True

    def planted(path: str, old: str, new: str, word: str, what: str) -> bool:
        body = read(path)
        if old not in body:
            print("CANNOT PLANT %-28s (the line it moves is not there)" % what)
            return False
        io.open(path, "w", encoding="utf-8", newline="").write(
            body.replace(old, new, 1))
        try:
            caught = [s for s in faults() if word in s]
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-34s %s" % (what, "seen" if caught else "MISSED"))
        return bool(caught)

    # The ids of the script being copied, carried onto the new capture.
    ok = planted(
        DISPENSE,
        "            icd10_code: i.icd10_code || DEFAULT_DIAGNOSIS,\n          }));",
        "            icd10_code: i.icd10_code || DEFAULT_DIAGNOSIS,\n"
        "            item_id: i.id,\n          }));",
        "item_id", "the original line ids carried") and ok

    # The screen left pointed at the script it copied.
    ok = planted(
        DISPENSE, "        setFromRx(null);\n", "",
        "fromRx", "still pointed at the original") and ok

    # The search put back where the script is already known.
    ok = planted(
        ALTER, "          {!only && (", "          {true && (",
        "already known", "the picker drawn anyway") and ok

    # A screen that prints the number and will not give it to you.
    ok = planted(
        os.path.join(SRC, "pages", "Scripts.tsx"),
        '<CopyNumber value={r.script_id} what="script number" />',
        "{null}",
        "retyped by eye", "no way to take the number") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
