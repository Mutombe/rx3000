"""A table that can be ticked draws the bar those ticks act through.

    python qa/a-tick-has-somewhere-to-act.py

THE FAULT THIS EXISTS FOR

`useRowPicker` hands a page three things: the header tick, the per-row tick,
and the bar that appears when anything is ticked. The bar is where the actions
live, including the export, which is the whole reason the hook exists.

Two pages took the first two and never rendered the third. Dispensing history
and will call both drew twenty-five tickable rows, and ticking them did
nothing at all — no bar, no count, no export, no error. The operator does the
work of choosing eleven rows and the screen answers with silence, which reads
as the page being broken rather than as a feature being absent, so nobody
reports it as a missing bar. It was reported as "the multi-select button does
not open anything".

WHY A SOURCE CHECK AND NOT A BROWSER ONE

Because the ticks and the bar are three separate expressions in a file that is
usually several hundred lines long, and the failure is a missing line rather
than a wrong one. Nothing about the page looks incomplete: the ticks are
there, the picker is configured with a full set of export columns, and the one
line that would have made it work is simply absent. A browser guard would have
to visit all thirty-nine of these tables and find rows in each — several are
empty in demonstration data, which is exactly how this went unnoticed.

This reads every `useRowPicker` in the product and insists that a page using
the ticks also uses the bar. It is an either/or, not a requirement: a page may
use the hook for `rows`/`ids` alone, without drawing a tick anywhere, and that
is a different and legitimate shape.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"

failures: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {said}")
    if not ok:
        failures.append(said)


if not SRC.exists():
    print(f"cannot run: the front end is not at {SRC}")
    sys.exit(2)

#: `const pick = useRowPicker(` — the name matters, because a file may hold
#: more than one picker and each one owns its own ticks and its own bar.
BOUND = re.compile(r"\bconst\s+(\w+)\s*=\s*useRowPicker\b")

looked_at = 0
pickers = 0
for file in sorted(SRC.rglob("*.tsx")):
    source = file.read_text(encoding="utf-8")
    if "useRowPicker" not in source:
        continue
    # The hook's own definition names all three parts in its documentation and
    # its interface, which is not a page using them.
    if file.name == "useRowPicker.tsx":
        continue
    looked_at += 1
    for name in BOUND.findall(source):
        pickers += 1
        ticks = bool(re.search(rf"\b{name}\.(head|cell)\b", source))
        bar = bool(re.search(rf"\b{name}\.bar\b", source))
        if not ticks:
            # Legitimate: the page wants the ticked rows and draws its own
            # controls, or none. Nothing is offered, so nothing is missing.
            continue
        check(bar,
              f"{file.name}: `{name}` draws ticks, so it must draw `{name}.bar`"
              + ("" if bar else ", and ticking does nothing on this page"))

print(f"\n  {pickers} picker(s) across {looked_at} file(s)")

print()
if failures:
    print(f"{len(failures)} check(s) failed. A tick the operator can set and "
          f"the software cannot act on is worse than no tick: it asks for work "
          f"and answers with silence.")
    sys.exit(1)
print("Every table that can be ticked has a bar for the ticks to act through.")
