"""Nothing in this product rotates to say it is busy.

THE RULE, AND WHY IT IS A RULE.

This product already had a loading language and a good one: wherever a value
is on its way, a skeleton stands in its place, at its size, and pulses. The
page never jumps and nothing claims to be a value that is not one.

Beside that there was a second language - a rotating `CircleNotch` - in eight
places, including inside every busy button in the product. Two dialects for
one statement is how an interface stops looking designed, and the rotating
one is the dialect of a web page from 2009. A dozen comments across this
codebase already say "not a spinner"; `BusyButton` was the thing contradicting
them.

SO THERE IS ONE BEAT, AND EVERYTHING WAITING KEEPS IT:

  no value yet          a skeleton at the value's size      `Block`, `sk-*`
  a value, provisional  the value itself, pulsing           `working`
  an action in flight   the control, pulsing                `is-busy`

AND THE ICON NEVER CHANGES. A control that swaps its glyph when pressed has
changed its meaning at the moment somebody used it, and a control that swaps
its label for a spinner changes width and moves every button beside it.

What this checks is narrow and exact: no rotation, and no `CircleNotch`
anywhere in the front end. The three-way rule above is a matter of judgement
and is not mechanically checkable; the ban is not.
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
CSS = SRC / "styles.css"


def _files():
    for pattern in ("*.ts", "*.tsx"):
        for path in SRC.rglob(pattern):
            if "node_modules" not in path.parts:
                yield path


def faults() -> list[str]:
    bad: list[str] = []

    # ---- 1. no spinner glyph, anywhere ----
    for path in _files():
        text = path.read_text(encoding="utf-8", errors="replace")
        where = path.relative_to(ROOT).as_posix()
        for line_no, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("*") or stripped.startswith("//"):
                continue          # the comments explaining the rule
            if "CircleNotch" in line:
                bad.append(
                    f"{where}:{line_no} uses CircleNotch. Waiting is said "
                    f"once in this product and it does not rotate: a "
                    f"skeleton where a value will land, `working` on a value "
                    f"that is provisional, `is-busy` on a control that is "
                    f"acting.")

    # ---- 2. nothing in the stylesheet rotates forever ----
    css = CSS.read_text(encoding="utf-8")
    css_bare = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for match in re.finditer(r"@keyframes\s+([\w-]+)\s*\{([^{}]*\{[^{}]*\}[^{}]*)*\}",
                             css_bare):
        body = match.group(0)
        if "rotate(" in body:
            bad.append(
                f"styles.css defines @keyframes {match.group(1)}, which "
                f"rotates. Nothing in this product turns to say it is busy.")
    for line_no, line in enumerate(css_bare.splitlines(), 1):
        if "animation" in line and "rotate" in line:
            bad.append(f"styles.css:{line_no} animates a rotation: "
                       f"{line.strip()[:70]}")

    return bad


def report() -> int:
    bad = faults()
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} thing(s) saying 'waiting' in a second dialect.")
        return 1
    print("ok   waiting is said one way: a skeleton where a value lands, a "
          "pulse on a value or a control. Nothing rotates.")
    return 0


# ---------------------------------------------------------------- the plants
PLANTS = ("a spinner back in a button",
          "a rotation back in the stylesheet")


def _planted() -> int:
    import os
    import subprocess

    button = SRC / "components" / "BusyButton.tsx"
    missed = []
    for which in PLANTS:
        if which == "a spinner back in a button":
            path, original = button, button.read_text(encoding="utf-8")
            broken = original.replace(
                "      {Glyph && <Glyph size={iconSize} weight=\"bold\" />}",
                "      {busy ? <CircleNotch size={iconSize} />"
                " : Glyph && <Glyph size={iconSize} weight=\"bold\" />}", 1)
        else:
            path, original = CSS, CSS.read_text(encoding="utf-8")
            broken = original.replace(
                ".working { animation: sk-pulse 1.6s ease-in-out infinite; }",
                "@keyframes busy-spin { to { transform: rotate(360deg); } }\n"
                ".working { animation: busy-spin 1s linear infinite; }", 1)
        if broken == original:
            print(f"  MISS  {which}: the plant changed nothing, so its "
                  f"anchor no longer matches the source.")
            missed.append(which)
            continue
        try:
            path.write_text(broken, encoding="utf-8")
            run = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = run.returncode != 0
            print(f"  {'caught' if caught else 'MISSED'}  {which}")
            if not caught:
                missed.append(which)
        finally:
            path.write_text(original, encoding="utf-8")
    return 1 if missed else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(_planted())
    raise SystemExit(report())
