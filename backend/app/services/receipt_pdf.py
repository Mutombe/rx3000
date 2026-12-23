"""The two pages a delivery produces: the receival note and the voucher.

WHY TWO, AND WHY NEITHER IS THE OTHER

A delivery is read by two people who want different things from it.

The RECEIVAL NOTE is the trading document, and it is the one the pharmacy
already recognises: their previous system printed exactly this and they keep
the stub. It is priced BOTH WAYS - what the line cost and what it will sell
for - because the person checking a delivery in is also the person deciding
whether the markup still works, and a note that shows only cost cannot answer
that. Stock code, description, pack size, quantity, cost, retail, tax, gross
margin, discount and nett, with the two parties at the head and a totals box
at the foot.

The GOODS RECEIVED VOUCHER is the ledger entry: what physically went on the
shelf, by batch, with its expiry and what it was held at. Accounts file that
one. The same split the inter-branch transfer already makes, and for the same
reason - one page cannot be both without burying the figure each reader came
for.

EVERY FIGURE ON THESE PAGES IS PER PACK, AND THAT IS NOT A DETAIL

`Product.cost_price` and `Product.unit_price` are what ONE PACK costs and
sells for - the model says so in as many words - and `GoodsReceiptLine
.quantity` is a count of PACKS, because `receiving.add_line` books the stock
in with `in_packs=True`. So cost times quantity is the nett, directly, with no
conversion. The inter-branch note had this wrong in the other direction and
overstated a thousand-tablet line by 1,216 times; it is written down here so
the next person does not have to rediscover which basis this document is on.

THE TAX COLUMN IS PRINTED FROM THE RATE HELD AGAINST EACH PRODUCT, and the
page says so. It is not assumed to be zero and it is not assumed to be
standard: see `_tax_note`.
"""
from __future__ import annotations

import io
from datetime import date, datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether,
                                PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

from . import brand

#: The measure, in millimetres. A4 less the 16mm margins `_frame` sets.
MEASURE = 178

#: The receival note's columns, in the order the pharmacy's own stub has them.
#: They sum to the measure exactly; a set that does not is a table reportlab
#: silently squeezes.
#: MEASURED AGAINST A REAL DELIVERY, NOT APPORTIONED BY EYE. The first set
#: wrapped its own heading - "P/Siz" over "e" - and broke "80.00" across two
#: lines in the GP column, which on a priced document is worse than ugly: a
#: figure split over two lines is a figure somebody misreads.
NOTE_WIDTHS = (20, 43, 14, 11, 15, 15, 13, 16, 12, 19)
NOTE_HEADS = ("Stock code", "Description", "P/Size", "Qty", "Cost", "Retail",
              "Tax", "GP%", "Disc", "Nett")

#: The voucher's columns. Fewer, because it answers one question.
GRV_WIDTHS = (20, 56, 24, 20, 12, 22, 24)
GRV_HEADS = ("Stock code", "Description", "Batch", "Expires", "Qty",
             "Cost a pack", "Value")


#: Characters the catalogue holds that Manrope has no glyph for, or that
#: reportlab would read as markup.
#:
#: BOTH OF THESE ARE REAL AND BOTH CAME OFF THE LIVE CATALOGUE. A product
#: called `IBUCET CAPS 30`S` printed with a hollow box where the backtick
#: should be - the previous system's apostrophe - and reportlab's `Paragraph`
#: parses its input as markup, so the first product name containing an
#: ampersand would not have rendered a box, it would have failed the whole
#: document.
_SWAP = {
    "`": "\u2019", "\u2018": "\u2019", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "\u2014", "\ufffd": "",
}


def _safe(text) -> str:
    """A string a PDF can set and reportlab will not read as markup."""
    out = str(text or "")
    for bad, good in _SWAP.items():
        out = out.replace(bad, good)
    return (out.replace("&", "&amp;").replace("<", "&lt;")
               .replace(">", "&gt;"))


def _money(value) -> str:
    if value is None:
        return "—"
    return f"{float(value):,.2f}"


def _day(raw) -> str:
    if not raw:
        return ""
    if isinstance(raw, (date, datetime)):
        return raw.strftime("%d %b %Y")
    text = str(raw)
    for form in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f"):
        try:
            return datetime.strptime(text[:len(form) + 2], form).strftime(
                "%d %b %Y")
        except ValueError:
            continue
    return text[:11]


