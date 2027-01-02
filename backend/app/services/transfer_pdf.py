# -*- coding: utf-8 -*-
"""An inter-branch transfer note, its receipt and its goods received
voucher, as files.

WHY THIS EXISTS WHEN THE SCREEN ALREADY PRINTS BOTH

Asked for in these words: "the transfer note should be downloadable not
printed, goes the same for the reciept".

`account_statement_pdf` already makes the argument and it is the same one
here: a document that can only be printed is a document somebody prints and
then scans back in to send it, and "print it and scan it back in" is not a
workflow - it is what people do when the software has not given them a file.
An IBT note travels with a driver between two shops and is argued about weeks
later in a third place. What the branches need is the file: to attach, to send
on, to keep.

WHAT IS NOT RECOMPUTED HERE

Nothing. Both builders take the dict `transfer_notes_router._shape` already
returned to the screen, and every figure on the page is one that endpoint
worked out. The reason is the one the cash-up sheet gives for the same rule:
two arrangements of one calculation is how a document comes to disagree with
the system that produced it. The only arithmetic below is the two totals the
printed note also does in the browser - the quantity sum and the nett - and
they are done from the same per-line figures.

THE COLUMN ORDER IS THEIRS, NOT A TIDIER ONE

Stock code, description, pack size, quantity, cost, retail, nett. It matches
`transferPaper.ts` deliberately: the two documents are the same document, and
a branch that receives the printed one on Monday and the file on Tuesday must
not have to read them differently. A column moved here to look better is a
column somebody has to hunt for while a driver waits.

A FIGURE THAT IS MISSING SAYS SO IN WORDS

`cost` and `retail` are null where a product carries no price, and a nought in
a money column reads as free. The printed note says "no price recorded"; so
does this. See `never-a-dash-for-missing-data` - the same rule the screens
follow.
"""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate,
                                Paragraph, Spacer, Table)

from . import brand

#: What a column is wide, in the order the branches read them. Millimetres,
#: and they add up to the A4 text width at these margins - reportlab will not
#: warn about a table that is wider than its frame, it will simply clip the
#: last column off every page.
NOTE_WIDTHS = (24, 56, 14, 14, 20, 20, 22)
RECEIPT_WIDTHS = (24, 54, 16, 18, 58)
GRV_WIDTHS = (22, 44, 24, 20, 14, 22, 24)


def _per_unit(value, pack_size) -> float | None:
    """A pack figure as a price for one, because the quantity is in ones.

    THIS IS A CORRECTION, NOT A REFINEMENT, AND IT WAS LIVE.

    `Product.cost_price` and `Product.unit_price` are PACK figures. Measured
    on CareXpress two independent ways and both say so to three decimal
    places: `cost_price / StockBatch.unit_cost` is the pack size on 5,090
    batches (pack 30 reads 31.4, pack 100 reads 131.8, pack 1000 reads
    1216.4 - the drift is price changes since, not a second basis), and
    `cost_price / SaleItem.unit_cost` is the pack size again on every pack
    size in the data. A transfer's quantity is in UNITS: the manifest it
    writes carries `StockBatch.unit_cost`, which is `cost_price` divided by
    the pack.

    So the note printed a pack cost in a column headed "Cost ea" and
    multiplied it by a unit quantity to get "Nett" - overstated by the pack
    size on every product that is not sold singly, which at CareXpress is a
    1,000-tablet line reading 1,216 times its worth. The heading was mine:
    "ea" was added to those two columns last week precisely to say what basis
    they were on, and it said the wrong one.

    None rather than nought where there is no price, because a nought in a
    money column reads as free. Pack size nought or missing is read as one:
    a product with no pack size is sold as it stands.
    """
    if value is None:
        return None
    pack = int(pack_size or 1) or 1
    return float(value) / pack


def _money(value) -> str:
    if value is None:
        return "no price recorded"
    return f"{float(value):,.2f}"


