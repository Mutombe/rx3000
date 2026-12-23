"""Build the onboarding pack as branded PDFs, one document per file.

WHY PDFs AND NOT ONE .docx

The pack goes to a customer, and the customer is handed the parts of it at
different times - the welcome letter and the readiness checklist before the
kickoff, the SLA before any data moves, the acceptance certificate at the end.
One long document means sending the whole pack to deliver one page of it, and
a page pulled out of it has no letterhead on it. One file per document, each
carrying the mark on every page.

AND WHY `app.services.brand`

Because that is what the rest of the product prints through, and a pack that
looks like the software it is selling is the point. The letterhead, the navy,
Manrope and the table rules here are the same objects a claim copy and a
goods received voucher are drawn with - not a copy of them.

    python -E build_pack.py [--out FOLDER]
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import docx                                                   # noqa: E402
from docx.table import Table                                  # noqa: E402
from docx.text.paragraph import Paragraph                     # noqa: E402
from reportlab.lib import colors                              # noqa: E402
from reportlab.lib.pagesizes import A4                        # noqa: E402
from reportlab.lib.styles import ParagraphStyle               # noqa: E402
from reportlab.lib.units import mm                            # noqa: E402
from reportlab.pdfbase import pdfmetrics                      # noqa: E402
from reportlab.platypus import (BaseDocTemplate, Frame,       # noqa: E402
                                KeepTogether, PageBreak, PageTemplate,
                                Paragraph as P, Spacer, Table as T,
                                TableStyle)

from app.services import brand                                # noqa: E402

from content_extra import AI_FEATURES, MODULES                # noqa: E402
from content_new import NEW_DOCUMENTS                         # noqa: E402

SOURCE = pathlib.Path(r"C:\Users\PC\Downloads"
                      r"\RX5000_Pharmacy_Onboarding_Documentation_Pack.docx")
VENDOR = "RX5000"
PRODUCT = "RX5000"
STAMP = date.today().strftime("%d %B %Y")

#: Characters Word uses that a PDF font has but an un-escaped XML string in
#: reportlab does not survive. Replaced rather than stripped: an em-dash that
#: becomes a question mark is a document somebody has to apologise for.
#: THE NAME THE PACK GOES OUT UNDER, however the source spells it.
#:
#: Most of this pack is read out of a Word document, so renaming the vendor
#: in the Python was only ever half of it - 16 pages still said Bit Studio
#: because that is what the .docx says. Substituted HERE, at the one point
#: every line of source text passes through, so a new .docx cannot
#: reintroduce it and nobody has to remember to edit Word.
#:
#: Longest first: "Bit Studio (Pvt) Ltd" has to be matched before "Bit
#: Studio", or the shorter rule fires and leaves "RX5000 (Pvt) Ltd".
RENAMED = (
    ("Bit Studio (Pvt) Ltd", "RX5000"),
    ("Bit Studio (Pvt) Ltd.", "RX5000"),
    ("BitStudio", "RX5000"),
    ("Bit Studio", "RX5000"),
)


def clean(text: str) -> str:
    out = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    out = out.replace("\u2019", "\u2019").replace("\xa0", " ")
    for was, now in RENAMED:
        out = out.replace(was, now)
    # AND A RENAME CAN COLLIDE WITH THE NAME ALREADY THERE. The source says
    # "For Bit Studio / RX5000:" in a signing cell, so substituting the
    # vendor turned it into "For RX5000 / RX5000:". Collapsed after the
    # renames, not during, because the duplicate only exists once they have
    # run.
    for doubled in ("RX5000 / RX5000", "RX5000/RX5000", "RX5000 RX5000"):
        while doubled in out:
            out = out.replace(doubled, "RX5000")
    return out.strip()


# ------------------------------------------------------------------ reading
def read_source() -> list[dict]:
    """The customer's own pack, split at each numbered heading.

    Their wording is carried across unchanged. It has been through their
    review, and quietly rewriting an SLA clause while 'branding' it is how a
    pack comes to say something nobody approved.
    """
    doc = docx.Document(str(SOURCE))
    sections: list[dict] = []
    current: dict | None = None
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = para.style.name
            if style == "Heading 1":
                current = {"title": text, "blocks": []}
                sections.append(current)
                continue
            if current is None:
                # The cover material above the first heading.
                current = {"title": "__cover__", "blocks": []}
                sections.append(current)
            kind = {"Heading 2": "h2", "Heading 3": "h3",
                    "List Bullet": "bullet", "List Number": "number"}.get(
                        style, "p")
            current["blocks"].append((kind, text))
        elif child.tag.endswith("}tbl"):
            if current is None:
                continue
            rows = [[c.text.strip().replace("\n", " ") for c in r.cells]
                    for r in Table(child, doc).rows]
            current["blocks"].append(("table", rows))
    return sections


# ------------------------------------------------------------------ drawing
def flow(blocks, st) -> list:
    """Blocks to reportlab flowables, collapsing runs of list items."""
    out: list = []
    pending: list[tuple[str, str]] = []

    def flush():
        """A run of bullets or numbers as ONE indented table.

        Drawn as a table rather than as paragraphs with a bullet character,
        because a wrapped second line has to hang under the first word and not
        under the bullet - which is the difference between a list and a
        paragraph with a dot in front of it.
        """
        nonlocal pending
        if not pending:
            return
        rows = []
        for i, (kind, text) in enumerate(pending, 1):
            lead = f"{i}." if kind == "number" else "\u2022"
            rows.append([P(lead, st["small"]), P(clean(text), st["body"])])
        table = T(rows, colWidths=[7 * mm, None], hAlign="LEFT")
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (0, -1), 2),
            ("LEFTPADDING", (1, 0), (1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ]))
        table.spaceBefore, table.spaceAfter = GAP["list"]
        out.append(table)
        pending = []

    for kind, payload in blocks:
        if kind in ("bullet", "number"):
            pending.append((kind, payload))
            continue
        flush()
        if kind == "h2":
            out.append(P(clean(payload), _with_next(st["section"], *GAP["h2"])))
        elif kind == "h3":
            out.append(P(clean(payload), _with_next(st["strong"], *GAP["h3"])))
        elif kind == "p":
            out.append(P(clean(payload), _spaced(st["body"], *GAP["p"])))
        elif kind == "note":
            out.append(_panel(clean(payload), st, brand.TINT, st["small"]))
        elif kind == "warn":
            out.append(_panel(clean(payload), st, colors.HexColor("#fdf1ee"),
                              st["warn"]))
        elif kind == "bullets":
            for item in payload:
                pending.append(("bullet", item))
            flush()
        elif kind == "numbers":
            for item in payload:
                pending.append(("number", item))
            flush()
        elif kind == "table":
            made = _table(payload, st)
            out.extend(made) if isinstance(made, list) else out.append(made)
        elif kind == "sign":
            out.append(_signatures(payload, st))
    flush()

    # A HEADING AND THE SHORT TABLE UNDER IT ARE ONE THING.
    #
    # `keepWithNext` alone did not finish the job. Where the next flowable is
    # a `KeepTogether` - which is what a short table is here - reportlab will
    # still set the heading at the foot of one page and move the block to the
    # next, and three section headings in this pack did exactly that. Pairing
    # them explicitly is the only thing that held when it was measured again.
    paired: list = []
    i = 0
    while i < len(out):
        item = out[i]
        after = out[i + 1] if i + 1 < len(out) else None
        if (isinstance(item, P)
                and getattr(item.style, "keepWithNext", 0)
                and isinstance(after, KeepTogether)):
            # FLATTENED, NEVER NESTED. A `KeepTogether` holding another one
            # does not behave: the pack's printer guide put its heading and a
            # 139pt table onto page two while 589pt of page one stood empty,
            # and the table was never the problem - measured, it fits five
            # times over. reportlab resolves a `KeepTogether` against the
            # frame at layout time and a nested one defeats that, so the
            # inner content is lifted out and the two are one block.
            merged = KeepTogether([item, *after._content])
            merged.spaceBefore = getattr(item.style, "spaceBefore", 0)
            merged.spaceAfter = getattr(after, "spaceAfter", 0)
            paired.append(merged)
            i += 2
            continue
        paired.append(item)
        i += 1
    return paired


def _with_next(style, before: float, after: float):
    """The same style, but it will not be left alone at the foot of a page.

    "3. Controls to be configured" printed as the last line of page one with
    its table on page two. A heading separated from the thing it introduces
    reads as the end of a document rather than the start of a section, and in
    a pack somebody signs that is worth more than the line of white it saves.

    THE SPACE HAS TO BE IN THE STYLE AND NOT A `Spacer` BESIDE IT. The first
    attempt set `keepWithNext` and went on emitting a spacer after the
    heading - so the thing the heading was kept with WAS the spacer, which
    will sit at the foot of a page quite happily, and all three headings
    stayed orphaned. Measured again afterwards rather than assumed.
    """
    nxt = ParagraphStyle(f"{style.name}+next", parent=style)
    nxt.keepWithNext = 1
    nxt.spaceBefore = before
    nxt.spaceAfter = after
    return nxt


#: THE VERTICAL RHYTHM, IN ONE PLACE: (before, after) in points.
#:
#: Every gap in the pack comes from here, and every one of them is a flowable's
#: own `spaceBefore`/`spaceAfter` rather than a `Spacer` sitting between two
#: things. That is the whole of the fix: platypus takes the gap between two
#: flowables as the GREATER of what one wants after it and the next wants
#: before it, so spacing stated this way collapses. A `Spacer` cannot collapse
#: - it is a flowable in its own right - so the old mixture gave a heading
#: after a paragraph a different gap from a heading after a table, and the
#: page had no rhythm to it at all.
#:
#: A heading sits CLOSER to what it introduces than to what it follows. That
#: asymmetry is what makes a section read as one block rather than as a line
#: of type with text under it.
#: MEASURED OFF THE BUILT PAGES, NOT CHOSEN. The first set put 4pt after a
#: 13pt heading, and a glyph box carries its own descender slack, so what
#: actually printed was 2.4pt of white between a section heading and its
#: first line - the heading read as part of the paragraph. Worse, it VARIED:
#: 2.4pt before a paragraph, 4.0pt before a list, 5.5pt before a table,
#: because each of those brings its own spaceBefore and platypus takes the
#: greater of the two.
#:
#: So the gap after a heading is set wide enough to survive that slack, and
#: every block's spaceBefore is 0 or near it - which makes the heading's own
#: spaceAfter the only thing deciding the gap, and therefore the same gap
#: whatever follows. Before is roughly twice after, which is what makes a
#: section read as one block.
# MEASURED OFF THE BUILT PAGES, NOT CHOSEN. A heading belongs to what
# FOLLOWS it, so the space above has to be clearly larger than the space
# below or the eye reads it as the tail of the paragraph before. At (22, 10)
# the built pages came out at 21.3pt above and 8.4pt below - a ratio of
# 2.5:1, which is not enough separation to make a section start look like
# one, and was reported twice as the headings not being spaced.
#
# These give about 29pt above and 6.5pt below: 4.5:1 on an h2 and 3.5:1 on
# an h3. The numbers are the GAP THE STYLE ASKS FOR, and platypus takes
# max(previous.spaceAfter, next.spaceBefore) between two flowables, so the
# space above a heading is this value against the body's 9 and the space
# below is this value against the body's 0.
GAP = {
    "h2":    (30, 8),
    "h3":    (21, 6),
    "p":     (0, 9),
    "list":  (0, 10),
    "table": (0, 12),
    "panel": (3, 12),
    "sign":  (14, 0),
}


def _spaced(style, before: float, after: float):
    """The same style with the pack's spacing on it."""
    out = ParagraphStyle(f"{style.name}~", parent=style)
    out.spaceBefore, out.spaceAfter = before, after
    return out


