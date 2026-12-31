"""A quotation as a PDF and as a Word file, off one set of facts.

TWO FORMATS AND ONE ARITHMETIC. `quotation.facts` settles every figure; both
renderers below name facts and never compute one. Three documents carrying
the same quotation number and disagreeing about the total is the failure this
shape exists to prevent, and it is exactly what happens when each format adds
up the lines itself.

THE WORD FILE IS A DOCUMENT, NOT A PICTURE OF ONE. Theirs was a single PNG
pasted into a .docx - which is why it could not be edited, searched or
totalled, and why changing one quantity meant rebuilding the whole thing.
This writes real paragraphs and a real table, so the pharmacy can still tweak
a word in Word if it wants to, and the figures stay figures.

python-docx IS DECLARED IN requirements.txt. It had better be: `openpyxl`
and `requests` were each missing from that file once, and the second one took
the whole API down because a module at import time needed it. So this one is
imported INSIDE the function that needs it and its absence is reported as
"Word is not available on this server, the PDF is", which is a sentence
somebody can act on - never a 500, and never a dead download link that looks
like the internet rather than the software.
"""
from __future__ import annotations

import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from . import brand


def _money(value, currency: str) -> str:
    if value is None:
        return ""
    return f"{currency} {float(value):,.2f}"


def _price(value, currency: str, quantity=None, total=None) -> str:
    """A unit price, printed at the precision its own column needs.

    THE COLUMN HAS TO MULTIPLY OUT. Two places is what money looks like and is
    what every other figure on this document uses; it is also wrong for a
    single tablet out of a box of thirty, where the price is 0.4667 and two
    places print 0.47 - which times sixty is 28.20 against a line total of
    28.00. A quotation whose own columns disagree by twenty cents is one the
    pharmacy cannot defend in front of the person holding it.

    So: two places where two places are exact, and up to four where they are
    not. A pack quotation - every quotation before single units existed - is
    printed exactly as it always was, because 14.00 is exact at two.
    """
    if value is None:
        return ""
    money = float(value)
    shown = round(money, 2)
    # EXACT AGAINST THE LINE'S OWN TOTAL, not against the price alone. 0.4667
    # is not 0.47, but on a line of 3 it makes no difference to the cent and
    # printing 0.4667 there would be noise. The question is only ever whether
    # the column adds up.
    if quantity is not None and total is not None:
        if abs(shown * float(quantity) - float(total)) < 0.005:
            return _money(shown, currency)
    elif abs(shown - money) < 0.00005:
        return _money(shown, currency)
    # Trailing zeros trimmed: 0.4670 is noise, 0.467 is a price.
    figure = f"{money:,.4f}".rstrip("0")
    return f"{currency} {figure}0" if figure.endswith(".") else f"{currency} {figure}"


def _qty(value) -> str:
    if value is None:
        return ""
    whole = float(value)
    return f"{whole:,.0f}" if abs(whole - round(whole)) < 0.005 else f"{whole:,.2f}"


# --------------------------------------------------------------- the PDF
#
# THE LAYOUT, AND WHY IT IS THIS ONE.
#
# A quotation is read by somebody who did not write it, usually a
# procurement officer with four of them on a desk. The first pass is not
# reading at all - it is locating. Whose is this, what is it for, how much,
# and until when. So those four are the only things set large, and
# everything else is quiet enough that they stand out.
#
# THE NUMBER IS THE HERO, top right, because that is what gets quoted back
# on the telephone and written on the purchase order.
#
# THE SECTIONS CARRY THEIR OWN SUBTOTALS. A clinic budgets per trade - "what
# are the IV fluids costing me" - and that question is unanswerable from a
# flat list of forty lines however neatly it is set.
#
# NOTHING IS CENTRED AND NOTHING IS BOXED FOR DECORATION. Every rule on the
# page separates two things that are genuinely different, and the only
# filled band is the one the eye should land on last and remember: the
# total.

#: The widths every table on the page shares, so the columns line up down
#: the whole document rather than shifting under each section.
COLUMNS = (0.46, 0.09, 0.10, 0.17, 0.18)


