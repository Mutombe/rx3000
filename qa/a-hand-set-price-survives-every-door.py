"""Every way back onto the console carries the prices somebody set by hand.

WHAT WENT WRONG

A script reaches the dispensing console through several doors - a reversed
claim, a draft reopened, a queued line off the worklist, a repeat, another
patient's script copied with `?like=`, a block pasted into the table. Each
door built its OWN mapping from the script's items to the lines on screen,
and only two of them carried the price.

So the same script came back at the shelf price or at the price that was
actually charged depending on which door it came through, and the dispenser
found out from the total. Reported from the counter:

    "i dont want our overidden prices to be lost whole this happens, there
     are 4 cases where the user gets to this scenario ... either the user has
     reversed a claim or clicked 'use lines on another script' or copy and
     paste or drafts, all of them inclusing the ones i dont know should not
     lose their overidden prices"

"the ones i dont know" is the whole reason this file exists. Fixing three
doors fixes three doors; the fourth is written next month by somebody reading
one of the other three as a template, and it will copy the mapping and not
the price.

WHAT THIS CHECKS

That every place in Dispense.tsx which builds console lines out of a script's
items also asks `handSetPrices` for that script's hand-set prices. The
line-building shape is distinctive - it filters the items on `not_dispensed`
and `product` - and it is the thing a new door copies.

WHAT IT DELIBERATELY DOES NOT CHECK

That the price is then charged. The figure is read-only on the way out of the
API and becomes real only behind a fresh authorisation, so what follows
`handSetPrices` is a step-up the server adjudicates. That path is exercised
by the paste flow in production. This guard covers the failure that actually
happened: a door that never collected them at all.

Run: python qa/a-hand-set-price-survives-every-door.py [--plant]
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONSOLE = os.path.join(HERE, "..", "frontend", "src", "pages", "Dispense.tsx")

#: What building console lines out of a script's items looks like. A door
#: that copies another door copies this with it.
BUILDS_LINES = re.compile(
    r"\.filter\(\(i: any\) => !i\.not_dispensed && i\.product")

#: The one extractor. Named here so a door that inlines its own copy of the
#: filter instead of calling it is still reported.
COLLECTS = "handSetPrices("

#: The extractor's own definition contains the line-building shape, which is
#: not a door. Found by name rather than by line number.
DEFINITION = "function handSetPrices("


def doors(source: str) -> list[tuple[int, str]]:
    """Each line-building site, as (line number, the text that follows it).

    The text runs to the next site or to the end, which is as much of the
    enclosing function as this needs to see: a door collects the prices for
    the script it has just read, before the next door starts.
    """
    at = [m.start() for m in BUILDS_LINES.finditer(source)]
    spans = []
    for i, start in enumerate(at):
        end = at[i + 1] if i + 1 < len(at) else len(source)
        spans.append((source.count("\n", 0, start) + 1, source[start:end]))
    return spans


def run(source: str) -> list[str]:
    complaints: list[str] = []

    if DEFINITION not in source:
        complaints.append(
            "`handSetPrices` is gone from Dispense.tsx. It is the one place "
            "that knows a hand-set price has to travel with the lines, and "
            "without it every door is free to forget again")
        return complaints

    where = source.index(DEFINITION)
    own = source.count("\n", 0, where) + 1

    found = doors(source)
    if len(found) < 2:
        complaints.append(
            f"only {len(found)} place(s) build console lines from a script's "
            f"items. That is fewer than the doors this guard was written for, "
            f"so either the shape changed and this no longer sees them - "
            f"which is worse than a failure - or they were removed")

    for line, body in found:
        # The extractor's own filter is not a door.
        if own <= line <= own + 12:
            continue
        if COLLECTS not in body:
            complaints.append(
                f"Dispense.tsx:{line} builds console lines out of a script's "
                f"items and never calls {COLLECTS[:-1]}. A price somebody set "
                f"by hand is lost coming through that door, and the script "
                f"comes back at the shelf price - which the dispenser finds "
                f"out from the total")

    return complaints


def main() -> int:
    plant = "--plant" in sys.argv
    with open(CONSOLE, encoding="utf-8") as fh:
        source = fh.read()

    if plant:
        # THE FAULT PUT BACK: one door stops collecting them. This is exactly
        # what `openQueued` did, and `openQueued` is the door a reversed
        # claim, a draft, a repeat and the worklist all come through.
        cut = source.rindex(COLLECTS)
        source = source[:cut] + "null; //" + source[cut + len(COLLECTS):]

    complaints = run(source)

    if plant:
        if complaints:
            print("ok  planted fault caught: a door that builds lines from a "
                  "script and leaves the hand-set prices behind")
            return 0
        print("FAIL  a door that drops the hand-set prices went unreported")
        return 1

    if not complaints:
        print(f"ok  all {len(doors(source)) - 1} door(s) onto the console "
              f"carry the prices somebody set by hand")
        return 0

    print(f"\nFAIL  {len(complaints)} door(s) lose a hand-set price\n")
    for line in complaints:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
