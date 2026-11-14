"""The claim, printed the way the funder holds it.

WHAT THIS IS, AND WHY IT IS NOT ONE OF THE OTHER THREE

The product already prints three things about a claim and this is none of
them:

  claim_form.py     the pre-printed stationery a pharmacy buys by the box,
                    filled in. What we ASK the funder for.
  claim_form_rx.py  the same claim set as an RX5000 document.
  claim_copy.py     the certified copy of the prescription for the file and
                    the inspector.

This is the funder's DECISION: their claim number, their status, their
response messages, and what they allowed on each line. NH263's own result
screen has a Print Claim button for exactly this, and the sheet it produces
is what a pharmacy staples to a query six months later - "you accepted this
on the twenty-first of October, here is your own claim number and the amount
you allowed".

So the facts on it are theirs and must not be recomputed here. Everything is
read from the capture kept on the claim at the moment it was answered. A
sheet that reprices itself from today's catalogue cannot settle an argument,
which is the whole reason the capture is stored.

THE LAYOUT IS THEIRS, THE SETTING IS OURS

Two blocks at the top - the member on the left, the pharmacy and the claim on
the right - then the lines, then the totals, then what they said. That is
their arrangement and the pharmacists using this read it every day.

What is ours: the pharmacy's name is the loudest thing on the page rather
than a line of 8pt above a practice number, labels recede and values carry,
a warning sits under the line it is about instead of being a row of its own,
and nothing absent is printed as a dash.
"""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from . import brand

RULE = brand.RULE
TINT = brand.TINT

#: What a response code means on paper. The screen says this too; a sheet
#: that travels to a funder has to carry it on its own.
STANDING = {
    "approved": "Accepted in full",
    "partial": "Accepted in part",
    "rejected": "Rejected",
    "deferred": "Held at the pharmacy, not yet sent",
    "reversed": "Reversed",
    "submitted": "With the funder",
}

BIO = {
    "signed": "Biometrically signed by the patient",
    "bypass": "Sent on the funder's bypass, with the reason",
}


def _styles() -> dict:
    st = brand.styles()
    figure = ParagraphStyle("fig", parent=st["small"], alignment=2,
                            fontName="Manrope-Semibold", textColor=brand.BODY)
    total = ParagraphStyle("tot", parent=st["strong"], alignment=2,
                           fontName="Manrope-Bold", fontSize=11, leading=13,
                           textColor=brand.INK)
    said = ParagraphStyle("said", parent=st["small"], fontSize=7.4, leading=9.4,
                          leftIndent=6, textColor=brand.STOP)
    return {**st, "figure": figure, "total": total, "said": said}


def _fact(st, label: str, value: str) -> list:
    """A labelled fact, or the absence said in words.

    Never a dash. This page is read by somebody deciding whether to pay, and
    a dash beside "Authorisation" is something they have to interpret.
    """
    text = str(value or "").strip()
    return [Paragraph(label.upper(), st["head"]),
            Paragraph(text or "not recorded",
                      st["strong"] if text else st["small"])]


def _block(st, rows: list, widths: list) -> Table:
    table = Table(rows, colWidths=widths)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return table