def _head_row(styles) -> list:
    return [Paragraph(f"<b>{t}</b>", styles["th"]) for t in
            ("DESCRIPTION", "QTY", "UNIT", "UNIT PRICE", "LINE TOTAL")]


def as_pdf(f: dict) -> bytes:
    """The quotation on the pharmacy's own letterhead."""
    base = brand.styles()
    styles = dict(base)
    # The few this page needs that no other document does.
    styles["th"] = ParagraphStyle(
        "th", parent=base["head"], fontName="Manrope-Bold", fontSize=7.6,
        leading=9.5, textColor=colors.white)
    styles["sect"] = ParagraphStyle(
        "sect", parent=base["section"], fontSize=11.5, leading=14,
        textColor=brand.INK)
    styles["lbl"] = ParagraphStyle(
        "lbl", parent=base["head"], fontSize=7.4, leading=11)
    styles["val"] = ParagraphStyle(
        "val", parent=base["strong"], fontSize=9.6, leading=11.5)
    styles["huge"] = ParagraphStyle(
        "huge", parent=base["title"], fontSize=23, leading=26,
        alignment=2)
    styles["kicker"] = ParagraphStyle(
        "kicker", parent=base["head"], fontSize=8.4, leading=11,
        alignment=2, textColor=brand.NAVY)
    styles["totw"] = ParagraphStyle(
        "totw", parent=base["mono"], fontSize=14, leading=17,
        textColor=colors.white, alignment=2)
    styles["totl"] = ParagraphStyle(
        "totl", parent=base["strong"], fontSize=11, leading=17,
        textColor=colors.white)

    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out, pagesize=A4,
        leftMargin=17 * mm, rightMargin=17 * mm,
        topMargin=16 * mm, bottomMargin=19 * mm,
        title=f"Quotation {f['number']}",
        author=f["from"]["name"] or "RX5000")
    wide = doc.width
    cols = [wide * c for c in COLUMNS]
    cur = f["currency"]

    flow: list = []

    # ---- THE LETTERHEAD -------------------------------------------------
    # Drawn as a flowable on page one rather than painted by `letterhead`,
    # because it is the full address block and it must push the body down
    # rather than sit behind it. Later pages get the quiet running band.
    art = brand.mark(f["from"].get("logo", ""), height=15 * mm)
    if art is None:
        art = brand.logo(height=15 * mm)

    ours = [f"<font size=16><b>{f['from']['name']}</b></font>"]
    for bit in (f["from"].get("branch", ""), f["from"]["address"],
                " · ".join(x for x in (f["from"]["phone"],
                                       f["from"]["email"]) if x),
                (f"VAT {f['from']['vat_number']}"
                 if f["from"].get("vat_number") else "")):
        if bit:
            ours += [b for b in str(bit).splitlines() if b.strip()]

    top = Table(
        [[art or "",
          Paragraph("QUOTATION", styles["kicker"])],
         [Paragraph("<br/>".join(ours), styles["small"]),
          Paragraph(f["number"], styles["huge"])]],
        colWidths=[wide * 0.60, wide * 0.40])
    top.setStyle(TableStyle([
        ("VALIGN", (0, 0), (0, 0), "TOP"),
        ("VALIGN", (1, 0), (1, 0), "BOTTOM"),
        ("VALIGN", (0, 1), (0, 1), "TOP"),
        ("VALIGN", (1, 1), (1, 1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
        ("TOPPADDING", (1, 1), (1, 1), -4),
    ]))
    flow.append(top)
    flow.append(Spacer(1, 3 * mm))
    flow.append(_rule(wide, brand.INK, 1.1))
    flow.append(Spacer(1, 5 * mm))

    # ---- WHO, AND WHEN --------------------------------------------------
    theirs = [f"<font size=11.5><b>"
              f"{f['customer']['name'] or 'no customer named yet'}</b></font>"]
    for bit in (f["customer"]["address"], f["customer"]["contact"]):
        if bit:
            theirs += [b for b in str(bit).splitlines() if b.strip()]

    facts_pairs = [("ISSUED", f["quoted_on_said"]),
                   ("HOLDS UNTIL", f["holds_until_said"])]
    if f["customer"]["reference"]:
        facts_pairs.append(("YOUR REFERENCE", f["customer"]["reference"]))
    if f.get("prepared_by"):
        facts_pairs.append(("PREPARED BY", f["prepared_by"]))
    facts_pairs.append(("STATUS", f["status"].title()))

    meta = Table(
        [[Paragraph(k, styles["lbl"]), Paragraph(str(v), styles["val"])]
         for k, v in facts_pairs],
        colWidths=[wide * 0.175, wide * 0.225])
    meta.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    who = Table(
        [[Paragraph("QUOTATION FOR", styles["head"]), ""],
         [Paragraph("<br/>".join(theirs), styles["body"]), meta]],
        colWidths=[wide * 0.56, wide * 0.44])
    who.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 4),
    ]))
    flow.append(who)

    if f.get("subject"):
        flow.append(Spacer(1, 5 * mm))
        flow.append(Paragraph("RE", styles["head"]))
        flow.append(Paragraph(f"<b>{f['subject']}</b>", styles["section"]))

    flow.append(Spacer(1, 6 * mm))

    # ---- THE WORK, SECTION BY SECTION -----------------------------------
    named = [sec for sec in f["sections"] if sec["title"]]
    for at, sec in enumerate(f["sections"]):
        block: list = []
        if sec["title"]:
            band = Table(
                [[Paragraph(sec["title"].upper(), styles["sect"]),
                  Paragraph(
                      f"{sec['count']} item{'' if sec['count'] == 1 else 's'}"
                      f" &nbsp;·&nbsp; {_money(sec['subtotal'], cur)}",
                      ParagraphStyle("r", parent=styles["small"],
                                     alignment=2))]],
                colWidths=[wide * 0.62, wide * 0.38])
            band.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), brand.TINT),
                # The accent bar. A section is a division of the work, and a
                # bar at its edge says so without a box around the whole of
                # it - a box would claim the lines below belong to a
                # different document.
                ("LINEBEFORE", (0, 0), (0, -1), 2.6, brand.INK),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (0, -1), 8),
                ("RIGHTPADDING", (-1, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            block.append(band)
            block.append(Spacer(1, 1.6 * mm))

        rows = [_head_row(styles)]
        for line in sec["lines"]:
            rows.append([
                Paragraph(line["description"], styles["body"]),
                Paragraph(_qty(line["quantity"]),
                          ParagraphStyle("c", parent=styles["body"],
                                         alignment=1)),
                Paragraph(line["pack"] or "",
                          ParagraphStyle("c2", parent=styles["small"],
                                         alignment=1)),
                Paragraph(_price(line["unit_price"], cur,
                                 line["quantity"], line["line_total"]),
                          ParagraphStyle("r2", parent=styles["body"],
                                         alignment=2)),
                Paragraph(f"<b>{_money(line['line_total'], cur)}</b>",
                          ParagraphStyle("r3", parent=styles["strong"],
                                         alignment=2)),
            ])
        rows.append([Paragraph(
                         f"Subtotal{' · ' + sec['title'] if sec['title'] else ''}",
                         ParagraphStyle("r4", parent=styles["small"],
                                        alignment=2)),
                     "", "", "",
                     Paragraph(f"<b>{_money(sec['subtotal'], cur)}</b>",
                               ParagraphStyle("r5", parent=styles["strong"],
                                              alignment=2))])

        table = Table(rows, colWidths=cols, repeatRows=1)
        last = len(rows) - 1
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), brand.INK),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            # A hairline under each line rather than a tint on alternate
            # ones: the sections already carry the tint, and two tints on one
            # page is a pattern rather than a structure.
            ("LINEBELOW", (0, 1), (-1, last - 1), 0.4, brand.RULE),
            ("LINEABOVE", (0, last), (-1, last), 0.8, brand.INK),
            ("TOPPADDING", (0, last), (-1, last), 7),
            # The label gets the width of four columns. Left in the one
            # narrow UNIT PRICE column it stacked "Subtotal - THEATRE
            # CONSUMABLES" three words deep and looked like a fault.
            ("SPAN", (0, last), (3, last)),
        ]))
        # A SHORT SECTION STAYS WHOLE. A band at the foot of a page with its
        # lines overleaf reads as an empty section, so anything that could
        # fit on one page is kept on one.
        #
        # A LONG ONE IS ALLOWED TO BREAK, because forcing forty lines onto
        # one page leaves most of the page before it blank. It breaks
        # safely: `repeatRows=1` reprints the column heads, so the far side
        # of the break is still readable, and the band and the first rows
        # are held together so the break never falls right under the title.
        if len(sec["lines"]) <= 14:
            flow.append(KeepTogether(block + [table]))
        else:
            flow += block
            flow.append(table)
        if at < len(f["sections"]) - 1:
            flow.append(Spacer(1, 5 * mm))

    # ---- WHAT IT COMES TO -----------------------------------------------
    flow.append(Spacer(1, 6 * mm))
    sums = []
    if f.get("tax") is not None:
        sums.append(["", Paragraph("Subtotal", styles["body"]),
                     Paragraph(_money(f["total"], cur),
                               ParagraphStyle("s1", parent=styles["strong"],
                                              alignment=2))])
        sums.append(["",
                     Paragraph(f"Tax ({f['tax_percent']:g}%)", styles["body"]),
                     Paragraph(_money(f["tax"], cur),
                               ParagraphStyle("s2", parent=styles["strong"],
                                              alignment=2))])
    if sums:
        lead = Table(sums, colWidths=[wide * 0.52, wide * 0.24, wide * 0.24])
        lead.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        flow.append(lead)
        flow.append(Spacer(1, 1.5 * mm))

    # WHAT THEY HAVE ALREADY HANDED OVER, AND WHAT IS LEFT.
    #
    # Drawn only where there IS a deposit: a quotation with nothing paid
    # against it must not carry a line reading "less paid 0.00", which looks
    # like a mistake in the document rather than an absence of one.
    #
    # The band at the bottom then says BALANCE DUE rather than TOTAL, because
    # the figure in it has changed meaning - and a customer reading "TOTAL
    # 70.00" under lines adding to 110.00 would reasonably think the paper
    # was wrong.
    paid = float(f.get("paid") or 0.0)
    if paid:
        note = (f" · {f['paid_note']}" if f.get("paid_note") else "")
        after = Table(
            [["", Paragraph(f"Less paid{note}", styles["body"]),
              Paragraph(f"-{_money(paid, cur)}",
                        ParagraphStyle("s3", parent=styles["strong"],
                                       alignment=2))]],
            # WIDER THAN THE ROWS ABOVE IT, because this label carries the
            # note with it - "Less paid · deposit, EcoCash" - and at the
            # 0.24 the tax rows use it wrapped onto a second line, leaving
            # the amount stranded beside the wrap. Rendered and looked at.
            colWidths=[wide * 0.34, wide * 0.42, wide * 0.24])
        after.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        flow.append(after)
        flow.append(Spacer(1, 1.5 * mm))

    grand = Table(
        [["", Paragraph("BALANCE DUE" if paid else "TOTAL", styles["totl"]),
          Paragraph(_money(f["balance"] if paid else f["due"], cur),
                    styles["totw"])]],
        # "BALANCE DUE" IS TWO WORDS AND "TOTAL" IS ONE. The band was sized
        # for the short one, so the longer label broke over two lines inside
        # a solid colour block - which on the one figure the customer is
        # going to pay looks like a fault in the paper. Measured by
        # rendering it, not by reading the table.
        colWidths=([wide * 0.40, wide * 0.30, wide * 0.30] if paid
                   else [wide * 0.52, wide * 0.18, wide * 0.30]))
    grand.setStyle(TableStyle([
        ("BACKGROUND", (1, 0), (-1, -1), brand.INK),
        ("VALIGN", (1, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (1, 0), (-1, -1), 10),
        ("RIGHTPADDING", (1, 0), (-1, -1), 10),
        ("TOPPADDING", (1, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (1, 0), (-1, -1), 9),
    ]))
    flow.append(grand)

    #: FOLLOWS THE FIGURE ABOVE IT. Where a deposit has been taken the band
    #: says BALANCE DUE, so converting the whole bill here would have the
    #: customer transfer the wrong amount in the other currency - and that
    #: is the number a clinic's accounts department actually types.
    shown = (f.get("also_balance") if paid and f.get("also_balance") is not None
             else f["also_total"])
    if shown is not None and f["also_currency"]:
        flow.append(Spacer(1, 2.5 * mm))
        flow.append(Paragraph(
            f"<b>{f['also_currency']} {shown:,.2f}</b> at "
            f"{f['also_rate']:,.4f} {f['also_currency']} to the "
            f"{f['currency']}, the rate on {f['quoted_on']}.",
            ParagraphStyle("alt", parent=styles["small"], alignment=2)))

    flow.append(Spacer(1, 5 * mm))
    flow.append(Paragraph(
        f"These prices hold until <b>{f['holds_until_said']}</b>.",
        styles["body"]))

    # ---- BANKING, TERMS, NOTES ------------------------------------------
    tail: list = []
    if (f["banking"] or "").strip():
        pairs = []
        for bit in f["banking"].splitlines():
            if not bit.strip():
                continue
            label, sep, value = bit.partition(":")
            if sep:
                pairs.append([Paragraph(label.strip().upper(), styles["lbl"]),
                              Paragraph(f"<b>{value.strip()}</b>",
                                        styles["val"])])
            else:
                pairs.append([Paragraph("", styles["lbl"]),
                              Paragraph(bit.strip(), styles["body"])])
        panel_rows = [[Paragraph("BANK DETAILS", styles["head"]), ""]] + pairs
        panel = Table(panel_rows, colWidths=[wide * 0.26, wide * 0.74])
        panel.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), brand.TINT),
            ("BOX", (0, 0), (-1, -1), 0.6, brand.RULE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, 0), 9),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 9),
            ("TOPPADDING", (0, 1), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -2), 2),
        ]))
        tail.append(Spacer(1, 6 * mm))
        tail.append(panel)

    for title, body in (("TERMS & CONDITIONS", f["terms"]),
                        ("NOTES", f["notes"])):
        if not (body or "").strip():
            continue
        tail.append(Spacer(1, 5 * mm))
        tail.append(Paragraph(title, styles["head"]))
        tail.append(Spacer(1, 1 * mm))
        tail.append(Paragraph(body.replace("\n", "<br/>"), styles["body"]))
    flow += tail

    def page(canvas, document):
        _running(canvas, document, f)

    doc.build(flow, onFirstPage=page, onLaterPages=page)
    return out.getvalue()


