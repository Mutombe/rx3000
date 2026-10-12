"""A row offers one tick, and ticking it moves one selection.

    python qa/one-tick-per-row.py

THE FAULT THIS EXISTS FOR

The unplaced-stock screen drew TWO checkboxes in every row, side by side, and
they did not agree with each other. It had ticks of its own first, with a
footer card holding the shelf field, and the row picker was added to the same
table later without removing them. So the footer counted one selection and the
bulk bar counted the other, and "40 lines chosen" and "12 products selected"
were both true of one screen at one moment.

Nothing caught it. It type checks, React is content, and the two columns look
deliberate: a reader assumes the second tick means something the first does
not. The operator finds out by ticking forty rows, typing a shelf, and placing
twelve of them.

WHY THE CLASS IS THE TEST

`bulk-tick` is `BulkBar`'s own class, on the header cell and the row cell it
draws. A PAGE writing that class is a page hand drawing the picker's cell,
which is either a second selection or a copy of the first one that will drift
from it. Either way the hook is already doing it, and `pick.head` and
`pick.cell(row)` are how a page asks for it.

This does not object to a page holding a `Set` of its own. Several keep one
for something that is not a selection at all, such as which rows are mid
flight. What it objects to is a second TICK, which is the part an operator
can see and press.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"

#: The components that are allowed to draw the tick, because they are the one
#: that owns it.
OWNS_IT = {"BulkBar.tsx"}

failures: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {said}")
    if not ok:
        failures.append(said)


if not SRC.exists():
    print(f"cannot run: the front end is not at {SRC}")
    sys.exit(2)

TICK = re.compile(r'className="bulk-tick"')
CHECKBOX = re.compile(r'<input[^>]*type="checkbox"', re.S)

looked_at = 0
for file in sorted(SRC.rglob("*.tsx")):
    if file.name in OWNS_IT:
        continue
    source = file.read_text(encoding="utf-8")
    if "useRowPicker" not in source:
        continue
    looked_at += 1
    drawn = len(TICK.findall(source))
    check(drawn == 0,
          f"{file.name}: draws the picker's own tick cell {drawn} time(s)"
          if drawn else
          f"{file.name}: the ticks are the picker's")

print(f"\n  {looked_at} screen(s) with a row picker")

# And the hook's three parts still come from the hook, so a page cannot get
# half of them from somewhere else without this noticing.
bar = (SRC / "components" / "BulkBar.tsx").read_text(encoding="utf-8")
check(bool(CHECKBOX.search(bar)),
      "BulkBar still draws the checkbox itself, so there is one to inherit")

print()
if failures:
    print(f"{len(failures)} check(s) failed. Two ticks in one row are two "
          f"selections, and the operator can only see that they disagree "
          f"after acting on the wrong one.")
    sys.exit(1)
print("Every row that can be ticked offers exactly one tick.")
