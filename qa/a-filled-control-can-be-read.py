# -*- coding: utf-8 -*-
"""Every filled control in the app has readable text on it, in both schemes.

WHAT SHIPPED, AND WHY NOBODY SAW IT HERE

`ink` is the wordmark's navy. On a light page it is the heading colour and it
makes a good solid button, so the Button filled itself with `ink` and wrote
white on top. In DARK mode `ink` becomes a PALE blue, because a heading on a
near black page has to be light. The button then filled itself with pale blue
and still wrote white: contrast of about 1.3 to 1, which is text you cannot
read, and it was reported from a handset within a day.

It was invisible in development because this machine's simulator runs light.
Two schemes means every colour pair has to be checked twice, and a person
cannot do that reliably by eye for twenty components.

WHAT THIS CHECKS

Every pair in the palette that the interface actually places on top of each
other, measured as WCAG contrast, in light and in dark:

  the filled button            onAction on action
  the navigation bar           onBar on bar
  body text                    body on page, and body on tint
  quiet text                   soft on page
  headings                     ink on page, navy on page
  state                        stop on page, go on page

The thresholds are the published ones: 4.5 for text, 3.0 for the large and
semibold sorts (headings, and the 16pt semibold a button is set in). They are
not an aesthetic opinion; they are the line below which somebody standing at a
bus stop in the sun cannot read the screen.

AND THAT NOTHING HARD CODES A COLOUR. A literal hex in a component is a colour
that cannot answer to the scheme, which is how the button got into this state:
`"#ffffff"` written straight into the text style, correct in light, wrong in
dark, and invisible to any palette change.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "mobile" / "packages" / "ui" / "src"
THEME = UI / "theme.ts"

#: What sits on what, and the floor it has to clear. 4.5 for ordinary text,
#: 3.0 where the type is large or heavy enough for the lower published bar.
PAIRS = (
    ("onAction", "action", 4.5, "the text on a filled button"),
    ("onBar", "bar", 4.5, "the title in the navigation bar"),
    ("body", "page", 4.5, "body text on the page"),
    ("body", "tint", 4.5, "body text on a tinted card"),
    ("soft", "page", 4.5, "the quiet line under a heading"),
    ("small" if False else "soft", "tint", 4.5, "the quiet line on a tint"),
    ("ink", "page", 3.0, "a heading"),
    ("navy", "page", 3.0, "a section heading"),
    ("stop", "page", 3.0, "something refused"),
    ("go", "page", 3.0, "something done"),
    ("faint", "page", 3.0, "a field label"),
    # The logo's red is decoration, never text, so it is held to the graphic
    # floor. It still has to be VISIBLE on the page it is drawn on, or the
    # brand is being stated to nobody.
    ("brand", "page", 3.0, "the brand rule beside a heading"),
    ("brand", "tint", 3.0, "the brand rule on a tinted card"),
)

#: The two reds do different jobs and must stay far enough apart to tell at a
#: glance. See theme.ts: `brand` is decoration, `stop` is state.
REDS_APART = 1.6


def read_palettes() -> dict[str, dict[str, str]]:
    """The two schemes, read out of theme.ts rather than duplicated here."""
    src = THEME.read_text(encoding="utf-8")
    out: dict[str, dict[str, str]] = {}
    for name, label in (("ink", "light"), ("night", "dark")):
        m = re.search(rf"const {name} = {{(.*?)}} as const;", src, re.S)
        if not m:
            continue
        out[label] = {
            k: v for k, v in re.findall(r'(\w+):\s*"(#[0-9a-fA-F]{6})"',
                                        m.group(1))
        }
    return out


def luminance(hexcolour: str) -> float:
    """Relative luminance, by the published formula."""
    r, g, b = (int(hexcolour[i:i + 2], 16) / 255 for i in (1, 3, 5))

    def channel(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = channel(r), channel(g), channel(b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def the_palette() -> list[str]:
    bad: list[str] = []
    schemes = read_palettes()
    if len(schemes) != 2:
        return [f"could not read both palettes out of {THEME.name}; this "
                f"guard is checking nothing"]

    for scheme, palette in schemes.items():
        for fg, bg, floor, what in PAIRS:
            if fg not in palette or bg not in palette:
                bad.append(f"{scheme}: the palette has no {fg!r} or no {bg!r}, "
                           f"so {what} has no defined colour")
                continue
            ratio = contrast(palette[fg], palette[bg])
            if ratio < floor:
                bad.append(
                    f"{scheme}: {what} is {palette[fg]} on {palette[bg]}, "
                    f"contrast {ratio:.2f} against a floor of {floor}. "
                    f"That is text somebody cannot read")

        # THE TWO REDS. One is the logo and one means stop. If they converge,
        # a decorative rule starts reading as a warning, which is the whole
        # risk taken on when the brand red was let into the palette.
        if "brand" in palette and "stop" in palette:
            apart = contrast(palette["brand"], palette["stop"])
            if apart < REDS_APART:
                bad.append(
                    f"{scheme}: the brand red {palette['brand']} and the stop "
                    f"red {palette['stop']} are only {apart:.2f} apart. A "
                    f"decorative rule will read as a warning")
    return bad


def the_components() -> list[str]:
    """A literal hex in a component cannot answer to the scheme."""
    bad: list[str] = []
    for f in sorted(UI.glob("*.tsx")) + sorted(
            (ROOT / "mobile" / "apps" / "rx5000" / "app").glob("*.tsx")):
        src = f.read_text(encoding="utf-8")
        # Comments explain the rule and quote the colours, so strip them.
        src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
        src = re.sub(r"^\s*//.*$", "", src, flags=re.M)
        for found in re.findall(r'"(#[0-9a-fA-F]{3,8})"', src):
            if f.name == "Map.tsx":
                # The map is a WebView of Leaflet: its stylesheet is a string
                # of CSS handed to another engine and cannot read the palette.
                continue
            if f.name == "scanner.tsx" and found == "#000":
                # The camera's own backdrop. Black behind a viewfinder is
                # black in both schemes.
                continue
            bad.append(f"{f.name} hard codes {found}. A literal cannot answer "
                       f"to the scheme, which is how white text ended up on a "
                       f"pale blue button; take it from useColours()")
    return bad


def faults() -> list[str]:
    return the_palette() + the_components()


def report() -> int:
    bad = faults()
    if not bad:
        n = len(PAIRS) * 2
        print(f"ok  all {n} colour pairs the interface places on top of each "
              f"other clear their contrast floor in light and in dark, and no "
              f"component hard codes a colour the scheme cannot reach")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) somebody cannot read\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Fill the button with the heading colour again, which is the bug."""
    src = THEME.read_text(encoding="utf-8")
    broken = src.replace('  action: "#2f62c4",', '  action: "#c8d8f5",', 1)
    if broken == src:
        print("FAIL  could not plant: the dark palette's `action` has moved, "
              "so this guard may be reading the wrong thing")
        return 1
    THEME.write_text(broken, encoding="utf-8")
    try:
        bad = the_palette()
    finally:
        THEME.write_text(src, encoding="utf-8")
    if not bad:
        print("FAIL  the dark button was filled with the heading colour and "
              "this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