def _rule(width: float, colour, thickness: float = 0.8) -> Table:
    """A horizontal rule as a flowable, so it sits in the flow."""
    bar = Table([[""]], colWidths=[width], rowHeights=[thickness])
    bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colour),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                             ("TOPPADDING", (0, 0), (-1, -1), 0),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return bar


def _running(canvas, doc, f: dict) -> None:
    """The quiet band on later pages, and the footer on every one.

    Page one carries the full letterhead as a flowable, so it gets no band -
    two letterheads on one page is what the old version did and it printed
    the word QUOTATION twice.
    """
    brand.use_fonts()
    canvas.saveState()
    page_w, page_h = doc.pagesize

    if canvas.getPageNumber() > 1:
        art = brand.mark(f["from"].get("logo", ""), height=7 * mm)
        if art is None:
            art = brand.logo(height=7 * mm)
        if art is not None:
            art.drawOn(canvas, doc.leftMargin, page_h - 13 * mm)
        canvas.setFont("Manrope-Bold", 9)
        canvas.setFillColor(brand.NAVY)
        canvas.drawRightString(page_w - doc.rightMargin, page_h - 11 * mm,
                               f"QUOTATION {f['number']}")
        canvas.setStrokeColor(brand.RULE)
        canvas.setLineWidth(0.7)
        canvas.line(doc.leftMargin, page_h - 15.5 * mm,
                    page_w - doc.rightMargin, page_h - 15.5 * mm)

    canvas.setStrokeColor(brand.RULE)
    canvas.setLineWidth(0.6)
    canvas.line(doc.leftMargin, 14 * mm, page_w - doc.rightMargin, 14 * mm)
    canvas.setFont("Manrope-Regular", 7.3)
    canvas.setFillColor(brand.FAINT)
    foot = " · ".join(x for x in (f["from"]["name"], f["from"]["phone"],
                                  f["from"]["email"]) if x)
    canvas.drawString(doc.leftMargin, 10 * mm, foot[:120])
    canvas.drawRightString(page_w - doc.rightMargin, 10 * mm,
                           f"Page {canvas.getPageNumber()}")
    canvas.restoreState()


