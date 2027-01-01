"""A creditor statement as a file, because it is sent rather than printed.

WHY THIS EXISTS BESIDE THE PRINT BUTTON

The screen could already put this statement in front of a print dialogue, and
a print dialogue is the right answer when somebody is standing at a counter
with a sheet of paper in their hand. It is the wrong answer for what a
creditor statement is actually for.

A pharmacy queries a wholesaler's account by email. It attaches its own
statement beside theirs and says "these two lines are not on ours". Asked for
in exactly those terms: when the Statement button is pressed the thing wanted
is the file, not the printer. "Print it, then save it as a PDF from the
dialogue" is two steps and a guess at which of the browser's printers is the
PDF one, and on a till running the desktop shell there is no such printer at
all -- the WebView's print path has no save-as-PDF target -- so the only
people it worked for were the ones using a browser.

`account_statement_pdf` makes the same argument for the debtor side and is
the document this is modelled on. Deliberately built on the SERVER rather
than in the browser, for the reason that one gives: the figures are the
server's, the letterhead is the pharmacy's registered one, and a statement a
wholesaler disputes should be reproducible from the data rather than from
whatever a till's browser happened to draw that afternoon.

NOTHING IS RECOMPUTED HERE. Every figure on the page is one
`creditor_statement.statement()` worked out, which is the same call the screen
reads. Two arrangements of one calculation is how a document comes to
disagree with the system that produced it.

WHAT IS ON IT, AND WHY

The balance brought forward, then every movement in the window, then the
closing balance -- a running ledger rather than a single figure. "You are
owed 4,312.80" is unanswerable: the wholesaler's accounts clerk cannot tick
it against their own ledger, so the query comes back as "send us the detail"
and a fortnight goes by.

The ageing, because "this is ninety days old" is a different conversation
from "this is outstanding", and the pharmacy has to be able to hold its end
of it.

And the window it covers, said in words at the top. A statement that silently
omits everything before a date somebody typed into a filter is the single
most dangerous document this product can produce, because it looks complete.
"""
from __future__ import annotations

import io
from datetime import date, datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

from . import brand

LINE = brand.colors.HexColor("#c9ccd4")
WASH = brand.colors.HexColor("#f2f3f6")
#: How many movements a statement prints. A two-year account runs to
#: hundreds and this is a document somebody reads; the window is the
#: instrument for narrowing it, and the screen says so.
LEDGER_ROWS = 120


def _money(value) -> str:
    try:
        return f"{float(value or 0.0):,.2f}"
    except (TypeError, ValueError):
        return "0.00"


