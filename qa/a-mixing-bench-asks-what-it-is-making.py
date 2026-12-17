# -*- coding: utf-8 -*-
"""The mixing bench asks what is being made, while it does not know.

WHAT WENT WRONG

Reported from the counter: "I was not seeing the Q.S. features in the UI in
the mix modal." They were there. They were three disclosures down, and the
first of the three did not say what it was standing in front of.

  the q.s. button      renders only under `byStrength`
  `byStrength`         is true only once a `basis` is set - w/w, v/v, w/v
  the basis            is set by saying what is being made
  that field           lived behind a chip reading "What is this?"

The basis is not a formality: a percentage means nothing until somebody says
whether it is by weight or by volume, and "a cream measured by volume is not
an unusual preparation, it is a mistake". So gating the strengths on it is
right. Defaulting the question to collapsed was not.

The reading is meant to come from the NAME - `guessPreparation` reads
"Calamine lotion" and settles the form, the route and the basis together,
which is the whole point of it and works well. But it knows 25 form words,
and a pharmacist who types "Salicylic acid 2% in aqueous", or who adds
ingredients before typing any name at all, leaves nothing read. Then the only
thing on screen about it is a chip saying "What is this?", which does not
look like the way to a q.s. button, and the bench quietly becomes a worse
calculator than the paper it replaced.

WHAT IS CHECKED

  asked when unknown   while nothing has been read or said, the panel
                       carrying "What is being made" is on screen.
  not nagged when known once the preparation IS known, it collapses back to
                       the chip - the ingredients want the room, which is why
                       it was a chip in the first place.
  q.s. still follows   the button stays gated on the basis, because a
                       percentage with no basis is the mistake above.
  the name still reads `guessPreparation` settles a basis from an ordinary
                       title, so the common path never sees the panel at all.

Run: python qa/a-mixing-bench-asks-what-it-is-making.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODAL = ROOT / "frontend" / "src" / "components" / "MixAtTheCounter.tsx"
NAMING = ROOT / "frontend" / "src" / "preparationName.ts"


def faults() -> list[str]:
    out: list[str] = []
    src = MODAL.open(encoding="utf-8", newline="").read()

    #: THE PANEL IS SHOWN WHILE NOTHING IS KNOWN.
    panel = re.search(r"\{\(?([^)]*?)\)?\s*&&\s*\(\s*\n\s*<div className=\"mix-fix\">",
                      src)
    if not panel:
        out.append("the mix-fix panel has gone, or its condition has changed "
                   "shape - this guard cannot tell whether the bench still "
                   "asks what is being made")
    else:
        cond = panel.group(1)
        if "!chosen" not in cond:
            out.append(
                f"the panel that says what is being made is shown on "
                f"`{cond.strip()}` alone. While nothing is known that is "
                f"collapsed, so the basis cannot be set, so `byStrength` is "
                f"false, so there is no q.s. button and nothing says why")
        if "fixing" not in cond:
            out.append("the chip can no longer open the panel by hand, so a "
                       "reading that is wrong cannot be corrected")

    #: AND IT GOES AWAY ONCE THE ANSWER IS KNOWN.
    if "mix-what-chip" not in src:
        out.append("the chip has gone: there is nothing to collapse back to, "
                   "and the four controls are in the body permanently")

    #: THE GATE ITSELF STAYS. A percentage with no basis is the real mistake.
    gate = re.search(r"const byStrength = ([^;]+);", src)
    if not gate:
        out.append("byStrength has gone, so the strength columns are no "
                   "longer tied to a basis at all")
    elif "basis" not in gate.group(1):
        out.append(f"byStrength no longer reads the basis ({gate.group(1)!r}) "
                   f"- a cream measured by volume is not an unusual "
                   f"preparation, it is a mistake")
    if 'className={`btn ghost small${l.qs ? " is-on" : ""}`}' not in src:
        out.append("the q.s. button is not where this guard can find it")

    #: THE COMMON PATH STILL NEVER SEES THE PANEL.
    naming = NAMING.open(encoding="utf-8", newline="").read()
    if "guessPreparation" not in naming:
        out.append("guessPreparation has gone, so every preparation now has "
                   "to be described by hand")
    return out


PLANTS = [
    (MODAL,
     "        {(fixing || !chosen) && (",
     "        {fixing && (",
     "the question goes back behind the chip",
     "nothing says why"),
    (MODAL,
     "  const byStrength = basis !== \"\" || lines.some((l) => l.percent.trim() !== \"\");",
     "  const byStrength = true;",
     "the strengths stop being tied to a basis",
     "it is a mistake"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:600])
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
        print("PASS: the bench asks what is being made while it does not "
              "know, collapses once it does, and the q.s. button still "
              "follows the basis.")
    raise SystemExit(1 if problems else 0)