def _gross_margin(cost: float, retail: float) -> str:
    """What the line makes, as a percentage OF THE SELLING PRICE.

    Gross margin and mark-up are two different numbers and people say "GP"
    for both. A pack bought at 10 and sold at 15 is a 50% MARK-UP and a 33.3%
    MARGIN. The pharmacy's own stub prints 44.01% against a cost of 20.88 and
    a retail of 37.29, and (37.29 - 20.88) / 37.29 is 44.01 - so their GP% is
    the margin, and this is the margin.
    """
    if not retail:
        return "—"
    return f"{(retail - cost) / retail * 100:,.2f}"


def _frame(buf, *, kind: str, stamp: str, pharmacy: str, footer: str,
           title: str, logo_uri: str = "") -> BaseDocTemplate:
    def furniture(canvas, d):
        brand.letterhead(canvas, d, kind=kind, stamp=stamp,
                         footer_left=pharmacy, footer_right=footer,
                         logo_uri=logo_uri)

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


def _parties(st, *, here: list[str], them: list[str],
             facts: list[tuple[str, str]]) -> Table:
    """Who received it, who sent it, and the numbers that identify it.

    Three boxes across the head, which is the shape of the document the
    pharmacy already files: themselves on the left, the other party in the
    middle, and the references on the right where a filing clerk looks first.
    """
    def block(lines: list[str], bold_first: bool = True) -> list:
        out = []
        for i, line in enumerate(lines):
            if not line:
                continue
            style = st["strong"] if (i == 0 and bold_first) else st["small"]
            out.append(Paragraph(_safe(line), style))
        return out or [Paragraph("not recorded", st["small"])]

    refs = Table(
        [[Paragraph(f"<b>{label}</b>", st["small"]),
          # NEVER A DASH FOR A MISSING FACT. A dash on a trading document
          # is read as "nil" - no order number, no discount - when what it
          # means is that nobody recorded one, and the two have different
          # consequences for the person querying the delivery.
          Paragraph(value or "not recorded", st["small"])]
         for label, value in facts],
        colWidths=[22 * mm, 30 * mm], hAlign="LEFT")
    refs.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))

    table = Table([[block(here), block(them), refs]],
                  colWidths=[62 * mm, 62 * mm, 54 * mm], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (0, 0), 0.7, brand.RULE),
        ("BOX", (1, 0), (1, 0), 0.7, brand.RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return table


def _totals(st, rows: list[tuple[str, str, bool]]) -> Table:
    """The box at the foot. Right-hand side, because that is where a reader's
    eye goes for a total and where their own stub puts it."""
    body = []
    for label, value, strong in rows:
        style = st["strong"] if strong else st["small"]
        body.append([Paragraph(f"<b>{label}</b>" if strong else label, style),
                     Paragraph(value, style)])
    table = Table(body, colWidths=[36 * mm, 30 * mm], hAlign="RIGHT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("BOX", (0, 0), (-1, -1), 0.7, brand.RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("LINEABOVE", (0, len(body) - 1), (-1, len(body) - 1), 0.9, brand.INK),
    ]
    table.setStyle(TableStyle(style))
    return table


def _tax_note(rates: set[float]) -> str:
    """What the tax column was worked out from, said on the page.

    NOT A DECORATION. Every product in this pharmacy's catalogue carries
    `vat_rate` 0.15, which is the column's schema DEFAULT and not a rate
    anybody set - and their own previous system printed 0.00 against every
    line, because dispensed medicines are zero-rated here. A document that
    prints 15% without saying where it got it is a document somebody files
    and later relies on.

    So the page states the rate it used. If that reads 15% on a zero-rated
    delivery, the rate on the product record is what is wrong, and the note
    is what makes that visible rather than hiding it inside a total.
    """
    if not rates:
        return "No tax rate is recorded against these products."
    if rates == {0.0}:
        return "Zero-rated: no tax is recorded against any line."
    shown = ", ".join(f"{r * 100:g}%" for r in sorted(rates))
    return (f"Tax is calculated at the rate held against each product "
            f"({shown}). Where that is wrong it is the product record that "
            f"needs correcting, not this page.")


def _signatures(st, pairs: list[tuple[str, str]]) -> Table:
    """Names above the rules people sign over. A drawn rule, not underscores:
    underscores are a fixed width and the cell is not, so they overflow."""
    width = (MEASURE / max(1, len(pairs))) * mm
    table = Table([[Paragraph(_safe(value), st["small"]) for _l, value in pairs],
                   [Paragraph(label, st["head"]) for label, _v in pairs]],
                  colWidths=[width] * len(pairs), hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("TOPPADDING", (0, 0), (-1, 0), 16),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 3),
        ("TOPPADDING", (0, 1), (-1, 1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]
    for c in range(len(pairs)):
        style.append(("LINEBELOW", (c, 0), (c, 0), 0.7, brand.SOFT))
    table.setStyle(TableStyle(style))
    return table


def _rows_table(st, heads, widths, body, aligns) -> Table:
    data = [[Paragraph(h, st["head"]) for h in heads]] + body
    table = Table(data, colWidths=[w * mm for w in widths], repeatRows=1,
                  hAlign="LEFT")
    style = brand.table_style(len(data))
    for col, how in enumerate(aligns):
        if how != "LEFT":
            style.append(("ALIGN", (col, 0), (col, -1), how))
    # TIGHTER THAN THE HOUSE TABLE, DELIBERATELY. `brand.table_style` pads a
    # row six points top and bottom, which is right for a page of eight rows
    # somebody reads. A delivery is thirty-one lines checked against a paper
    # invoice line by line, and at six points that ran to three pages against
    # the one page their own stub fits it on - so the reader is turning pages
    # to follow a column. Three points, which is still a clear row.
    style += [("TOPPADDING", (0, 1), (-1, -1), 3),
              ("BOTTOMPADDING", (0, 1), (-1, -1), 3)]
    table.setStyle(TableStyle(style))
    return table


def receival_note_bytes(said: dict, *, pharmacy: str, here: list[str],
                        them: list[str], logo_uri: str = "") -> bytes:
    """The trading document for one delivery, priced both ways."""
    st = brand.styles()
    buf = io.BytesIO()
    number = said.get("grv_number") or ""
    doc = _frame(
        buf, kind="Receival note",
        stamp=_day(said.get("received_at")) or _day(datetime.utcnow()),
        pharmacy=pharmacy,
        footer=f"Delivery {number}",
        title=f"Receival note {number}", logo_uri=logo_uri)

    body: list = []
    goods = tax_total = retail_total = 0.0
    packs = 0
    rates: set[float] = set()
    for item in said.get("items", []):
        qty = int(item.get("quantity") or 0)
        cost = float(item.get("unit_cost") or 0.0)
        retail = item.get("retail")
        retail = float(retail) if retail is not None else 0.0
        rate = float(item.get("vat_rate") or 0.0)
        rates.add(rate)
        nett = round(cost * qty, 2)
        tax = round(nett * rate, 2)
        goods += nett
        tax_total += tax
        retail_total += retail * qty
        packs += qty
        body.append([
            # A PRODUCT WITH NO STOCK CODE SAYS SO. Several of CareXpress's
            # own lines carry no code at all, and a dash in that column
            # reads as a code somebody failed to type rather than one the
            # catalogue has never held.
            Paragraph(_safe(item.get("stock_code")) or "no code",
                      st["small"]),
            Paragraph(_safe(item.get("product")), st["small"]),
            Paragraph(str(item.get("pack_size") or "not stated"),
                      st["small"]),
            Paragraph(f"{qty:,}", st["small"]),
            Paragraph(_money(cost), st["small"]),
            # NO RETAIL PRICE IS NOT A RETAIL PRICE OF NOTHING, which is
            # what a dash in a money column says. The GP% beside it is
            # already blank for the same line, so saying it once in words
            # is what makes the pair legible.
            Paragraph(_money(retail) if retail else "not priced",
                      st["small"]),
            Paragraph(_money(tax), st["small"]),
            Paragraph(_gross_margin(cost, retail), st["small"]),
            Paragraph(_money(item.get("discount") or 0.0), st["small"]),
            Paragraph(_money(nett), st["strong"]),
        ])

    if not body:
        body = [[Paragraph("Nothing has been booked in against this delivery "
                           "yet.", st["small"])] + [Paragraph("", st["small"])
                                                    for _ in range(9)]]

    aligns = ("LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT",
              "RIGHT", "RIGHT", "RIGHT")
    story = [
        _parties(st, here=here, them=them, facts=[
            ("Doc no", number),
            ("GRV no", number),
            ("Order no", said.get("order_number") or ""),
            ("Invoice", said.get("invoice_number") or ""),
            ("Delivery note", said.get("delivery_note") or ""),
            ("Capture date", _day(said.get("received_at"))),
        ]),
        Spacer(1, 10),
        _rows_table(st, NOTE_HEADS, NOTE_WIDTHS, body, aligns),
        Spacer(1, 8),
    ]

    invoiced = said.get("invoice_total")
    totals = [("Sub total", _money(goods), False),
              ("Tax", _money(tax_total), False),
              ("Total", _money(goods + tax_total), True)]
    story.append(_totals(st, totals))
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        f"{packs:,} pack(s) on {len(said.get('items', []))} line(s). "
        f"Retail value {_money(retail_total)}.", st["small"]))
    if invoiced is not None:
        gap = round(float(invoiced) - (goods + tax_total), 2)
        story.append(Paragraph(
            f"Invoiced at {_money(invoiced)}, which is "
            + ("in agreement with this note."
               if abs(gap) < 0.01 else
               f"{_money(abs(gap))} "
               f"{'more' if gap > 0 else 'less'} than this note."),
            st["warn"] if abs(gap) >= 0.01 else st["small"]))
    story.append(Paragraph(_tax_note(rates), st["small"]))
    story.append(Spacer(1, 4))
    story.append(KeepTogether([_signatures(st, [
        ("Received and checked by", said.get("received_by") or ""),
        ("Pharmacist", ""),
        ("Date", ""),
    ])]))

    doc.build(story)
    return buf.getvalue()