def _panel(text, st, fill, style) -> KeepTogether:
    """A tinted box. Kept together: a warning split over a page break is a
    warning half of whose readers see only the reassuring half."""
    table = T([[P(text, style)]], colWidths=[None])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), fill),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LINEBEFORE", (0, 0), (0, -1), 2.2,
         brand.STOP if fill != brand.TINT else brand.NAVY),
    ]))
    kept = KeepTogether([table])
    kept.spaceBefore, kept.spaceAfter = GAP["panel"]
    return kept


#: The measure a table has to fit, in points. A4 less the two margins.
MEASURE = A4[0] - 40 * mm

#: And the height of the frame it sits in, for the same reason.
FRAME = A4[1] - 34 * mm - 20 * mm

#: A column wider than this is a paragraph, and a paragraph does not get to
#: decide the whole table's proportions. 46 characters is about where a column
#: stops being a label and starts being prose.
CAP = 46


#: The padding `brand.table_style` puts either side of a cell, in points.
CELL_PAD = 12.0

#: A cell no longer than this is a LABEL, and a label that wraps is a label
#: that has broken its row's alignment. "Appendix A" is eleven characters.
LABEL = 18


def _text_width(text: str, font: str, size: float) -> float:
    brand.use_fonts()
    return pdfmetrics.stringWidth(text, font, size)


