# -*- coding: utf-8 -*-
"""Every cell on the script-totals strip is placed in a column by name.

WHAT WENT WRONG, TWICE, AND WHY IT LOOKED LIKE ARITHMETIC

Reported from a counter:

    This script sells at 471.37 below cost.
    Gross
    Fee
    $30.51
    Cost
    $562.90
    Margin
    -$471.37

Read as a money bug - a gross that had gone missing - and it is not one. The
figures are right and the margin proves it: 562.90 - 471.37 is a gross of
91.53, which was on the screen all along. What had gone was the ROW. Four
figures that belong side by side under a table had become a list down the page,
and a list of labels and amounts with one of them seemingly unpaired reads
exactly like a total that has lost its value.

THE CAUSE

In the dispensary console this strip is not a flex row of boxes. It is a GRID
whose ten columns are the table's own, so that Cost sits under the Margin
column and Margin under Action, and the eye can run down a column from the rows
above into the total. Each cell is placed by name:

    .st-foot-warn    1 / -1      a row of its own, above the figures
    .st-foot-gross   1 / 8
    .st-foot-fee     8           the Amount column it is part of
    .st-foot-cost    9
    .st-foot-margin  10

A Fee cell was added to the component carrying only the base `st-foot-cell`
class. A cell with no name has no column, and a grid does not put such a cell
at the end - it AUTO-PLACES it, and with 1-8, 9 and 10 already claimed there
was nowhere on the row for it, so it opened a second row and took the rest of
the strip with it.

It was not caught sooner because every check on this strip was about the money:
the fee is returned, the fee is totalled, the fee is rendered. All true. The
one about the fee's class had been DELETED on purpose, with a comment - the
class "had no rule anywhere", so watching for it looked like watching for
decoration. It was not decoration. It was the column.

WHAT THIS GUARD HOLDS

The cells are read out of the component, not listed here, so a cell added
tomorrow is checked tomorrow:

  1. no cell is rendered with the base class alone - a cell has a name
  2. every name the component renders is placed by this stylesheet
  3. Gross does not overlap the fee's column, and takes it back on a cash
     script, where there is no fee cell to put in it

READ OFF THE SOURCE, NOT OFF A RENDERED PAGE. It proves the placement is
declared for every cell that exists. It cannot prove the strip fits a narrow
window - only that nothing in it is unplaced, which is what broke.

    python -E qa/a-cell-on-the-totals-strip-has-a-column-of-its-own.py
    python -E qa/a-cell-on-the-totals-strip-has-a-column-of-its-own.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
STRIP = ROOT / "frontend" / "src" / "components" / "ScriptTotals.tsx"
SHEET = ROOT / "frontend" / "src" / "styles.css"

# The base class carries the look of a cell. It is shared by all of them and
# so can never be the thing that places one.
BASE = "cell"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("Every cell on the totals strip has a column of its own")
    front = STRIP.read_text(encoding="utf-8", errors="replace")
    sheet = SHEET.read_text(encoding="utf-8", errors="replace")

    # ---- 1. a cell has a name -------------------------------------------
    #
    # Each `className` that starts with the base class, with whatever follows
    # it - a second class, a template literal, a conditional modifier. What
    # follows must include a name of its own.
    nameless = 0
    seen = 0
    for tail in re.findall(r"className=\{?[\"`]st-foot-cell([^\"`]*)", front):
        seen += 1
        if "st-foot-" not in tail:
            nameless += 1
    report(seen >= 4,
           f"the component's cells can be read ({seen} found)")
    report(nameless == 0,
           "no cell is rendered with the base class alone, which is a cell "
           f"the grid has nowhere to put ({nameless} such)")

    # ---- 2. every name is placed ----------------------------------------
    names = sorted(set(re.findall(r"st-foot-([a-z]+)", front)) - {BASE})
    report(len(names) >= 4,
           f"and the names it uses are {', '.join(names)}")
    for name in names:
        # Anchored on the cell being the LAST thing before the brace, so a
        # mention of the same class inside another rule's selector - as
        # `:not(:has(> .st-foot-fee))` is inside Gross's - cannot stand in
        # for the rule that places it.
        placed = re.search(r"> \.st-foot-" + name + r"\s*\{[^}]*grid-column",
                           sheet)
        report(placed is not None,
               f"`st-foot-{name}` is placed in a column by the stylesheet")

    # ---- 3. Gross does not sit on top of the fee ------------------------
    #
    # Gross spanned 1/9 when it had the Amount column to itself. It gives that
    # column up to the fee, and takes it back where there is no fee cell -
    # which is every cash script, and most scripts - rather than leaving a
    # hole in the strip where a figure used to be.
    report(re.search(r"> \.st-foot-gross \{ grid-column: 1 / 8; \}", sheet)
           is not None,
           "Gross stops where the fee's column starts")
    report(re.search(r":not\(:has\(> \.st-foot-fee\)\)\s*\n?\s*"
                     r"> \.st-foot-gross \{ grid-column: 1 / 9; \}", sheet)
           is not None,
           "and takes that column back on a script with no fee on it")


PLANTS = [
    (SHEET,
     ".disp-dense .disp-grid .st-foot > .st-foot-fee { grid-column: 8; }",
     ".disp-dense .disp-grid .st-foot > .st-foot-fee { font-weight: 600; }",
     "the fee keeps its class but loses its column, and auto-places onto a "
     "second row"),
    (STRIP,
     '<span className="st-foot-cell st-foot-fee">',
     '<span className="st-foot-cell">',
     "the fee's name is dropped again as decoration, which is how this "
     "happened"),
    (SHEET,
     "> .st-foot-gross { grid-column: 1 / 8; }",
     "> .st-foot-gross { grid-column: 1 / 9; }",
     "Gross spans the fee's column too, so two cells want column 8"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT  {says}: the source has moved, cannot plant")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
