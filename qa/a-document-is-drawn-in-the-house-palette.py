"""Every document this pharmacy sends out is drawn in one palette.

    python qa/a-document-is-drawn-in-the-house-palette.py [--plant]

WHY THIS EXISTS

Asked for directly: *"the same goes for the exported documents as well"* -
after *"OUR SCREENS ARE TOO DULL ... MAYBE ITS TOO LIGHT"*. The screens were
measured and answered. The documents turned out to have the same fault for a
different reason: there WAS a palette, in `services/brand.py`, stating the
wordmark's own navy and the greys tinted toward it, and eight generators were
quietly not using it.

WHAT WAS ACTUALLY WRONG, WHICH IS NOT WHAT IT LOOKED LIKE

Not one of the strays was a bad colour. They were near-misses: `#c9ccd4` where
the palette says `#d5dae6`, `#6b7280` where it says `#4a4956`, `#d7d9de` and
`#f5f6f8` and `#e9ebf1` each a hair off a tier that already existed. Nobody
would call any of them wrong on its own page. Put an account statement beside
a cash-up beside a reconciliation workbook and they are three companies'
stationery, which is exactly what a pharmacy's customer sees.

AND THE HALF THAT HAD NO PALETTE AT ALL. Every workbook - the report export,
the claims reconciliation sheet, the receivables sheet - was declaring its own
bold white header over its own near-black fill: `2F2F3A` in two of them and
`2B2A4C` in the third. Three shades of almost-navy, none of them the
wordmark's, on files that leave the pharmacy as often as the PDFs do.

WHY A GUARD AND NOT JUST A FIX

`qa/literal-colours.py` has held the front end to its tokens for months and
reads `frontend/src` only. Nothing had ever read the other side of the wall,
so the drift was invisible and free. A palette with no guard is a palette that
is already drifting.

WHAT IS DELIBERATELY ALLOWED, EACH FOR A STATED REASON

`brand.py`           it IS the palette.
`claim_form.py`      prints into pre-printed continuous stationery the
                     pharmacy buys by the box. Its ink is plain and its
                     geometry belongs to whoever printed the form; a brand
                     navy in somebody else's box would be vandalism.
`report_charts.py`   its series hues are mirrored from
                     `frontend/src/chartPalette.ts` ON PURPOSE, so a chart is
                     the same colour on paper as on screen, and its grid and
                     axis are the paper equivalents of that file's alpha
                     rules. Those belong to the chart palette, not this one.
"""
from __future__ import annotations

import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVICES = ROOT / "backend" / "app" / "services"

PLANT = "--plant" in sys.argv

#: Named above, each with its reason. Spelled as paths relative to `services`.
ALLOWED = {"brand.py", "claim_form.py", "report_charts.py"}

#: A string that is nothing but a colour - "2F2F3A", "FFFFFFFF" - or one that
#: carries a colour inside it, as an inline `<font color='#8a8a99'>` does.
WHOLE = re.compile(r"[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
INSIDE = re.compile(r"#[0-9a-fA-F]{6}\b")

passed = failed = 0


def check(said, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  FAIL {said}")
        if detail:
            for line in str(detail).splitlines():
                print(f"       {line}")


def draws(source: str) -> bool:
    """Does this module DRAW a document, rather than read one?

    `spreadsheet.py` and `advice_excel.py` both import openpyxl and neither
    writes anything: they parse what a wholesaler or a funder sent. A guard
    that called them generators would be measuring the wrong files and would
    say so only by passing them trivially.
    """
    return "reportlab" in source \
        or "Workbook()" in source or "Workbook(write_only" in source


def colours_in(source: str) -> list[str]:
    """Every colour literal in the CODE, ignoring prose.

    Read off the syntax tree rather than with a regex over the text, because
    this file's own docstring above names six of the colours it is hunting and
    a textual scan would report them. Docstrings are collected and skipped for
    the same reason.
    """
    tree = ast.parse(source)
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef,
                             ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", None)
            if body and isinstance(body[0], ast.Expr) \
                    and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                skip.add(id(body[0].value))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or id(node) in skip:
            continue
        if not isinstance(node.value, str):
            continue
        text = node.value
        if WHOLE.fullmatch(text) or INSIDE.search(text):
            found.append(f"line {node.lineno}: {text[:60]!r}")
    return found


generators = {}
for path in sorted(SERVICES.rglob("*.py")):
    source = path.read_text(encoding="utf-8")
    if draws(source):
        generators[path.relative_to(SERVICES).as_posix()] = source

print("\na document is drawn in the house palette"
      + ("  [--plant]" if PLANT else "") + "\n")

# NON-VACUITY. An empty scan passes every check below it.
check(f"there are generators to read ({len(generators)} of them)",
      len(generators) >= 12,
      "" if len(generators) >= 12 else sorted(generators))

missing = sorted(n for n in ALLOWED if n not in generators)
check("every allowance names a generator that still exists",
      not missing,
      "no longer there, so the allowance is silently widening: "
      + ", ".join(missing) if missing else "")

if PLANT:
    # THE PLANT is the exact line `cashup_pdf.py` shipped with until this
    # release: its own grey, a hair off the palette's. If the guard still
    # passes with this in the text it is not reading what it claims to.
    target = "cashup_pdf.py"
    generators[target] = generators[target].replace(
        "LINE = brand.RULE",
        'LINE = colors.HexColor("#d7d9de")', 1)
    check("the plant found its line to put back",
          '"#d7d9de"' in generators[target])

stray = {}
for name, source in sorted(generators.items()):
    if name in ALLOWED:
        continue
    found = colours_in(source)
    if found:
        stray[name] = found

check(f"no generator writes its own colour ({len(generators) - len(ALLOWED)} read)",
      not stray,
      "\n".join(f"{n}\n  " + "\n  ".join(w) for n, w in stray.items()))

# A WORKBOOK IS BRANDED TOO. The xlsx side is where the drift was total
# rather than partial, so it is checked by name and not only by colour: a
# builder that declares no colour at all passes the check above and still
# hands somebody Excel's own defaults.
books = {n: s for n, s in generators.items()
         if "Workbook()" in s or "Workbook(write_only" in s}
check(f"there are workbooks to read ({len(books)})", len(books) >= 3,
      "" if len(books) >= 3 else sorted(books))

unbranded = sorted(n for n, s in books.items() if "xl_styles()" not in s)
check("every workbook takes its styling from the palette",
      not unbranded,
      "builds a workbook without brand.xl_styles(): "
      + ", ".join(unbranded) if unbranded else "")

print(f"\n  {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
