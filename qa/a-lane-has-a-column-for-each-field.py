# -*- coding: utf-8 -*-
"""The dispensing lane declares a column for each field it actually has.

WHAT WENT WRONG, TWICE

The lane holds patient, prescriber and medicine, and a fourth field for the
medical aid that is rendered ONLY once a patient is chosen, because a scheme
belongs to a person. The grid declared four columns unconditionally, so on an
empty script it held very nearly a quarter of its width open for a field that
was not there, and the three fields somebody actually types into stopped a
quarter short of the right hand edge.

That was reported, fixed, and reported again, because the fix went into the
wrong rule. SIX rules in styles.css set `grid-template-columns` on this band.
The one that wins is not the last one: `.disp-dense .card.sec-patient` carries
three classes and outranks every `.disp-dense .sec-patient` however far down
the file it sits. One of the losing rules already carries a comment saying as
much, written by somebody who lost an hour to it. The comment did not stop it
happening again, because a comment is not a check.

WHAT THIS CHECKS

It works out which rule actually decides, the way a browser does: by
specificity first and source order second. Then:

  the winner declares THREE columns, which is the lane as it stands with no
  patient chosen; and

  a `:has(> .disp-aid)` companion at the same or greater specificity declares
  FOUR, so the band grows when the field appears.

And it says how many rules are competing, so the next person changing this
knows the figure they are editing may be one nobody sees.

It cannot tell whether the proportions are right. That is measured at a real
window width against real hints, and it is argued out in the comments beside
the rule.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
CSS = ROOT / "frontend" / "src" / "styles.css"

#: The band, and the field that only exists once a patient is chosen.
BAND = "sec-patient"
FOURTH = "disp-aid"


def specificity(selector: str) -> tuple[int, int, int]:
    """(ids, classes, elements), near enough for this file.

    `:has(...)` takes the specificity of its argument, and every selector here
    is built from classes, so counting class tokens inside and out is right.
    """
    ids = len(re.findall(r"#[\w-]+", selector))
    classes = len(re.findall(r"\.[\w-]+", selector))
    classes += len(re.findall(r"\[[^\]]+\]", selector))
    elements = len(re.findall(r"(?<![\w.#-])[a-z]+(?![\w-]*\()", selector))
    return ids, classes, elements


def declarations() -> list[dict]:
    """Every rule that sets the band's columns, in source order."""
    css = CSS.read_text(encoding="utf-8")
    # Comments carry example selectors and whole blocks of prose; a rule is
    # what is left once they are gone.
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)

    out: list[dict] = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        selector = " ".join(m.group(1).split())
        if BAND not in selector:
            continue
        # THE BAND ITSELF, NOT WHAT IS ON IT. Each field in the lane is its own
        # little grid — a label beside an input — so `.sec-patient > .disp-doctor`
        # also sets grid-template-columns and has a higher specificity than the
        # band's own rule. Counting those made the guard report that the lane
        # declares two columns, which is true of a field and nonsense of a band.
        if not all(part.rstrip().endswith(BAND)
                   or re.sub(r":has\(.*?\)$", "", part.rstrip()).endswith(BAND)
                   for part in selector.split(",")):
            continue
        cols = re.search(r"grid-template-columns:\s*([^;]+);", m.group(2))
        if not cols:
            continue
        value = " ".join(cols.group(1).split())
        out.append({
            "selector": selector,
            "value": value,
            "columns": len(re.findall(r"minmax\([^)]*\)|repeat\([^)]*\)|\b\d*\.?\d+fr\b|\bauto\b",
                                      value)),
            "has_fourth": FOURTH in selector,
            "spec": specificity(selector),
            "line": css[:m.start()].count("\n") + 1,
        })
    return out


def winner(rules: list[dict], *, with_fourth: bool) -> dict | None:
    """What the browser would use: specificity first, source order second."""
    runners = [r for r in rules if r["has_fourth"] is with_fourth]
    if not runners:
        return None
    return max(runners, key=lambda r: (r["spec"], r["line"]))


def faults() -> list[str]:
    bad: list[str] = []
    rules = declarations()
    if not rules:
        return [f"no rule sets grid-template-columns on .{BAND}; this guard "
                f"is checking nothing"]

    base = winner(rules, with_fourth=False)
    grown = winner(rules, with_fourth=True)

    if base is None:
        bad.append(f"nothing sets the lane's columns for the ordinary case")
    elif base["columns"] != 3:
        bad.append(
            f"the rule that decides the lane declares {base['columns']} "
            f"columns, not 3:\n      {base['selector']}  (line {base['line']})"
            f"\n      {base['value']}\n"
            f"      With no patient chosen the lane holds patient, prescriber "
            f"and medicine. A fourth column reserves a quarter of the band for "
            f"a field that is not rendered, and the three stop short of the "
            f"right hand edge.")

    if grown is None:
        bad.append(
            f"no rule grows the lane when the medical aid field appears. "
            f"Without a `:has(> .{FOURTH})` companion the fourth field is "
            f"squeezed into an implicit column sized to its content.")
    elif grown["columns"] != 4:
        bad.append(
            f"the `:has(> .{FOURTH})` rule declares {grown['columns']} "
            f"columns, not 4:\n      {grown['selector']}  (line {grown['line']})")
    elif base is not None and grown["spec"] < base["spec"]:
        bad.append(
            f"the rule that grows the lane is weaker than the one that sizes "
            f"it, so it never applies:\n"
            f"      grows:  {grown['selector']}  {grown['spec']}\n"
            f"      sizes:  {base['selector']}  {base['spec']}")
    return bad


def report() -> int:
    rules = declarations()
    bad = faults()
    if not bad:
        base = winner(rules, with_fourth=False)
        print(f"ok  the lane declares 3 columns and grows to 4 when the "
              f"medical aid field appears; of {len(rules)} rules setting its "
              f"columns the one that decides is {base['selector']} at line "
              f"{base['line']}")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with how the lane shares its "
          f"width\n")
    for line in bad:
        print("  " + line)
    print(f"\n  {len(rules)} rule(s) in this file set this band's columns. "
          f"Editing any but the strongest changes nothing.")
    return 1


def plant() -> int:
    """Put the always-four back, which is the fault that was reported twice."""
    src = CSS.read_text(encoding="utf-8")
    broken = src.replace(
        "  grid-template-columns: minmax(0, 1.78fr) minmax(0, 1.02fr) minmax(0, .97fr);",
        "  grid-template-columns: minmax(0, 1.78fr) minmax(0, 1.02fr) "
        "minmax(0, .97fr) minmax(0, 1.2fr);", 1)
    if broken == src:
        print("FAIL  could not plant: the lane's base rule has moved")
        return 1
    CSS.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        CSS.write_text(src, encoding="utf-8")
    if not bad:
        print("FAIL  the lane went back to holding a column empty and this "
              "said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0].splitlines()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
