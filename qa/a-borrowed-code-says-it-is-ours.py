# -*- coding: utf-8 -*-
"""A claim line carrying our own number says so, and quietly.

WHAT WAS INVISIBLE

Where a funder has published no code for a medicine, `scheme_codes.for_products`
sends the pharmacy's own catalogue number under `codeSet: "N"` - a NAPPI. The
console drew nothing: `unclaimable()` marks only `origin === "none"`, so a
borrowed code read as answered on every screen.

Measured over every claim CareXpress has filed, 16 December 2026:

    a code the funder published     819 lines    28 complaints    3.4%
    our own catalogue number        415 lines    65 complaints   15.7%

Four and a half times, and every "A21 Drug/Tariff code/ICD not found" bar one
sits on our own number. 214 of the 767 (scheme, medicine) pairs this pharmacy
has claimed go out that way.

AND WHY IT HAS TO BE QUIET

It marks about a quarter of claim lines. A red warning on a quarter of the
work is a warning people learn to look past - which is exactly how the length
rule that used to stand here stopped working and had to be removed. So this
guard holds BOTH halves: the mark is drawn, and it is not the red one.

Run: python qa/a-borrowed-code-says-it-is-ours.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARK = ROOT / "frontend" / "src" / "components" / "SchemeCode.tsx"
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
CSS = ROOT / "frontend" / "src" / "styles.css"
SERVER = ROOT / "backend" / "app" / "services" / "scheme_codes.py"


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    out: list[str] = []
    mark = _read(MARK)

    if 'known.origin !== "general"' not in mark:
        out.append("nothing on the console tells a borrowed code from the "
                   "funder's own, so a line carrying this pharmacy's "
                   "catalogue number reads as answered")
    # AND IT IS A DIFFERENT MARK FROM THE RED ONE.
    if "rx-ourcode" not in mark:
        out.append("the borrowed code has no mark of its own")
    if "rx-nocode" not in mark:
        out.append("the no-code mark has gone - that one IS red, and it means "
                   "the line will be rejected, which is a different fact")
    # THE TWO MUST NOT BE THE SAME ELEMENT. A borrowed code wearing the
    # refusal's mark is the warning-on-a-quarter-of-the-work that stops
    # being read.
    borrowed = mark.split("export function BorrowedCodeMark")
    if len(borrowed) < 2:
        out.append("`BorrowedCodeMark` has gone, so this guard cannot read "
                   "what the borrowed code draws")
    elif "rx-nocode" in borrowed[1].split("export function")[0]:
        out.append("the borrowed code is drawn with `rx-nocode`, the refusal's "
                   "own red mark. It is on about a quarter of claim lines, and "
                   "a red mark on a quarter of the work is one people learn to "
                   "look past")

    css = _read(CSS)
    if ".rx-ourcode {" not in css:
        out.append("`rx-ourcode` is asked for by the markup and styled "
                   "nowhere, so it draws nothing at all")
    rule = css.split(".rx-ourcode {")
    if len(rule) > 1 and "var(--danger)" in rule[1].split("}")[0]:
        out.append("the borrowed-code mark is drawn in the danger colour. It "
                   "is not a refusal: the line has a code and is usually paid")

    console = _read(CONSOLE)
    # THE TAG, NOT A PREFIX OF IT. `"<BorrowedCodeMark" in console` is also
    # true of `<BorrowedCodeMarkOff`, so the plant that renamed the component
    # was missed - the check passed on a console that drew nothing.
    drawn = any(f"<BorrowedCodeMark{end}" in console
                for end in ("\n", "\r\n", " ", ">"))
    if not drawn:
        out.append("the dispensary console never draws the borrowed-code "
                   "mark, so the rule is right in a component and silent at "
                   "the counter")
    if "BorrowedCodeMark" in console and "onFix=" not in console.split(
            "<BorrowedCodeMark")[1][:400]:
        out.append("the borrowed-code mark cannot be pressed, so a dispenser "
                   "holding the box has no way to teach the right code")

    # AND THE SERVER STILL HAS TO SAY WHICH IT IS.
    server = _read(SERVER)
    if '"origin": GENERAL' not in server and '"origin": SCHEME,' not in server:
        out.append("scheme_codes no longer reports where a code came from, so "
                   "the console cannot tell a borrowed code from a published "
                   "one however it draws them")
    return out


PLANTS = [
    (MARK, 'if (!known || known.origin !== "general") return null;',
     "if (true) return null;",
     "the borrowed code stops being marked at all",
     "reads as answered"),
    (MARK, 'className="rx-ourcode"', 'className="rx-nocode"',
     "the borrowed code wears the refusal's red mark",
     "a red mark on a quarter of the work"),
    (CSS, ".rx-ourcode {\n  display: inline-flex; align-items: center;",
     ".rx-ourcode-off {\n  display: inline-flex; align-items: center;",
     "the mark is asked for and styled nowhere",
     "styled nowhere"),
    (CONSOLE, "<BorrowedCodeMark", "<BorrowedCodeMarkOff",
     "the console stops drawing it",
     "silent at the counter"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle, hurt = needle.replace("\n", "\r\n"), hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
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
        print("PASS: a line carrying our own catalogue number says so, in ink "
              "rather than in alarm, and can be corrected from the row.")
    raise SystemExit(1 if problems else 0)