def _expiry(raw) -> str:
    """An expiry date, with no time of day on it.

    A batch expires on a date, not at a minute, and `_day` prints the hour
    because the things it was written for - a despatch, a count - happened at
    one. "31 Mar 2027 00:00" on a voucher reads as a timestamp somebody will
    ask about.
    """
    if not raw:
        return "no expiry recorded"
    if isinstance(raw, str):
        try:
            raw = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return raw
    return raw.strftime("%d %b %Y")


def _day(raw) -> str:
    """A date somebody can read, or nothing at all.

    Never "Unknown" and never a dash: a document asserting something false is
    worse than one with a gap in it, and a blank above a rule is a line
    waiting to be signed.
    """
    if not raw:
        return ""
    if isinstance(raw, str):
        try:
            raw = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return raw
    return raw.strftime("%d %b %Y %H:%M")


def _frame(buf, *, kind: str, stamp: str, pharmacy: str, footer: str,
           title: str) -> BaseDocTemplate:
    def furniture(canvas, d):
        brand.letterhead(canvas, d, kind=kind, stamp=stamp,
                         footer_left=pharmacy, footer_right=footer)

    doc = BaseDocTemplate(
        buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=32 * mm, bottomMargin=20 * mm,
        title=title, author=pharmacy)
    doc.addPageTemplates([PageTemplate(
        id="all",
        frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
                      id="body", showBoundary=0)],
        onPage=furniture)])
    return doc


def _meta(st, pairs: list[tuple[str, str]]) -> Table:
    """The block of facts at the head: two columns of label and value.

    A table rather than a paragraph so the values line up down the page. Where
    a value is empty the row is still drawn, because the absence is a fact on
    this document - an order number nobody recorded is a thing the receiving
    branch will ask about.
    """
    from reportlab.platypus import TableStyle

    rows = [[Paragraph(f"<b>{label}</b>", st["small"]),
             Paragraph(value or "not recorded", st["small"])]
            for label, value in pairs]
    table = Table(rows, colWidths=[30 * mm, 60 * mm], hAlign="LEFT")
    # NOT `brand.table_style`. That one rules under ROW 0 because every other
    # table in the product has a heading there - and this one does not. So the
    # first fact on the note, the document number, was drawn with a line under
    # it and the five below it were not, which reads as a heading or as a
    # printing fault. It is a list of pairs; none of them is a heading.
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return table


def _signatures(st, pairs: list[tuple[str, str]]) -> Table:
    """Names above the rules people sign over.

    The name is printed where the system knows it and the space is left blank
    where it does not. Blank is correct: the rule is there to be signed.

    THE RULE IS A DRAWN LINE, NOT A ROW OF UNDERSCORES. Underscores were the
    first version and they do not fit: five blocks across the text width is
    36mm each, a 26-character rule is wider than that, and reportlab clips the
    overflow silently - the proof PDF read "N Banda ____ Assistant 4 ____ ___"
    with two of the five rules cut in half. A `LINEBELOW` is exactly the cell
    width at any number of columns, which is the property wanted.
    """
    from reportlab.platypus import TableStyle

    # FIVE RULES, NOT ONE RULE WITH FIVE CAPTIONS UNDER IT.
    #
    # `LINEBELOW (0,0)-(-1,0)` draws one continuous line the width of the
    # page, and five labels sat under it. That does not read as five places
    # to sign; it reads as one field somebody has annotated, and it is most
    # of "I don't understand the format of the IBT notes".
    #
    # A gap column between each pair separates them. It has to be a real
    # column because reportlab's LINEBELOW spans the whole cell including
    # its padding, so padding alone cannot break the line.
    gap = 4.0
    span = (178.0 - gap * (len(pairs) - 1)) / max(1, len(pairs))
    widths: list[float] = []
    names: list = []
    labels: list = []
    signing: list[int] = []
    for i, (label, value) in enumerate(pairs):
        if i:
            widths.append(gap * mm)
            names.append(Paragraph("&nbsp;", st["small"]))
            labels.append(Paragraph("&nbsp;", st["small"]))
        signing.append(len(widths))
        widths.append(span * mm)
        names.append(Paragraph(value or "&nbsp;", st["small"]))
        quiet = brand.xl(brand.FAINT)
        labels.append(Paragraph(
            f"<font size=7 color='#{quiet}'>{label}</font>", st["small"]))
    table = Table([names, labels], colWidths=widths, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, 0), 14),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
    ]
    # The line somebody signs over, under the name and above its label - one
    # per signing column, so each has its own place to put a pen.
    style += [("LINEBELOW", (c, 0), (c, 0), 0.5, brand.RULE) for c in signing]
    table.setStyle(TableStyle(style))
    return table


