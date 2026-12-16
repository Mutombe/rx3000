# -*- coding: utf-8 -*-
"""The same dispensing is marked the same way on all three screens.

`verdict()` lived inside `DispensingHistory`, the one page that had the
colour coding. The worklist's own history rail and the patient's history list
the SAME dispensings and drew nothing - so a refused claim was marked on one
screen out of three, and the two that said nothing are the ones a dispenser
is on while serving somebody.

It is one exported function now, in `claimVerdict`, read by all three. A
second copy is how two of them come to disagree about what a shortfall is,
and the one that disagrees is whichever somebody happens to be reading.

WHAT THE RULE ACTUALLY IS, and why it is not just a colour:

  * reversed outranks everything - a claim taken back is not a shortfall;
  * an APPROVED claim with a levy on it is a shortfall to the person at the
    counter, whatever the funder called it;
  * a script with no claim behind it gets NO mark, which is itself the answer
    to "was there a claim on this one";
  * and on a rail row, where one script holds several lines, the WORST line
    decides - a row marked from whichever line came first would draw a script
    containing a refusal as the row you can ignore.

Run: python qa/a-history-row-is-marked-the-same-everywhere.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
SHARED = SRC / "claimVerdict.ts"
PAGE = SRC / "pages" / "DispensingHistory.tsx"
RAIL = SRC / "components" / "DispensaryWorklist.tsx"
PATIENT = SRC / "pages" / "PatientDetail.tsx"
CSS = SRC / "styles.css"


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    out: list[str] = []
    if not SHARED.exists():
        return ["`claimVerdict` has gone, so each screen decides for itself "
                "what a shortfall is"]
    shared = _read(SHARED)
    for want, why in (("export function verdict(", "the verdict itself"),
                      ("export function rowTone(", "the row's classes")):
        if want not in shared:
            out.append(f"`claimVerdict` no longer exports {why}")

    # THE RULES, read from the one place that holds them.
    if 'if (status === "reversed")' not in shared:
        out.append("reversed no longer outranks everything, so a claim taken "
                   "back can be drawn as a shortfall or a payment")
    if "liable > 0.005" not in shared:
        out.append("an approved claim with a levy on it is no longer a "
                   "shortfall, so the row and the Shortfalls tab disagree")
    if 'if (!status) return null;' not in shared:
        out.append("a dispensing with no claim behind it is given a verdict, "
                   "so a cash sale is marked and the mark stops meaning "
                   "'there was a claim'")

    # ALL THREE SCREENS READ IT.
    for path, what in ((PAGE, "the dispensing history"),
                       (RAIL, "the worklist's history rail"),
                       (PATIENT, "the patient's history")):
        body = _read(path)
        # THE IMPORT, NOT THE WORD. Every one of these files also mentions
        # `claimVerdict` in a comment pointing at it, so looking for the name
        # passed on a screen that had stopped importing it.
        if 'from "../claimVerdict"' not in body:
            out.append(f"{what} does not read the shared verdict, so the same "
                       f"dispensing is marked differently depending on which "
                       f"screen somebody is on")

    # THE RAIL TAKES THE WORST LINE, NOT THE FIRST.
    rail = _read(RAIL)
    takes_worst = ('      if (WORSE.indexOf(line.claim_status || "")\n'
                   in rail.replace("\r\n", "\n"))
    if "const WORSE = [" not in rail or not takes_worst:
        out.append("the rail no longer takes the worst line's verdict, so a "
                   "script with one refusal among four accepted lines is "
                   "drawn as the row a dispenser can ignore")

    # AND THE MARK IS A ROUNDED BAR, which is what was asked for.
    css = _read(CSS)
    if ".wl-past-row.is-rejected::before" not in css:
        out.append("the rail's rows have no mark of their own, so the class "
                   "is set and nothing is drawn")
    bar = css.split(".dh-row.is-rejected > td:first-child::before")
    if len(bar) < 2:
        out.append("the table's mark is not drawn as its own element, so it "
                   "cannot have corners")
    elif "border-radius" not in bar[1][:600]:
        out.append("the mark down the left is square again - asked for as "
                   "'the left top and bottom corners should be cornered'")
    return out


PLANTS = [
    (SHARED, "  if (!status) return null;", "  if (false) return null;",
     "a cash sale is given a verdict",
     "the mark stops meaning"),
    (SHARED, "  if (liable > 0.005) {", "  if (false) {",
     "a levy stops being a shortfall",
     "the row and the Shortfalls tab disagree"),
    (RAIL, "      if (WORSE.indexOf(line.claim_status || \"\")",
     "      if (false && WORSE.indexOf(line.claim_status || \"\")",
     "the rail takes the first line rather than the worst",
     "no longer takes the worst line's verdict"),
    (PATIENT, 'import { rowTone } from "../claimVerdict";', "",
     "the patient's history stops reading the shared verdict",
     "does not read the shared verdict"),
    (CSS, "  border-radius: 3px; background: var(--ink-faint);",
     "  background: var(--ink-faint);",
     "the mark goes square again",
     "square again"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle, hurt = needle.replace("\n", "\r\n"), hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: one verdict, read by the dispensing history, the "
              "worklist rail and the patient's history, drawn as a rounded "
              "bar down the left of the row.")
    raise SystemExit(1 if problems else 0)
