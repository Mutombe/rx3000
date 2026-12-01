"""The shape of every report this pharmacy sends out of the building.

WHAT WAS WRONG WITH THE OLD ONE

It was a table. A title, the parameters it ran with in a grey line, and then
the grid, lifted off the screen and set on a page at equal column widths. Six
things a reader needs were missing, and every one of them is the difference
between a document and a screenshot:

  - WHAT IT IS FOR. Every report in the catalogue declares a purpose - ninety
    seven of them, all written - and the document printed none of them. So the
    person holding "Stock by branch" had the pharmacy's own sentence about why
    that report exists sitting in the source code and not on the page.
  - THE FIGURE. A report whose point is one number made the reader add a
    column up to find it.
  - THE READING. No chart, so every reader did the same arithmetic by eye.
  - A COLUMN THAT FITS. `doc.width / len(columns)` gives a date the same
    measure as a product name, so the names wrapped onto three lines and the
    dates sat in a third of a page of white.
  - A PAGE THAT KNOWS ITS PLACE. A bare number at the foot, so a page
    separated from the rest could not be put back, and nobody could tell a
    document that had finished printing from one that had not.
  - ROOM. Rules and type at screen density on a sheet nobody can scroll.

HOW IT IS SET

The measure is 182mm on a portrait page. A title block at the head: the module
this report belongs to as a kicker, the title, the pharmacy's own sentence
about what the report answers, and a rule that carries the brand ink for its
first stretch and goes quiet after. Then the figures the report totals, as a
strip of panels. Then the reading - a chart, drawn, never photographed; see
`report_charts`. Then the table, in columns measured against their own
contents. Then what the reader is holding: the question it answers, the inputs
it ran with, and where the figures came from.

Nothing here decides anything per report. Every report in the catalogue
describes its own columns, and this reads that description - which is why all
ninety seven got a document the day this was written rather than the first six.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame,
                                KeepTogether, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

from . import brand, report_charts

#: The margins. 14mm at the sides is the measure every other RX5000 document
#: uses; the head is deeper because the band and the letterhead live in it.
SIDE = 14 * mm
HEAD = 34 * mm
FOOT = 18 * mm


# ------------------------------------------------------------ page numbering


class Numbered(pdf_canvas.Canvas):
    """A canvas that can say "page 2 of 7".

    A page number with no total is no use on the one occasion a page number
    matters: a sheet that has come away from the rest of a document, or a
    print that stopped halfway. reportlab draws each page as it goes and so
    cannot know the total, which is why every document that wants one holds
    its pages back and writes them all at the end.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._held: list[dict] = []

    def showPage(self):
        self._held.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._held)
        for state in self._held:
            self.__dict__.update(state)
            self._tell_the_page(total)
            super().showPage()
        super().save()

    def _tell_the_page(self, total: int) -> None:
        brand.use_fonts()
        self.saveState()
        self.setFont("Manrope-Regular", 7.2)
        self.setFillColor(brand.FAINT)
        self.drawCentredString(self._pagesize[0] / 2, 11 * mm,
                               f"Page {self._pageNumber} of {total}")
        self.restoreState()


# ----------------------------------------------------------------- the styles


def _styles() -> dict[str, ParagraphStyle]:
    """The report document's own type, on top of the house styles.

    HEADINGS ARE SET IN TITLE CASE, NOT CAPITALS.

    A table header in capitals is a convention from a time when there was one
    weight of type available, and it costs the reader the word shapes they
    read by: ON HAND and On hand are the same words and the second is read
    rather than deciphered. Capitals are kept for the kicker alone, which is
    three words of furniture nobody reads twice.
    """
    base = brand.styles()
    return base | {
        "doctitle": ParagraphStyle(
            "doctitle", fontName="Manrope-Extrabold", fontSize=20, leading=23,
            textColor=brand.INK, spaceAfter=2),
        "kicker": ParagraphStyle(
            "kicker", fontName="Manrope-Bold", fontSize=7.6, leading=10,
            textColor=brand.NAVY, spaceAfter=3),
        "purpose": ParagraphStyle(
            "purpose", fontName="Manrope-Regular", fontSize=10, leading=14.5,
            textColor=brand.SOFT),
        "h2": ParagraphStyle(
            "h2", fontName="Manrope-Bold", fontSize=12.5, leading=15,
            textColor=brand.INK, spaceAfter=1),
        "h2sub": ParagraphStyle(
            "h2sub", fontName="Manrope-Regular", fontSize=8.6, leading=11.5,
            textColor=brand.FAINT),
        "metalabel": ParagraphStyle(
            "metalabel", fontName="Manrope-Semibold", fontSize=7, leading=9,
            textColor=brand.FAINT),
        "metavalue": ParagraphStyle(
            "metavalue", fontName="Manrope-Semibold", fontSize=9.4,
            leading=12, textColor=brand.BODY),
        "statfig": ParagraphStyle(
            "statfig", fontName="Manrope-Extrabold", fontSize=16, leading=19,
            textColor=brand.INK),
        "statcap": ParagraphStyle(
            "statcap", fontName="Manrope-Regular", fontSize=7.6, leading=10,
            textColor=brand.SOFT),
        "th": ParagraphStyle(
            "th", fontName="Manrope-Semibold", fontSize=8, leading=10.5,
            textColor=brand.NAVY),
        "thr": ParagraphStyle(
            "thr", fontName="Manrope-Semibold", fontSize=8, leading=10.5,
            textColor=brand.NAVY, alignment=TA_RIGHT),
        "td": ParagraphStyle(
            "td", fontName="Manrope-Regular", fontSize=8.6, leading=11.4,
            textColor=brand.BODY),
        "tdr": ParagraphStyle(
            "tdr", fontName="Manrope-Semibold", fontSize=8.6, leading=11.4,
            textColor=brand.BODY, alignment=TA_RIGHT),
        "tdtotal": ParagraphStyle(
            "tdtotal", fontName="Manrope-Extrabold", fontSize=8.8,
            leading=11.6, textColor=brand.INK, alignment=TA_RIGHT),
        "tdtotall": ParagraphStyle(
            "tdtotall", fontName="Manrope-Extrabold", fontSize=8.8,
            leading=11.6, textColor=brand.INK, alignment=TA_LEFT),
        "note": ParagraphStyle(
            "note", fontName="Manrope-Regular", fontSize=8.4, leading=12.4,
            textColor=brand.SOFT),
    }


