"""The cash-up, as a sheet somebody can file, hand over or defend.

WHY A DOCUMENT AND NOT A SCREEN

A cash-up is the one record in this system that is handed from one person to
another at the moment it is made. The counter counts, the money goes in a bag,
and the bag goes to whoever carries it to the bank — and what has to travel
with it is a statement of what is in it, signed. Today that statement exists
only on the screen it was typed on, so the pharmacy prints a screenshot or
writes the figures on the bag, and a month later a disputed banking has
nothing behind it.

It is also what an accountant asks for. "Send me Tuesday's cash-up" is a
request for a document, and the only answer the product had was "log in and
look at the run list", which is not an answer a bookkeeper can put in a file.

WHAT IS ON IT, AND WHY EACH THING IS THERE

The run, the till, the counter and the times, because a sheet that cannot be
tied back to one drawer on one day proves nothing.

Every instrument on its own row — counted, expected, difference — rather than
one cash figure. Money taken on EcoCash is not money in the drawer, and a
sheet that adds them together is a sheet that cannot be checked against
anything. This is the same list the screen shows, from the same stored
reconciliation, because two arrangements of one count is how a printed sheet
comes to disagree with the system that produced it.

The variance, said in words as well as in figures. "Short by $4.20" is read
correctly by everybody; a negative number in a column is not.

The denomination count where one was taken, because "the drawer was $12 short"
is not a useful record without knowing whether that was one missing twenty and
eight extra singles.

Voids and credits raised on the drawer, which is the first thing anybody looks
at next to a variance: a sale voided after the cash was taken leaves the drawer
over by exactly that amount.

Money that is NOT in this drawer and must not be counted against it — a
driver's round, payments the till could not name an instrument for — stated
beside the variance rather than folded into it.

And two signature lines. The sheet exists to be handed over, and a handover
with nobody's name on either end is the thing it is meant to prevent.

WHAT IT REFUSES TO DO

It renders a cash-up that has been committed, and nothing else. There is no
"preview" of this document, because the expected figure is on it and showing a
counter the expected figure before they count is the one thing a blind count
exists to prevent. `shifts_router` enforces that; it is restated here so a
second caller cannot get it wrong.

Nothing on the page is computed here. Every figure is read out of the stored
reconciliation, which is the figure that was committed — not the figure the
same arithmetic would produce today against a database that has moved on.
"""
from __future__ import annotations

import io
import json
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

from . import brand

LINE = colors.HexColor("#d7d9de")
WASH = colors.HexColor("#f5f6f8")
SHORT = colors.HexColor("#b3261e")
OVER = colors.HexColor("#8a6100")


def _money(value) -> str:
    """A figure on a cash sheet. Never blank, never a dash.

    Zero is a fact on this document — "nothing was taken on card" — and a
    blank in its place reads as a column the sheet failed to fill in.
    """
    try:
        return f"{float(value or 0.0):,.2f}"
    except (TypeError, ValueError):
        return "0.00"


def _when(raw) -> str:
    if isinstance(raw, datetime):
        return f"{raw:%d %b %Y, %H:%M}"
    try:
        return f"{datetime.fromisoformat(str(raw)):%d %b %Y, %H:%M}"
    except (TypeError, ValueError):
        return ""


def variance_words(result: dict) -> str:
    """The variance as a sentence, which is how it is read correctly.

    A DRAWER WHOSE FLOAT NOBODY COUNTED HAS NO VARIANCE, and this says so
    rather than printing a figure that reads exactly like a shortage. That is
    the same rule `cashup.store` applies when it declines to write one.
    """
    if not result.get("float_counted", True):
        return ("Nothing was recorded as being in the drawer before trading "
                "started, so this count cannot be checked against anything. "
                "The figures below are what was counted, not a variance.")
    gap = round(float(result.get("cash_variance") or 0.0), 2)
    if abs(gap) < 0.005:
        return "The drawer balanced to the cent."
    if gap < 0:
        return (f"The drawer is short by {_money(abs(gap))} against what the "
                f"till says was taken.")
    return (f"The drawer is over by {_money(gap)} against what the till says "
            f"was taken.")


