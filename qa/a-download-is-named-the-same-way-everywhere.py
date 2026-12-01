"""Every file a pharmacy downloads is named the same way.

WHY THIS GUARD EXISTS

Asked for directly: *"all exported files should have title cases for each word
and dashes, together with the date and pharmacy branch name"*. Three
requirements, and the product met none of them twice in a row. A folder with
one of each download in it read like four different programs had written them:

    Payment mix - 01 Nov 2026 to 30 Nov 2026 - Care Xpress Chinamano.xlsx
    unpaid-scripts-20261201.xlsx
    cash-up-run-412.pdf
    claims-reconciliation-20261201.xlsx

Three casings, two separators, and only one of the four naming the branch at
all. A pharmacist mailing these to a funder has to rename them by hand.

WHAT IS CHECKED

1. `export_name.export_filename` does what it says: Title Case, dashes, the
   branch, and a date.
2. The small words stay down in the middle of a name and come up at the ends,
   so it reads as a title rather than as shouting.
3. An initialism keeps its own spelling - "VAT", never "Vat".
4. A branch whose name contains digits still gets a date. This is the bug the
   first version shipped with: the check for "does the name already say when"
   read the 5000 in "RX5000 Pharmacy Central" as a year, and every file from
   that pharmacy came out undated.
5. No router hand-rolls a `Content-Disposition` filename any more, with the
   deliberate exceptions named below.
6. `report_doc.filename` routes through the shared namer rather than keeping
   its own second opinion.

WHAT IS DELIBERATELY NOT RENAMED, AND MUST NOT BE

`claim-copy-CLM....pdf` is not a download. It is the file UPLOADED to NH263 as
a claim's supporting document; its name is part of what they receive and what
we quote back when a document has to be re-offered. Renaming it is a change to
a live funder integration wearing a cosmetic sweep's clothes. The same goes for
a stored document served under its own name, and for an order format whose
filename a supplier agreed to.

So those three are listed here by name. The point of listing them is that an
exception somebody adds later has to be written down next to the reason,
instead of the rule quietly being abandoned.

    python qa/a-download-is-named-the-same-way-everywhere.py [--plant]
"""
from __future__ import annotations

import datetime as dt
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

PLANT = "--plant" in sys.argv

from app.services import export_name  # noqa: E402

if PLANT:
    # THE PLANT: go back to the fault that shipped - test the WHOLE stem,
    # branch included, for a year. Any four digits then read as one, so a
    # pharmacy with a number in its name loses the date from every file it
    # ever exports, which is the one thing the name is here to carry.
    #
    # It has to replace the function rather than just `_YEAR`, because the
    # fix was not the pattern on its own: it was testing the parts instead of
    # the stem. A plant that only loosens the pattern leaves the fixed
    # arrangement in place and passes, which is the shape of guard that sits
    # green over a broken product.
    def _as_it_was(*parts, extension, branch="", when=None, limit=150):
        bits = [export_name.titled(export_name._BAD.sub(" ", str(p)))
                for p in parts if p and str(p).strip()]
        if branch:
            bits.append(export_name.titled(export_name._BAD.sub(" ", str(branch))))
        stem = "-".join(b for b in bits if b)
        if not re.search(r"\d{4}", stem):          # the whole stem, as before
            day = when or dt.date.today()
            stem = f"{stem}-{day:%d-%b-%Y}" if stem else f"{day:%d-%b-%Y}"
        stem = re.sub(r"-{2,}", "-", stem).strip("-. ")[:limit].strip("-. ")
        return f"{stem or 'Export'}.{extension}"

    export_name.export_filename = _as_it_was

passed = failed = 0


def check(said, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")


name = export_name.export_filename  # after any plant

# ---- 1. the shape ------------------------------------------------------
got = name("payment mix", extension="xlsx", branch="Care Xpress Chinamano",
           when=dt.date(2026, 12, 1))
check("a download is Title Case, dashed, with the branch and the date",
      got == "Payment-Mix-Care-Xpress-Chinamano-01-Dec-2026.xlsx", got)

check("no spaces survive in a filename", " " not in got, got)

# ---- 2. the small words ------------------------------------------------
got = name("what funders owe", "codes to decide", extension="csv")
check("a small word stays down in the middle", "-to-Decide" in got, got)
got = name("to follows", extension="csv")
check("and comes up when it starts the name", got.startswith("To-Follows"), got)

# ---- 3. an initialism keeps its spelling -------------------------------
got = name("VAT return", "Nov 2026", extension="pdf")
check("an initialism is not re-cased", got.startswith("VAT-Return"), got)

# ---- 4. the bug that shipped -------------------------------------------
got = name("claims reconciliation", extension="xlsx",
           branch="RX5000 Pharmacy Central", when=dt.date(2026, 12, 1))
check("a branch with digits in its name still gets a date",
      got.endswith("-01-Dec-2026.xlsx"), got)

# A name that genuinely says when it is about does NOT get a second date.
got = name("payment mix", "01 Nov 2026 to 30 Nov 2026", extension="xlsx",
           branch="Care Xpress Chinamano")
#    Counting the year is the wrong test and was wrong here first: the period
#    "01 Nov 2026 to 30 Nov 2026" contains it twice all by itself. What
#    matters is that nothing was APPENDED, so the name ends on the branch.
check("a name that already states its period is not dated again",
      got.endswith("Care-Xpress-Chinamano.xlsx"), got)

# ---- 5. nobody hand-rolls a filename any more --------------------------
#: file -> why its own filename is correct and must stay
ALLOWED = {
    "claim_switch.py": "the document UPLOADED to NH263",
    "prescriptions_router.py": "the claim copy that mirrors the NH263 upload",
    "compliance_router.py": "a stored document served under its own name",
    "stock_files.py": "an order format whose name a supplier agreed to",
    "quotations_router.py": "a quotation's own numbered name",
    "accounts_router.py": "a statement named for the account it is for",
}
LITERAL = re.compile(r'filename="[a-z][a-z0-9-]*[-.]')
offenders = []
for f in sorted((ROOT / "backend" / "app").rglob("*.py")):
    if "__pycache__" in f.parts:
        continue
    for i, line in enumerate(f.read_text(encoding="utf-8").split("\n"), 1):
        if LITERAL.search(line) and f.name not in ALLOWED:
            offenders.append(f"{f.relative_to(ROOT)}:{i}")
check("no router writes its own lower-case filename",
      not offenders, f"{len(offenders)}: " + ", ".join(offenders[:6]))

# ---- 6. one namer, not two ---------------------------------------------
doc = (ROOT / "backend/app/services/report_doc.py").read_text(encoding="utf-8")
check("report_doc defers to the shared namer",
      "export_name.export_filename" in doc
      and '" - ".join' not in doc.split("def filename")[1][:3000])

print(f"\n  {passed} passed, {failed} failed\n")
if PLANT:
    print("  (--plant: a branch with digits in its name should lose its date)")
sys.exit(1 if failed else 0)
