# -*- coding: utf-8 -*-
"""A label names the medicine once, strength included.

A bottle went home from Chinamano reading

    PROCEDYL LINCTUS 100ML 100ML

because the label pasted the strength column after the name regardless, and
most of this catalogue's names already carry it. Measured at CareXpress:
7,110 products repeat their strength that way and 2,093 repeat their form.

`formulation.fullName` has appended a column only where the name does not
already say it since the day it was written - matched on the squashed text,
so "250 MG" and "250MG" are one strength written two ways. The LABEL paths
were the ones not asking it: all four built `${product_name} ${strength}` by
hand, including the preview a dispenser proof-reads before the roll runs.

Run: python qa/a-label-says-the-strength-once.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
WHERE = {
    "the PDF sticker": SRC / "labelPdf.ts",
    "the HTML print": SRC / "print.ts",
    "the ESC/POS roll": SRC / "deviceAgent.ts",
    "the preview a dispenser proof-reads": SRC / "components/ScriptLabels.tsx",
}
RULE = SRC / "formulation.ts"


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    out: list[str] = []
    rule = _read(RULE)
    if "export function onTheLabel(" not in rule:
        out.append("`onTheLabel` has gone, so each label path names the "
                   "medicine its own way again")
        return out
    # THE RULE ITSELF. A helper that pastes the two together unconditionally
    # would satisfy every check below and print the fault anyway.
    body = rule.split("export function onTheLabel(")[1].split("\n}")[0]
    if "fullName(" not in body:
        out.append("`onTheLabel` no longer goes through `fullName`, so it "
                   "can paste a strength the name already carries")
    if "!flat.includes(squash(t))" not in rule:
        out.append("`fullName` no longer checks whether the name already "
                   "says it, so every label repeats the strength again")
    if "squash" not in rule:
        out.append("the comparison is no longer done on squashed text, so "
                   "'250 MG' and '250MG' read as two different strengths and "
                   "the label prints both")

    for what, path in WHERE.items():
        body = _read(path)
        if "onTheLabel(" not in body:
            out.append(f"{what} builds the medicine's name itself, so it can "
                       f"print the strength twice while the others do not")
        if '${l.product_name} ${l.strength' in body \
                or '${l.product_name ?? ""} ${l.strength' in body:
            out.append(f"{what} still pastes the strength after the name by "
                       f"hand - that is the line that printed "
                       f"'PROCEDYL LINCTUS 100ML 100ML'")
    return out


PLANTS = [
    (RULE, "  return fullName({ name: l.product_name ?? \"\", strength: l.strength ?? \"\" });",
     "  return `${l.product_name ?? \"\"} ${l.strength ?? \"\"}`.trim();",
     "the one rule goes back to pasting them together",
     "no longer goes through `fullName`"),
    (RULE, "    if (t && !flat.includes(squash(t))) bits.push(t);",
     "    if (t) bits.push(t);",
     "fullName stops checking what the name already says",
     "no longer checks whether the name already says it"),
    (WHERE["the PDF sticker"], "  put(onTheLabel(l), \"bold\", 7.4, 0.9,",
     "  put(`${l.product_name ?? \"\"} ${l.strength ?? \"\"}`.trim(), \"bold\", 7.4, 0.9,",
     "the PDF sticker names the medicine its own way again",
     "the PDF sticker"),
    (WHERE["the preview a dispenser proof-reads"],
     "    case \"name\": return onTheLabel(l);",
     "    case \"name\": return `${l.product_name} ${l.strength ?? \"\"}`.trim();",
     "the preview disagrees with the roll",
     "the preview a dispenser proof-reads"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        if find not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(find, hurt_with, 1))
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
        print("PASS: all four label paths name the medicine through one "
              "rule, and that rule says the strength once.")
    raise SystemExit(1 if problems else 0)