# -------------------------------------------------------------- the Word
class WordUnavailable(RuntimeError):
    """Said rather than raised as a 500. See the note at the top."""


def as_docx(f: dict) -> bytes:
    """The same quotation as a real Word document.

    Real paragraphs and a real table. Theirs was one PNG in a .docx, which is
    why nobody could change a quantity without starting again.
    """
    try:
        import docx
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt, RGBColor
        from docx.shared import Mm
    except ImportError as why:  # pragma: no cover - a deployment fault
        raise WordUnavailable(
            "Word documents are not available on this server "
            f"({why}). The PDF is, and prints the same quotation.") from why

    cur = f["currency"]
    d = docx.Document()
    for section in d.sections:
        section.left_margin = Mm(18)
        section.right_margin = Mm(18)
        section.top_margin = Mm(16)
        section.bottom_margin = Mm(16)

    # THE SAME TYPE AS THE REPORTS, which is what was asked for. Manrope
    # where the machine has it; Word falls back on its own if not, and a
    # fallback typeface is a far smaller problem than a document nobody can
    # edit.
    normal = d.styles["Normal"]
    normal.font.name = "Manrope"
    normal.font.size = Pt(10)

    # THE PHARMACY'S OWN MARK, the product's only where it has none.
    art = d.add_paragraph()
    art.alignment = WD_ALIGN_PARAGRAPH.LEFT
    drawn = False
    uri = f["from"].get("logo", "")
    if uri.startswith("data:") and "svg" not in uri.split(",")[0].lower():
        try:
            import base64
            raw = io.BytesIO(base64.b64decode(uri.partition(",")[2]))
            art.add_run().add_picture(raw, height=Mm(11))
            drawn = True
        except Exception:
            # Same rule as `brand.mark`: a logo is never worth a failed
            # document.
            drawn = False
    if not drawn and brand.LOGO.exists():
        art.add_run().add_picture(str(brand.LOGO), height=Mm(11))

    title = d.add_paragraph()
    run = title.add_run("QUOTATION")
    run.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = RGBColor(0x03, 0x21, 0x53)
    d.add_paragraph(f"{f['number']} · {f['quoted_on_said']}")
    if f.get("subject"):
        subject = d.add_paragraph()
        subject.add_run(f["subject"]).bold = True

    who = d.add_table(rows=2, cols=2)
    who.alignment = WD_TABLE_ALIGNMENT.LEFT
    who.cell(0, 0).text = "QUOTATION FOR"
    who.cell(0, 1).text = "FROM"
    theirs = [f["customer"]["name"] or "no customer named yet"]
    if f["customer"]["address"]:
        theirs += f["customer"]["address"].splitlines()
    if f["customer"]["contact"]:
        theirs.append(f["customer"]["contact"])
    if f["customer"]["reference"]:
        theirs.append(f"Your reference: {f['customer']['reference']}")
    ours = [f["from"]["name"]]
    for bit in (f["from"]["branch"], f["from"]["address"],
                f"Tel: {f['from']['phone']}" if f["from"]["phone"] else "",
                f["from"]["email"],
                f"VAT: {f['from']['vat_number']}"
                if f["from"]["vat_number"] else ""):
        if bit:
            ours += str(bit).splitlines()
    who.cell(1, 0).text = "\n".join(theirs)
    who.cell(1, 1).text = "\n".join(ours)

    d.add_paragraph()
    table = d.add_table(rows=1, cols=4)
    table.style = "Light Grid Accent 1"
    for at, text in enumerate(("Item", "Qty", "Unit price", "Total")):
        cell = table.rows[0].cells[at]
        cell.text = text
        for para in cell.paragraphs:
            for r in para.runs:
                r.bold = True

    def _money_row(label: str, amount: float, *, bold: bool = True) -> None:
        cells = table.add_row().cells
        cells[0].text = label
        cells[3].text = _money(amount, cur)
        if bold:
            for cell in (cells[0], cells[3]):
                for para in cell.paragraphs:
                    for r in para.runs:
                        r.bold = True
        for para in cells[3].paragraphs:
            para.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    # WALKED BY SECTION, exactly as the PDF walks it. The flat list this
    # used to walk could not carry the per-section subtotals, and once a
    # quotation had tax on it the Word file's "Total" was the figure BEFORE
    # tax while the PDF's was after - two documents with one number on them
    # disagreeing about what was owed, which is the whole thing `facts`
    # exists to make impossible.
    for sec in f["sections"]:
        if sec["title"]:
            row = table.add_row().cells
            # A HEADING IS MERGED ACROSS THE ROW, for the reason the PDF
            # merges it: it is not a line with a missing price.
            merged = row[0].merge(row[3])
            merged.text = sec["title"].upper()
            for para in merged.paragraphs:
                for r in para.runs:
                    r.bold = True
        for line in sec["lines"]:
            row = table.add_row().cells
            what = line["description"]
            if line["pack"]:
                what += f" · {line['pack']}"
            row[0].text = what
            row[1].text = _qty(line["quantity"])
            row[2].text = _price(line["unit_price"], cur,
                                 line["quantity"], line["line_total"])
            row[3].text = _money(line["line_total"], cur)
            for at in (1, 2, 3):
                for para in row[at].paragraphs:
                    para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if sec["title"]:
            _money_row(f"Subtotal · {sec['title']}", sec["subtotal"])

    if f.get("tax") is not None:
        _money_row("Subtotal", f["total"], bold=False)
        _money_row(f"Tax ({f['tax_percent']:g}%)", f["tax"], bold=False)
    #: The same three lines as the PDF, in the same order, because the two
    #: are the same document in two formats and a customer may hold both.
    paid = float(f.get("paid") or 0.0)
    if paid:
        note = (f" · {f['paid_note']}" if f.get("paid_note") else "")
        _money_row(f"Less paid{note}", -paid, bold=False)
    _money_row("BALANCE DUE" if paid else "TOTAL",
               f["balance"] if paid else f["due"])

    #: THE CONVERSION FOLLOWS THE FIGURE ABOVE IT. A customer who has paid
    #: a deposit transfers the balance, so converting the whole bill would
    #: have them send the wrong amount in the other currency.
    if paid and f.get("also_balance") is not None and f["also_currency"]:
        d.add_paragraph(
            f"{f['also_currency']} {f['also_balance']:,.2f} at "
            f"{f['also_rate']:g} to the {f['currency']}")
    elif f["also_total"] is not None and f["also_currency"]:
        d.add_paragraph(
            f"{f['also_currency']} {f['also_total']:,.2f} at "
            f"{f['also_rate']:,.4f} {f['also_currency']} to the "
            f"{f['currency']}, the rate on {f['quoted_on_said']}.")

    d.add_paragraph(f"These prices hold until {f['holds_until_said']}.")

    for title_text, body in (("Terms", f["terms"]),
                             ("Banking", f["banking"]),
                             ("Notes", f["notes"])):
        if not (body or "").strip():
            continue
        head = d.add_paragraph()
        head.add_run(title_text).bold = True
        for bit in body.splitlines():
            if bit.strip():
                d.add_paragraph(bit)
    if f["prepared_by"]:
        d.add_paragraph(f"Prepared by {f['prepared_by']}.")

    out = io.BytesIO()
    d.save(out)
    return out.getvalue()