def _day(raw) -> str:
    if isinstance(raw, datetime):
        return raw.strftime("%d %b %Y")
    if isinstance(raw, date):
        return raw.strftime("%d %b %Y")
    said = str(raw or "")[:10]
    try:
        return datetime.strptime(said, "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        # NOT A DASH, AND NOT A GUESS. A date this could not read says so,
        # which is the house rule `never-a-dash-for-missing-data` states.
        return said or "No date"


def _grid(rows: list[list], widths: list[float], *,
          right_from: int = 1, strong_last: bool = False,
          opening_row: bool = False) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (right_from, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, LINE),
        ("LINEBELOW", (0, 1), (-1, -2), 0.25, LINE),
        ("BACKGROUND", (0, 0), (-1, 0), WASH),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    if opening_row:
        # The brought-forward is furniture, not a movement: it is the only
        # line on the page nobody can open an invoice behind.
        style.append(("BACKGROUND", (0, 1), (-1, 1), WASH))
    if strong_last:
        style.append(("LINEABOVE", (0, -1), (-1, -1), 0.6, LINE))
        style.append(("BACKGROUND", (0, -1), (-1, -1), WASH))
    table.setStyle(TableStyle(style))
    return table


def build(said: dict, *, pharmacy: str, printed_by: str = "") -> bytes:
    """Render what `creditor_statement.statement` returned, to PDF bytes."""
    st = brand.styles()
    name = said.get("supplier") or "Supplier"
    account = said.get("account_code") or ""
    buf = io.BytesIO()

    def furniture(canvas, d):
        brand.letterhead(
            canvas, d, kind="Statement of account",
            stamp=f"{name}" + (f" \u00b7 {account}" if account else ""),
            footer_left=pharmacy,
            footer_right="Please quote the account reference above on every "
                         "remittance.")

    doc = BaseDocTemplate(
        buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=32 * mm, bottomMargin=20 * mm,
        title=f"{pharmacy}, statement for {name}", author=pharmacy)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
                  id="body", showBoundary=0)
    doc.addPageTemplates([PageTemplate(id="all", frames=[frame],
                                       onPage=furniture)])

    flow: list = []

    # ------------------------------------------------------- who, and when
    #
    # THE WINDOW IS STATED BEFORE THE FIGURES. A reader who does not know
    # what period they are holding cannot tie it to anything, and the screen
    # lets anybody narrow it to a fortnight.
    to_whom = [x for x in (said.get("contact"), said.get("phone"),
                           said.get("email")) if x]
    flow.append(Paragraph(f"<b>{name}</b>", st["strong"]))
    if to_whom:
        flow.append(Paragraph(" \u00b7 ".join(str(x) for x in to_whom),
                              st["small"]))
    flow.append(Spacer(1, 3 * mm))
    flow.append(Paragraph(
        f"Movements from {_day(said.get('from'))} to "
        f"{_day(said.get('to'))}. The balance on this account is "
        f"<b>{_money(said.get('amount_due'))}</b>.",
        st["body"]))
    flow.append(Spacer(1, 6 * mm))

    # ------------------------------------------------------------ the ageing
    ageing = list(said.get("ageing") or [])
    if ageing:
        flow.append(Paragraph("How old it is", st["section"]))
        flow.append(Spacer(1, 2 * mm))
        flow.append(_grid(
            [[str(a.get("label") or "") for a in ageing],
             [_money(a.get("value")) for a in ageing]],
            [doc.width / len(ageing)] * len(ageing), right_from=0))
        flow.append(Spacer(1, 6 * mm))

    # ----------------------------------------------------------- the ledger
    lines = list(said.get("lines") or [])
    flow.append(Paragraph("The account, movement by movement", st["section"]))
    flow.append(Spacer(1, 2 * mm))

    rows = [["Date", "Reference", "Description", "Debit", "Credit", "Balance"]]
    rows.append(["", "", "Balance brought forward", "", "",
                 _money(said.get("brought_forward"))])
    for line in lines[:LEDGER_ROWS]:
        rows.append([
            _day(line.get("date")),
            str(line.get("reference") or ""),
            str(line.get("description") or ""),
            "" if line.get("debit") is None else _money(line.get("debit")),
            "" if line.get("credit") is None else _money(line.get("credit")),
            _money(line.get("balance")),
        ])
    rows.append(["", "", "Closing balance",
                 _money(said.get("debits")), _money(said.get("credits")),
                 _money(said.get("closing"))])
    flow.append(_grid(
        rows,
        [doc.width * w for w in (0.15, 0.19, 0.30, 0.12, 0.12, 0.12)],
        right_from=3, strong_last=True, opening_row=True))

    if len(lines) > LEDGER_ROWS:
        flow.append(Spacer(1, 2 * mm))
        # SAID, NOT SILENTLY DROPPED. A statement that stops at a hundred and
        # twenty lines without admitting it is a statement that does not add
        # up, and the reader will be the one who discovers that.
        flow.append(Paragraph(
            f"{len(lines) - LEDGER_ROWS} further movement(s) fall in this "
            f"period and are not printed here. Narrow the period to see "
            f"them.", st["warn"]))
    flow.append(Spacer(1, 6 * mm))

    if printed_by:
        flow.append(Paragraph(f"Prepared by {printed_by}.", st["small"]))

    doc.build(flow)
    return buf.getvalue()