def escape(value) -> str:
    """Text safe to hand reportlab's little markup parser."""
    if value is None:
        return ""
    if isinstance(value, (_dt.datetime,)):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, _dt.date):
        return value.strftime("%Y-%m-%d")
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def _sentence(text: str) -> str:
    """One space after a full stop, and a full stop at the end of it.

    Half the purposes in the catalogue end in one and half do not, because
    they were written to sit under a heading on a screen where it did not
    matter. On a page of prose it does.
    """
    text = " ".join(str(text or "").split())
    if text and text[-1] not in ".?!":
        text += "."
    return text


# ----------------------------------------------------------- the furniture


class Rule(Flowable):
    """The rule under the title: brand ink for a stretch, then quiet.

    A full-measure rule in the brand ink is a line somebody has to read past
    to reach the report. A full-measure rule in grey is a horizon and nothing
    else. This is both - about the width of the kicker above it in ink, and
    the rest quiet - so the eye is carried from the title into the page
    rather than stopped across it.
    """

    def __init__(self, width: float, *, ink=None, thickness: float = 2.0,
                 lead: float = 64.0):
        super().__init__()
        self.width = width
        self.height = thickness
        self.ink = ink or brand.INK
        self.lead = min(lead, width)

    def wrap(self, *_args):
        return self.width, self.height

    def draw(self):
        canvas = self.canv
        canvas.setFillColor(brand.RULE)
        canvas.rect(0, 0, self.width, self.height, fill=1, stroke=0)
        canvas.setFillColor(self.ink)
        canvas.rect(0, 0, self.lead, self.height, fill=1, stroke=0)


def panel(inner: list, *, width: float, accent=None,
          padding: tuple[float, float] = (9, 11)) -> Table:
    """A bordered box round a group of flowables.

    reportlab has no container that draws a border, so a one-celled table is
    the container: it measures its contents, it breaks across a page the way
    the contents would, and the border is a cell style rather than something
    drawn behind at a guess.

    `accent` puts a bar of colour down the left edge, which is how a panel
    says what KIND of thing it is - a figure, a reading, a warning - without
    a second heading saying it in words.
    """
    vertical, horizontal = padding
    style = [
        ("BOX", (0, 0), (-1, -1), 0.7, brand.RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), horizontal),
        ("RIGHTPADDING", (0, 0), (-1, -1), horizontal),
        ("TOPPADDING", (0, 0), (-1, -1), vertical),
        ("BOTTOMPADDING", (0, 0), (-1, -1), vertical),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    if accent is not None:
        style.append(("LINEBEFORE", (0, 0), (0, -1), 2.4, accent))
    box = Table([[inner]], colWidths=[width])
    box.setStyle(TableStyle(style))
    return box


#: What a module is called above a report's title.
#:
#: The module name is a filing word - "Claims", "Finance", "CRM" - and three
#: of the seven read as jargon the moment they are printed on something handed
#: to somebody outside this software. A funder's clerk is given a "Claiming
#: report", not a "Claims report"; an accountant an "Accounts report", not a
#: "Finance report"; nobody anywhere is given a "CRM report".
#:
#: The screen's own copy of this is `frontend/src/reportModules.ts`, and the
#: two must say the same thing: a report read on screen and the same report
#: printed and put in front of a manager have to announce themselves
#: identically, or they look like two different documents.
SAID_AS = {
    "Claims": "Claiming report",
    "Finance": "Accounts report",
    "Procurement": "Purchasing report",
    "CRM": "Customer report",
}


def title_block(style: dict, *, kicker: str, title: str, purpose: str,
                width: float) -> list:
    """The head of the document: who it belongs to, what it is, what it answers."""
    flow: list = []
    if kicker:
        # The one place capitals are used. See `_styles`.
        flow.append(Paragraph(escape(kicker).upper(), style["kicker"]))
    flow.append(Paragraph(escape(title), style["doctitle"]))
    if purpose:
        flow.append(Spacer(1, 1))
        flow.append(Paragraph(escape(_sentence(purpose)), style["purpose"]))
    flow.append(Spacer(1, 7))
    flow.append(Rule(width))
    flow.append(Spacer(1, 11))
    return flow


def meta_strip(style: dict, items: list[tuple[str, str]], *,
               width: float) -> Table | None:
    """The inputs the report ran with, as labelled fields rather than a line.

    "branch: Avondale, from: 2026-10-01, to: 2026-10-31" is what the old
    document printed, in grey, at seven and a half points, as one string. It
    is the provenance of every figure below it and it read as a filename.
    """
    if not items:
        return None
    columns = min(4, len(items))
    rows: list[list] = []
    cells: list = []
    for label, value in items:
        cells.append([Paragraph(escape(label).upper(), style["metalabel"]),
                      Paragraph(escape(value), style["metavalue"])])
        if len(cells) == columns:
            rows.append(cells)
            cells = []
    if cells:
        cells += [""] * (columns - len(cells))
        rows.append(cells)

    inner = []
    for row in rows:
        inner.append([
            Table([[c[0]], [c[1]]], colWidths=[width / columns - 12],
                  style=TableStyle([
                      ("LEFTPADDING", (0, 0), (-1, -1), 0),
                      ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                      ("TOPPADDING", (0, 0), (-1, 0), 0),
                      ("BOTTOMPADDING", (0, 0), (-1, 0), 1),
                      ("TOPPADDING", (0, 1), (-1, 1), 0),
                      ("BOTTOMPADDING", (0, 1), (-1, -1), 0),
                  ]))
            if isinstance(c, list) else ""
            for c in row])

    table = Table(inner, colWidths=[width / columns] * columns)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEABOVE", (0, 0), (-1, 0), 0.7, brand.RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 0.7, brand.RULE),
    ]))
    return table


