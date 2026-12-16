"""An account statement as a file, because it is sent rather than handed over.

WHY A FILE AND NOT A PRINT DIALOGUE

The product could already print this statement, and printing is the right
answer when somebody is standing at the counter. It is the wrong answer for
the thing an account statement is actually for: a hospital's accounts office
reads it, three weeks later, in another building. What the pharmacy needs to
do is attach it to an email, and "print it, then scan it back in" is not a
workflow - it is what people do when the software has not given them the
file.

So this renders the same statement to PDF bytes. Deliberately the same
document as the printed one in its content, and deliberately generated on
the server rather than in the browser: the figures are the server's, the
letterhead is the pharmacy's registered one, and a statement a payer disputes
should be reproducible from the data rather than from whatever a till's
browser happened to draw that afternoon.

WHAT IS ON IT, AND WHY

Every unpaid bill, never a single closing figure. "You owe 4,312.80" is
unanswerable: the office cannot tick it against their own ledger, so the
query comes back as "send us the detail" and a month goes by.

The ageing, because "this is ninety days old" is a different conversation
from "this is outstanding", and the pharmacy has to be able to say it and be
right.

Money paid in advance as its own line, never netted off. A payer who has
handed over more than they owed is entitled to see the pharmacy admitting it
holds their money; a reader who cannot see why your figure differs from
theirs assumes the difference is in your favour, because it usually is.

Anything carried in from the previous system as its own line too, with the
date it was true. CareXpress came across with 91,531.59 already on 99
accounts and no invoice here behind any of it, so a statement that silently
mixed it in with bills raised in this product would be asking a payer to
accept a figure nothing on the page explains.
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
#: The medicines under a bill. Quieter than the invoice they explain:
#: a detail line in the same weight as its bill reads as another bill.
SOFT = brand.colors.HexColor("#5b6070")
#: How many carried-over transactions a statement prints. One account
#: holds 1,850 of them and this is a document somebody reads; the
#: Excel export carries every row for an office that wants them all.
LEDGER_ROWS = 40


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
        # NOT A DASH, AND NOT A GUESS. A date this could not read is said in
        # words; an empty cell on a statement is read as "no date" and then
        # argued about.
        return said or "no date recorded"


def _grid(rows: list[list], widths: list[float], *,
          right_from: int = 1) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (right_from, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, LINE),
        ("LINEBELOW", (0, 1), (-1, -2), 0.25, LINE),
        ("BACKGROUND", (0, 0), (-1, 0), WASH),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def build(said: dict, *, pharmacy: str, printed_by: str = "") -> bytes:
    """Render what `accounts_router.statement` returned, to PDF bytes.

    Nothing is recomputed here. Every figure on the page is one the endpoint
    worked out, for the reason the cash-up sheet gives for the same rule: two
    arrangements of one calculation is how a document comes to disagree with
    the system that produced it.
    """
    st = brand.styles()
    account = dict(said.get("account") or {})
    name = account.get("name") or "Account"
    number = account.get("account_number") or ""
    buf = io.BytesIO()

    def furniture(canvas, d):
        brand.letterhead(
            canvas, d, kind="Statement of account",
            stamp=f"{name}" + (f" · {number}" if number else ""),
            footer_left=pharmacy,
            footer_right="Every unpaid bill is listed. Queries to the "
                         "pharmacy's accounts office.")

    doc = BaseDocTemplate(
        buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=32 * mm, bottomMargin=20 * mm,
        title=f"{pharmacy}, statement for {name}", author=pharmacy)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
                  id="body", showBoundary=0)
    doc.addPageTemplates([PageTemplate(id="all", frames=[frame],
                                       onPage=furniture)])

    flow: list = []
    owed = float(said.get("owed") or 0.0)
    credit = float(said.get("credit") or 0.0)
    net = float(said.get("net") or owed - credit)

    flow.append(Paragraph(
        f"As at {_day(datetime.utcnow())}, this account owes "
        f"<b>{_money(owed)}</b>."
        + (f" The pharmacy also holds <b>{_money(credit)}</b> paid in advance,"
           f" leaving <b>{_money(net)}</b> due."
           if credit > 0.005 else ""),
        st["body"]))
    flow.append(Spacer(1, 6 * mm))

    # ---------------------------------------------------------- the ageing
    buckets = dict(said.get("buckets") or {})
    flow.append(Paragraph("How old it is", st["section"]))
    flow.append(Spacer(1, 2 * mm))
    flow.append(_grid(
        [["Under 30 days", "30 to 59", "60 to 89", "90 to 119",
          "120 and over"],
         [_money(buckets.get("current")), _money(buckets.get("30")),
          _money(buckets.get("60")), _money(buckets.get("90")),
          _money(buckets.get("older"))]],
        [doc.width / 5] * 5, right_from=0))
    flow.append(Spacer(1, 6 * mm))

    # ------------------------------------------------- carried from before
    brought = said.get("brought_forward")
    if brought:
        flow.append(Paragraph("Carried over from the previous system",
                              st["section"]))
        flow.append(Spacer(1, 2 * mm))
        # THE ROW'S OWN NOTE IS NOT PRINTED. It is the pharmacy's record of
        # where the figure came from and how confident it was - "bf+current
        # only; account A36 in the previous system" - which is exactly right
        # on the staff screen and reads as jargon to a hospital's accounts
        # office. What a payer needs is the amount and the date, which are
        # both here.
        flow.append(Paragraph(
            f"<b>{_money(brought.get('total'))}</b> of the figure above was "
            f"already owed on this account when it came across on "
            f"{_day(brought.get('as_at'))}, and has no invoice in this "
            f"system behind it. It is shown here rather than mixed in with "
            f"the bills below, so that both can be checked separately.",
            st["body"]))
        flow.append(Spacer(1, 6 * mm))

    # ------------------------------------------------------ the bills
    # THE PREVIOUS SYSTEM'S LEDGER, BEFORE THIS ONE'S BILLS.
    #
    # Oldest first, so the whole account reads as one history in date order
    # rather than a cliff at the day the pharmacy changed software. Asked
    # for by name: the carried-over figure had to be seen in detail too, not
    # only the part raised here.
    #
    # Capped, because one of these accounts carries 1,850 transactions and a
    # statement is handed to a person. The cap SAYS so, and the figure under
    # it is every row, not the shown ones - a total computed from a capped
    # list is simply wrong.
    before = list(said.get("before") or [])
    if before:
        flow.append(Paragraph("Before this system", st["section"]))
        flow.append(Spacer(1, 2 * mm))
        shown = before[-LEDGER_ROWS:]
        if len(before) > len(shown):
            flow.append(Paragraph(
                f"{len(before):,} transactions were carried over from the "
                f"previous system, from "
                f"{_day(before[0].get('happened_at'))}. The most recent "
                f"{len(shown)} are listed; the figure beneath them is all "
                f"{len(before):,}.", st["body"]))
            flow.append(Spacer(1, 2 * mm))
        rows: list[list] = [["Date", "Reference", "What", "", "Amount"]]
        detail: list[int] = []
        for one in shown:
            rows.append([
                _day(one.get("happened_at")),
                str(one.get("reference") or ""),
                {"PMT": "Payment received", "CRN": "Credit note"}.get(
                    str(one.get("kind")), "Invoice"),
                "",
                _money(one.get("amount")),
            ])
            for line in (one.get("items") or []):
                detail.append(len(rows))
                rows.append(["", f"{line.get('quantity')} \u00d7",
                             str(line.get("what") or ""), "",
                             _money(line.get("line_total"))])
        rows.append(["", "", "", "Carried over",
                     _money(said.get("before_total"))])
        table = _grid(rows, [doc.width * w for w in
                             (0.17, 0.20, 0.33, 0.15, 0.15)], right_from=3)
        style = [
            ("LINEABOVE", (0, len(rows) - 1), (-1, len(rows) - 1), 0.6, LINE),
            ("FONTNAME", (3, len(rows) - 1), (-1, len(rows) - 1),
             "Manrope-Bold"),
        ]
        for at in detail:
            style.append(("TEXTCOLOR", (0, at), (-1, at), SOFT))
            style.append(("FONTSIZE", (0, at), (-1, at), 7.6))
            style.append(("TOPPADDING", (0, at), (-1, at), 0.6))
            style.append(("BOTTOMPADDING", (0, at), (-1, at), 0.6))
        table.setStyle(TableStyle(style))
        flow.append(table)
        flow.append(Spacer(1, 6 * mm))

    items = list(said.get("items") or [])
    flow.append(Paragraph("Bills outstanding", st["section"]))
    flow.append(Spacer(1, 2 * mm))
    if items:
        # WHAT WAS TAKEN, UNDER THE BILL THAT BILLED IT.
        #
        # A statement of invoice totals answers "how much" and not "for
        # what". The person this is handed to is an accounts office that has
        # to agree it before paying, and "RX-1183, 412.50" is not something
        # anybody can check against their own records - three named medicines
        # with quantities is. Asked for by name: the line by line of what was
        # taken on credit, to give to the customer.
        #
        # Indented under their bill rather than in a table of their own, so
        # the document still reads as a list of invoices with a total at the
        # bottom, which is the shape an accounts office expects.
        rows: list[list] = [["Bill", "Raised", "For", "Age", "Owed"]]
        detail: list[int] = []
        for bill in items:
            rows.append([
                str(bill.get("sale_number") or ""),
                _day(bill.get("created_at")),
                str(bill.get("patient") or ""),
                (f"{bill.get('days')} days"
                 + (", past terms" if bill.get("overdue") else "")),
                _money(bill.get("owed")),
            ])
            for line in (bill.get("items") or []):
                detail.append(len(rows))
                took = line.get("quantity")
                rows.append([
                    "",
                    f"{took} \u00d7",
                    str(line.get("what") or ""),
                    (f"at {_money(line.get('unit_price'))}"
                     + (f", {line.get('returned')} returned"
                        if line.get("returned") else "")),
                    _money(line.get("line_total")),
                ])
        rows.append(["", "", "", "Total", _money(
            sum(float(b.get("owed") or 0.0) for b in items))])
        table = _grid(rows, [doc.width * w for w in
                             (0.20, 0.17, 0.30, 0.18, 0.15)], right_from=3)
        style = [
            ("LINEABOVE", (0, len(rows) - 1), (-1, len(rows) - 1), 0.6, LINE),
            ("FONTNAME", (3, len(rows) - 1), (-1, len(rows) - 1),
             "Manrope-Bold"),
        ]
        # QUIETER THAN THE BILL ABOVE THEM. These explain a figure; they are
        # not figures to be settled, and a detail line in the same weight as
        # its invoice reads as another invoice.
        for at in detail:
            style.append(("TEXTCOLOR", (0, at), (-1, at), SOFT))
            style.append(("FONTSIZE", (0, at), (-1, at), 7.6))
            style.append(("TOPPADDING", (0, at), (-1, at), 0.6))
            style.append(("BOTTOMPADDING", (0, at), (-1, at), 0.6))
        table.setStyle(TableStyle(style))
        flow.append(table)
    else:
        flow.append(Paragraph(
            "Every bill raised on this account has been paid."
            + (" The balance above is what was carried over."
               if brought else ""),
            st["body"]))
    flow.append(Spacer(1, 6 * mm))

    # ------------------------------------------------------- what was paid
    payments = list(said.get("payments") or [])
    if payments:
        flow.append(Paragraph("Payments received", st["section"]))
        flow.append(Spacer(1, 2 * mm))
        rows = [["Receipt", "Taken", "Reference", "Amount"]]
        for paid in payments[:40]:
            rows.append([
                str(paid.get("reference_no") or ""),
                _day(paid.get("taken_at")),
                str(paid.get("reference") or paid.get("instrument") or ""),
                _money(paid.get("amount"))
                + (f" {paid.get('currency_code')}"
                   if paid.get("currency_code")
                   and paid.get("currency_code") != "USD" else ""),
            ])
        flow.append(_grid(rows, [doc.width * w for w in
                                 (0.24, 0.20, 0.34, 0.22)], right_from=3))
        flow.append(Spacer(1, 6 * mm))

    if printed_by:
        flow.append(Paragraph(
            f"Prepared by {printed_by}.", st["small"]))

    doc.build(flow)
    return buf.getvalue()