def build(capture: dict, *, pharmacy: str, pharmacy_address: str = "",
          captured_by: str = "", prescriber: str = "",
          prescriber_number: str = "", patient_born: str = "") -> bytes:
    """One A4 page from one capture result. `capture` is claim_capture.result."""
    st = _styles()
    # WHETHER THIS SHEET IS ABOUT A REHEARSAL. Read off the capture, which has
    # carried `filed_as_test` since it was first built; the name `rehearsal`
    # was used below and never bound, so every capture sheet raised NameError
    # rather than printing - including the ones that most needed the mark.
    rehearsal = bool(capture.get("filed_as_test"))
    money = _money_of(capture)
    totals = capture.get("totals") or {}
    status = (capture.get("status") or "").lower()
    standing = (capture.get("response_said")
                or STANDING.get(status, status.title() or "Sent"))

    buf = io.BytesIO()
    number = capture.get("claim_number") or capture.get("sale_number") or ""
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=32 * mm, bottomMargin=18 * mm,
        title=f"Claim {number}", author=pharmacy)

    when = capture.get("captured_at")
    stamp = f"{number} · {_when(when)}" if number else _when(when)

    def furniture(canvas, d):
        brand.letterhead(
            canvas, d, kind="Claim", stamp=stamp, footer_left=pharmacy,
            footer_right="What the funder answered, as it was answered.")

    flow: list = []
    flow.append(Paragraph(pharmacy, st["title"]))
    bits = [x for x in (pharmacy_address,
                        f"Practice {capture['provider_number']}"
                        if capture.get("provider_number") else "") if x]
    if bits:
        flow.append(Paragraph(" &middot; ".join(bits), st["sub"]))
    if rehearsal:
        # Immediately under the pharmacy's name, where it cannot be filed
        # without being read. A sheet that reaches an accountant or a funder
        # with a transaction number on it and no mark is a sheet that will be
        # treated as a claim.
        flow.append(Paragraph(
            "FILED AS A TEST. This claim was sent to the funder marked as a "
            "test, so it will not be paid. The amounts below are their "
            "answer to a rehearsal.", st["warn"]))
    flow.append(Spacer(1, 5 * mm))

    # ---- who it is for, and what became of it ---------------------------
    # The funder's own fund code beside their name, because the two are not
    # the same thing to them: "First Mutual Health" is the scheme and
    # "FMH Gold USD" is the fund that pays, and a query quotes the fund.
    funder = capture.get("funder") or ""
    if capture.get("funder_code") and capture["funder_code"] != funder:
        funder = f"{funder} · {capture['funder_code']}" if funder             else capture["funder_code"]
    member = " · ".join(x for x in (capture.get("member_number") or "",
                                    capture.get("suffix") or "") if x)
    left = _block(st, [
        _fact(st, "Funder", funder),
        _fact(st, "Member", member),
        _fact(st, "Patient", capture.get("patient") or ""),
        _fact(st, "Date of birth", patient_born),
        _fact(st, "Fingerprint", BIO.get(capture.get("biometric") or "", "")),
    ], [24 * mm, 56 * mm])
    right = _block(st, [
        _fact(st, "Claim number", capture.get("claim_number") or ""),
        _fact(st, "Claim date", _when(when)),
        _fact(st, "Status", standing),
        _fact(st, "Transaction", capture.get("transaction_number") or ""),
        _fact(st, "Captured by", captured_by),
    ], [24 * mm, 56 * mm])

    both = Table([[left, right]], colWidths=[84 * mm, 84 * mm], hAlign="LEFT")
    both.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (0, 0), 0),
        ("LEFTPADDING", (1, 0), (1, 0), 10),
        ("LINEBEFORE", (1, 0), (1, 0), 0.6, RULE),
    ]))
    flow.append(both)
    flow.append(Spacer(1, 6 * mm))

    # ---- the lines, with the funder's word under each --------------------
    #
    # THE LAST TWO COLUMNS BELONG TO A FUNDER. Where none answered, this page
    # used to rule them and print "not said" on every row - a table two thirds
    # empty, which reads as a claim that went wrong rather than as a claim
    # nobody was asked about. They are dropped instead, and the sentence under
    # the table says who answered and why it was not a funder.
    theirs = bool(capture.get("from_the_funder"))
    # ON THE PAPER TOO. This is the sheet a pharmacy files and argues a claim
    # from months later, and a rehearsal prints identically to a claim without
    # it - same transaction number, same approved amounts, no money ever.
    rehearsal = theirs and capture.get("filed_as_test") is not False
    head = ["Code", "Medicine", "Diag.", "Qty", "Claimed"]
    if theirs:
        head += ["Scheme", "Patient"]
    rows = [[Paragraph(h.upper(), st["head"]) for h in head[:3]]
            + [Paragraph(h.upper(), ParagraphStyle(
                "hr", parent=st["head"], alignment=2)) for h in head[3:]]]
    marks = []
    for line in capture.get("lines") or []:
        name = line.get("description") or f"Line {line.get('line_number')}"
        said = (line.get("said") or "").strip()
        # WHAT TOOK THE MONEY OFF THIS LINE, under the medicine it came off.
        # A claim is argued from this page, and "short paid" without the levy,
        # the discount or the amount above their price is the half of the
        # sentence that cannot be argued with.
        took = " · ".join(f"{v['name']} {money(v['amount'])}"
                          for v in (line.get("values") or []) if v.get("amount"))
        under = [Paragraph(t, st["said"]) for t in (said, took) if t]
        cell = ([Paragraph(name, st["strong"])] + under if under
                else Paragraph(name, st["strong"]))
        row = [
            Paragraph(str(line.get("code") or ""), st["small"]),
            cell,
            Paragraph(str(line.get("icd10") or ""), st["small"]),
            Paragraph(_qty(line.get("quantity")), st["figure"]),
            Paragraph(money(line.get("gross")), st["figure"]),
        ]
        if theirs:
            row += [Paragraph(money(line.get("nett")), st["figure"]),
                    Paragraph(money(line.get("patient_pays")), st["figure"])]
        rows.append(row)
        if (line.get("status") or "") == "REJECTED":
            marks.append(len(rows) - 1)

    # The claim's own totals, which exist whoever worked them out: the levy
    # this pharmacy applied is a figure about the claim and not about any one
    # medicine, so it is printed here and not spread across the lines.
    total = ["", Paragraph("Total", st["strong"]), "", "",
             Paragraph(money(totals.get("gross")), st["total"])]
    if theirs:
        total += [Paragraph(money(totals.get("nett")), st["total"]),
                  Paragraph(money(totals.get("patient_pays")), st["total"])]
    rows.append(total)

    # THE MONEY COLUMNS HOLD THE MONEY. At 22mm "USD 12.00" wrapped to two
    # lines while "USD 9.77" beside it did not, so the claim's own total was
    # the one figure on the page broken in half - on the sheet a pharmacy
    # argues the claim from. The text block is 178mm; this uses 174 of it.
    widths = [18 * mm, 55 * mm, 14 * mm, 12 * mm, 25 * mm]
    if theirs:
        widths += [25 * mm, 25 * mm]
    else:
        # The space the two columns held goes to the medicine, which is the
        # column that was being wrapped to make room for them.
        widths[1] += 50 * mm
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, brand.INK),
        ("LINEBELOW", (0, 1), (-1, -3), 0.4, RULE),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, brand.INK),
        ("BACKGROUND", (0, -1), (-1, -1), TINT),
    ]
    # A refused line marked on the page itself. On their print it is a
    # sentence in a different table and the medicine it belongs to is three
    # columns away; here the line is struck down its left edge.
    for at in marks:
        style.append(("LINEBEFORE", (0, at), (0, at), 1.6, colors.HexColor("#a8341f")))
    table.setStyle(TableStyle(style))
    flow.append(table)

    # ---- what they said about the claim as a whole -----------------------
    messages = [m for m in (capture.get("messages") or [])
                if (m.get("said") or m.get("theirs"))]
    if messages:
        block = [Spacer(1, 6 * mm), Paragraph("WHAT THE FUNDER SAID", st["head"])]
        for m in messages:
            code = (m.get("code") or "").strip()
            text = (m.get("said") or m.get("theirs") or "").strip()
            block.append(Paragraph(
                f"<b>{code}</b> &nbsp;{text}" if code else text,
                st["warn"] if m.get("kind") in ("refused", "warning")
                else st["body"]))
        flow.append(KeepTogether(block))

    if not theirs:
        flow.append(Spacer(1, 4 * mm))
        flow.append(Paragraph(
            capture.get("nothing_from_the_funder")
            or "No funder has answered this claim.", st["warn"]))
        # NUMBERED HERE TOO, for the same reason as on the screen: a sheet
        # taken to a funder is argued one point at a time, and "the third
        # one" has to mean something to both people holding a copy.
        for at, point in enumerate(capture.get("nothing_points") or [], start=1):
            flow.append(Paragraph(f"{at}. {point}", st["warn"]))
        flow.append(Paragraph(
            f"What the scheme carries and what the patient owes are the "
            f"totals above, for the claim as a whole. They are not split per "
            f"medicine, because the levy is not charged per medicine.",
            st["body"]))

    if prescriber or prescriber_number:
        flow.append(Spacer(1, 6 * mm))
        flow.append(Paragraph("PRESCRIBED BY", st["head"]))
        flow.append(Paragraph(
            " ".join(x for x in (prescriber_number, prescriber) if x),
            st["body"]))

    if capture.get("reversed_at"):
        flow.append(Spacer(1, 5 * mm))
        flow.append(Paragraph(
            f"REVERSED {_when(capture['reversed_at'])}"
            + (f" &middot; {capture['reversal_reason']}"
               if capture.get("reversal_reason") else ""), st["warn"]))

    doc.build(flow, onFirstPage=furniture, onLaterPages=furniture)
    return buf.getvalue()


def _money_of(capture: dict):
    """Money in the currency the claim was answered in, or nothing at all."""
    code = ((capture.get("totals") or {}).get("currency") or "").upper()

    def write(amount) -> str:
        if amount is None or amount == "":
            # Not zero. A funder that said nothing about a figure has not said
            # nought, and printing 0.00 would be us putting words in their
            # mouth on the one page that exists to quote them.
            return "not said"
        return f"{code} {float(amount):,.2f}" if code else f"{float(amount):,.2f}"

    return write


def _qty(value) -> str:
    if value in (None, ""):
        return ""
    number = float(value)
    return str(int(number)) if number == int(number) else f"{number:g}"


def _when(value) -> str:
    if not value:
        return "not recorded"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    return value.strftime("%d %b %Y %H:%M")