def stat_strip(style: dict, stats: list[tuple[str, str]], *,
               width: float, charted: int = -1) -> Table | None:
    """The figures the report totals, as the first thing under the title.

    A report that totals three columns is a report about three numbers, and
    they were at the bottom of page four. Each cell takes a rule of its own
    colour across the top, in the series order, so the figure and the column
    it came from are the same colour wherever they appear on the page.
    """
    if not stats:
        return None
    # AS MANY CELLS AS THERE ARE FIGURES, AND NO EMPTY ONES.
    #
    # An empty ruled box beside four full ones is read as a figure the report
    # could not work out. Up to five go in one row; more are split as evenly
    # as they divide, and a strip that does not divide evenly is drawn as two
    # strips rather than one with a gap in it.
    # FIVE WAS A PORTRAIT NUMBER APPLIED TO EVERY PAGE. A landscape report is
    # half as wide again, and six figures across it have 188 points each -
    # more than the portrait page gives four. Splitting them into two rows
    # there cost a hundred points of height, which is what pushed the chart
    # off page one and left the top of the document half empty. What decides
    # it is whether a cell still has room to be read.
    if len(stats) <= max(5, int(width // 150)):
        return _stat_row(style, stats, width=width, first=0, charted=charted)
    half = (len(stats) + 1) // 2
    top = _stat_row(style, stats[:half], width=width, first=0,
                    charted=charted)
    bottom = _stat_row(style, stats[half:], width=width, first=half,
                       charted=charted)
    stacked = Table([[top], [bottom]], colWidths=[width])
    stacked.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, 0), 0),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("TOPPADDING", (0, 1), (-1, 1), 0),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 0),
    ]))
    return stacked


def _stat_row(style: dict, stats: list[tuple[str, str]], *, width: float,
              first: int, charted: int = -1) -> Table:
    """One row of figures, each under a rule.

    `charted` is the position in the whole strip of the figure the chart below
    is drawn from. That one takes the chart's own first colour, because the
    figure and the picture of it are the same fact. Every other rule is the
    brand's navy and claims nothing.
    """
    columns = len(stats)
    cells: list = []
    for caption, figure in stats:
        cells.append(Table(
            [[Paragraph(escape(figure), style["statfig"])],
             [Paragraph(escape(caption), style["statcap"])]],
            colWidths=[width / columns - 18],
            style=TableStyle([
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, 0), 0),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 1),
                ("TOPPADDING", (0, 1), (-1, 1), 0),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 0),
            ])))

    table = Table([cells], colWidths=[width / columns] * columns)
    style_rules = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("BOX", (0, 0), (-1, -1), 0.7, brand.RULE),
        ("INNERGRID", (0, 0), (-1, -1), 0.7, brand.RULE),
    ]
    for column in range(columns):
        hue = (report_charts.SERIES[0] if first + column == charted
               else brand.NAVY)
        style_rules.append(("LINEABOVE", (column, 0), (column, 0), 2.4, hue))
    table.setStyle(TableStyle(style_rules))
    return table


def section(style: dict, heading: str, sub: str = "") -> list:
    """A heading and, under it, what the reader is about to look at."""
    flow = [Paragraph(escape(heading), style["h2"])]
    if sub:
        flow.append(Paragraph(escape(sub), style["h2sub"]))
    return flow


@dataclass
class Measured:
    #: The widths to set the table in: scaled to the measure of the page.
    widths: list[float]
    #: What the columns asked for before being fitted to it. The orientation
    #: is decided on these, since the scaled ones always sum to the page and
    #: so can say nothing about whether the page was big enough.
    wanted: list[float]
    numeric: set