def _widths(rows: list[list[str]]) -> list[float]:
    """Share the measure out between the columns by what is actually in them.

    WHY NOT reportlab's AUTO. It sizes to the longest cell, which is right
    when the columns hold similar things and wrong the moment one of them is
    blank. The accounting schedule has an "Agreed" column that is empty by
    design - somebody writes in it - and auto gave it the width of the word
    "Agreed" while the column beside it wrapped "The currency the books are /
    kept in" mid-phrase. A form nobody can write on is not a form.

    AND A LABEL IS MEASURED, NOT ESTIMATED. The first version shared the
    measure out by CHARACTER COUNT, which is a guess about how wide a string
    will be set - and it guessed "Appendix A" into a column a hair too narrow,
    so the pack's own contents page broke it over two lines. Two rows of the
    table were then a line taller than the rest and nothing lined up across
    them. A column whose every cell is short is measured in the actual face at
    the actual size and given exactly that, before anything else is shared
    out; what is left over goes to the columns that genuinely hold prose.
    """
    cols = max(len(r) for r in rows)
    fixed: dict[int, float] = {}
    flex: dict[int, float] = {}
    for c in range(cols):
        cells = [str(r[c]) if c < len(r) else "" for r in rows]
        head, body = cells[0], cells[1:]
        if body and not any(t.strip() for t in body):
            # A COLUMN SOMEBODY FILLS IN BY HAND. Wide enough to write a date,
            # a name or a tick in, never just wide enough for its own heading.
            # ROOM TO WRITE A DATE OR A TICK, and no more. This was 26mm,
            # which is a comfortable hand-written line - and it squeezed the
            # column beside it until the rows grew a line each, until the
            # table no longer fitted the page it was on, until a whole page
            # was left white. Generosity in one column is taken from another.
            fixed[c] = max(
                19 * mm,
                _text_width(head, "Manrope-Semibold", 7.4) + CELL_PAD)
        elif all(len(t) <= LABEL for t in cells):
            widest = max(
                [_text_width(t, "Manrope-Regular", 9.5) for t in body]
                + [_text_width(head, "Manrope-Semibold", 7.4)])
            fixed[c] = widest + CELL_PAD
        else:
            longest = max((len(t) for t in cells), default=1)
            flex[c] = float(max(10, min(longest, CAP)))

    spare = MEASURE - sum(fixed.values())
    # NOT ENOUGH ROOM TO HONOUR THEM ALL. Rare, and it has to degrade to
    # something rather than to a negative width: everything goes back to being
    # shared by content, which wraps but does not raise.
    if flex and spare < 20 * mm:
        by_content = {**{c: w / 4 for c, w in fixed.items()}, **flex}
        total = sum(by_content.values()) or 1.0
        return [MEASURE * by_content[c] / total for c in range(cols)]
    if flex:
        total = sum(flex.values()) or 1.0
        for c, w in flex.items():
            fixed[c] = spare * w / total
    else:
        # Every column a label: spread the slack so the table still fills the
        # measure rather than stopping short of the margin.
        scale = MEASURE / max(sum(fixed.values()), 1.0)
        fixed = {c: w * scale for c, w in fixed.items()}
    return [fixed[c] for c in range(cols)]


