"""Every gap between two things is one of eight numbers, and none of them is typed.

WHAT WENT WRONG

Thirty-eight gaps in this product were written by hand, inline, on the screen
that happened to need one. The same relationship got ten pixels on one page,
fourteen on the next, eighteen and twenty-two on two halves of one component.
Nobody chose that; it is what happens when a gap is a number somebody types
rather than a thing somebody names.

It reads as carelessness even to people who could not say why, because a
person moving between two screens is comparing them whether they mean to or
not. Fierce consistency is what makes a layout predictable, and predictable is
most of what people mean when they say they trust a piece of software.

THE RULE

Two halves, and the second is the one that matters:

  1. A gap of eight pixels or more is on the 4/8 spine - 8, 12, 16, 20, 24,
     32, 40, 48 and so on. Below eight pixels is an optical correction inside
     a control, where the thing being balanced is a glyph rather than a block,
     and those are left alone.

  2. A gap is NEVER a number typed into a `style=` attribute. It is one of the
     six names in the stylesheet, under "HOW A THING IS SET ON THE PAGE":
     `set-close`, `set-below`, `set-apart`, `set-beside`, `set-row`,
     `set-off`, `set-over`. An eighth answer typed into a component is how
     the first seven drifted apart in the first place.

WHAT THIS DOES NOT MEASURE

Padding inside a control, which is that control's own business, and which
`qa/one-rail-down-the-page.mjs` already holds where it moves words off a rail.
A measured value is also not a gap: a chart's axis gutter is the width of its
widest tick label and answers to the label, not to the scale.

Run:   python -E qa/every-gap-is-on-the-spine.py [--plant]
"""
import re
import sys
import pathlib

sys.stdout.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "src"
PLANT = "--plant" in sys.argv

# 4 up to 24, then 8s. Nothing between, and nothing beside.
SPINE = {0, 1, 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 56, 64, 72, 80, 88, 96}
OPTICAL = 8          # below this, a correction inside a control
BETWEEN = ("margin", "gap", "row-gap", "column-gap")

faults = []

# ---- 1. The stylesheet ------------------------------------------------
css = (ROOT / "styles.css").read_text(encoding="utf-8")
if PLANT:
    css = css.replace(".set-apart  { margin-top: var(--s6); }",
                      ".set-apart  { margin-top: 18px; }")
    if "margin-top: 18px" not in css:
        print("FAIL  the plant did not take: the six names have been rewritten, "
              "so this guard is guarding nothing")
        raise SystemExit(1)
css = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), css, flags=re.S)

for n, line in enumerate(css.split("\n"), 1):
    for prop, value in re.findall(r"([a-z-]+)\s*:\s*([^;{}]+)", line):
        if not any(prop == p or prop.startswith(p + "-") for p in BETWEEN):
            continue
        for px in re.findall(r"(-?\d+(?:\.\d+)?)px", value):
            v = abs(float(px))
            if v >= OPTICAL and v not in SPINE:
                faults.append(
                    f"styles.css:{n}  {prop}: {value.strip()[:46]}  "
                    f"- {v:g}px is not on the spine")

# ---- 2. The components ------------------------------------------------
INLINE = re.compile(
    r"(margin\w*|gap|rowGap|columnGap)\s*:\s*(-?\d+(?:\.\d+)?)\s*[,}]")
for f in sorted(ROOT.rglob("*.tsx")):
    text = f.read_text(encoding="utf-8")
    # A block comment quoting the old way of doing this is not the old way of
    # doing this. This guard's own prose would otherwise fail it.
    text = re.sub(r"/\*.*?\*/",
                  lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    if PLANT and f.name == "POS.tsx":
        text = text.replace('<div className="basket-total">',
                            '<div className="basket-total" style={{ marginBottom: 14 }}>')
    for n, line in enumerate(text.split("\n"), 1):
        if "style={{" not in line:
            continue
        for prop, num in INLINE.findall(line):
            # A ZERO IS A RESET, NOT A GAP. `margin: 0` takes a gap away -
            # usually one a browser or a parent put there - and taking
            # something away is not the same act as choosing a distance.
            if float(num) == 0:
                continue
            faults.append(
                f"{f.relative_to(ROOT)}:{n}  {prop}: {num}  - a gap is one of "
                "the six names, not a number typed here")

if PLANT:
    print(f"ok  planted fault caught: {faults[0]}" if faults
          else "FAIL  a gap went off the spine and nothing noticed")
    raise SystemExit(0 if faults else 1)
if not faults:
    print("ok  every gap in the stylesheet is on the 4/8 spine, and no "
          "component types one of its own")
    raise SystemExit(0)
print(f"\nFAIL  {len(faults)} gap(s) off the spine\n")
for f in faults:
    print("  " + f)
raise SystemExit(1)