def measure_columns(report, rows: list[dict], *, width: float,
                    canvas_font: str = "Manrope-Regular") -> Measured:
    """How wide each column should actually be.

    EQUAL WIDTHS ARE THE WORST GUESS AVAILABLE.

    A report with a date, a product name and three money columns divided the
    page into five and gave the date two and a half centimetres it could not
    use while the product name wrapped onto three lines underneath. Every
    column here is measured against its own longest value and its own header,
    then they are scaled to the measure of the page together - so a long name
    takes the room a short date is not using, and nothing wraps that did not
    have to.

    A column still has a floor and a ceiling. A name that runs to sixty
    characters cannot have sixty characters of page, so it is capped and wraps
    inside its cell, which is what a cell is for.
    """
    from reportlab.pdfbase import pdfmetrics

    brand.use_fonts()
    floor = 34.0
    ceiling = width * 0.34
    wanted: list[float] = []
    #: What each column's own HEADER needs. A value may wrap inside its cell -
    #: that is what a cell is for - but a header that wraps gives "Departmen"
    #: over "t", and the one line a reader uses to find the column is the one
    #: line that has been broken.
    heads: list[float] = []
    #: What each column needs for its longest header WORD, which is the line
    #: below which a header stops being readable rather than merely tall.
    syllable: list[float] = []
    numeric = set()
    sample = rows[:400]
    for index, column in enumerate(report.columns):
        if (column.align == "right"
                or column.kind in report_charts.NUMERIC_KINDS):
            numeric.add(index)
        label = str(column.header or "")
        header = pdfmetrics.stringWidth(label, "Manrope-Semibold", 8)
        heads.append(header + 16)
        # THE WIDEST SINGLE WORD IN THE HEADER. `heads` above is the whole
        # label on one line, which a fourteen-column register cannot afford
        # for every column; this is what it may never go under, because below
        # it the renderer breaks the word itself and sets "Quan" over "tity".
        # Plus the cell's own padding, which is 6 a side in `data_table`,
        # and a point of slack. Measured at 10 first, which is less than the
        # 12 the padding alone takes, so every column came out one point
        # short of its own longest word and the register was still headed
        # "Quantit / y". A floor that does not clear the padding is not a
        # floor.
        syllable.append(max(
            (pdfmetrics.stringWidth(w, "Manrope-Semibold", 8)
             for w in label.split()), default=0.0) + 14)
        longest = header
        for row in sample:
            text = str(row.get(column.key, ""))
            if not text:
                continue
            longest = max(longest, pdfmetrics.stringWidth(
                text[:70], canvas_font, 8.6))
        if column.width:
            # A report that states a width has a reason; honour it as a
            # preference rather than an instruction, since the page is the
            # one thing it cannot know.
            longest = max(longest, float(column.width))
        # The cell's own padding, and a point of slack. At 13 a figure whose
        # text came to within a point of the column broke across two lines -
        # "$900.0" over "0" - which is the one thing a money column may never
        # do. Three points of air is cheaper than that by any measure.
        wanted.append(min(ceiling, max(floor, longest + 16)))

    total = sum(wanted) or 1.0

    # A FIGURE NEVER WRAPS. WORDS DO.
    #
    # The shortfall used to be taken off every column in proportion, so an
    # eleven-column report broke "$874.00" across two lines as "$874." and
    # "00", and set its header as "Reven / ue". A number split down the middle
    # is not a smaller number, it is an unreadable one, and in a column of
    # them the eye cannot run down the decimal point at all. A product name
    # wrapping onto a second line costs nothing and is what a cell is for.
    #
    # So money and counts keep what they measured, the text columns carry the
    # whole difference between them, and only if that would take a text column
    # under the floor do the figures give any of it back.
    if total <= width:
        scaled = [w / total * width for w in wanted]
    else:
        words = [i for i in range(len(wanted)) if i not in numeric]
        figures_want = sum(wanted[i] for i in numeric)
        words_want = sum(wanted[i] for i in words) or 1.0
        room_for_words = width - figures_want
        if words and room_for_words >= sum(heads[i] for i in words):
            share = room_for_words / words_want
            scaled = [wanted[i] if i in numeric
                      else max(heads[i], wanted[i] * share)
                      for i in range(len(wanted))]
            # Clamping to the headers can push the total back over the page.
            # Take the overshoot off the widest words, which have the most to
            # give and are the ones a wrap costs least.
            over = sum(scaled) - width
            while over > 0.5 and words:
                widest = max(words, key=lambda j: scaled[j])
                room = scaled[widest] - heads[widest]
                if room <= 0.5:
                    break
                take = min(room, over)
                scaled[widest] -= take
                over -= take
        else:
            scaled = [w / total * width for w in wanted]

    # A HEADER MAY WRAP BETWEEN ITS WORDS. IT MAY NEVER BREAK ONE.
    #
    # With fourteen columns on a landscape page there is not room to set every
    # header on one line, and the fallback above divided the page in
    # proportion with no regard for them at all - so the dispensing register
    # was headed "Quan / tity", "Sche / dule", "Signe / d for" and "Ratin / g".
    # A reader finds a column by its name, and a name broken down the middle
    # is not a name.
    #
    # Two lines of "Signed" over "for" is fine and is what the extra header
    # height is for. So every column is lifted to its longest word, and the
    # difference comes off whichever column has the most to spare - as long as
    # the words fit the page at all. Where they genuinely do not, nothing is
    # changed: a table with more columns than the paper has room for cannot be
    # rescued here, and pretending otherwise would only move the damage.
    #
    # Taken from every column with room, in proportion to how much room it
    # has - not from one donor at a time. Written the single-donor way first,
    # and on the patients export, where four columns all wanted lifting at
    # once, no one column could cover the fourth on its own, so the pass gave
    # up silently and "Registered" went out with 22pt for a 44pt word.
    #
    # It always fits, because the slack above the words is by definition at
    # least as big as the overshoot when the words themselves fit the page.
    if sum(syllable) <= width:
        need = [max(scaled[i], syllable[i]) for i in range(len(scaled))]
        over = sum(need) - width
        slack = [need[i] - syllable[i] for i in range(len(need))]
        spare = sum(slack)
        if over > 0.5 and spare > 0:
            for i in range(len(need)):
                need[i] -= over * (slack[i] / spare)
        scaled = need

    # Scaling down can take a narrow column below the floor; give it the floor
    # back and take the difference off the widest, which has room to lose it.
    for i, value in enumerate(scaled):
        if value < floor and total > width:
            shortfall = floor - value
            widest = max(range(len(scaled)), key=lambda j: scaled[j])
            if widest != i and scaled[widest] - shortfall > floor:
                scaled[widest] -= shortfall
                scaled[i] = floor
    drift = width - sum(scaled)
    if abs(drift) > 0.01 and scaled:
        widest = max(range(len(scaled)), key=lambda j: scaled[j])
        scaled[widest] += drift
    return Measured(widths=scaled, wanted=wanted, numeric=numeric)


def data_table(style: dict, report, rows: list[dict], totals: dict | None, *,
               width: float) -> Table:
    """The grid, set as a document rather than as a screen.

    A header band in the brand ink's own tint with the column names in Title
    Case; hairline rules under each row rather than a tint on every other one,
    because a page of alternating bands is a document that looks like a
    spreadsheet somebody printed; figures right-aligned in tabular numerals so
    a column of money can be read down; and the header repeated on every page,
    since a table that runs to page three without one is three pages of
    anonymous numbers.
    """
    measured = measure_columns(report, rows, width=width)

    # ALREADY SET, AND ALREADY SAFE. The rows reaching here have been
    # through `cell`, which formats the value and escapes it. Escaping again
    # turns an ampersand in a product name into the markup that was meant to
    # protect it, and "Calamine &amp; Menthol" went out on a document.
    head = [Paragraph(escape(column.header),
                      style["thr"] if i in measured.numeric else style["th"])
            for i, column in enumerate(report.columns)]
    body = [head]
    for row in rows:
        line = []
        for i, column in enumerate(report.columns):
            line.append(Paragraph(
                str(row.get(column.key, "")),
                style["tdr"] if i in measured.numeric else style["td"]))
        body.append(line)

    rules = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("TOPPADDING", (0, 1), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
        ("BACKGROUND", (0, 0), (-1, 0), brand.TINT),
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, brand.INK),
        ("LINEBELOW", (0, 1), (-1, -2 if totals else -1), 0.45, GRID_RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 0.7, brand.RULE),
    ]

    if totals:
        line = []
        for i, column in enumerate(report.columns):
            value = totals.get(column.key, "")
            if i == 0 and not value:
                line.append(Paragraph("Total", style["tdtotall"]))
                continue
            line.append(Paragraph(
                str(value),
                style["tdtotal"] if i in measured.numeric
                else style["tdtotall"]))
        body.append(line)
        rules += [
            ("LINEABOVE", (0, -1), (-1, -1), 0.9, brand.INK),
            ("BACKGROUND", (0, -1), (-1, -1), brand.TINT),
            ("TOPPADDING", (0, -1), (-1, -1), 7),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
        ]

    table = Table(body, colWidths=measured.widths, repeatRows=1)
    table.setStyle(TableStyle(rules))
    return table