def _table(rows, st):
    """A table in the house style, with the first row as its heading.

    KEPT TOGETHER ONLY WHILE IT IS SHORT. Wrapping every table in
    `KeepTogether` put the pack's own contents - twenty-four rows - onto page
    two and left two thirds of page one white, because a table that cannot fit
    on the remainder of a page is moved whole to the next one. Over nine rows
    it flows instead and repeats its heading, which is what `repeatRows` is
    for.
    """
    if not rows:
        return Spacer(1, 0)
    body = [[P(clean(c), st["head"] if i == 0 else st["body"])
             for c in row] for i, row in enumerate(rows)]
    table = T(body, colWidths=_widths(rows), repeatRows=1, hAlign="LEFT")
    table.spaceBefore, table.spaceAfter = GAP["table"]
    style = brand.table_style(len(body))
    # A RULE TO WRITE ON, in any column that is blank all the way down. It is
    # a form: the line is the instruction.
    cols = max(len(r) for r in rows)
    for c in range(cols):
        under = [str(r[c]) if c < len(r) else "" for r in rows][1:]
        if under and not any(t.strip() for t in under):
            style.append(("LINEBELOW", (c, 1), (c, -1), 0.4, brand.RULE))
    table.setStyle(TableStyle(style))
    # HELD WHOLE ONLY IF IT IS GENUINELY SMALL - MEASURED, NOT COUNTED.
    #
    # The rule was a row count, first nine and then six, and a row count is
    # not the question. The training pack's curriculum is six rows of
    # sentences and stands 300pt tall; the printer guide's is six rows of
    # three words and stands 140pt. Held whole, the tall one jumped a page
    # and left 58% of it white.
    #
    # So the table is wrapped at the measure and asked how tall it actually
    # is. Under a third of the frame it is a small table and is kept whole,
    # because a six-line table broken over a page break is harder to read
    # than a page with some air on it. Over that it flows and repeats its
    # heading, which is what a reader expects of a long table anyway.
    _w, high = table.wrap(MEASURE, FRAME)
    if high <= FRAME / 3:
        kept = KeepTogether([table])
        kept.spaceBefore, kept.spaceAfter = GAP["table"]
        return kept
    return [table]


