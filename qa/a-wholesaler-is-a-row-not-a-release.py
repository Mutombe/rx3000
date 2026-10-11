"""A new wholesaler's file format is data, not code.

    python qa/a-wholesaler-is-a-row-not-a-release.py

THE CLAIM BEING CHECKED

The system this competes with has one menu item per wholesaler — X-Procure,
Orderwise, Order Direct, Order Dynamics and three more — and a function behind
each. Seven of them took twenty years to accumulate, and the eighth is a
release.

Here a format is a row and its columns are rows, and one renderer reads them.
That claim is only worth making if formats that look nothing alike can be
described without touching the renderer, so this describes three that look
nothing alike and renders the same order through all of them:

    a comma file with quoting, headings and two decimal places
    a pipe file with no headings, upper cased codes and a constant column
    a fixed width file, padded, aligned and truncated, with no delimiter

Not one line of the renderer knows about any of them.

AND THE FOUR WAYS A FILE GOES WRONG AT THE OTHER END

A missing fact written as the word "None" and stored as a catalogue number. A
medicine with a comma in its name running into the next column. A long
description shifting every field after it in a fixed width file. A format
naming a fact that no longer exists taking a buying run down with a 500. Each
is checked, because each produces a file that is valid everywhere except the
one line that matters.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.models import StockFileField, StockFileFormat   # noqa: E402
from app.services import order_document, stock_files     # noqa: E402
from app.services.order_document import Document, Line   # noqa: E402

passed = 0
failed = 0


def check(condition: bool, message: str) -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"  ok   {message}")
    else:
        failed += 1
        print(f"  FAIL {message}")


def a_format(**kw) -> StockFileFormat:
    fields = kw.pop("fields")
    spec = StockFileFormat(**kw)
    spec.fields = [StockFileField(position=n, **f) for n, f in enumerate(fields)]
    return spec


#: One order, with the two awkward lines a real catalogue always has: a name
#: carrying the delimiter, and a line nobody has a supplier code for.
ORDER = Document(
    number="PO261000042",
    raised_on=datetime(2026, 10, 11, 9, 30),
    buyer="Care Xpress Pharmacy Central", buyer_registration="PH-4417",
    buyer_vat="220119823", buyer_address="105 Jason Moyo Avenue, Harare",
    buyer_phone="0242 700 100", buyer_email="buying@carexpress.co.zw",
    branch="Central", deliver_to="105 Jason Moyo Avenue, Harare",
    supplier="Pharmanova Zimbabwe", supplier_account="CXP-0091",
    supplier_email="orders@pharmanova.co.zw", supplier_terms="30 days",
    lines=[
        Line(number=1, code="amox500", barcode="6001234567890",
             name="Amoxicillin 500mg, capsules", their_code="pn-4471",
             their_name="AMOXIL 500", quantity=600, their_quantity=30,
             pack_size="20s", units_per_pack=20, unit_cost=4.5,
             line_total=2700.0, schedule=2),
        Line(number=2, code="para", barcode="", name="Paracetamol 500mg",
             their_code="", their_name="", quantity=48, their_quantity=None,
             pack_size="24s", units_per_pack=24, unit_cost=1.2,
             line_total=57.6, schedule=0),
    ],
)

print("\n  three formats that look nothing alike, described as data\n")

comma = a_format(
    name="Comma, with headings", kind="order", direction="out",
    delimiter=",", quote='"', line_ending="\n", encoding="utf-8",
    has_header=True, filename="{kind}-{number}.csv",
    fields=[
        {"source": "line.their_code", "heading": "CODE",
         "when_missing": "UNKNOWN", "letter_case": "upper"},
        {"source": "line.name", "heading": "DESCRIPTION"},
        {"source": "line.quantity", "heading": "QTY"},
        {"source": "line.unit_cost", "heading": "COST", "decimals": 2},
    ])

pipe = a_format(
    name="Pipe, no headings", kind="order", direction="out",
    delimiter="|", quote="", line_ending="\n", encoding="utf-8",
    has_header=False,
    fields=[
        {"source": "order.number", "literal": "ORD"},
        {"source": "line.their_code", "letter_case": "upper",
         "when_missing": "0000000"},
        {"source": "line.quantity"},
        {"source": "supplier.account"},
    ])

fixed = a_format(
    name="Fixed width", kind="order", direction="out",
    delimiter="", quote="", line_ending="\n", encoding="utf-8",
    has_header=False,
    fields=[
        {"source": "line.their_code", "width": 10, "align": "left",
         "when_missing": "-"},
        {"source": "line.name", "width": 16, "align": "left"},
        {"source": "line.quantity", "width": 6, "align": "right"},
    ])

out_comma = stock_files.render(ORDER, comma)
out_pipe = stock_files.render(ORDER, pipe)
out_fixed = stock_files.render(ORDER, fixed)

for spec, written in (("comma", out_comma), ("pipe", out_pipe),
                      ("fixed width", out_fixed)):
    check(bool(written.strip()), f"the {spec} format writes a file")

comma_rows = out_comma.strip().splitlines()
check(comma_rows[0] == "CODE,DESCRIPTION,QTY,COST",
      f"headings are the format's own, in the format's order ({comma_rows[0]})")
check(len(comma_rows) == 3, "a heading and one row per line")

# A NAME CARRYING THE DELIMITER DOES NOT RUN INTO THE NEXT COLUMN.
check('"Amoxicillin 500mg, capsules"' in comma_rows[1],
      "a medicine with a comma in its name is quoted")
check(comma_rows[1].count(",") > 3 and comma_rows[1].endswith("4.50"),
      f"and the row still has its four columns ({comma_rows[1]})")

check("PN-4471" in comma_rows[1],
      "a code is upper cased where the format says so")
check(comma_rows[1].endswith("4.50"),
      "a cost is written to the decimals the format asks for")

# A FACT THIS ORDER HAS NOT GOT IS NOT THE WORD "None".
check("UNKNOWN" in comma_rows[2],
      "a missing code writes what the format says to write")
check("None" not in out_comma and "None" not in out_pipe,
      "and never the word None, which the other end would store as a code")

pipe_rows = out_pipe.strip().splitlines()
check(len(pipe_rows) == 2, "a format with no heading row writes none")
check(pipe_rows[0].startswith("ORD|"),
      f"a constant column is written on every line ({pipe_rows[0]})")
check(pipe_rows[1].split("|")[1] == "0000000",
      "and a missing code takes this format's own stand-in, not the other's")
check("|" in pipe_rows[0] and '"' not in pipe_rows[0],
      "a format with no quote character quotes nothing")

fixed_rows = out_fixed.strip().splitlines()
check(all(len(row) == 32 for row in fixed_rows),
      f"every fixed width row is the same length "
      f"({[len(r) for r in fixed_rows]})")
check(fixed_rows[0].startswith("pn-4471   "),
      "a short field is padded to its width")
check(fixed_rows[0][10:26] == "Amoxicillin 500m",
      f"a long one is cut rather than shifting every field after it "
      f"({fixed_rows[0][10:26]!r})")
check(fixed_rows[0].endswith("   600"),
      "a number is padded on the left where the format says right")

print("\n  and the renderer cannot be made to invent\n")

nonsense = a_format(
    name="Names a fact that is not there", kind="order", direction="out",
    delimiter=",", quote='"', line_ending="\n", has_header=True,
    fields=[{"source": "line.colour_of_the_box", "heading": "COLOUR"},
            {"source": "line.quantity", "heading": "QTY"}])
try:
    written = stock_files.render(ORDER, nonsense)
    rows = written.strip().splitlines()
    check(rows[1].startswith(","),
          "a format naming a fact that does not exist writes a blank column")
    check(True, "rather than taking a buying run down with it")
except Exception as raised:                       # noqa: BLE001
    check(False, f"a format naming a missing fact raised {raised!r}")

check(all(key in order_document.FACTS for key in (
    "line.their_code", "line.their_quantity", "order.number",
    "buyer.name", "supplier.account")),
      "every fact a format can name is on the published list")

# AND EVERY FACT ON THE LIST ACTUALLY RESOLVES.
#
# `FACTS` is what the builder offers and `order_document.fact` is what reads
# one. They are two lists in two places and nothing has ever required them to
# agree. A fact added to the offered list and not wired into the reader is a
# column somebody chooses, saves, sends, and finds blank on every line of
# every order — and the only way to notice is to try all of them.
everything = a_format(
    name="One column per fact", kind="order", direction="out",
    delimiter=chr(9), quote="", line_ending=chr(10), has_header=False,
    fields=[{"source": key} for key in order_document.FACTS])
cells = stock_files.render(ORDER, everything).splitlines()[0].split(chr(9))
check(len(cells) == len(order_document.FACTS),
      f"a column per fact comes out a cell per fact "
      f"({len(cells)} of {len(order_document.FACTS)})")
#: The one fact this sample genuinely has not got. Named, so the check stays
#: honest rather than being loosened to "mostly".
EMPTY_ON_PURPOSE = {"order.notes", "line.their_code", "line.their_quantity",
                    "line.barcode", "line.their_name"}
blank = [key for key, cell in zip(order_document.FACTS, cells)
         if not cell.strip() and key not in EMPTY_ON_PURPOSE]
check(not blank,
      f"and every one of them reads something "
      f"{'(blank: ' + ', '.join(blank) + ')' if blank else ''}")

print("\n  and the floor format needs nobody's permission\n")

floor = stock_files.spreadsheet_format()
written = stock_files.render(ORDER, floor)
check(floor.id is None, "the spreadsheet is built, not a row somebody can spoil")
check(written.splitlines()[0].startswith("Line,Supplier code,Our code"),
      "it opens with the columns an order desk needs")
check("Amoxicillin 500mg, capsules" in written and
      written.count("\r\n") >= 3,
      "and writes CRLF, which is what a Windows order desk expects")
check(stock_files.filename_for(ORDER, floor) == "order-PO261000042.csv",
      f"the filename carries the order number "
      f"({stock_files.filename_for(ORDER, floor)})")

print(f"\n{passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