#: The hairline under a data row. Lighter than the house rule: thirty of them
#: down a page at the house weight is a timetable.
GRID_RULE = colors.HexColor("#e9ebf1")


def closing_note(style: dict, *, width: float, lines: list[str],
                 noun: str = "report") -> Table:
    """What the reader is holding, said at the end rather than assumed.

    The last thing on a report should answer the question somebody asks three
    weeks later when they find it in a drawer: what is this, what was it run
    with, and can I act on the figures. None of that was on the page.
    """
    inner = [Paragraph(f"About this {noun}", style["h2"]),
             Spacer(1, 2)]
    for line in lines:
        if not line:
            continue
        inner.append(Paragraph(escape(_sentence(line)), style["note"]))
        inner.append(Spacer(1, 3))
    return panel(inner[:-1] if len(inner) > 2 else inner, width=width,
                 accent=brand.NAVY)


# ------------------------------------------------------- saying what a cell is


#: What an empty cell says, in the terms the question was asked in.
#:
#: THE SAME WORDS THE SCREEN USES, from `ReportRunner.tsx`'s `ABSENT` map, and
#: for the reason written there: an unrecorded amount and an unmeasured rate
#: are not the same fact and must not read the same. A document that said
#: "none" where the screen said "not recorded" would be a second opinion about
#: the same blank, and `qa/a-report-never-prints-a-dash.py` guards both ends.
ABSENT = {
    "money": "not recorded",
    "percent": "not measured",
    "number": "not counted",
    "date": "no date",
}


def cell(value, kind: str, *, symbol: str = "") -> str:
    """One value, set the way the screen sets it.

    NEVER A DASH. A dash in a cell is read as not applicable, as nothing, as
    nought and as withheld, and on a page handed to a funder or an inspector
    it is read as the last of those - the only reading that costs the pharmacy
    anything. So an absence is named.
    """
    if value is None or value == "":
        return ABSENT.get(kind, "none")
    if kind in ("money", "currency"):
        try:
            amount = float(value)
        except (TypeError, ValueError):
            return escape(value)
        # The sign goes in front of the symbol. "$-6,560.92" is how no ledger
        # or bank statement writes a credit balance, and in a column of dollar
        # signs the minus is exactly where it cannot be seen. `money()` in
        # `frontend/src/api.ts` was corrected to match, so the screen and the
        # document write a negative the same way.
        return f"{'-' if amount < 0 else ''}{symbol}{abs(amount):,.2f}"
    if kind == "percent":
        try:
            return f"{float(value):,.1f}%"
        except (TypeError, ValueError):
            return escape(value)
    if kind in ("number", "int", "quantity"):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return escape(value)
        if number == int(number):
            return f"{int(number):,}"
        return f"{number:,.2f}"
    if kind == "date":
        if isinstance(value, (_dt.date, _dt.datetime)):
            return value.strftime("%d %b %Y")
        text = str(value)
        for shape in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return _dt.datetime.strptime(text[:19], shape).strftime(
                    "%d %b %Y")
            except ValueError:
                continue
        return escape(value)
    return escape(value)


def _formatted(report, rows: list[dict], *, symbol: str) -> list[dict]:
    """Every row with every cell already set, so nothing downstream guesses."""
    out = []
    for row in rows:
        out.append({c.key: cell(row.get(c.key), c.kind, symbol=symbol)
                    for c in report.columns})
    return out


