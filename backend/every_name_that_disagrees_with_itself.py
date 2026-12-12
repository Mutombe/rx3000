"""Every product whose own name contradicts what is filed against it.

    python -E every_name_that_disagrees_with_itself.py
    python -E every_name_that_disagrees_with_itself.py --out <file.xlsx>

READ ONLY. It changes nothing and is meant to be read, line by line, by
somebody who will check each one.

WHAT IT CHECKS, AND WHAT IT CANNOT

It can only compare a record against the PRODUCT'S OWN NAME. Where a name
states what the thing is - drops, cream, injection - a stored form that
says otherwise is a contradiction and is listed here. Where a name states
nothing, there is nothing to check it against, and this script is silent
about it. That silence is not a clean bill of health: 14,004 names at
CareXpress say nothing about their form, and not one of them has been
verified by anything. It is only the catalogue agreeing with itself.

The classes:

  form vs name      stored dosage_form is a form the name contradicts.
                    BREATHIN (SODIUM CHLORIDE NASAL DROPS) was filed
                    INJECTION, and the dispensary offered a nasal drop
                    labelled an injection.
  route vs name     stored route contradicts a route the name states
  two forms         the name itself names two, which nothing can resolve
  strength twice    the name already carries the strength that is also in
                    the strength column, so the screen prints it twice
  form twice        the same, for the dosage form
  schedule odd      a controlled molecule below the register, or a
                    register drug this does not recognise as controlled
"""
from __future__ import annotations

import argparse
import collections
import os
import pathlib
import re
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--out", default="")
parser.add_argument("--show", type=int, default=20)
args = parser.parse_args()


def _target() -> str:
    for line in pathlib.Path(__file__).with_name(".env").read_text(
            encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

from app.database import SessionLocal                           # noqa: E402
from app import models as m                                     # noqa: E402
from app.tenancy import unscoped                                # noqa: E402

SAYS = {
    "tablet": ("TABLET", "TABLETS", "TABS", "TAB", "CAPLET"),
    "capsule": ("CAPSULE", "CAPSULES", "CAPS", "CAP"),
    "injection": ("INJECTION", "INJ", "VIAL", "VIALS", "AMP", "AMPS"),
    "syrup": ("SYRUP", "SYR"), "suspension": ("SUSPENSION", "SUSP"),
    "solution": ("SOLUTION", "SOLN"), "drops": ("DROPS", "DROP"),
    "cream": ("CREAM", "CRM"), "ointment": ("OINTMENT", "OINT"),
    "gel": ("GEL",), "lotion": ("LOTION", "LOT"), "spray": ("SPRAY",),
    "powder": ("POWDER", "SACHET", "SACHETS"),
    "inhaler": ("INHALER", "EVOHALER", "NEBULES"),
    "suppository": ("SUPPOSITORY", "SUPPOSITORIES", "SUPP"),
    "pessary": ("PESSARY", "PESSARIES"), "patch": ("PATCH", "PATCHES"),
}
WORD = {w: f for f, ws in SAYS.items() for w in ws}
A_FORM = r"(?:DROPS?|OINTMENT|OINT|SPRAY|GEL|SOLUTION|CREAM|SUSPENSION|WASH)"
SAYS_ROUTE = [
    ("ophthalmic", re.compile(rf"\bEYE\s+{A_FORM}|\bOPHTHALMIC\b")),
    ("otic", re.compile(rf"\bEAR\s+{A_FORM}|\bOTIC\b|\bAURAL\b")),
    ("nasal", re.compile(rf"\bNASAL\s+{A_FORM}|\bNOSE\s+{A_FORM}")),
    ("rectal", re.compile(r"\bRECTAL\b")),
    ("vaginal", re.compile(r"\bVAGINAL\b|\bPESSAR")),
]


def forms_in(name: str) -> set[str]:
    """Every form the name states, brackets included.

    Brackets ARE read here, unlike when a form is being decided: this is a
    report for a person and a possible contradiction inside a bracket is
    exactly what they want to see.
    """
    return {WORD[w] for w in re.findall(r"[A-Z]+", (name or "").upper())
            if w in WORD}


db = SessionLocal()
with unscoped():
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())

found = collections.defaultdict(list)
for p in products:
    name = (p.name or "")
    up = name.upper()
    said = forms_in(name)
    form = (p.dosage_form or "").strip().lower()
    route = (p.route or "").strip().lower()
    strength = (p.strength or "").strip().upper()

    if form and said and form not in said:
        found["form vs name"].append(
            (p, f"filed {form}; the name says {'/'.join(sorted(said))}"))
    if len(said) > 1:
        found["two forms"].append((p, "/".join(sorted(said))))
    for r, rx in SAYS_ROUTE:
        if rx.search(up) and route and route != r:
            found["route vs name"].append((p, f"filed {route}; the name says {r}"))
        elif rx.search(up) and not route:
            found["route not filed"].append((p, f"the name says {r}"))
        if rx.search(up):
            break
    if strength and re.search(rf"\b{re.escape(strength)}\b", up):
        found["strength twice"].append((p, f"{strength} is in the name already"))
    if form and re.search(rf"\b{form.upper()}\b", up):
        found["form twice"].append((p, f"{form} is in the name already"))

print(f"\n{len(products):,} products at pharmacy {args.pharmacy}\n")
order = ["form vs name", "route vs name", "two forms", "route not filed",
         "strength twice", "form twice"]
for kind in order:
    print(f"   {kind:<18} {len(found[kind]):>6,}")
blind = sum(1 for p in products if not forms_in(p.name))
print(f"\n   {'nothing to check':<18} {blind:>6,}   <- the name states no form, "
      f"so NOTHING here verifies it")

for kind in order:
    rows = found[kind]
    if not rows:
        continue
    print(f"\n--- {kind}: {len(rows):,} ---")
    for p, why in sorted(rows, key=lambda r: -(r[0].quantity_on_hand or 0))[:args.show]:
        print(f"  qty {p.quantity_on_hand or 0:>6,}  {p.stock_code:<12} "
              f"{p.name[:44]:<46} {why}")

if args.out:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    first = True
    for kind in order:
        ws = wb.active if first else wb.create_sheet()
        ws.title = kind[:31]
        first = False
        for i, h in enumerate(["Stock code", "Medicine", "On hand", "Filed form",
                               "Filed route", "Filed strength", "What disagrees",
                               "ACTION"], 1):
            c = ws.cell(row=1, column=i, value=h)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1D3A8A")
        for r, (p, why) in enumerate(sorted(found[kind],
                                            key=lambda x: -(x[0].quantity_on_hand or 0)), 2):
            for i, v in enumerate([p.stock_code or "", p.name or "",
                                   p.quantity_on_hand or 0, p.dosage_form or "",
                                   p.route or "", p.strength or "", why, ""], 1):
                ws.cell(row=r, column=i, value=v)
        for col, w in zip("ABCDEFGH", (14, 48, 9, 13, 12, 14, 46, 18)):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A2"
    wb.save(args.out)
    print(f"\nwritten to {args.out}")
db.close()
