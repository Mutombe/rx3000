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
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from . import brand


def _money(value, currency: str) -> str:
    if value is None:
        return ""
    return f"{currency} {float(value):,.2f}"


def _qty(value) -> str:
    if value is None:
        return ""
    whole = float(value)
    return f"{whole:,.0f}" if abs(whole - round(whole)) < 0.005 else f"{whole:,.2f}"


# --------------------------------------------------------------- the PDF
def as_pdf(f: dict) -> bytes:
    """The quotation on the pharmacy's own letterhead."""
    styles = brand.styles()
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        # 32mm, NOT THE 26 THIS STARTED AT. The band's hairline sits 30mm
        # down, and a 19pt title beginning at 26 began ABOVE IT - the Q
        # touching the rule. Measured rather than nudged: the rule is at
        # `top`, so the first flowable has to start below it.
        topMargin=32 * mm, bottomMargin=20 * mm,
        title=f"Quotation {f['number']}",
        author=f["from"]["name"] or "RX5000")

    flow: list = []
    flow.append(Paragraph("QUOTATION", styles["title"]))
    flow.append(Paragraph(
        f"{f['number']} &nbsp;·&nbsp; {f['quoted_on']}", styles["sub"]))
    flow.append(Spacer(1, 6 * mm))

    # WHO IT IS FOR AND WHO IT IS FROM, side by side. The customer block
    # leads, because the person opening it is looking for their own name.
    theirs = [f"<b>{f['customer']['name'] or 'no customer named yet'}</b>"]
    if f["customer"]["address"]:
        theirs += f["customer"]["address"].splitlines()
    if f["customer"]["contact"]:
        theirs.append(f["customer"]["contact"])
    if f["customer"]["reference"]:
        theirs.append(f"Your reference: {f['customer']['reference']}")

    ours = [f"<b>{f['from']['name']}</b>"]
    if f["from"]["branch"]:
        ours.append(f["from"]["branch"])
    if f["from"]["address"]:
        ours += f["from"]["address"].splitlines()
    if f["from"]["phone"]:
        ours.append(f"Tel: {f['from']['phone']}")
    if f["from"]["email"]:
        ours.append(f["from"]["email"])
    if f["from"]["vat_number"]:
        ours.append(f"VAT: {f['from']['vat_number']}")

    head = Table(
        [[Paragraph("QUOTATION FOR", styles["head"]),
          Paragraph("FROM", styles["head"])],
         [Paragraph("<br/>".join(theirs), styles["body"]),
          Paragraph("<br/>".join(ours), styles["body"])]],
        colWidths=[(doc.width) * 0.54, (doc.width) * 0.46])
    head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    flow.append(head)
    flow.append(Spacer(1, 6 * mm))

    # THE LINES.
    cur = f["currency"]
    rows = [[Paragraph("ITEM", styles["head"]),
             Paragraph("QTY", styles["head"]),
             Paragraph("UNIT PRICE", styles["head"]),
             Paragraph("TOTAL", styles["head"])]]
    headings: list[int] = []
    for line in f["lines"]:
        if line["is_heading"]:
            headings.append(len(rows))
            rows.append([Paragraph(line["description"].upper(),
                                   styles["strong"]), "", "", ""])
            continue
        what = line["description"]
        if line["pack"]:
            # THE PACK INSIDE THE ITEM CELL, as theirs has it. A price is not
            # comparable without it, and it does not earn a column.
            what += f" <font color='#8a8a99'>· {line['pack']}</font>"
        rows.append([
            Paragraph(what, styles["body"]),
            Paragraph(_qty(line["quantity"]), styles["body"]),
            Paragraph(_money(line["unit_price"], cur), styles["body"]),
            Paragraph(_money(line["line_total"], cur), styles["strong"]),
        ])

    rows.append([Paragraph("Total", styles["strong"]), "", "",
                 Paragraph(_money(f["total"], cur), styles["mono"])])

    # THE TOTAL COLUMN IS THE WIDEST, which looks wrong written down and is
    # right on the page: it carries the longest string in the table. At 18%
    # "USD 5,096.40" in 11.5pt broke over two lines, so the one figure the
    # customer looks for first was the only thing on the sheet that wrapped.
    table = Table(rows, colWidths=[doc.width * 0.46, doc.width * 0.11,
                                   doc.width * 0.19, doc.width * 0.24],
                  repeatRows=1)
    style = brand.table_style(len(rows))
    style += [
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEABOVE", (0, len(rows) - 1), (-1, len(rows) - 1), 0.9, brand.INK),
        ("TOPPADDING", (0, len(rows) - 1), (-1, len(rows) - 1), 6),
    ]
    for at in headings:
        # A heading row spans the lot: it is not a thing being sold, so it
        # must not sit in the item column with three empty cells beside it
        # pretending to be a line with no price.
        style += [("SPAN", (0, at), (-1, at)),
                  ("BACKGROUND", (0, at), (-1, at), brand.TINT)]
    table.setStyle(TableStyle(style))
    flow.append(table)

    if f["also_total"] is not None and f["also_currency"]:
        flow.append(Spacer(1, 2.5 * mm))
        flow.append(Paragraph(
            f"<b>{f['also_currency']} {f['also_total']:,.2f}</b> at "
            f"{f['also_rate']:,.4f} {f['also_currency']} to the "
            f"{f['currency']}, the rate on {f['quoted_on']}.",
            styles["small"]))

    flow.append(Spacer(1, 5 * mm))
    flow.append(Paragraph(
        f"These prices hold until <b>{f['holds_until_said']}</b>.",
        styles["body"]))

    tail: list = []
    for title, body in (("TERMS", f["terms"]), ("BANKING", f["banking"]),
                        ("NOTES", f["notes"])):
        if not (body or "").strip():
            continue
        tail.append(Spacer(1, 4 * mm))
        tail.append(Paragraph(title, styles["head"]))
        tail.append(Paragraph(body.replace("\n", "<br/>"), styles["small"]))
    if f["prepared_by"]:
        tail.append(Spacer(1, 4 * mm))
        tail.append(Paragraph(f"Prepared by {f['prepared_by']}.",
                              styles["small"]))
    if tail:
        flow.append(KeepTogether(tail))

    def page(canvas, document):
        # NO `kind` HERE. The band prints the document's kind at the top
        # right, and this page already says QUOTATION in 19pt an inch below
        # it. Two of the same word is not a letterhead, it is a mistake
        # somebody will ask about.
        brand.letterhead(canvas, document, stamp=f["number"],
                         footer_left=f["from"]["name"],
                         footer_right=f"Quotation {f['number']}",
                         logo_uri=f["from"].get("logo", ""))

    doc.build(flow, onFirstPage=page, onLaterPages=page)
    return out.getvalue()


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
    d.add_paragraph(f"{f['number']} · {f['quoted_on']}")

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

    for line in f["lines"]:
        row = table.add_row().cells
        if line["is_heading"]:
            # A HEADING IS MERGED ACROSS THE ROW, for the reason the PDF
            # merges it: it is not a line with a missing price.
            merged = row[0].merge(row[3])
            merged.text = line["description"].upper()
            for para in merged.paragraphs:
                for r in para.runs:
                    r.bold = True
            continue
        what = line["description"]
        if line["pack"]:
            what += f" · {line['pack']}"
        row[0].text = what
        row[1].text = _qty(line["quantity"])
        row[2].text = _money(line["unit_price"], cur)
        row[3].text = _money(line["line_total"], cur)
        for at in (1, 2, 3):
            for para in row[at].paragraphs:
                para.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    last = table.add_row().cells
    last[0].text = "Total"
    last[3].text = _money(f["total"], cur)
    for cell in (last[0], last[3]):
        for para in cell.paragraphs:
            for r in para.runs:
                r.bold = True
    for para in last[3].paragraphs:
        para.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    if f["also_total"] is not None and f["also_currency"]:
        d.add_paragraph(
            f"{f['also_currency']} {f['also_total']:,.2f} at "
            f"{f['also_rate']:,.4f} {f['also_currency']} to the "
            f"{f['currency']}, the rate on {f['quoted_on']}.")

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