def filename(report, params: dict, extension: str, *, branch: str = "",
             generated: _dt.datetime | None = None) -> str:
    """What the downloaded file is called.

    A NAME IS THE ONLY LABEL A FILE HAS IN A FOLDER OF FORTY.

    These were called "Payment-mix-2026-11-13.pdf", where the date is the day
    somebody pressed the button - so October's report downloaded in November
    was named November, three reports run for three branches on one morning
    were named identically, and a folder of them could not be told apart
    without opening every one.

    The name now carries what the document carries: what it is, what period
    it covers, and whose figures they are. The date it was run moves inside
    the document, where it was always stated and where it belongs - it is
    provenance, not identity.
    """
    # local time on purpose: this prints at the foot of a page somebody
    # reads in Harare, so it says the time on their own clock.
    generated = generated or _dt.datetime.now()

    def when(value):
        if isinstance(value, (_dt.date, _dt.datetime)):
            return value.strftime("%d %b %Y")
        text = str(value or "")
        for cut, shape in ((19, "%Y-%m-%dT%H:%M:%S"), (10, "%Y-%m-%d")):
            try:
                return _dt.datetime.strptime(text[:cut], shape).strftime(
                    "%d %b %Y")
            except ValueError:
                continue
        return text

    starts = next((params[k] for k in ("date_from", "from", "start")
                   if params.get(k)), None)
    ends = next((params[k] for k in ("date_to", "to", "upto")
                 if params.get(k)), None)
    if starts and ends:
        period = f"{when(starts)} to {when(ends)}"
    elif starts:
        period = f"from {when(starts)}"
    elif ends:
        period = f"to {when(ends)}"
    elif params.get("month"):
        period = str(params["month"])
    elif params.get("days"):
        caption, value = said_as(report, "days", params["days"])
        # "Expiring stock - Expiring within 90 days" says it twice. The title
        # is right beside it in the same name, so a caption whose first word
        # the title has already used gives that word up.
        words = caption.split()
        # Whole words, not substrings: "Over the last" lost its "Over" on a
        # report called Fast movers, because "movers" happens to contain it.
        already = {w.strip("()-,").lower() for w in report.title.split()}
        if words and words[0].lower() in already:
            caption = " ".join(words[1:])
        period = f"{caption} {value}".strip() if caption else value
    else:
        period = f"as at {generated:%d %b %Y}"

    # TITLE CASE AND DASHES, THE SAME AS EVERY OTHER DOWNLOAD.
    #
    # This joined the parts with " - " and kept the spaces, on the reasoning
    # that "a name somebody has to read is not improved by hyphens between
    # every word, and every system this runs on has handled them for twenty
    # years". Sound on its own, and overruled on purpose: a name with spaces
    # is quoted by a shell, broken across a line by a mail client and
    # percent-escaped in a URL, and a pharmacy mailing these to a funder
    # meets all three. The casing, the separator and the scrubbing now come
    # from `export_name`, which every other download in the product also
    # uses - one rule everywhere beats a better rule in one place.
    from . import export_name
    return export_name.export_filename(
        report.title, period, extension=extension, branch=branch)


def _span(days: int) -> str:
    """A stretch of days, said the way somebody would say it."""
    if days % 365 == 0 and days >= 365:
        years = days // 365
        return "year" if years == 1 else f"{years} years"
    if days % 7 == 0 and days >= 7:
        weeks = days // 7
        return "week" if weeks == 1 else f"{weeks} weeks"
    if days >= 28 and days % 30 == 0:
        months = days // 30
        return "month" if months == 1 else f"{months} months"
    return "day" if days == 1 else f"{days} days"


def _movement(change, percent, kind: str, *, symbol: str) -> str:
    """Which way a figure went, in words, with the size of it.

    NEVER AN ARROW AND NEVER A SIGNED NUMBER ON ITS OWN. "-52.2%" in a cell
    is read as a quantity that happens to be negative as often as it is read
    as a fall, and on a page handed to somebody who did not run the report
    the word is unambiguous where the sign is not.
    """
    if change is None:
        return "nothing to compare"
    size = cell(abs(change), kind, symbol=symbol)
    if abs(change) < 0.005:
        return "the same"
    way = "up" if change > 0 else "down"
    if percent is None:
        # SOMETHING WHERE THERE HAD BEEN NOTHING, said as the absence rather
        # than as a rise. A percentage of nought is not a large rise, it is
        # not a number at all - and "up 10, from nothing" repeats the figure
        # that is already in the column beside it. On a report where every
        # row did this, the panel read as four sentences all saying the same
        # thing twice. The absence is the whole of the news.
        return "none then"
    return f"{way} {size}, {abs(percent):,.1f}%"


def comparison_panel(style: dict, comparison: dict, *, width: float,
                     symbol: str = "") -> KeepTogether | None:
    """The same figures over the stretch before, and a year before that.

    A FIGURE WITH NOTHING BESIDE IT IS A NUMBER, NOT A MEASUREMENT. $952 of
    takings is not good or bad, rising or falling, ordinary or alarming. The
    reader used to supply that by running the report again for last month, by
    hand, every time, on every report - so the one piece of work that turns a
    quantity into a reading was the one piece the software did not do.

    Not a target. There is no table of targets, nobody has set any, and a
    figure this software invented and printed as an expectation is a figure a
    pharmacy could make a decision against. The stretch before says whether
    this is moving; the same stretch a year ago says whether it is the season.
    """
    lines = comparison.get("columns") or []
    if not lines:
        return None
    span = _span(int(comparison.get("span_days") or 0))
    periods = comparison.get("periods") or {}

    def said(window: str) -> str:
        pair = periods.get(window) or []
        if len(pair) != 2:
            return ""
        return f"{cell(pair[0], 'date')} to {cell(pair[1], 'date')}"

    # "This 13 days" is not English. A stretch of one unit takes "this", any
    # other number takes "these", and getting that wrong on a document that
    # goes to an accountant is the kind of thing that is noticed before the
    # figures are.
    many = span.split()[0].isdigit()
    head = [Paragraph("", style["th"]),
            Paragraph(("These " if many else "This ") + span, style["thr"]),
            Paragraph("The " + span + " before", style["thr"]),
            Paragraph("A year earlier", style["thr"])]
    body = [head]
    for line in lines:
        kind = line.get("kind") or "number"
        body.append([
            Paragraph(escape(line.get("header", "")), style["td"]),
            Paragraph(cell(line.get("now"), kind, symbol=symbol),
                      style["tdtotal"]),
            Paragraph(_movement(line.get("before_change"),
                                line.get("before_percent"), kind,
                                symbol=symbol), style["tdr"]),
            Paragraph(_movement(line.get("year_ago_change"),
                                line.get("year_ago_percent"), kind,
                                symbol=symbol), style["tdr"]),
        ])
    inner_w = width - 22
    first = inner_w * 0.28
    rest = (inner_w - first) / 3
    table = Table(body, colWidths=[first, rest, rest, rest], repeatRows=1)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, brand.INK),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, GRID_RULE),
    ]))
    both = [x for x in (said("before"), said("year_ago")) if x]
    # NOT HELD TOGETHER, BECAUSE IT IS A LIST AND A LIST MAY BREAK.
    #
    # Held together, a nine-measure panel comes to 246pt, the figures above it
    # leave 208pt of a landscape page, and the whole panel steps to the next
    # page - so the document opens with a title, eight figures and a third of
    # a page of nothing, and the table it was introducing starts on page
    # three. A chart cannot be cut in half and is still held; rows can, and a
    # heading that breaks from its first rows is the only cost, which is what
    # the repeated column headers are for.
    return panel(
        section(style, "Measured against",
                ("; and ".join(both) if both else
                 f"the {span} before, and the same {span} a year earlier"))
        + [Spacer(1, 6), table], width=width)