def note_bytes(said: dict, *, pharmacy: str) -> bytes:
    """The sender's note: what left, and what it is worth.

    SENT QUANTITIES ONLY, and no column to write a count in. That is the
    printed note's rule and it is load-bearing: a figure pencilled into the
    sender's own column is a correction to somebody else's paperwork rather
    than a count in its own right. The count has its own document below.
    """
    st = brand.styles()
    lines = list(said.get("lines") or [])
    reference = said.get("reference") or ""
    buf = io.BytesIO()

    doc = _frame(
        buf,
        kind="Inter-branch transfer note",
        stamp=f"{said.get('from_branch') or ''} to "
              f"{said.get('to_branch') or ''}",
        pharmacy=pharmacy,
        footer="Goods remain the pharmacy's property in transit. "
               "Count on arrival and record what you find.",
        title=f"{reference} transfer note")

    flow: list = [
        _meta(st, [
            ("Doc no", reference),
            ("Date", _day(said.get("despatched_at"))
                     or _day(datetime.utcnow())),
            ("Order no", said.get("order_no") or ""),
            ("From", said.get("from_branch") or ""),
            ("To", said.get("to_branch") or ""),
            ("Lines", str(len(lines))),
        ]),
        Spacer(1, 6 * mm),
    ]

    # "ea" ON THE TWO THAT ARE PER UNIT, because the third is not and the
    # three sat together unlabelled. A line read `Cost 128.00`, `Retail
    # 190.00`, `Nett 5,376.00` and nothing on the page said that the first
    # two are each and the third is the line - so the only way to find out
    # was to divide 5,376 by 42 and see whether it came to 128. Part of "I
    # don't understand the format of the IBT notes".
    #
    # AND THEY WERE NOT PER UNIT WHEN THAT LABEL WENT ON. Both are stored per
    # PACK; the quantity beside them is in units. See `_per_unit`, which is
    # what makes the heading true.
    head = ["Stock code", "Description", "P/Size", "Qty", "Cost ea",
            "Retail ea", "Nett"]
    body = [[Paragraph(f"<b>{h}</b>", st["small"]) for h in head]]
    sent_total = 0
    nett_total = 0.0
    priced = False
    for line in lines:
        sent = int(line.get("sent") or 0)
        pack = line.get("pack_size") or 1
        cost = _per_unit(line.get("cost"), pack)
        sent_total += sent
        if cost is not None:
            priced = True
            nett_total += float(cost) * sent
        body.append([
            Paragraph(line.get("stock_code") or "no stock code", st["small"]),
            Paragraph(line.get("product") or "", st["small"]),
            Paragraph(str(line.get("pack_size") or 1), st["small"]),
            Paragraph(str(sent), st["small"]),
            Paragraph(_money(cost), st["small"]),
            Paragraph(_money(_per_unit(line.get("retail"), pack)),
                      st["small"]),
            Paragraph(_money(float(cost) * sent) if cost is not None
                      else "no price recorded", st["small"]),
        ])
    body.append([
        Paragraph("", st["small"]), Paragraph("<b>Total</b>", st["small"]),
        Paragraph("", st["small"]), Paragraph(f"<b>{sent_total}</b>", st["small"]),
        Paragraph("", st["small"]), Paragraph("", st["small"]),
        Paragraph(f"<b>{_money(nett_total)}</b>" if priced else "",
                  st["small"]),
    ])

    table = Table(body, colWidths=[w * mm for w in NOTE_WIDTHS],
                  repeatRows=1, hAlign="LEFT")
    table.setStyle(brand.table_style(len(body)))
    flow.append(table)

    if said.get("notes"):
        flow += [Spacer(1, 5 * mm),
                 Paragraph(f"<b>Note.</b> {said['notes']}", st["small"])]

    flow += [Spacer(1, 10 * mm), _signatures(st, [
        ("Assistant", said.get("raised_by") or ""),
        ("Station no", said.get("station_no") or ""),
        ("Driver", said.get("driver_name") or ""),
        ("Vehicle", said.get("vehicle_registration") or ""),
        ("Security", said.get("security_signed_by") or ""),
    ])]

    doc.build(flow)
    return buf.getvalue()


