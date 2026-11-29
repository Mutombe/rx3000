"""Every export, in every format it offers, actually produces a file.

WHAT THIS IS FOR

"Export as PDF" on the dispensing history answered 500. What the pharmacist
saw was "Something went wrong at our end", which tells them nothing and
leaves them without the one file a scheme audit is answered from.

The cause was a column called `collected`. In a cash-up that is money; on a
dispensing it is a timestamp. `dataset_doc` asked the column's NAME what sort
of thing it held before it looked at the values, decided it was money,
decided money totals, and ran `float()` over a column of datetimes. CSV and
Excel were fine, because neither of them totals anything - so the fault was
in exactly one of the three buttons, and only on the datasets where a date
happens to be called something that sounds like an amount.

That is not a thing anybody finds by reading. It is found by pressing all
three buttons on all twenty-eight datasets, which is what this does.

AND THE HEADERS

A table of fourteen columns had no room to set every header on one line, and
the renderer broke the words themselves: "Quan / tity", "Signe / d for",
"Ratin / g". A reader finds a column by its name, and a name broken down the
middle is not a name. Wrapping BETWEEN words is fine and expected. So this
also measures every column of every export against its own longest header
word.

Run:    python -E qa/an-export-leaves-the-building.py
Plant:  python -E qa/an-export-leaves-the-building.py --plant
"""
import os
import sys
import traceback

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

# A SCRATCH DATABASE, BEFORE THE APP IS IMPORTED. The models bind their engine
# at import time, so a DATABASE_URL set afterwards is set too late. This reads
# only, but it reads whichever database the developer happens to have.
os.environ.setdefault(
    "DATABASE_URL",
    "sqlite:///" + os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "backend", "rx3000.db")))

from app import database, tenancy  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.services import brand, dataset_doc, report_doc  # noqa: E402
from app.routers import dispensing_extras_router as sheets  # noqa: E402
from reportlab.lib.pagesizes import A4, landscape  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402

PLANTING = "--plant" in sys.argv

#: What `data_table` pads a cell by, left plus right.
PADDING = 12
#: The widest measure a document uses, which is the landscape page.
WIDEST = landscape(A4)[0] - 2 * 36


def planted():
    """The fault as it shipped, both halves of it.

    The name believed over the values is what picked the wrong column; the
    strict `float()` over that column is what turned a wrong guess into a
    500. Either one alone is survivable now - which is the point of fixing
    both - so planting one and watching nothing happen would prove nothing.
    """
    real = dataset_doc._kind

    def by_name_first(key, values):
        if key.lower() in dataset_doc.MONEY:
            return "money"
        return real(key, values)

    def unforgiving(rows, key):
        return round(sum(float(r.get(key) or 0) for r in rows), 2)

    dataset_doc._kind = by_name_first
    dataset_doc._added = unforgiving


def header_breaks(dataset, rows):
    """Columns whose longest header word will not fit the width given it."""
    if not rows:
        return []
    # WHAT THE PDF RENDERS, not the full column list. The CSV and the
    # XLSX carry every column and a header's width means nothing in a
    # spreadsheet; this check is about paper, so it measures the paper.
    report = dataset_doc.for_paper(dataset, rows)
    shown = report_doc._formatted(report, rows, symbol="$")
    measured = report_doc.measure_columns(report, shown, width=WIDEST)
    out = []
    for column, got in zip(report.columns, measured.widths):
        label = str(column.header or "")
        longest = max((pdfmetrics.stringWidth(w, "Manrope-Semibold", 8)
                       for w in label.split()), default=0.0)
        if got - PADDING < longest:
            out.append(f"{dataset}: “{label}” has {got - PADDING:.0f}pt "
                       f"for a word {longest:.0f}pt wide")
    return out


def main() -> int:
    if PLANTING:
        planted()
    brand.use_fonts()

    broke, cut, tried = [], [], 0
    seen_rows = {}
    with database.job_session() as db:
        tenancy.set_current_pharmacy(1)

        # The rows are captured on the way past rather than rebuilt here: a
        # second copy of how each dataset is assembled would be a second thing
        # to keep in step, and it is the real rows that carry the real types.
        real_document = dataset_doc.document

        def watching(name, rows, **rest):
            seen_rows[name] = rows
            return real_document(name, rows, **rest)

        dataset_doc.document = watching

        # WHAT A DATASET CANNOT BE ASKED FOR WITHOUT.
        #
        # Three of these refused every format and were counted as failures for
        # as long as this guard has existed, and the refusal was correct:
        # `account-ledger` is one account's movements and there is no such
        # thing as "all accounts' ledgers" - it answers "Which account? Pass a
        # code." So the guard was asserting that a question nobody can answer
        # gets answered.
        #
        # It is still worth exporting, so the guard now ASKS IT PROPERLY, with
        # a real code off the chart of accounts. That tests more than the old
        # version did, not less: the ledger export was never once built by
        # this sweep.
        needs = {}
        first_code = db.execute(
            text("SELECT code FROM accounts ORDER BY code LIMIT 1")).first()
        if first_code:
            needs["account-ledger"] = {"code": first_code[0]}
        else:
            # Said rather than skipped. A snapshot with no chart of accounts
            # is a fixture problem, and a silently unexercised export is how
            # this one stayed broken.
            print("  note: no accounts in this database, so the ledger "
                  "export is not exercised\n")

        try:
            for name in sorted(dataset_doc.CATALOGUE):
                extra = needs.get(name, {})
                for fmt in ("csv", "xlsx", "pdf"):
                    tried += 1
                    try:
                        sheets.export(dataset=name, format=fmt, db=db, **extra)
                    except Exception as e:                   # noqa: BLE001
                        broke.append(f"{name} as {fmt}: "
                                     f"{type(e).__name__}: {str(e)[:120]}")
                        if not PLANTING:
                            traceback.print_exc(limit=4)
        finally:
            dataset_doc.document = real_document

        for name, rows in seen_rows.items():
            cut.extend(header_breaks(name, rows))

    if PLANTING:
        caught = broke or cut
        print("ok  planted fault caught: " + (broke or cut)[0] if caught
              else "FAIL  the name was believed over the values and nothing "
                   "noticed")
        return 0 if caught else 1

    if not broke and not cut:
        print(f"ok  {tried} export(s) across {len(dataset_doc.CATALOGUE)} "
              f"dataset(s) all produced a file, and no column is narrower "
              f"than its own longest header word")
        return 0

    print(f"\nFAIL  {len(broke)} export(s) refused and "
          f"{len(cut)} header(s) would break a word\n")
    for line in broke + cut:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
