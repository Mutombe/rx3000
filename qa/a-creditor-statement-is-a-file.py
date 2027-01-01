"""A creditor statement comes back as a PDF, and the window is on the face of it.

WHY THIS GUARD EXISTS

Pressing Statement on a supplier used to fetch the account as data, render it
to HTML in the browser, and open a print window. Asked to stop, in these
words: "when i click the statement button i need it to download the pdf no
print it".

The request is right about what the document is for. Nobody walks a creditor
statement to a counter; it is attached to an email querying the wholesaler's
own statement, weeks after the period it covers. Printing it so it can be
saved as a PDF is two steps and a guess at which of the machine's printers is
the PDF one - and on a till running the desktop shell there is no such
printer, so on the machines this product actually runs on there was no route
to the file at all.

THE PART THAT IS WORTH GUARDING IS NOT THE BUTTON. It is the second line of
the document. `creditor_statement.statement()` takes `since` and `upto`, and
a statement that silently drops everything before a date somebody typed into
a filter is the most dangerous document this product can produce, because it
looks complete and it balances. So the window is printed on the page, and the
balance brought forward is printed under it, and this checks both are there
and that the ledger ties.

    python -E qa/a-creditor-statement-is-a-file.py
    python -E qa/a-creditor-statement-is-a-file.py --plant
"""
import pathlib
import re
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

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


#: A statement shaped exactly as `creditor_statement.statement()` returns one,
#: so the builder is exercised without a database behind it.
SAID = {
    "supplier": "A WHOLESALER", "supplier_id": 9, "account_code": "CR0009",
    "contact": "Somebody", "phone": "0242 000 000", "email": "a@b.cd",
    "from": date(2026, 11, 15), "to": date(2026, 12, 31),
    "brought_forward": 2582.50,
    "lines": [
        {"date": date(2026, 11, 22), "reference": "TT-7741",
         "description": "Payment received with thanks",
         "debit": None, "credit": 1840.50, "balance": 742.00},
        {"date": date(2026, 11, 28), "reference": "INV-90233",
         "description": "Invoice",
         "debit": 2310.75, "credit": None, "balance": 3052.75},
    ],
    "debits": 2310.75, "credits": 1840.50, "closing": 3052.75,
    "ageing": [{"label": "30 days", "value": 742.00},
               {"label": "Current", "value": 2310.75}],
    "amount_due": 3052.75,
}

planting = "--plant" in sys.argv
print(__doc__.strip().split("\n")[0])
print()

# ------------------------------------------------------------- the screen
WEB = ROOT / "frontend" / "src" / "pages" / "SupplierDetail.tsx"
screen = WEB.read_text(encoding="utf-8")
check("the supplier record no longer prints the statement",
      "printDocument" not in screen,
      "the print dialogue is back, so the till has no route to the file")
check("it asks the server for statement.pdf",
      "statement.pdf" in screen, "nothing on the screen fetches the file")
check("and it saves it through the downloads route, which carries the token",
      "fetchFile(" in screen,
      "an anchor or window.open cannot authenticate, so it would 401")

# ------------------------------------------------------------- the route
router = (ROOT / "backend" / "app" / "routers"
          / "payables_router.py").read_text(encoding="utf-8")
check("the API serves it as an attachment, not inline",
      '@router.get("/suppliers/{supplier_id}/statement.pdf")' in router
      and "attachment; filename=" in router
      and 'media_type="application/pdf"' in router,
      "the endpoint is missing, or it is not offered as a file")
check("it takes the same window the screen offers",
      re.search(r"statement\.pdf.*?\n.*?since: date \| None", router,
                re.S) is not None,
      "the period cannot be narrowed, so only the whole account is sendable")

# ------------------------------------------------------------- the document
from app.services import creditor_statement_pdf  # noqa: E402

if planting:
    # A PLANT ON THE DOCUMENT ITSELF. The failure being guarded against is a
    # statement that looks complete and is not, so the plant is the omission:
    # the brought-forward left off the page.
    print()
    print("  PLANT: the statement is built without its brought-forward")
    SAID = {**SAID, "brought_forward": None}

pdf = creditor_statement_pdf.build(SAID, pharmacy="A PHARMACY",
                                   printed_by="Somebody")
check("it builds real PDF bytes",
      pdf[:5] == b"%PDF-" and len(pdf) > 3000,
      f"{len(pdf)} bytes, starting {pdf[:8]!r}")

try:
    import fitz
    words = "\n".join(p.get_text() for p in fitz.open("pdf", pdf))
except ImportError:                                  # pragma: no cover
    words = ""
    check("PyMuPDF is available to read the page back", False,
          "install it, or this guard only proves the bytes are a PDF")

if words:
    check("the page says which window it covers",
          "15 Nov 2026" in words and "31 Dec 2026" in words,
          "a statement whose period is not on it cannot be tied to anything")
    check("the balance brought forward is on it",
          "2,582.50" in words and "brought forward" in words.lower(),
          "every movement before the window is missing with nothing said")
    check("the ledger ties from the brought-forward to the closing balance",
          abs((2582.50 + SAID["debits"] - SAID["credits"])
              - SAID["closing"]) < 0.005 and "3,052.75" in words,
          "the closing balance does not follow from what is printed above it")
    check("the ageing is on it",
          "How old it is" in words,
          "'this is ninety days old' is a different conversation from "
          "'this is outstanding'")

print(f"\n  {passed} passed, {failed} failed\n")
sys.exit(1 if failed else 0)
