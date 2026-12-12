"""Turn the price argument into a worksheet somebody can work down.

    python -E build_the_price_reconciliation.py <their-export.xlsx> --out <file.xlsx>

READ ONLY against the database. It writes one spreadsheet and nothing else.

WHY A SPREADSHEET AND NOT A FIX

`what_do_their_prices_say.py` measured the complaint: on Chinamano's own
export, 15,854 of 16,449 priced codes agree to the cent and 19 differ. The
dispute is not in the prices that match. It is in the 413 codes that do not
line up, 237 of which the branch is holding stock of - the assistant
searches, finds nothing or finds another code at another price, and reports
it as the system being wrong.

Those 413 cannot be fixed from here. A name match is a QUESTION: DORZOLAMIDE
is not DORZOLAMIDE/TIMOLOL, and a price written onto the wrong product at a
live counter is worse than a missing one. So each row carries the evidence
for its candidate and an ACTION column for a person to answer, and nothing
is written until somebody has.

WHAT EACH TAB IS FOR

  Read me          what the figures mean and what to do with each tab
  Rings up free    we hold it at 0.00 and they price it - a till risk FIRST
  Not in RX5000    their code has nothing here; a same-name candidate if any
  Prices differ    both priced, both matched, and not the same figure
  Their duplicates two of their codes resolving to one product here
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import sys

parser = argparse.ArgumentParser()
parser.add_argument("sheet")
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--branch-name", default="Chinamano")
parser.add_argument("--out", default="")
args = parser.parse_args()


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

import openpyxl                                               # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill      # noqa: E402
from openpyxl.utils import get_column_letter                  # noqa: E402
from app.database import SessionLocal                          # noqa: E402
from app import models as m                                    # noqa: E402
from app.tenancy import unscoped                               # noqa: E402

INK = "1D3A8A"
WARN = "FFF3CD"
BAD = "F8D7DA"


def money(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def flatten(name: str) -> str:
    out = "".join(c if c.isalnum() else " " for c in (name or "").upper())
    return " ".join(out.split())


# ---------------------------------------------------------------- their sheet
book = openpyxl.load_workbook(args.sheet, read_only=True, data_only=True)
page = book[book.sheetnames[0]]
head, theirs, by_flat_code = None, {}, {}
for row in page.iter_rows(values_only=True):
    if head is None:
        if row and str(row[0] or "").strip().upper() == "STOCKCD":
            head = [str(c or "").strip().upper() for c in row]
        continue
    at = dict(zip(head, row))
    code = str(at.get("STOCKCD") or "").strip()
    if not code:
        continue
    price = money(at.get("RETAIL"))
    if code in theirs and theirs[code]["price"] and not price:
        continue
    theirs[code] = {
        "name": str(at.get("DESCR") or "").strip(),
        "price": price,
        "cost": money(at.get("COST")),
        "pack": money(at.get("PACKSIZE")) or 1,
        "on_hand": money(at.get("STOCKOH")) or 0,
        "bin": str(at.get("BINLOCATION") or "").strip(),
        "dept": str(at.get("DEPDESCR") or "").strip(),
        "supplier": str(at.get("Supplier") or at.get("SUPPLIER") or "").strip(),
    }
if head is None:
    sys.exit("No STOCKCD header row in that sheet - is it a stock export?")

# --------------------------------------------------------------------- ours
db = SessionLocal()
with unscoped():
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())
ours = {}
for p in products:
    code = (p.stock_code or "").strip()
    if code:
        ours[code] = p
by_name = {}
for p in products:
    by_name.setdefault(flatten(p.name), []).append(p)

free, absent, differ, dupes = [], [], [], []
for code, t in sorted(theirs.items()):
    if t["price"] is None:
        continue
    p = ours.get(code)
    if p is None:
        hits = by_name.get(flatten(t["name"]), [])
        cand = hits[0] if len(hits) == 1 else None
        if cand is not None and (money(cand.unit_price) or 0) == 0 and t["price"]:
            free.append((code, t, cand))
        absent.append((code, t, cand, len(hits)))
        continue
    mine = money(p.unit_price) or 0.0
    if mine == 0 and t["price"]:
        free.append((code, t, p))
    elif mine and abs(mine - t["price"]) >= 0.005:
        differ.append((code, t, p, mine))

# two of THEIR codes landing on one product here
landing = {}
for code, t, cand, n in absent:
    if cand is not None:
        landing.setdefault(cand.id, []).append((code, t, cand))
for pid, rows in landing.items():
    if len(rows) > 1:
        dupes.extend(rows)

# ------------------------------------------------------------------ workbook
wb = openpyxl.Workbook()


def sheet(title, columns, rows, note="", fill=None):
    ws = wb.create_sheet(title)
    if note:
        ws.cell(row=1, column=1, value=note).font = Font(italic=True, size=10)
        ws.merge_cells(start_row=1, start_column=1,
                       end_row=1, end_column=len(columns))
        ws.cell(row=1, column=1).alignment = Alignment(wrap_text=True,
                                                       vertical="center")
        ws.row_dimensions[1].height = 30
    top = 2 if note else 1
    for i, name in enumerate(columns, 1):
        c = ws.cell(row=top, column=i, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=INK)
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for r, values in enumerate(rows, top + 1):
        for i, v in enumerate(values, 1):
            cell = ws.cell(row=r, column=i, value=v)
            if fill and i == 1:
                for j in range(1, len(columns) + 1):
                    ws.cell(row=r, column=j).fill = PatternFill("solid",
                                                                fgColor=fill)
    widths = [max(10, min(46, max([len(str(c))] +
              [len(str(v[i - 1])) for v in rows] or [0]) + 2))
              for i, c in enumerate(columns, 1)]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(row=top + 1, column=1)
    return ws


readme = wb.active
readme.title = "Read me"
lines = [
    (f"{args.branch_name} price reconciliation", True),
    (f"Built {dt.datetime.now():%d %B %Y %H:%M} from "
     f"{pathlib.Path(args.sheet).name} against RX5000 pharmacy "
     f"{args.pharmacy}.", False),
    ("", False),
    ("WHAT WAS MEASURED", True),
    (f"Their export holds {len(theirs):,} stock codes. Joined on the stock "
     "code - the only identifier that means the same thing in both systems "
     "- the two systems AGREE TO THE CENT on the overwhelming majority.", False),
    ("", False),
    ("The disagreement is not spread across the shop. It sits almost "
     "entirely in codes that do not line up at all, which is a different "
     "problem from a wrong price and has a different fix.", False),
    ("", False),
    ("HOW TO USE THIS", True),
    ("Work the tabs in order. Each row has an ACTION column; nothing has "
     "been changed in RX5000 and nothing will be until somebody fills it in.",
     False),
    ("", False),
    ("1. Rings up free - we hold these at 0.00 and your sheet prices them. "
     "These sell for nothing at the till. Do these first.", False),
    ("2. Not in RX5000 - your code has no product here. Where exactly one "
     "product carries the identical name it is offered as a CANDIDATE. A "
     "name is a question, not an answer: confirm each one.", False),
    ("3. Prices differ - both systems hold the code and disagree on the "
     "figure. Check the pack columns first; a price per pack of 100 set "
     "against a price per tablet is not a disagreement.", False),
    ("4. Their duplicates - two of your codes resolve to one product here, "
     "so your own stock figure for that line is split in two.", False),
    ("", False),
    ("WHAT THIS CANNOT TELL YOU", True),
    ("Whether a candidate is the same medicine. DORZOLAMIDE and "
     "DORZOLAMIDE/TIMOLOL differ by one slash and are different "
     "prescriptions. Every candidate needs a human yes.", False),
    ("Which price is right. Your sheet is one day's export; RX5000 is live. "
     "Where they differ, somebody has to say which one the shop charges.",
     False),
]
for r, (text, bold) in enumerate(lines, 1):
    c = readme.cell(row=r, column=1, value=text)
    c.font = Font(bold=bold, size=12 if bold and r == 1 else 11)
    c.alignment = Alignment(wrap_text=True, vertical="top")
readme.column_dimensions["A"].width = 112
for r in range(1, len(lines) + 1):
    readme.row_dimensions[r].height = 30

sheet("Rings up free",
      ["Their code", "Our code", "Medicine", "Their price", "Our price",
       "They hold", "Our pack", "Department", "ACTION - price to set"],
      [[code, (p.stock_code or "-"), t["name"], t["price"],
        money(p.unit_price) or 0, t["on_hand"], p.units_per_pack or 1,
        t["dept"], ""] for code, t, p in
       sorted(free, key=lambda x: -(x[1]["on_hand"] or 0))],
      note="We hold these at 0.00 and their sheet prices them, so they sell "
           "for nothing at the till. Highest stock first.",
      fill=BAD)

sheet("Not in RX5000",
      ["Their code", "Medicine", "Their price", "They hold", "Department",
       "Supplier", "Candidate code here", "Candidate name", "Candidate price",
       "Candidate pack", "Same name matches", "ACTION - is it the same?"],
      [[code, t["name"], t["price"], t["on_hand"], t["dept"], t["supplier"],
        (cand.stock_code or "-") if cand else "",
        cand.name if cand else "",
        (money(cand.unit_price) or 0) if cand else "",
        (cand.units_per_pack or 1) if cand else "",
        n, ""] for code, t, cand, n in
       sorted(absent, key=lambda x: -(x[1]["on_hand"] or 0))],
      note="Their code has no product in RX5000. Where EXACTLY ONE product "
           "carries the identical name it is offered as a candidate - a "
           "question for a person, never a match to act on unchecked.")

sheet("Prices differ",
      ["Their code", "Medicine", "Their price", "Our price", "Gap",
       "Gap %", "Their pack", "Our pack", "They hold",
       "ACTION - which is right?"],
      [[code, t["name"], t["price"], mine, round(mine - t["price"], 2),
        round((mine - t["price"]) / t["price"] * 100, 1) if t["price"] else "",
        t["pack"], p.units_per_pack or 1, t["on_hand"], ""]
       for code, t, p, mine in
       sorted(differ, key=lambda x: -abs((x[3] - x[1]["price"]) /
                                         (x[1]["price"] or 1)))],
      note="Both systems hold this code and disagree on the price. Check the "
           "two pack columns before calling it wrong.",
      fill=WARN)

if dupes:
    sheet("Their duplicates",
          ["Their code", "Medicine", "Their price", "They hold",
           "Resolves to our code", "Our name", "ACTION"],
          [[code, t["name"], t["price"], t["on_hand"],
            cand.stock_code or "-", cand.name, ""]
           for code, t, cand in sorted(dupes, key=lambda x: x[2].id)],
          note="Two or more of their codes land on one product here, so their "
               "own stock figure for that line is split across codes.")

out = args.out or str(pathlib.Path(args.sheet).with_name(
    f"{args.branch_name} price reconciliation.xlsx"))
wb.save(out)
db.close()
print(f"rings up free     {len(free):>6,}")
print(f"not in RX5000     {len(absent):>6,}   "
      f"({sum(1 for a in absent if a[2] is not None):,} with a same-name candidate)")
print(f"prices differ     {len(differ):>6,}")
print(f"their duplicates  {len(dupes):>6,}")
print(f"\nwritten to {out}")