#: How tall the role line is allowed to be before the rule under it moves.
#: Two lines of `small`, so "Pharmacy - accountable person" and a one-word
#: role put their rules at the same height.
ROLE_HEIGHT = 26


def _signatures(roles, st) -> KeepTogether:
    """Signing blocks side by side, each with a rule to sign on.

    A DRAWN LINE, NOT A ROW OF UNDERSCORES, AND A FIXED HEIGHT ABOVE IT.
    Each cell used to be one paragraph - role, three breaks, twenty-nine
    underscores, caption - and it failed in two ways at once the first time
    a role needed two lines.

    The underscores are text, so they WRAP: a column narrower than the run
    put four of them on a line of their own under the rule, which reads as
    a second, shorter thing to sign. And a role that wrapped pushed
    everything below it down, so in a three-column block the middle rule
    sat lower than the two beside it and the captions stepped down the
    page.

    Three rows now: the role in a cell of fixed height, a rule drawn by
    LINEBELOW which cannot wrap or overflow, and the caption. However the
    role breaks, every rule in the row is at the same height.
    """
    cells = []
    for role in roles:
        inner = T([[P(clean(role), st["small"])],
                   [""],
                   [P("<font size=7.6>Name, signature and date</font>",
                      st["small"])]],
                  colWidths=[None], rowHeights=[ROLE_HEIGHT, 14, None])
        inner.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            # The rule itself. Under the empty middle row, so it spans the
            # column exactly and stops where the column stops.
            ("LINEBELOW", (0, 1), (0, 1), 0.6, brand.LINE
             if hasattr(brand, "LINE") else colors.HexColor("#9aa3b2")),
            ("TOPPADDING", (0, 2), (0, 2), 4),
        ]))
        cells.append(inner)
    table = T([cells], colWidths=[None] * len(cells), hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (0, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
    ]))
    kept = KeepTogether([table])
    kept.spaceBefore, kept.spaceAfter = GAP["sign"]
    return kept