def grv_bytes(said: dict, *, pharmacy: str, here: list[str],
              them: list[str], logo_uri: str = "") -> bytes:
    """The ledger entry: what went on the shelf, by batch, at cost."""
    st = brand.styles()
    buf = io.BytesIO()
    number = said.get("grv_number") or ""
    doc = _frame(
        buf, kind="Goods received voucher",
        stamp=_day(said.get("received_at")) or _day(datetime.utcnow()),
        pharmacy=pharmacy, footer=f"Delivery {number}",
        title=f"Goods received voucher {number}", logo_uri=logo_uri)

    body: list = []
    value = 0.0
    packs = 0
    nameless = undated = 0
    damaged = 0
    for item in said.get("items", []):
        qty = int(item.get("quantity") or 0)
        cost = float(item.get("unit_cost") or 0.0)
        line = round(cost * qty, 2)
        value += line
        packs += qty
        batch = (item.get("batch") or "").strip()
        expiry = _day(item.get("expiry"))
        if not batch:
            nameless += 1
        if not expiry:
            undated += 1
        if (item.get("condition") or "good") == "damaged":
            damaged += qty
        body.append([
            Paragraph(_safe(item.get("stock_code")) or "no code",
                      st["small"]),
            Paragraph(_safe(item.get("product")), st["small"]),
            # SAID IN WORDS, NEVER LEFT BLANK. An empty cell on a voucher
            # reads as a field somebody forgot; "no batch recorded" is a
            # fact about the delivery and accounts need to see it.
            Paragraph(_safe(batch) or "no batch recorded", st["small"]),
            Paragraph(expiry or "no expiry recorded", st["small"]),
            Paragraph(f"{qty:,}", st["small"]),
            Paragraph(_money(cost), st["small"]),
            Paragraph(_money(line), st["strong"]),
        ])

    if not body:
        body = [[Paragraph("Nothing has been booked in against this delivery "
                           "yet.", st["small"])] + [Paragraph("", st["small"])
                                                    for _ in range(6)]]

    aligns = ("LEFT", "LEFT", "LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT")
    story = [
        _parties(st, here=here, them=them, facts=[
            ("GRV no", number),
            ("Order no", said.get("order_number") or ""),
            ("Invoice", said.get("invoice_number") or ""),
            ("Received", _day(said.get("received_at"))),
            ("Status", "signed off" if said.get("status") == "received"
                       else "open, not yet signed"),
        ]),
        Spacer(1, 10),
        _rows_table(st, GRV_HEADS, GRV_WIDTHS, body, aligns),
        Spacer(1, 8),
        _totals(st, [("Packs on the shelf", f"{packs:,}", False),
                     ("Value at cost", _money(value), True)]),
        Spacer(1, 6),
    ]
    if nameless or undated:
        story.append(Paragraph(
            f"{nameless} line(s) carry no batch number and {undated} no "
            f"expiry date. Both are said on the line rather than left blank.",
            st["small"]))
    if damaged:
        story.append(Paragraph(
            f"{damaged:,} pack(s) were booked in damaged and are held in "
            f"quarantine rather than on the floor.", st["warn"]))
    story.append(Spacer(1, 4))
    story.append(KeepTogether([_signatures(st, [
        ("Booked in by", said.get("received_by") or ""),
        ("Checked by", ""),
        ("Posted to the ledger by", ""),
    ])]))

    doc.build(story)
    return buf.getvalue()