def _grid(rows: list[list], widths: list[float], *, tint: list[int] = ()) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, LINE),
        ("LINEBELOW", (0, 1), (-1, -2), 0.25, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    for row in tint:
        style.append(("BACKGROUND", (0, row), (-1, row), WASH))
    table.setStyle(TableStyle(style))
    return table


def build(stored: dict, *, shift, pharmacy: str, branch: str = "",
          counted_by: str = "", printed_by: str = "") -> bytes:
    """Render a committed cash-up to PDF bytes.

    `stored` is what `shifts_router.read_cashup` returns — the reconciliation
    exactly as it was committed, plus the coinage, the note and when it was
    counted. Nothing is recomputed: see the module docstring.
    """
    result = dict(stored.get("result") or {})
    coinage = dict(stored.get("coinage") or {})
    note = (stored.get("notes") or "").strip()
    st = brand.styles()
    buf = io.BytesIO()

    if branch.strip().lower() == pharmacy.strip().lower():
        branch = ""

    run = result.get("run_number") or getattr(shift, "run_number", 0) or 0
    till = result.get("till_no") or getattr(shift, "till_no", "") or ""
    counted_at = stored.get("counted_at") or getattr(shift, "counted_at", None)

    def furniture(canvas, d):
        brand.letterhead(
            canvas, d, kind="Cash-up",
            stamp=f"Run {run}" + (f" · till {till}" if till else ""),
            footer_left=f"{pharmacy}{' · ' + branch if branch else ''}",
            footer_right="Counted blind. The expected figure was not shown "
                         "while the drawer was counted.")

    doc = BaseDocTemplate(
        buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=32 * mm, bottomMargin=20 * mm,
        title=f"{pharmacy}, cash-up run {run}", author=pharmacy)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
                  id="body", showBoundary=0)
    doc.addPageTemplates([PageTemplate(id="all", frames=[frame],
                                       onPage=furniture)])

    flow: list = [
        Paragraph("Cash-up", st["title"]),
        Paragraph(
            f"Run {run}"
            + (f" &middot; till {till}" if till else "")
            + (f" &middot; drawer {getattr(shift, 'draw_no', '')}"
               if getattr(shift, "draw_no", "") else "")
            + f" &middot; opened {_when(getattr(shift, 'opened_at', None))}"
            + f" &middot; counted {_when(counted_at)}"
            + (f" by {counted_by}" if counted_by else ""),
            st["sub"]),
        Spacer(1, 9),
    ]

    # THE VARIANCE FIRST, IN WORDS. It is the one thing anybody opens this
    # sheet to read, and a reader should not have to find it in a column.
    words = variance_words(result)
    tint = (WASH if abs(float(result.get("cash_variance") or 0.0)) < 0.005
            or not result.get("float_counted", True) else
            colors.HexColor("#fdf0ef")
            if float(result.get("cash_variance") or 0.0) < 0
            else colors.HexColor("#fdf7e8"))
    box = Table([[Paragraph(f"<b>{words}</b>", st["body"])]],
                colWidths=[doc.width])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), tint),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    flow += [box, Spacer(1, 10)]

    # ---------------------------------------------------- what was counted
    flow.append(Paragraph("What was counted", st["section"]))
    head = [Paragraph("<b>Taken as</b>", st["body"]),
            Paragraph("<b>Counted</b>", st["body"]),
            Paragraph("<b>The till says</b>", st["body"]),
            Paragraph("<b>Difference</b>", st["body"])]
    rows = [head]
    for line in result.get("lines", []):
        label = line.get("label") or line.get("method") or "Unnamed"
        if line.get("currency"):
            label = f"{label} ({line['currency']})"
        gap = round(float(line.get("difference") or 0.0), 2)
        rows.append([
            Paragraph(label, st["body"]),
            Paragraph(_money(line.get("counted")), st["body"]),
            Paragraph(_money(line.get("system")), st["body"]),
            Paragraph(
                f'<font color="{SHORT if gap < 0 else OVER}">{_money(gap)}</font>'
                if abs(gap) >= 0.005 else _money(gap), st["body"]),
        ])
    rows.append([
        Paragraph("<b>All of it</b>", st["body"]),
        Paragraph(f"<b>{_money(result.get('total_counted'))}</b>", st["body"]),
        Paragraph(f"<b>{_money(result.get('total_system'))}</b>", st["body"]),
        Paragraph(f"<b>{_money(result.get('variance'))}</b>", st["body"]),
    ])
    w = doc.width
    flow += [_grid(rows, [w - 99 * mm, 33 * mm, 33 * mm, 33 * mm],
                   tint=[len(rows) - 1]),
             Spacer(1, 10)]

    # ------------------------------------------------- the drawer's own sum
    flow.append(Paragraph("The drawer", st["section"]))
    drawer_rows = [
        [Paragraph("<b>In the drawer</b>", st["body"]),
         Paragraph("<b>Amount</b>", st["body"])],
        [Paragraph("Float it started with", st["body"]),
         Paragraph(_money(result.get("opening_float"))
                   if result.get("float_counted", True)
                   else "never counted", st["body"])],
        [Paragraph("Petty cash in or out", st["body"]),
         Paragraph(_money(result.get("petty_cash")), st["body"])],
        [Paragraph("Expected in the drawer", st["body"]),
         Paragraph(_money(result.get("expected_cash")), st["body"])],
        [Paragraph("<b>Counted in the drawer</b>", st["body"]),
         Paragraph(f"<b>{_money(result.get('counted_cash'))}</b>", st["body"])],
    ]
    flow += [_grid(drawer_rows, [w - 40 * mm, 40 * mm],
                   tint=[len(drawer_rows) - 1]), Spacer(1, 10)]

    # --------------------------------------------- the notes and the coins
    if coinage:
        flow.append(Paragraph("How the cash was made up", st["section"]))
        coins = [[Paragraph("<b>Denomination</b>", st["body"]),
                  Paragraph("<b>How many</b>", st["body"]),
                  Paragraph("<b>Comes to</b>", st["body"])]]
        for face, count in sorted(
                coinage.items(),
                key=lambda kv: -(float(kv[0]) if str(kv[0]).replace(".", "", 1)
                                 .isdigit() else 0)):
            try:
                value = float(face) * int(count or 0)
            except (TypeError, ValueError):
                continue
            if not int(count or 0):
                continue
            coins.append([Paragraph(_money(face), st["body"]),
                          Paragraph(str(int(count or 0)), st["body"]),
                          Paragraph(_money(value), st["body"])])
        if len(coins) > 1:
            flow += [_grid(coins, [w - 70 * mm, 35 * mm, 35 * mm]),
                     Spacer(1, 10)]
        else:
            flow.pop()

    # ---------------------------------------- what is NOT in this drawer
    aside: list[str] = []
    if result.get("on_the_road_total"):
        aside.append(
            f"{_money(result['on_the_road_total'])} was taken on delivery and "
            f"is out with a driver. It is not in this drawer and is not "
            f"counted against it.")
    if result.get("unnamed_total"):
        aside.append(
            f"{_money(result['unnamed_total'])} was taken on something the "
            f"till could not name. The money is in the totals above; it "
            f"cannot be ticked off against a statement until whatever sent it "
            f"is put right.")
    no_drawer = result.get("no_drawer") or {}
    if isinstance(no_drawer, dict) and no_drawer.get("total"):
        aside.append(
            f"{_money(no_drawer['total'])} moved during this run on no drawer "
            f"at all. It belongs to nobody's count, including this one.")
    if result.get("void_count") or result.get("credit_count"):
        aside.append(
            f"{int(result.get('void_count') or 0)} void"
            f"{'s' if int(result.get('void_count') or 0) != 1 else ''} "
            f"({_money(result.get('void_total'))}) and "
            f"{int(result.get('credit_count') or 0)} credit"
            f"{'s' if int(result.get('credit_count') or 0) != 1 else ''} "
            f"({_money(result.get('credit_total'))}) were raised on this "
            f"drawer. A sale voided after the cash was taken leaves a drawer "
            f"over by exactly that amount.")
    if aside:
        flow.append(Paragraph("Beside the variance, not inside it", st["section"]))
        for sentence in aside:
            flow.append(Paragraph(sentence, st["body"]))
        flow.append(Spacer(1, 8))

    # WHAT THIS SHEET CANNOT SAY, said rather than left to be assumed. A run
    # counted before the breakdown was kept has real figures and no detail
    # behind them, and a reader is entitled to know which this is.
    if stored.get("partial"):
        flow += [Paragraph("What was not kept", st["section"]),
                 Paragraph(
                     "This run was counted before the system kept the "
                     "instrument-by-instrument breakdown behind a count. The "
                     "figures above are the ones that were committed at the "
                     "time and are unchanged. The denomination count, the "
                     "voids raised on the drawer and the split by payment "
                     "instrument were not recorded for this run and are not "
                     "reconstructed here — working them out now, against a "
                     "database that has moved on, would produce a sheet that "
                     "disagreed with the count it claims to report.",
                     st["body"]),
                 Spacer(1, 8)]

    if note:
        flow += [Paragraph("What the counter wrote", st["section"]),
                 Paragraph(note.replace("\n", "<br/>"), st["body"]),
                 Spacer(1, 8)]

    # ------------------------------------------------- corrected afterwards
    #
    # A CASH-UP THAT QUIETLY BECAME CORRECT IS THE DOCUMENT AN AUDITOR IS
    # LOOKING FOR. Where the system's own figures were wrong on the night -
    # a ZiG swipe recorded in USD, which is the fault this was built for -
    # the reconciliation above is the corrected one, and the sheet has to say
    # so and say what it said before. The counted side is not restated,
    # because a correction never touches it: see
    # `cashup.recount_against_corrected_system`.
    corrections = list(stored.get("corrections") or [])
    if corrections:
        flow += [Paragraph("Corrected after it was committed", st["section"])]
        for fix in corrections:
            was = fix.get("was") or {}
            now = fix.get("now") or {}
            when = str(fix.get("at") or "")[:16].replace("T", " ")
            said = fix.get("why") or ""
            shifted = []
            for key, name in (("cash_variance", "the drawer"),
                              ("variance", "the run")):
                a, b = was.get(key), now.get(key)
                if a is None or b is None or round(a - b, 2) == 0:
                    continue
                shifted.append(f"{name} read {a:,.2f} and now reads {b:,.2f}")
            flow += [Paragraph(
                f"{when} — {said}"
                + (". " + "; ".join(shifted) + "." if shifted else
                   ". The figures are unchanged."),
                st["body"])]
            # A TICK THAT TRAVELLED WITH ITS MONEY, named. No total changed
            # and nothing was re-entered, but a counted figure did move from
            # one currency of an instrument to another, and a sheet that did
            # that without saying so would be exactly the quiet correction
            # this section exists to prevent.
            for line in (fix.get("followed") or []):
                flow += [Paragraph(f"— {line}.", st["body"])]
        flow += [Paragraph(
            "Nothing that was counted has been re-entered, and the total "
            "counted is unchanged. Only the figures the count was compared "
            "against were worked out again, so the variance above is the "
            "same count measured against a corrected system.",
            st["body"]), Spacer(1, 8)]

    # ------------------------------------------------------- the handover
    flow.append(Spacer(1, 10))
    sign = Table([
        [Paragraph("Counted by", st["body"]),
         Paragraph("Received by", st["body"])],
        [Paragraph(counted_by or "", st["body"]), Paragraph("", st["body"])],
        [Paragraph("Signature and date", st["body"]),
         Paragraph("Signature and date", st["body"])],
    ], colWidths=[w / 2 - 4 * mm, w / 2 - 4 * mm], hAlign="LEFT")
    sign.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("TOPPADDING", (0, 1), (-1, 1), 16),
        ("LINEBELOW", (0, 1), (-1, 1), 0.5, LINE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#6b7280")),
        ("TEXTCOLOR", (0, 2), (-1, 2), colors.HexColor("#6b7280")),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    flow.append(sign)

    doc.build(flow)
    return buf.getvalue()


def stored_for(shift) -> dict:
    """The committed reconciliation on a shift, or {} if it was never counted.

    One reader, so the router and anything else that wants the sheet cannot
    disagree about where it lives or what an absent one looks like.

    A RUN THAT WAS COUNTED BEFORE THE DETAIL WAS KEPT STILL GETS A SHEET.

    `cashup_json` arrived after `counted_cash`, `expected_cash` and
    `variance` did — `cashup.store` still guards it with `hasattr` — so every
    run counted before it exists carries the figures and not the breakdown.
    Refusing those would mean "this till has not been cashed up yet" printed
    against a drawer that plainly was, which is the system calling a true
    record a missing one.

    So the figures that WERE committed are assembled into the same shape, and
    the sheet says in words that the per-instrument breakdown was not kept —
    rather than printing one made up now from a database that has moved on.
    """
    if not getattr(shift, "counted_at", None):
        return {}
    try:
        kept = json.loads(getattr(shift, "cashup_json", "") or "{}")
    except ValueError:
        kept = {}
    if kept.get("result"):
        return kept

    counted = getattr(shift, "counted_cash", None)
    expected = getattr(shift, "expected_cash", None)
    lines = []
    # Only what was actually committed to a column of its own. A zero here is
    # a figure somebody recorded; an absent one is not invented.
    for label, amount in (("Cash", counted),
                          ("Card", getattr(shift, "card_total", None)),
                          ("Medical aid", getattr(shift, "medical_aid_total",
                                                  None))):
        if amount is None:
            continue
        lines.append({"method": label.lower(), "instrument": "",
                      "label": label, "currency": "",
                      "counted": round(float(amount), 2),
                      "system": round(float(expected or 0.0), 2)
                                if label == "Cash" else round(float(amount), 2),
                      "difference": round(float(getattr(shift, "variance", 0.0)
                                                or 0.0), 2)
                                    if label == "Cash" else 0.0})
    return {
        "counted_at": getattr(shift, "counted_at", None),
        "notes": getattr(shift, "notes", "") or "",
        "coinage": {},
        "partial": True,
        "result": {
            "run_number": getattr(shift, "run_number", 0) or 0,
            "till_no": getattr(shift, "till_no", "") or "",
            "opening_float": getattr(shift, "opening_float", None),
            "float_counted": getattr(shift, "opening_float", None) is not None,
            "petty_cash": 0.0,
            "expected_cash": round(float(expected or 0.0), 2),
            "counted_cash": round(float(counted or 0.0), 2),
            "cash_variance": round(float(getattr(shift, "variance", 0.0)
                                         or 0.0), 2),
            "lines": lines,
            "total_counted": round(sum(l["counted"] for l in lines), 2),
            "total_system": round(sum(l["system"] for l in lines), 2),
            "variance": round(float(getattr(shift, "variance", 0.0) or 0.0), 2),
        },
    }