# ------------------------------------------------------------- the whole page


#: The handful of inputs whose names are shorter and clearer than the labels
#: the catalogue gives them. A date range is the only thing nearly every
#: report takes, and "From / To" beats "Date from / Date to" in a strip read
#: at a glance.
PRETTY = {
    "date_from": "From", "date_to": "To", "from": "From", "to": "To",
    "start": "From", "upto": "To", "month": "Month",
    "limit": "Rows asked for",
}


def _declared(report, key: str) -> str:
    """The label the report itself gives this input."""
    for param in getattr(report, "params", None) or ():
        if getattr(param, "key", None) == key:
            return getattr(param, "label", "") or ""
    return ""


def said_as(report, key: str, value) -> tuple[str, str]:
    """One input as a caption and a value, in the report's own words.

    THE UNIT LIVES IN THE LABEL, AND THE LABEL IS NOT OURS TO REWRITE. A
    `days` param was captioned "Window" and valued "Last 90 days" wherever it
    appeared, and four reports take one: expiring within 90 days, no movement
    for 90 days, and over the last 90 days twice. So two of the four were
    printed as looking the opposite way down the calendar from the way they
    look, on the document somebody files.

    A label written "Expiring within (days)" is split at its bracket, which is
    the convention the catalogue already uses for a unit: the caption is what
    comes before it and the value carries the unit after it.
    """
    if isinstance(value, (_dt.date, _dt.datetime)):
        return (PRETTY.get(key) or _declared(report, key)
                or str(key).replace("_", " ").capitalize(),
                value.strftime("%d %b %Y"))
    declared = _declared(report, key)
    if declared and "(" in declared and declared.rstrip().endswith(")"):
        head, _, tail = declared.partition("(")
        unit = tail.rsplit(")", 1)[0].strip()
        return head.strip(), f"{value} {unit}".strip()
    label = (PRETTY.get(key) or declared
             or str(key).replace("_", " ").capitalize())
    return label, str(value)


def _meta_items(report, params: dict) -> list[tuple[str, str]]:
    """The inputs worth printing, in words rather than as a query string."""
    items: list[tuple[str, str]] = []
    for key, value in params.items():
        if value in (None, "", 0):
            continue
        items.append(said_as(report, key, value))
    return items


def _stats(report, totals: dict, *, rows: int, symbol: str,
           noun: str = "report") -> list[tuple[str, str]]:
    """The figures this report is about, as the first thing under the title."""
    stats: list[tuple[str, str]] = [(f"Rows on this {noun}", f"{rows:,}")]
    for column in report.columns:
        if not column.total or column.key not in totals:
            continue
        stats.append((column.header,
                      cell(totals.get(column.key), column.kind,
                           symbol=symbol)))
    return stats[:8]


def _chart_heading(picked) -> str:
    """What the chart is of, in the report's own column names."""
    if picked.measure_header and picked.label_header:
        return f"{picked.measure_header} by {picked.label_header.lower()}"
    return picked.measure_header or "At a glance"


def _chart_caption(picked) -> str:
    """What the heading above it has not already said.

    The caption was written to stand alone and the heading is now built from
    the same two column names, so a chart of a payment mix was headed "Value
    by tender" with "Value by tender" directly underneath it. The caption
    keeps what it adds - how many there are, which were folded together, how
    many carry no date - and says nothing twice.
    """
    heading = _chart_heading(picked)
    caption = picked.caption or ""
    if caption.lower().startswith(heading.lower()):
        caption = caption[len(heading):].lstrip(" ,")
        caption = caption[:1].upper() + caption[1:] if caption else ""
    return caption


