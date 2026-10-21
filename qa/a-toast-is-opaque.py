# -*- coding: utf-8 -*-
"""A toast is a solid colour with the page behind it hidden, and it is legible.

WHAT WENT WRONG, REPORTED FROM A COUNTER

A toast was painted with the status colour's tint: `--ok-soft`, `--warn-soft`,
`--danger-soft`. On the light theme those are pale hexes. On the dark theme —
which is what a dispensary runs — they are the status colour at thirteen per
cent alpha, laid over nothing. So the toast was seven eighths transparent, and
what showed through it was the dispensing screen: medicine names, quantities
and money, directly behind the four words somebody had four seconds to read.

"You can't really see what they are talking about, mainly because their
background is too chunked up with what is happening in its background."

So a toast is now the status colour at full strength, with ink chosen to pass
on it — white on the light theme's dark status colours, near-black on the dark
theme's light ones. This checks the two things that would undo that:

    THE FILL IS OPAQUE. No `rgba(`, no `*-soft` token, no `transparent`. A
    translucent fill is the whole of the original fault and it is invisible in
    a screenshot of the light theme, where the tints happen to be solid.

    THE INK PASSES ON THE FILL. Both themes, every status, 4.5:1 or better.
    Strong colour is no use if the sentence on it cannot be read, which is the
    failure the previous version of this rule was fixing when it introduced
    the tint.

    python qa/a-toast-is-opaque.py
    python qa/a-toast-is-opaque.py --plant
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHEET = ROOT / "frontend" / "src" / "styles.css"

#: The three toasts, as (what it is called, background token, ink token).
TOASTS = [
    ("ok", "--toast-ok-bg", "--toast-ok-ink"),
    ("warn", "--toast-warn-bg", "--toast-warn-ink"),
    ("error", "--toast-danger-bg", "--toast-danger-ink"),
]

#: Where each theme's tokens are declared. The sheet keeps one dark block,
#: keyed on the attribute, with no `prefers-color-scheme` copy to drift.
THEMES = [("light", ":root {"), ("dark", ':root[data-theme="dark"] {')]


def block(src: str, opener: str) -> str:
    at = src.find(opener)
    if at == -1:
        return ""
    depth, i = 0, at + len(opener) - 1
    for i in range(at + len(opener) - 1, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[at:i]
    return src[at:]


def token(scope: str, name: str, seen=None) -> str:
    """One token's value, following a `var(--other)` to what it resolves to."""
    seen = seen or set()
    if name in seen:
        return ""
    found = re.search(rf"{re.escape(name)}\s*:\s*([^;]+);", scope)
    if not found:
        return ""
    value = found.group(1).strip()
    chained = re.fullmatch(r"var\((--[\w-]+)\)", value)
    if chained:
        return token(scope, chained.group(1), seen | {name})
    return value


def luminance(colour: str) -> float | None:
    hexed = re.fullmatch(r"#([0-9a-fA-F]{6})", colour.strip())
    if not hexed:
        return None
    raw = hexed.group(1)
    parts = [int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
             for c in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(ink: str, fill: str) -> float | None:
    a, b = luminance(ink), luminance(fill)
    if a is None or b is None:
        return None
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def faults(src: str) -> list[str]:
    bad: list[str] = []

    # ---- the rules still use the toast's own tokens -----------------------
    for name, fill, _ in TOASTS:
        # Anchored at the start of a line, so the grouped rule that gives all
        # three their shadow is not mistaken for the one that paints this one.
        rule = re.search(rf"^\.toast-{name}\s*\{{([^}}]*)\}}", src, re.M)
        if not rule:
            bad.append(f"there is no .toast-{name} rule any more")
            continue
        body = rule.group(1)
        if f"var({fill})" not in body:
            bad.append(f".toast-{name} is no longer painted with {fill}. If it "
                       "has gone back to a `-soft` tint, it is translucent on "
                       "the dark theme and the dispensary shows through it")
        if "-soft" in body:
            bad.append(f".toast-{name} is painted with a wash again, which is "
                       "the original fault: a 13% fill over a busy screen")

    # ---- and those tokens are opaque, in both themes ----------------------
    for theme, opener in THEMES:
        scope = block(src, opener)
        if not scope:
            bad.append(f"the {theme} token block cannot be found, so this "
                       "guard is proving nothing about it")
            continue
        for name, fill, ink in TOASTS:
            painted = token(scope, fill)
            written = token(scope, ink)
            if not painted or not written:
                bad.append(f"{theme}: {fill} or {ink} is not declared")
                continue
            if "rgba" in painted or "transparent" in painted:
                bad.append(f"{theme}: the {name} toast is filled with "
                           f"{painted!r}, which lets the page behind it "
                           "through. That is what was reported from the "
                           "counter")
                continue
            measured = contrast(written, painted)
            if measured is None:
                bad.append(f"{theme}: cannot measure {written!r} on "
                           f"{painted!r}; this check needs two plain hexes")
            elif measured < 4.5:
                bad.append(f"{theme}: the {name} toast reads {measured:.2f}:1, "
                           "below AA. A strong colour is no use if the one "
                           "sentence on it cannot be read")

    return bad


def report() -> int:
    src = SHEET.read_text(encoding="utf-8")
    bad = faults(src)
    if not bad:
        print("\nA toast is solid, and the sentence on it is legible\n")
        for theme, opener in THEMES:
            scope = block(src, opener)
            for name, fill, ink in TOASTS:
                measured = contrast(token(scope, ink), token(scope, fill))
                print(f"  {theme:<6}{name:<6}{token(scope, fill):<9}"
                      f"{measured:5.2f}:1")
        print()
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about a toast\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Put the dark theme's green toast back on its 13% wash."""
    src = SHEET.read_text(encoding="utf-8")
    broken = src.replace("--toast-ok-bg: var(--ok);         --toast-ok-ink: #11131a;",
                         "--toast-ok-bg: var(--ok-soft);    --toast-ok-ink: #11131a;", 1)
    if broken == src:
        print("FAIL  could not plant: the dark toast tokens have moved")
        return 1
    bad = faults(broken)
    if not any("through" in line or "measure" in line for line in bad):
        print("FAIL  the toast was made translucent again and this said nothing")
        return 1
    print("ok  planted fault caught: a toast the dispensary shows through")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
