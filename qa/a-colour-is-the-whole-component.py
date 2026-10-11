# -*- coding: utf-8 -*-
"""A component that has a colour wears it, rather than wearing a stripe.

    python qa/a-colour-is-the-whole-component.py
    python qa/a-colour-is-the-whole-component.py --plant

WHAT THIS FORBIDS

A coloured bar down the left edge of an otherwise neutral box: the demo
notice on the sign-in card with an amber bar, the reconciliation tiles with
a green, amber or red bar, a picked patient with a navy bar, the medical aid
panel inside a modal with an amber bar. Twenty-seven component families had
one, and the stripe was often the ONLY thing the colour did -- the box behind
it stayed white.

WHY IT IS WRONG, which is a judgement and therefore written down rather than
assumed. A stripe is an accessory. It says "something about this is amber"
without the thing itself being amber, so a screen of eight such boxes reads
as eight white boxes with decoration rather than as a green one, two amber
ones and five plain. Every colour in this product already comes in three
weights -- `--warn`, `--warn-line` and `--warn-soft` -- for exactly this: the
rule round the whole box and the wash inside it. Using the strong weight on
one edge and leaving the other two unused is the accessory instead of the
clothing.

WHAT IS STILL ALLOWED, because it is not the same thing

  - A hairline between cells in a table or a row of figures. That is
    structure: it separates two things rather than describing one, and it is
    1px in a rule colour on every edge it is used on.
  - `border-left: 0` and `border-left: none`, which remove an edge.
  - A transparent left edge reserving width.

So: a left edge may be a hairline in a rule colour, or nothing at all.
Anything thicker, or in a colour that MEANS something, is the stripe coming
back, and the component should take the colour instead.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHEET = ROOT / "frontend" / "src" / "styles.css"

#: A colour that separates rather than describes. `--rule` and the `--line`
#: family are the product's hairlines; a bare rgba is one written out.
STRUCTURAL = re.compile(
    r"var\(--(line|line-soft|line-strong|rule)[^)]*\)|rgba\(|#[0-9a-fA-F]{3,8}$")

LEFT = re.compile(r"\bborder-left(-color|-width|-style)?\s*:\s*([^;}]+)")


def allowed(prop: str, value: str) -> bool:
    v = " ".join(value.split()).strip().lower()
    # `!important` says how hard the rule argues, not what it draws.
    v = v.replace("!important", "").strip()

    # Taking the edge away is always fine.
    if v in ("0", "none", "0px"):
        return True
    # Reserved width with nothing drawn, which is how an arrow is made.
    if "transparent" in v:
        return True

    if prop == "-width":
        return v in ("1px", "0", "0px", "thin")
    if prop == "-style":
        # A style on its own only matters next to a width and a colour, both
        # of which are checked in their own right.
        return True
    if prop == "-color":
        return bool(STRUCTURAL.search(v))

    # The shorthand. A hairline in a rule colour is structure; anything else
    # is a mark down the side of something.
    m = re.match(r"^([\d.]+)(px|mm|rem|em)\s+(\w+)\s+(.+)$", v)
    if not m:
        return False
    width, unit, _style, colour = m.groups()
    thin = (unit == "px" and float(width) <= 1) or \
           (unit == "mm" and float(width) <= 0.3)
    return thin and bool(STRUCTURAL.search(colour))


def faults(text: str) -> list[str]:
    bad: list[str] = []
    selector = ""
    for n, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.endswith("{"):
            selector = stripped[:-1].strip()
        for m in LEFT.finditer(line):
            prop, value = m.group(1) or "", m.group(2)
            if allowed(prop, value):
                continue
            bad.append(
                f"styles.css:{n}  {selector or '?'}\n"
                f"      border-left{prop}: {value.strip()}\n"
                f"      A mark down one side. Give the component the colour "
                f"instead: the rule in its `-line` weight on all four edges "
                f"and the wash in its `-soft` weight behind it.")
    return bad


def report() -> int:
    bad = faults(SHEET.read_text(encoding="utf-8"))
    if bad:
        print(f"\nFAIL  {len(bad)} coloured edge(s) where a themed component "
              f"belongs\n")
        for line in bad:
            print("  " + line)
        return 1
    print("ok    no component wears a stripe; the ones with a colour wear it")
    return 0


def plant() -> int:
    """Put one back and check it is seen."""
    real = SHEET.read_text(encoding="utf-8")
    spoiled = real.replace(
        ".login-note {", ".login-note {\n  border-left: 2px solid var(--warn);",
        1)
    if spoiled == real:
        print("FAIL  could not plant: .login-note is not where this expects it")
        return 1
    before = {b.splitlines()[0] for b in faults(real)}
    # Only the planted one counts. A guard that passes its own plant test on
    # the strength of something it was already reporting has proved nothing.
    caught = [b for b in faults(spoiled)
              if b.splitlines()[0] not in before and ".login-note" in b]
    if not caught:
        print("FAIL  an amber stripe was put back on the sign-in notice and "
              "this said nothing about it")
        return 1
    print("ok    planted stripe caught: " + caught[0].splitlines()[0].strip())
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