def grv_bytes(said: dict, *, pharmacy: str) -> bytes:
    """The goods received voucher: what went on the shelf, and what it is worth.

    WHY THIS IS NOT THE RECEIPT, WHICH ALREADY EXISTS

    The receipt is a COUNT: sent against counted, with the difference said in
    words, for two branches to argue over. The voucher is a LEDGER entry: the
    stock that went onto this shop's shelf, by batch, with its expiry and what
    it was held at, and a value for the lot. Accounts file the second and the
    branches file the first; one page cannot be both without burying the
    figure each reader came for.

    THE QUANTITY IS WHAT WENT ON THE SHELF, NOT WHAT WAS COUNTED

    They are the same number on almost every line and they are not the same
    fact. `branches.receive` books in `min(counted, sent)`, so a line where
    eleven were counted against ten sent puts TEN on the shelf - and a voucher
    claiming eleven would be a stock figure nobody can reconcile. Where the
    two differ the page says so rather than quietly printing the smaller one.

    THE BATCHES ARE THE ONES THAT ARRIVED, WALKED BY THE SERVICE'S OWN RULE

    `branches.units_that_arrived` is the same walk `receive` does. A transfer
    received in two parts has arrived only as far as the manifest's first
    `on_shelf` units, and valuing the whole manifest would overstate a pallet
    that is still half on a lorry.

    WHAT HAPPENS ON THE 7,480 IMPORTED LINES

    Measured, not assumed: of CareXpress's transfer lines, every one raised in
    this product carries a batch manifest and NONE of the imported history
    does. Those have no batch, no expiry and no cost-at-the-time to print, so
    the voucher says which fact is absent in words and falls back to the
    product's cost price today - LABELLED AS TODAY'S, because an estimate
    printed as a recorded figure is worse than no figure. See
    `no-sale-line-recorded-its-cost`: the same rule the movement reports use.
    """
    st = brand.styles()
    lines = list(said.get("lines") or [])
    reference = said.get("reference") or ""

    buf = io.BytesIO()
    doc = _frame(
        buf,
        kind="Goods received voucher",
        stamp=f"onto the shelf at {said.get('to_branch') or ''}",
        pharmacy=pharmacy,
        footer="Stock received from another branch of the same pharmacy. "
               "There is no supplier invoice behind this voucher.",
        title=f"{reference} goods received")

    on_shelf_total = 0
    value_total = 0.0
    rows: list[list] = []
    estimated = 0        # lines valued at today's cost price, not the manifest's
    unmanifested = 0     # lines with no batch record at all
    over_counted = []    # counted more than was sent, so not all of it is ours

    for line in lines:
        on_shelf = int(line.get("on_shelf") or 0)
        if on_shelf <= 0:
            continue
        counted = line.get("counted")
        if counted is not None and int(counted) != on_shelf:
            over_counted.append((line, int(counted), on_shelf))
        on_shelf_total += on_shelf

        parts = _arrived(line.get("batches") or [], on_shelf)
        if not parts:
            unmanifested += 1
            parts = [{"batch_number": "", "expiry_date": None,
                      "quantity": on_shelf, "unit_cost": None}]

        for part in parts:
            got = int(part.get("quantity") or 0)
            cost = part.get("unit_cost")
            if cost is None or float(cost) <= 0:
                # Nothing recorded at the time, so today's cost price, said
                # to be today's - and divided by the pack, because the
                # quantity on this row is in units and `cost_price` is not.
                # See `_per_unit`.
                cost = _per_unit(line.get("cost"), line.get("pack_size") or 1)
                if cost is not None:
                    estimated += 1
            worth = None if cost is None else float(cost) * got
            if worth is not None:
                value_total += worth
            rows.append([
                Paragraph(line.get("stock_code") or "no stock code",
                          st["small"]),
                Paragraph(line.get("product") or "", st["small"]),
                Paragraph(part.get("batch_number")
                          or "no batch recorded", st["small"]),
                Paragraph(_expiry(part.get("expiry_date")), st["small"]),
                Paragraph(str(got), st["small"]),
                Paragraph(_money(cost), st["small"]),
                Paragraph(_money(worth) if worth is not None
                          else "no price recorded", st["small"]),
            ])

    flow: list = [
        _meta(st, [
            ("Doc no", reference),
            ("Received at", said.get("to_branch") or ""),
            ("From", said.get("from_branch") or ""),
            ("Received", _day(said.get("counted_at"))),
            ("Order no", said.get("order_no") or ""),
            ("Lines", str(len(rows))),
        ]),
        Spacer(1, 6 * mm),
    ]

    head = ["Stock code", "Description", "Batch", "Expires", "Qty",
            "Cost ea", "Value"]
    body = [[Paragraph(f"<b>{h}</b>", st["small"]) for h in head]]
    body += rows
    body.append([
        Paragraph("", st["small"]),
        Paragraph("<b>Received onto the shelf</b>", st["small"]),
        Paragraph("", st["small"]), Paragraph("", st["small"]),
        Paragraph(f"<b>{on_shelf_total}</b>", st["small"]),
        Paragraph("", st["small"]),
        Paragraph(f"<b>{_money(value_total)}</b>", st["small"]),
    ])
    table = Table(body, colWidths=[w * mm for w in GRV_WIDTHS],
                  repeatRows=1, hAlign="LEFT")
    table.setStyle(brand.table_style(len(body)))
    flow.append(table)

    # WHAT THE FIGURE ABOVE IS MADE OF, where part of it is not a recorded
    # cost. An accountant posting this needs to know which, and finding out
    # by subtraction is not finding out.
    if unmanifested:
        flow += [Spacer(1, 5 * mm), Paragraph(
            f"<b>{unmanifested} line{'' if unmanifested == 1 else 's'}</b> "
            f"came in on a note with no batch record, so the batch number and "
            f"expiry are not known for "
            f"{'it' if unmanifested == 1 else 'them'}.", st["small"])]
    if estimated:
        flow += [Spacer(1, 3 * mm), Paragraph(
            f"<b>Valued at today's cost price</b> on {estimated} "
            f"line{'' if estimated == 1 else 's'}, because no cost was "
            f"recorded when the stock left. That part of the total is an "
            f"estimate.", st["small"])]
    for line, counted, on_shelf in over_counted:
        flow += [Spacer(1, 3 * mm), Paragraph(
            f"<b>{line.get('stock_code') or line.get('product') or 'One line'}:"
            f"</b> {counted} were counted and {on_shelf} went on the shelf, "
            f"because only what was sent can be received here. The difference "
            f"is on the receipt, not on this voucher.", st["small"])]

    flow += [Spacer(1, 10 * mm), _signatures(st, [
        ("Received by", said.get("counted_by") or ""),
        ("Despatched by", said.get("despatched_by") or ""),
        ("Checked into accounts", ""),
    ])]

    doc.build(flow)
    return buf.getvalue()