def build(path: pathlib.Path, number: str, title: str, kind: str,
          blocks, subtitle: str | None = None,
          footer: str | None = None) -> None:
    """One document on the house letterhead.

    `subtitle` and `footer` default to the onboarding pack's wording, which
    is what twenty-four of these are. They are arguments because the
    twenty-fifth is not part of that pack and saying it is would be wrong
    on the page - a standalone agreement that calls itself "Document  of
    the RX5000 pharmacy onboarding pack" has a gap where its number should
    be and a claim that is not true.
    """
    st = brand.styles()
    doc = BaseDocTemplate(
        str(path), pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=34 * mm, bottomMargin=20 * mm,
        title=f"{PRODUCT} \u2014 {title}", author=VENDOR,
        subject="Pharmacy onboarding documentation pack")
    frame = Frame(doc.leftMargin, doc.bottomMargin,
                  doc.width, doc.height, id="f")

    def page(canvas, document):
        brand.letterhead(
            canvas, document, kind=kind, stamp=STAMP,
            footer_left=footer if footer is not None else (
                f"{PRODUCT} onboarding pack \u2014 {number} {title}"
                if number else f"{PRODUCT} onboarding pack"),
            footer_right=f"{VENDOR}  \u00b7  commercial in confidence",
            top=30 * mm)

    doc.addPageTemplates([PageTemplate(id="p", frames=[frame],
                                       onPage=page)])
    story: list = [
        P(clean(title), st["title"]),
        P(clean(subtitle) if subtitle is not None else (
            f"Document {number} of the {PRODUCT} pharmacy onboarding pack"
            if number else f"{PRODUCT} pharmacy onboarding pack"),
          _spaced(st["sub"], 0, 13)),
    ]
    story += flow(blocks, st)
    doc.build(story)


# ------------------------------------------------------------- the overview
def overview_blocks(existing_blocks) -> list:
    """02, with the modules the source pack never mentioned.

    The source listed user groups and operating principles and then said the
    feature list lives in the Order Form. A pharmacy deciding whether to buy
    this cannot read that. The modules below are the navigation's own names.
    """
    blocks = list(existing_blocks)
    blocks.append(("h2", "Modules"))
    blocks.append(("p", "Which of these a particular pharmacy has depends on "
                        "the signed Order Form. The screens named are the "
                        "product's own."))
    rows = [["Module", "Screens", "What it is for"]]
    for name, screens, what in MODULES:
        rows.append([name, screens, what])
    blocks.append(("table", rows))
    blocks.append(("h2", "Printing and peripherals"))
    blocks.append(("p", "RX5000 prints dispensing labels, delivery labels, "
                        "till receipts, shelf stickers, claim forms, "
                        "statements and reports. Receipt and label printers "
                        "are driven directly, so no manufacturer driver is "
                        "required \u2014 see document 20 for setup, "
                        "calibration and testing."))
    return blocks


def ai_blocks(existing_blocks) -> list:
    blocks = list(existing_blocks)
    blocks.append(("h2", "Which AI features exist"))
    rows = [["Feature", "What it does"]]
    for name, what in AI_FEATURES:
        rows.append([name, what])
    blocks.append(("table", rows))
    blocks.append(("warn", "An AI suggestion is a proposal and never an "
                           "answer. Nothing is dispensed, claimed, priced or "
                           "posted on an AI suggestion that a qualified "
                           "member of staff has not reviewed."))
    return blocks