def build(report, params: dict, rows: list[dict], totals: dict | None = None,
          *, symbol: str = "", branch: str = "", kind: str = "REPORT",
          kicker: str = "", noun: str = "report", comparison: dict | None = None,
          generated: _dt.datetime | None = None) -> bytes:
    """One report, as a document.

    Everything on the page is derived from the report's own description, so
    this is the document for all ninety seven of them and there is no second
    place a new one has to be added to.
    """
    import io

    style = _styles()
    totals = totals or {}
    symbol = symbol or ""
    # local time on purpose: this prints at the foot of a page somebody
    # reads in Harare, so it says the time on their own clock.
    generated = generated or _dt.datetime.now()

    # PORTRAIT UNLESS THE COLUMNS CANNOT BE HAD FOR IT.
    #
    # Measured rather than counted. The old rule was "more than six columns is
    # landscape", which turned a report of seven dates sideways and left one
    # of six product names squeezed into a third of the room it needed. What
    # decides it is how much width the content actually wants.
    portrait_measure = A4[0] - 2 * SIDE
    # MEASURED ON WHAT IS DRAWN, NOT ON WHAT CAME OUT OF THE DATABASE.
    #
    # This measured the raw values and the table then printed the formatted
    # ones, so a revenue of 900.0 was measured at six characters and set as
    # "$900.00" at seven - and the one column in a hundred that straddled the
    # boundary broke as "$900.0" over "0". Formatted once here, and the same
    # rows are measured, drawn and totalled.
    shown = _formatted(report, rows, symbol=symbol) if rows else []
    natural = measure_columns(report, shown, width=portrait_measure)
    size = (landscape(A4) if sum(natural.wanted) > portrait_measure * 1.12
            else A4)
    measure = size[0] - 2 * SIDE

    buffer = io.BytesIO()
    doc = BaseDocTemplate(
        buffer, pagesize=size,
        leftMargin=SIDE, rightMargin=SIDE, topMargin=HEAD, bottomMargin=FOOT,
        title=report.title, author="RX5000", subject=report.purpose or "",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
                  id="body", showBoundary=0)

    def furniture(canvas, document):
        brand.letterhead(
            canvas, document, kind=kind, stamp=branch or "",
            footer_left=report.title,
            footer_right=f"Generated {generated:%d %b %Y %H:%M}",
            # `Numbered` writes "Page 2 of 7" in that same place.
            number=False)

    doc.addPageTemplates([PageTemplate(id="report", frames=[frame],
                                       onPage=furniture)])

    flow: list = title_block(
        style,
        kicker=kicker or SAID_AS.get(report.module, f"{report.module} report"),
        title=report.title,
        purpose=report.purpose, width=measure)

    strip = meta_strip(style, _meta_items(report, params), width=measure)
    if strip is not None:
        flow += [strip, Spacer(1, 12)]

    picked = report_charts.pick(report, rows, noun=noun)

    figures = _stats(report, totals, rows=len(rows), symbol=symbol,
                     noun=noun)
    # A STRIP OF ONE FIGURE IS NOT A STRIP. On a report that totals nothing,
    # this drew a single panel of "60 / Rows on this report" ruled across the
    # whole page, which reads as four cells that failed to render - and the
    # table's own caption two inches below already says how many rows there
    # are. One figure only is left to the caption.
    if rows and len(figures) > 1:
        charted = next(
            (i for i, (caption, _) in enumerate(figures)
             if caption == picked.measure_header), -1)
        stats = stat_strip(style, figures, width=measure, charted=charted)
        if stats is not None:
            flow += [stats, Spacer(1, 13)]

    # Directly under the figures, because it is what they mean rather than a
    # second set of them.
    if comparison:
        against = comparison_panel(style, comparison, width=measure,
                                   symbol=symbol)
        if against is not None:
            flow += [against, Spacer(1, 13)]

    # ------------------------------------------------------------ the reading
    if picked.form == "trend":
        chart = report_charts.Trend(picked.bars, width=measure - 24,
                                    height=132, money=picked.money)
        flow.append(KeepTogether(panel(
            section(style, _chart_heading(picked), _chart_caption(picked))
            + [Spacer(1, 6), chart], width=measure)))
        flow.append(Spacer(1, 13))
    elif picked.form == "columns":
        beside = (report_charts.pie_is_honest(picked.parts)
                  and len(picked.bars) > 2)
        if beside:
            left_w = measure * 0.57
            right_w = measure - left_w - 10
            bars = report_charts.Columns3D(
                picked.bars, width=left_w - 24, height=150,
                money=picked.money)
            shares = report_charts.Pie3D(
                picked.parts, width=right_w - 24, height=150,
                money=picked.money)
            pair = Table([[
                panel(section(style, _chart_heading(picked),
                              _chart_caption(picked))
                      + [Spacer(1, 6), bars], width=left_w),
                "",
                panel(section(style, "Share of the whole",
                              f"{len(picked.parts)} of them, by "
                              f"{picked.measure_header.lower()}")
                      + [Spacer(1, 6), shares], width=right_w),
            ]], colWidths=[left_w, 10, right_w])
            pair.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]))
            flow.append(KeepTogether(pair))
        else:
            # A LITTLE SHORTER ON A WIDE PAGE, SO IT STAYS ON PAGE ONE.
            #
            # A landscape page has a third less height than a portrait one and
            # the same furniture above the chart, so a panel built to the
            # portrait measure missed the bottom of page one by a few points,
            # moved whole to page two, and left the top of the document ending
            # in half a page of nothing. A wide chart needs less height to be
            # read anyway - it has half as far to spread the same columns.
            bars = report_charts.Columns3D(
                picked.bars, width=measure - 24,
                height=128 if measure > 600 else 152,
                money=picked.money)
            flow.append(KeepTogether(panel(
                section(style, _chart_heading(picked), _chart_caption(picked))
                + [Spacer(1, 6), bars], width=measure)))
        flow.append(Spacer(1, 13))

    # -------------------------------------------------------------- the grid
    if not rows:
        flow.append(panel([Paragraph(
            f"Nothing matched. The {noun} ran and found no rows, which is not "
            f"the same as the {noun} having failed - the inputs above are "
            "what it was asked for.", style["note"])],
            width=measure, accent=brand.NAVY))
    else:
        flow += section(style, "The rows",
                        f"{len(rows):,} of them, every one this {noun} found")
        flow.append(Spacer(1, 5))
        shown_totals = None
        if totals:
            kinds = {c.key: c.kind for c in report.columns}
            shown_totals = {
                key: cell(value, kinds.get(key, "number"), symbol=symbol)
                for key, value in totals.items()}
        flow.append(data_table(
            style, report, shown,
            shown_totals, width=measure))

    # ------------------------------------------------------ what this answers
    lines = [report.purpose or ""]
    if picked.why_not:
        lines.append(picked.why_not)
    inputs = _meta_items(report, params)
    if inputs:
        spoken = dict(inputs)
        period = ""
        if "From" in spoken and "To" in spoken:
            period = f"It covers {spoken.pop('From')} to {spoken.pop('To')}."
        elif "From" in spoken:
            period = f"It covers everything from {spoken.pop('From')}."
        elif "To" in spoken:
            period = f"It covers everything up to {spoken.pop('To')}."
        rest = ", ".join(f"{label.lower()} {value}"
                         for label, value in spoken.items())
        if period and rest:
            lines.append(f"{period} It was also narrowed by {rest}.")
        elif period:
            lines.append(period)
        elif rest:
            lines.append(f"It was narrowed by {rest}.")
    lines.append(
        f"Generated {generated:%d %B %Y at %H:%M} by RX5000"
        + (f" at {branch}" if branch else "")
        + ". Every figure on it is what this pharmacy's own records held at "
          "that moment, and the rows are all of them rather than the page "
          "that happened to be on screen.")
    flow.append(Spacer(1, 14))
    flow.append(closing_note(style, width=measure, lines=lines,
                             noun=noun))

    doc.build(flow, canvasmaker=Numbered)
    return buffer.getvalue()
