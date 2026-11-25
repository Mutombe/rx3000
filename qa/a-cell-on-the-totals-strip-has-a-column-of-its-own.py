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

    .st-foot-gross   1 / 4
    .st-foot-warn    4 / 8       beside Gross, not above it
    .st-foot-cost    8 / 10     two columns wide, so a four-figure cost fits
    .st-foot-margin  10

The Fee cell this was first written about is gone entirely — it was printing
a professional fee that no sale charges, and Gross is now what the sale will
charge. The warning moved off its own row and onto this one for the same
reason the cell had to be placed at all: a sticky strip under a table a
dispenser works in all day is worth keeping one row high.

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
    # Three since the Fee cell went: Gross, Cost, Margin. The warning is not
    # an `st-foot-cell` - it is prose, not a figure - and is checked below.
    report(seen >= 3,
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
        placed = re.search(r"> \.st-foot-" + name + r"\s*\{([^}]*)\}", sheet)
        rules = placed.group(1) if placed else ""
        report("grid-column" in rules,
               f"`st-foot-{name}` is placed in a column by the stylesheet")
        # AND IN A ROW, which is the same rule and hides better. A column
        # alone does not pin a cell to a row - the grid still auto-places it,
        # and the cursor only moves forward - so a cell whose column sits to
        # the LEFT of one already placed cannot fit and opens a second row.
        # Measured: the warning takes 4-8, Gross wants 1-4, and Gross landed
        # on row two. Columns all correct, strip 59px instead of 41px.
        report("grid-row" in rules,
               f"and `st-foot-{name}` names its row, so the order it is "
               f"written in cannot move it")

    # ---- 3. the warning is beside Gross, not above it ------------------
    #
    # It had `grid-column: 1 / -1`, a row of its own. That is a whole extra
    # row of a sticky strip under a table somebody works in all day, and it
    # appears exactly when something is wrong - so the table shrank at the
    # worst moment. Asked for: "that message should be to the right of
    # 'Gross', not on top, we are trying as much as possible to reduce the
    # height of that row".
    warn_rule = re.search(r"> \.st-foot-warn \{([^}]*)\}", sheet)
    warn_at = warn_rule.group(1) if warn_rule else ""
    report("grid-column: 4 / 8" in warn_at,
           "the warning sits in the middle columns, beside Gross")
    report("1 / -1" not in warn_at,
           "and no longer takes a row of its own, which cost the table a row "
           "whenever anything was wrong")
    report(re.search(r"> \.st-foot-gross \{ grid-row: 1; grid-column: 1 / 4; \}", sheet)
           is not None,
           "Gross stops where the warning starts")
    report(re.search(r":not\(:has\(> \.st-foot-warn\)\)\s*\n?\s*"
                     r"> \.st-foot-gross \{ grid-row: 1; grid-column: 1 / 9; \}", sheet)
           is not None,
           "and spreads into that space on a script with nothing wrong, "
           "rather than leaving a gap where a message is not")

    # ---- 4. and there is no fee cell to place --------------------------
    report("st-foot-fee" not in front,
           "no Fee cell: a professional fee is the funder's figure and no "
           "sale charges one, so there is nothing for it to show")


PLANTS = [
    (SHEET,
     "  grid-row: 1; grid-column: 4 / 8; border-left: 0;",
     "  grid-column: 1 / -1; border-left: 0;",
     "the warning takes a row of its own again, and the strip is two rows "
     "high exactly when something is wrong"),
    (SHEET,
     "> .st-foot-margin { grid-row: 1; grid-column: 10; }",
     "> .st-foot-margin { grid-column: 10; }",
     "Margin stops naming its row, so the markup's order can move it to a "
     "second one even though its column is right"),
    (SHEET,
     "> .st-foot-margin { grid-row: 1; grid-column: 10; }",
     "> .st-foot-margin { font-weight: 600; }",
     "Margin loses its column and auto-places onto a second row"),
    (SHEET,
     "> .st-foot-gross { grid-row: 1; grid-column: 1 / 4; }",
     "> .st-foot-gross { grid-row: 1; grid-column: 1 / 9; }",
     "Gross spans the warning's columns too, so two cells want column 4"),
    (STRIP,
     "<span className={`st-foot-cell st-foot-cost`}>\n          <span>Cost</span>",
     "<span className={`st-foot-cell st-foot-fee`}>\n          <span>Fee</span>",
     "a cell goes back to printing a fee that no sale charges"),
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