# ------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(
        pathlib.Path(r"C:\Users\PC\Downloads")
        / "RX5000_Pharmacy_Onboarding_Documentation_Pack"))
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sections = read_source()
    made: list[tuple[str, str, pathlib.Path]] = []

    for section in sections:
        title = section["title"]
        if title in ("__cover__", "Pack contents"):
            continue
        found = re.match(r"^(\d{2}|Appendix [A-Z])[.\s]+(.*)$", title)
        if found:
            number, name = found.group(1), found.group(2).strip()
        else:
            number, name = "", title
        blocks = section["blocks"]
        if number == "02":
            blocks = overview_blocks(blocks)
        elif number == "08":
            blocks = ai_blocks(blocks)
        kind = ("Appendix" if number.startswith("Appendix")
                else _kind_for(number, name))
        safe = re.sub(r"[^A-Za-z0-9 ()\u2014-]", "", name).strip()
        label = f"{number} - {safe}" if number else safe
        path = out / f"{label}.pdf"
        build(path, number, name, kind, blocks)
        made.append((number or "\u2014", name, path))

    for number, name, kind, blocks in NEW_DOCUMENTS:
        safe = re.sub(r"[^A-Za-z0-9 ()\u2014-]", "", name).strip()
        path = out / f"{number} - {safe}.pdf"
        build(path, number, name, kind, blocks)
        made.append((number, name, path))

    made.sort(key=lambda r: (r[0].startswith("Appendix"), r[0]))
    _contents(out, made)

    print(f"  {len(made) + 1} documents in {out}")
    for number, name, path in made:
        print(f"    {number:>10}  {name[:52]:54s} {path.stat().st_size // 1024:>4} KB")
    return 0


def _kind_for(number: str, name: str) -> str:
    low = name.lower()
    if "agreement" in low or "sla" in low:
        return "Agreement"
    if "schedule" in low or "authorisation" in low:
        return "Schedule"
    if "certificate" in low:
        return "Certificate"
    if "checklist" in low or "register" in low or "record" in low:
        return "Form"
    if "notice" in low:
        return "Notice"
    if "procedure" in low or "plan" in low:
        return "Procedure"
    if "welcome" in low:
        return "Letter"
    return "Guide"


def _contents(out: pathlib.Path, made) -> None:
    rows = [["", "Document", "When it is used"]]
    when = {
        "01": "Before kickoff", "02": "Before kickoff",
        "03": "At kickoff", "04": "Before installation",
        "05": "Before any data is moved", "06": "Before go-live, signed",
        "07": "Before go-live, signed", "08": "With the SLA",
        "09": "Before claiming is enabled", "10": "During training",
        "11": "At go-live", "12": "At go-live",
        "13": "At go-live", "14": "As required",
        "15": "At go-live and on change", "16": "30 days after go-live",
        "17": "Before opening balances", "18": "Before staff accounts",
        "19": "During training", "20": "At installation",
        "21": "At go-live",
    }
    for number, name, _path in made:
        rows.append([number, name, when.get(number, "As required")])
    blocks = [
        ("p", "This pack is a working commercial and operational template. "
              "Every document must be reviewed and completed for the "
              "individual pharmacy, and the commercial and legal terms "
              "confirmed by the parties, before it is issued."),
        ("table", rows),
        ("h2", "How to use the pack"),
        ("bullets", [
            "Send 01, 02 and 04 before the kickoff meeting.",
            "Complete and sign 06 and 07 before any production data is "
            "uploaded or staff access is enabled.",
            "Agree the scope, source format, test sample, reconciliation "
            "method and target date in 05 before migration begins.",
            "Record every trainee in 10. Attendance is not competence; use "
            "the practical sign-off.",
            "Complete 11 only after the agreed tests and reconciliation have "
            "passed.",
            "Keep signed copies in the customer's implementation file and "
            "give the pharmacy its own copies.",
        ]),
        ("note", "Documents 17 to 21 cover accounting, people and payroll, "
                 "funder reconciliation, printing and data tools. They are "
                 "setup schedules and references rather than contracts, and "
                 "they carry the decisions that are expensive to change once "
                 "the pharmacy is trading."),
    ]
    build(out / "00 - Pack contents.pdf", "00", "Pack contents",
          "Contents", blocks)


if __name__ == "__main__":
    raise SystemExit(main())