def _arrived(batches: list[dict], on_shelf: int) -> list[dict]:
    """The batches a voucher may claim, by the service's own arithmetic.

    Imported rather than reimplemented. `branches.units_that_arrived` is the
    walk `branches.receive` performs when it books stock in, and a second copy
    here is how a voucher comes to disagree with the shelf it describes.
    """
    from .branches import units_that_arrived

    return units_that_arrived(list(batches), skip=0, take=int(on_shelf))


def receipt_bytes(said: dict, *, pharmacy: str) -> bytes:
    """The receiving branch's count: sent and counted, side by side.

    BOTH FIGURES, WHETHER OR NOT THEY AGREE, and the last column says which in
    words rather than leaving the reader to subtract. A receipt that prints
    only the figure that was accepted cannot be used to argue, which is the
    one thing the people holding it need it for.

    A LINE NOBODY COUNTED IS NOT A LINE THAT AGREES. Counted as one, a note
    where five agreed, two differed and one was never looked at reads "six of
    eight" - on the document whose whole job is keeping those three apart.
    """
    st = brand.styles()
    lines = list(said.get("lines") or [])
    reference = said.get("reference") or ""

    differing = [l for l in lines
                 if l.get("counted") is not None
                 and int(l["counted"]) != int(l.get("sent") or 0)]
    uncounted = [l for l in lines if l.get("counted") is None]
    agreeing = len(lines) - len(differing) - len(uncounted)

    buf = io.BytesIO()
    doc = _frame(
        buf,
        kind="Transfer received",
        stamp=f"counted at {said.get('to_branch') or ''}",
        pharmacy=pharmacy,
        footer="What was counted is what went on the shelf. A difference is "
               "settled between the two branches, not corrected on this "
               "sheet.",
        title=f"{reference} received")

    flow: list = [
        _meta(st, [
            ("Doc no", reference),
            ("Sent by", said.get("from_branch") or ""),
            ("Received at", said.get("to_branch") or ""),
            ("Counted", _day(said.get("counted_at"))),
            ("Lines", str(len(lines))),
            ("Agreeing", f"{agreeing} of {len(lines)}"),
        ]),
        Spacer(1, 6 * mm),
    ]

    head = ["Stock code", "Description", "Sent", "Counted", ""]
    body = [[Paragraph(f"<b>{h}</b>", st["small"]) for h in head]]
    for line in lines:
        sent = int(line.get("sent") or 0)
        counted = line.get("counted")
        if counted is None:
            says = "not counted yet"
            shown = ""
        else:
            counted = int(counted)
            shown = str(counted)
            if counted == sent:
                says = "agrees"
            else:
                short = sent - counted
                says = (f"{short} short" if short > 0
                        else f"{-short} over")
        body.append([
            Paragraph(line.get("stock_code") or "no stock code", st["small"]),
            Paragraph(line.get("product") or "", st["small"]),
            Paragraph(str(sent), st["small"]),
            Paragraph(shown, st["small"]),
            Paragraph(says, st["small"]),
        ])

    table = Table(body, colWidths=[w * mm for w in RECEIPT_WIDTHS],
                  repeatRows=1, hAlign="LEFT")
    table.setStyle(brand.table_style(len(body)))
    flow.append(table)

    if uncounted:
        flow += [Spacer(1, 5 * mm), Paragraph(
            f"<b>{len(uncounted)} line"
            f"{'' if len(uncounted) == 1 else 's'} ha"
            f"{'s' if len(uncounted) == 1 else 've'} not been counted.</b> "
            f"Those are neither agreed nor disputed.", st["small"])]

    flow += [Spacer(1, 10 * mm), _signatures(st, [
        ("Counted by", said.get("counted_by") or ""),
        ("Despatched by", said.get("despatched_by") or ""),
        ("Driver", said.get("driver_name") or ""),
    ])]

    doc.build(flow)
    return buf.getvalue()
