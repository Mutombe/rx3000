"""A BORDER CAN BE SEEN.

    python -E qa/a-border-can-be-seen.py
    python -E qa/a-border-can-be-seen.py --plant

WHY THIS IS A TEST AND NOT A PREFERENCE.

The product was reported as dull - "OUR SCREENS ARE TOO DULL IN ALL UI, I
DONT KNOW IF ITS BECAUSE OF THE GREY YOU USED IN TEXT, BORDERS ETC, MAYBE
ITS TOO LIGHT". The obvious suspect was the text. The text was innocent:
every ink token cleared AA body contrast, the weakest of them at 5.38.

The lines were drawing at 1.23, 1.41 and 1.78 against the surface. WCAG
1.4.11 asks 3.0 of any boundary somebody has to see in order to act. Every
border in the product was at roughly half.

That is a number, so it is a test. A line tier is the kind of value that
gets nudged down half a point at a time by somebody making one screen
calmer, and three of those nudges is how it got here in the first place.

WHAT EACH TIER HAS TO MEET, and why they are not all 3.0:

  --line-soft    >= 1.4   a hairline INSIDE one component. A rail is one
                          instrument; a 3.0 line between its segments
                          would chop it into four boxes, which is the
                          fault `a-button-in-a-rail-is-a-segment` exists
                          to prevent. It only has to be visible.
  --line         >= 1.8   one row from the next, one card from the page.
  --line-strong  >= 3.0   the edge of a CONTROL. This is the 1.4.11 tier,
                          and the only one a person must find to act.

Checked in BOTH themes, against each theme's own --surface. White over a
dark ground lifts faster than black over a light one, so the same alpha is
not the same contrast and the dark values are measured, not copied.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = ROOT / "frontend" / "src" / "styles.css"

FLOOR = {"--line-soft": 1.4, "--line": 1.8, "--line-strong": 3.0}
JOB = {
    "--line-soft": "a hairline inside one component",
    "--line": "one row from the next, one card from the page",
    "--line-strong": "the edge of a control, which is the 1.4.11 tier",
}


def _lin(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _lum(rgb) -> float:
    r, g, b = rgb
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _ratio(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def _hex(h: str):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _over(rgba, ground):
    """What an rgba() line actually paints, composited on its ground."""
    r, g, b, a = rgba
    return tuple(round(c * a + ground[i] * (1 - a)) for i, c in enumerate((r, g, b)))


def _blocks(src: str):
    """The light block is :root; the dark one is whatever carries the dark
    --surface. Found by position rather than by selector name, because the
    selector has been renamed twice and the test should not care."""
    # The END of a block is the NEXT DECLARATION of --surface, found with
    # the same pattern that found the start. A plain `find("--surface:")`
    # was wrong and wrong in the worst way: the light block's own comment
    # says "measured over --surface:", so the block was cut off two lines
    # above the values it exists to read, and the guard reported the light
    # theme's tiers MISSING while the file held them in plain sight.
    marks = [(m.start(), m.end(), _hex(m.group(1))) for m in
             re.finditer(r"--surface:\s*(#[0-9a-fA-F]{3,6})\s*;", src)]
    out = []
    for i, (_, end, ground) in enumerate(marks):
        stop = marks[i + 1][0] if i + 1 < len(marks) else len(src)
        out.append((ground, src[end:stop]))
    return out


def _rgba(src: str, name: str):
    m = re.search(rf"{re.escape(name)}:\s*rgba\(([^)]+)\)", src)
    if not m:
        return None
    parts = [float(x.strip()) for x in m.group(1).split(",")]
    return tuple(parts) if len(parts) == 4 else None


def main() -> int:
    src = CSS.read_text(encoding="utf-8")
    if "--plant" in sys.argv:
        # THE PLANT is the exact value this guard was written against: the
        # control edge as it shipped for the life of the product.
        src = src.replace("--line-strong: rgba(20, 20, 26, 0.46)",
                          "--line-strong: rgba(20, 20, 26, 0.26)")

    themes = _blocks(src)
    bad, rows = [], []
    if len(themes) < 2:
        print(f"  FAIL found {len(themes)} theme(s), expected light and dark")
        return 1

    for ground, block in themes:
        light = _lum(ground) > 0.5
        for name, floor in FLOOR.items():
            val = _rgba(block, name)
            if val is None:
                bad.append(f"{name} is not an rgba() in the "
                           f"{'light' if light else 'dark'} theme, so what it "
                           f"paints cannot be worked out")
                continue
            got = _ratio(_over(val, ground), ground)
            rows.append((("light" if light else "dark "), name, val[3], got, floor))
            if got + 0.005 < floor:
                bad.append(
                    f"{'light' if light else 'dark'} {name} paints at "
                    f"{got:.2f}:1 against its surface, under the {floor:.1f} "
                    f"this tier has to reach - it is {JOB[name]}")

    print()
    for theme, name, alpha, got, floor in rows:
        ok = "ok  " if got + 0.005 >= floor else "FAIL"
        print(f"  {ok} {theme} {name:14} alpha {alpha:.2f}  "
              f"{got:5.2f} : 1   (floor {floor:.1f})")

    print()
    if bad:
        print("  FAIL a border somebody has to see is drawn under the contrast "
              "it needs")
        for b in bad:
            print(f"       {b}")
        print()
        print("  The screens were called dull and the text was not the cause. "
              "Do not nudge these back down one screen at a time.")
        return 1

    print("  Every line tier is drawn at the contrast its job needs, in both "
          "themes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
