# -*- coding: utf-8 -*-
"""A dispensing with a claim on it never goes out as a cash counter sale.

THE FAULT THIS EXISTS FOR

The dispensary decides for itself whether it is dispensing a script or selling
over the counter, which is right: a dispenser should not have to choose a lane
before they have looked anything up. It decided by reading the SCHEDULES of
what was in the basket, and nothing else.

A pharmacy's medicine list is imported from whatever it kept before, and the
schedule is the field most often left at zero. MIRENA came across at schedule
0 with no NAPPI code. So a dispensing of it to a First Mutual Health member -
prescriber named, membership number typed, fingerprint demanded, the Pay &
dispense dialog reading "First Mutual Health pays $305.25" and "PATIENT PAYS
$69.75" - was a counter sale as far as this screen was concerned.

Which meant the Dispense button called `sellOverTheCounter`: a cash sale on
/api/dispensing/otc, no script record, no prescriber, NO CLAIM. The patient
would have been asked for the whole $375.00 at the till and the scheme would
never have heard of it. Nothing on the screen would have said so.

So a prescriber on the screen, or a claim actually being raised, makes it a
script whatever the catalogue thinks of the medicine. The schedules still
decide on their own for the ordinary counter sale, where neither is true.

    python qa/a-claim-is-never-sold-over-the-counter.py
    python qa/a-claim-is-never-sold-over-the-counter.py --plant
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCREEN = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"


def between(src: str, start: str, end: str) -> str:
    at = src.find(start)
    if at == -1:
        return ""
    stop = src.find(end, at + len(start))
    return src[at:stop if stop != -1 else len(src)]


def faults(src: str) -> list[str]:
    bad: list[str] = []

    # ---- what makes this a script ----------------------------------------
    said = re.search(r"const asAScript = (.+);", src)
    if not said:
        bad.append("`asAScript` is gone, so the screen is deciding what it is "
                   "dispensing from the catalogue alone again. Read the "
                   "comment on it before putting this back")
        return bad
    rule = said.group(1)
    if "claiming" not in rule:
        bad.append("a claim being raised no longer makes this a script. The "
                   "counter path cannot claim at all, so a dispensing that "
                   "reaches it with a scheme on the screen is billed to "
                   "nobody and collected from the patient in full")
    if "doctorId" not in rule:
        bad.append("a prescriber named on the screen no longer makes this a "
                   "script, so a medicine whose schedule nobody filled in is "
                   "dispensed as if somebody had bought it off the shelf")
    if "needsScript" not in rule:
        bad.append("the schedules have stopped counting, which is the one "
                   "thing that was always right: a schedule 4 is a script "
                   "whether or not anybody filled the rest of the screen in")

    # ---- and the three places that have to ask the same question ---------
    dispense = between(src, "function createAndDispense()", "\n  function ")
    if not dispense:
        bad.append("createAndDispense has moved; this guard is proving nothing")
    else:
        branch = re.search(r"if \(!(\w+)\) \{\s*\n\s*sellOverTheCounter\(\);",
                           dispense)
        if not branch:
            bad.append("the counter-sale branch in createAndDispense has "
                       "changed shape. It is the branch that drops a claim "
                       "silently, so read it before changing this")
        elif branch.group(1) != "asAScript":
            bad.append(f"the dispense button sends a basket to the counter "
                       f"path on `{branch.group(1)}` rather than `asAScript`. "
                       "That is the fault this guard exists for: the claim is "
                       "dropped and the patient pays the gross")

    default = between(src, "function printDefault(", "\n  function ")
    if 'if (kind === "label") return asAScript;' not in default:
        bad.append("the dispensing label no longer follows `asAScript`, so a "
                   "script whose medicine is unscheduled prints no label")

    label_tile = between(src, 'const absent = d.kind === "label"', "const where")
    if "asAScript" not in label_tile:
        bad.append("the Labels tile is greyed out on something other than "
                   "`asAScript`, so it disagrees with what is about to happen")

    gate = between(src, "if (asAScript) {", "if (needsCompliance")
    if "Choose the prescriber." not in gate:
        bad.append("the button no longer asks for a prescriber on a script. "
                   "With a claim on the screen and nobody named, it goes grey "
                   "or it fails with a toast, neither of which says what is "
                   "missing")

    # ---- and the counter path is still what it was -----------------------
    counter = between(src, "async function sellOverTheCounter()", "\n  function ")
    if 'payment_method: "cash"' not in counter:
        bad.append("sellOverTheCounter no longer posts cash. If it has learnt "
                   "to claim, this whole guard needs rewriting rather than "
                   "relaxing")
    if "medical_aid" in counter.replace('"medical_aid"', "", 1) and \
            "aidScheme" in counter:
        bad.append("the counter path has grown a scheme. It writes no script, "
                   "so a claim raised from there has nothing to claim for")

    return bad


def report() -> int:
    bad = faults(SCREEN.read_text(encoding="utf-8"))
    if not bad:
        print("\nA claim is never sold over the counter\n")
        print("  a prescriber or a claim makes it a script, whatever the "
              "catalogue says")
        print("  the dispense button, the label default and the Labels tile "
              "all ask the same question")
        print("  a claim with no prescriber is named as the thing that is "
              "missing\n")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) between a claim and the counter\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Put the decision back on the schedules alone, which is the fault."""
    src = SCREEN.read_text(encoding="utf-8")
    broken = src.replace(
        "const asAScript = needsScript || claiming || (!!patient && doctorId !== \"\");",
        "const asAScript = needsScript;", 1)
    if broken == src:
        print("FAIL  could not plant: the `asAScript` line has moved")
        return 1
    bad = faults(broken)
    if not any("claim being raised" in line for line in bad):
        print("FAIL  the decision was put back on the schedules alone and "
              "this said nothing")
        return 1
    print("ok  planted fault caught: a claim would reach the counter path")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
