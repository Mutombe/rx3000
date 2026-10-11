# -*- coding: utf-8 -*-
"""No component calls a hook after it may already have returned.

    python qa/a-hook-is-never-below-a-refusal.py
    python qa/a-hook-is-never-below-a-refusal.py --plant

THE FAULT THIS EXISTS FOR, WHICH TURNED A POLITE REFUSAL INTO A BLANK SCREEN

`Pharmacies.tsx` is written to be refused. A pharmacy's own administrator may
not look across tenants, the server answers 403, and the page has a whole
branch that says so in its own words rather than rendering an empty table that
looks broken.

It never ran. `useRowPicker` sat twenty lines BELOW that branch's `return`, so
the render that took the branch called one hook fewer than the render before
it. React counts them and throws error #300, and what the administrator got
was a white screen with a 403 in the console underneath — which reads as the
software falling over, and was reported as exactly that.

Two more pages had the same shape: the payables ageing screen, whose "that
could not be loaded" sentence crashed instead of appearing, and a patient
record, whose "this record could not be read" did the same. All three faults
are only reachable on the failure path, which is the path nobody opens on
purpose, so all three had been there for as long as the pages had.

WHY A GUARD AND NOT A LINTER. `react-hooks/rules-of-hooks` is exactly this
check and would have caught all three. There is no eslint in this project at
all — no config, no dependency, no script — so adding one to catch this would
mean adding a toolchain, a ruleset and an argument about every other rule in
it. This is the one rule whose breach is a blank screen, so it is the one
written down.

WHAT IT LOOKS FOR. Inside a top level function, the first point where control
may leave early — `if (...) return`, or an `if (...) {` block containing a
return — and then any hook called at the component's own indentation after it.
A hook inside a nested function or a callback is not the component's and is
skipped, which is why the function boundary is tracked rather than the file.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"

#: A hook at the component's own top level. Two spaces, which is this
#: codebase's indentation for a function body throughout.
HOOK = re.compile(r"^  (?:const|let)\s+[^=]*=\s*(use[A-Z]\w*)\s*\(")
BARE = re.compile(r"^  (use[A-Z]\w*)\s*\(")
IF_OPEN = re.compile(r"^  if\s*\(")
IF_RETURNS = re.compile(r"^  if\s*\(.*\)\s*$|^  if\s*\(.*\)\s*return\b")
BLOCK_CLOSE = re.compile(r"^  \}")
RETURN_IN = re.compile(r"^    return\b")


def faults() -> list[str]:
    bad: list[str] = []
    for path in sorted(SRC.rglob("*.tsx")):
        lines = path.read_text(encoding="utf-8").splitlines()
        early: int | None = None
        early_said = ""
        in_if = False
        if_at = 0
        has_return = False
        for n, line in enumerate(lines, 1):
            # A new top level function is a new component. Without this, one
            # helper's early return is carried into every component after it in
            # the file and the scan reports five hundred of them.
            if line and (not line[0].isspace() or line.startswith("}")):
                early, in_if, has_return = None, False, False
                continue

            if early is None:
                if IF_RETURNS.match(line) and "return" in line:
                    early, early_said = n, line.strip()
                    continue
                if IF_OPEN.match(line):
                    in_if, has_return, if_at = True, False, n
                    continue
                if in_if:
                    if RETURN_IN.match(line):
                        has_return = True
                    if BLOCK_CLOSE.match(line):
                        if has_return:
                            early, early_said = if_at, lines[if_at - 1].strip()
                        in_if = False
                    continue
                # An `if (...)` whose return is on the next line, unbraced.
                if n > 1 and IF_OPEN.match(lines[n - 2]) and line.strip().startswith("return"):
                    early, early_said = n - 1, lines[n - 2].strip()
                continue

            m = HOOK.match(line) or BARE.match(line)
            if m:
                bad.append(
                    f"frontend/src/{path.relative_to(SRC).as_posix()}:{n}\n"
                    f"      {m.group(1)} is called after line {early} can "
                    f"return:\n"
                    f"        {early_said[:72]}\n"
                    f"      React counts the hooks a render calls and refuses a "
                    f"render that calls fewer. The moment that branch is taken "
                    f"the screen throws error #300 and goes blank, which is "
                    f"usually the one path written to explain a failure "
                    f"gently. Move the hook above the return.")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"\nFAIL  {len(bad)} hook(s) below a point the component can "
              f"return from\n")
        for line in bad:
            print("  " + line)
        return 1
    print("ok    no component calls a hook after it may already have returned")
    return 0


def plant() -> int:
    """Put one back, in the page it was found in, and check it is seen."""
    path = SRC / "pages" / "Pharmacies.tsx"
    real = path.read_text(encoding="utf-8")
    marker = "  if (forbidden) {"
    if marker not in real:
        print("FAIL  could not plant: Pharmacies.tsx is not where this expects it")
        return 1
    # The real fault: the picker moved back below the refusal.
    spoiled = real.replace(
        "  const pick = useRowPicker(rows ?? [], (p) => p.id, { noun: \"pharmacy\" });\n",
        "", 1).replace(
        "  return (\n    <>\n",
        "  const pick = useRowPicker(rows ?? [], (p) => p.id, { noun: \"pharmacy\" });\n"
        "  return (\n    <>\n", 1)
    if spoiled == real:
        print("FAIL  could not plant: the picker is not where this expects it")
        return 1
    before = {b.splitlines()[0] for b in faults()}
    path.write_text(spoiled, encoding="utf-8")
    try:
        caught = [b for b in faults() if b.splitlines()[0] not in before]
    finally:
        path.write_text(real, encoding="utf-8")
    if not caught:
        print("FAIL  a hook was put back below the refusal on Pharmacies.tsx "
              "and this said nothing")
        return 1
    print("ok    planted fault caught: " + caught[0].splitlines()[0])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
