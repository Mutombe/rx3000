"""Charts for the documents this pharmacy sends out.

WHY A PRINTED REPORT HAS A CHART ON IT AT ALL

A table is the record and a chart is the reading of it. Somebody handed forty
rows of daily takings can tell you what the figures were; the same person
handed a column chart can tell you which week went wrong, and that is the
question they opened the report to answer. The table stays — it is the
evidence, and a chart is never the only thing on one of these pages — but a
document that is only a table makes every reader do the same arithmetic by
eye, one at a time, forever.

WHY THEY ARE DRAWN AND NOT PHOTOGRAPHED

The obvious way to put the interface's charts on paper is to photograph the
screen: render the page off to one side, rasterise it, and paste the pixels
into a PDF. It is half the work and it is the wrong document. A report leaves
this building to be attached to an email for a funder, handed to an inspector,
or filed against a month, and a picture of a page cannot be searched, cannot
have a figure copied out of it, prints soft on anything better than a laptop
screen, and arrives ten times the size. So these are drawn: real vector
geometry on the same canvas as the type, in the same palette, at whatever
resolution the thing it is opened on can manage.

WHY THEY ARE DRAWN IN THREE DIMENSIONS

An oblique extrusion carries no information that the flat column does not —
the height is still the whole measurement, and the depth is a constant. What
it buys is weight on the page: a document somebody is meant to read rather
than audit wants its figures to look like objects, and a flat bar at this size
reads as a table rule. The depth is small and constant for exactly that
reason. It is set dressing, honestly declared, and it never encodes anything.

WHAT IS NEVER DRAWN

A figure nobody measured. Where a report has no column worth summing there is
no chart and the document says so in a sentence, because a chart of nothing is
indistinguishable on a page from a chart that failed to render, and somebody
will ask which it was.
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass, field

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from . import brand

# --------------------------------------------------------------- the palette
#
# THE INTERFACE'S SERIES COLOURS, NOT A SECOND SET.
#
# `frontend/src/chartPalette.ts` holds these and the comment there explains the
# order: one hue per series, in a fixed sequence, never cycled. The same hexes
# are repeated here rather than imported because nothing on this side of the
# wall can read a TypeScript module, and `qa/a-chart-is-the-same-colour-on-
# paper.py` fails if the two lists ever diverge.
SERIES = [
    colors.HexColor("#2a78d6"),
    colors.HexColor("#eb6834"),
    colors.HexColor("#1baf7a"),
    colors.HexColor("#eda100"),
    colors.HexColor("#8b6cd8"),
    colors.HexColor("#e87ba4"),
    colors.HexColor("#0f8f8f"),
    colors.HexColor("#b4654a"),
]
#: The tail, where there are more categories than hues. Deliberately grey: a
#: ninth generated hue is indistinguishable from one already in use, and
#: "everything else" is not a category anybody wants to look up.
REST = colors.HexColor("#9aa1b4")
GRID = colors.HexColor("#eceef2")
AXIS = colors.HexColor("#c3c8d2")

#: How many categories get their own hue and their own column before the tail
#: is folded together. Ten fits the measure of an A4 page at this type size
#: without the labels needing to be turned on their side.
MAX_CATEGORIES = 10


def _mix(colour, other, weight: float):
    """`colour` mixed with `other`, `weight` of the way across."""
    return colors.Color(
        colour.red + (other.red - colour.red) * weight,
        colour.green + (other.green - colour.green) * weight,
        colour.blue + (other.blue - colour.blue) * weight,
    )


def darker(colour, weight: float = 0.30):
    return _mix(colour, colors.black, weight)


def lighter(colour, weight: float = 0.28):
    return _mix(colour, colors.white, weight)


def nice_ticks(top: float, count: int = 4) -> tuple[float, list[float]]:
    """A ceiling and the gridlines under it, both at numbers people say.

    4,000 and 8,000 rather than 3,847 and 7,694. An axis is a ruler, and a
    ruler marked in the data's own arbitrary maxima is a ruler nobody can read
    a second value off.
    """
    if top <= 0:
        return 1.0, [0.0, 1.0]
    raw = top / count
    power = 10 ** math.floor(math.log10(raw))
    for step in (1, 2, 2.5, 5, 10):
        if raw <= step * power:
            unit = step * power
            break
    else:                                                 # pragma: no cover
        unit = 10 * power
    ceiling = math.ceil(top / unit) * unit
    steps = int(round(ceiling / unit))
    return ceiling, [unit * i for i in range(steps + 1)]


def short(value: float, money: bool = False, *, places: int | None = None
          ) -> str:
    """A figure at axis size: 4.2m, not 4,200,000.00.

    The axis wants the order of magnitude and the table beside it keeps every
    decimal. Seventy points of plot spent on six zeros is seventy points not
    spent on the chart.

    `places` is decided once for a whole chart by `decimals` below and passed
    in, so two columns side by side are never written to different precisions.
    """
    sign = "-" if value < 0 else ""
    n = abs(value)
    for cut, suffix in ((1_000_000_000, "b"), (1_000_000, "m"), (1_000, "k")):
        if n >= cut:
            trimmed = f"{n / cut:.1f}".rstrip("0").rstrip(".")
            return f"{sign}{trimmed}{suffix}"
    if places is not None:
        return f"{sign}{n:,.{places}f}"
    if money:
        return f"{sign}{n:,.0f}" if n >= 100 else f"{sign}{n:,.2f}"
    if n == int(n):
        return f"{sign}{int(n):,}"
    return f"{sign}{n:,.2f}"


def decimals(values: list[float], money: bool) -> int:
    """How many decimal places EVERY figure on one chart is written to.

    Decided by the largest, because that is the one that sets the scale the
    others are read against. Money under a hundred keeps its cents; above it
    the cents are noise at this size and the table has them anyway.
    """
    biggest = max((abs(v) for v in values), default=0.0)
    if biggest >= 1000:
        return 0
    if money:
        return 2 if biggest < 100 else 0
    return 0 if all(float(v) == int(v) for v in values) else 2


@dataclass
class Slice:
    label: str
    value: float
    colour: colors.Color


@dataclass
class Bar:
    label: str
    value: float
    colour: colors.Color = field(default=None)       # type: ignore[assignment]


# ------------------------------------------------------------- the flowables


class Columns3D(Flowable):
    """Magnitude by category, as columns standing on the page.

    The extrusion is oblique: one front face carrying the measurement, one
    side face in the same hue darkened, one cap in it lightened, and a ground
    shadow under the lot. Three faces of one constant-depth box, which is why
    the depth means nothing and is never read as anything.
    """

    def __init__(self, bars: list[Bar], *, width: float, height: float,
                 money: bool = False, unit: str = ""):
        super().__init__()
        self.bars = [b for b in bars]
        self.width = width
        self.height = height
        self.money = money
        self.unit = unit

    def wrap(self, *_args):
        return self.width, self.height

    def draw(self):                                           # noqa: C901
        canvas = self.canv
        brand.use_fonts()
        if not self.bars:
            return

        values = [b.value for b in self.bars]
        places = decimals(values, self.money)
        top, ticks = nice_ticks(max(values + [0]))
        floor_v = min(values + [0.0])
        if floor_v < 0:
            # A chart with a negative in it needs a baseline somewhere other
            # than the bottom edge, or the loss is drawn as nothing at all.
            bottom, _ = nice_ticks(abs(floor_v), 2)
            bottom = -bottom
            ticks = [bottom] + ticks
        else:
            bottom = 0.0

        # Room for the axis labels, the category labels, and the cap of the
        # tallest column plus the figure printed over it.
        pad_l = 34
        pad_r = 10
        # Room under the axis for two lines of category label. See `_wrapped`:
        # one line of it was giving "Cost of g…" on anything with more than
        # about eight columns.
        pad_b = 28
        pad_t = 16
        plot_w = self.width - pad_l - pad_r
        plot_h = self.height - pad_b - pad_t
        if plot_w <= 20 or plot_h <= 20:
            return

        span = (top - bottom) or 1.0

        def y_of(value: float) -> float:
            return pad_b + (value - bottom) / span * plot_h

        band = plot_w / len(self.bars)
        # THE CEILING RISES AS THE BARS THIN OUT. A fixed 30 points against a
        # band of three hundred drew two pencils in an empty field; against a
        # band of forty it is the right column. What is constant is the
        # proportion of the band, and the ceiling is only there to stop three
        # categories becoming three slabs.
        depth = min(9.0, band * 0.22)
        bar_w = min(max(30.0, band * 0.34), band * 0.52)

        # Gridlines first, so nothing is drawn over a column.
        canvas.setLineWidth(0.6)
        canvas.setFont("Manrope-Regular", 7.2)
        for tick in ticks:
            y = y_of(tick)
            canvas.setStrokeColor(GRID)
            canvas.line(pad_l, y, pad_l + plot_w, y)
            canvas.setFillColor(brand.FAINT)
            canvas.drawRightString(pad_l - 6, y - 2.4,
                                   short(tick, self.money, places=places))

        for index, bar in enumerate(self.bars):
            hue = bar.colour or SERIES[index % len(SERIES)]
            centre = pad_l + band * index + band / 2
            x0 = centre - bar_w / 2 - depth / 2
            base = y_of(0)
            apex = y_of(bar.value)
            rising = apex >= base
            low, high = (base, apex) if rising else (apex, base)

            # The shadow on the ground, which is what stops the column
            # looking like it is floating a few points above the axis.
            canvas.setFillColor(_mix(brand.BODY, colors.white, 0.90))
            path = canvas.beginPath()
            path.moveTo(x0, base)
            path.lineTo(x0 + depth, base + depth * 0.62)
            path.lineTo(x0 + bar_w + depth, base + depth * 0.62)
            path.lineTo(x0 + bar_w, base)
            path.close()
            canvas.drawPath(path, fill=1, stroke=0)

            # The side face, in shadow.
            canvas.setFillColor(darker(hue, 0.34))
            path = canvas.beginPath()
            path.moveTo(x0 + bar_w, low)
            path.lineTo(x0 + bar_w + depth, low + depth * 0.62)
            path.lineTo(x0 + bar_w + depth, high + depth * 0.62)
            path.lineTo(x0 + bar_w, high)
            path.close()
            canvas.drawPath(path, fill=1, stroke=0)

            # The front face, which carries the measurement.
            canvas.setFillColor(hue)
            canvas.rect(x0, low, bar_w, max(0.4, high - low),
                        fill=1, stroke=0)

            # The cap, lit.
            canvas.setFillColor(lighter(hue, 0.30))
            path = canvas.beginPath()
            path.moveTo(x0, high)
            path.lineTo(x0 + depth, high + depth * 0.62)
            path.lineTo(x0 + bar_w + depth, high + depth * 0.62)
            path.lineTo(x0 + bar_w, high)
            path.close()
            canvas.drawPath(path, fill=1, stroke=0)

            # The figure, over the cap where the column rises and under the
            # foot where it falls.
            canvas.setFont("Manrope-Semibold", 7.4)
            canvas.setFillColor(brand.BODY)
            if rising:
                canvas.drawCentredString(
                    centre, high + depth * 0.62 + 3.4,
                    short(bar.value, self.money, places=places))
            else:
                canvas.drawCentredString(
                    centre, low - 8.5,
                    short(bar.value, self.money, places=places))

            # THE CATEGORY, ON TWO LINES BEFORE IT IS CUT.
            #
            # Clipping alone gave a trial balance "Cash on …", "Cost of g…"
            # and "Dispensa…" under eleven columns - a chart whose categories
            # cannot be told apart, which is the one thing a category chart
            # has to do. A label is broken at a space onto a second line
            # first, and only what still does not fit is cut. It is never
            # allowed to run into its neighbour.
            canvas.setFont("Manrope-Regular", 7.2)
            canvas.setFillColor(brand.SOFT)
            for i, line in enumerate(_wrapped(canvas, bar.label, band - 3)):
                canvas.drawCentredString(centre, pad_b - 11 - i * 7.6, line)

        canvas.setStrokeColor(AXIS)
        canvas.setLineWidth(0.8)
        canvas.line(pad_l, y_of(0), pad_l + plot_w, y_of(0))


class Pie3D(Flowable):
    """Share of a whole, as a disc lying on the page.

    An ellipse with a wall under its front half, the largest slice turned to
    the back so the smaller ones are not hidden behind it, and every slice
    lifted a little out of the centre so the divisions read at this size. The
    percentages are the measurement; the perspective is not.
    """

    def __init__(self, parts: list[Slice], *, width: float, height: float,
                 money: bool = False):
        super().__init__()
        self.parts = [p for p in parts if p.value > 0]
        self.width = width
        self.height = height
        self.money = money

    def wrap(self, *_args):
        return self.width, self.height

    def draw(self):                                           # noqa: C901
        canvas = self.canv
        brand.use_fonts()
        parts = self.parts
        total = sum(p.value for p in parts)
        if not parts or total <= 0:
            return

        beside = self.width > 300
        legend_w = 118 if beside else 0
        # One line per slice, under the disc, where there is no room beside.
        legend_h = 0 if beside else min(len(parts), 6) * 11.5 + 6
        disc_w = self.width - legend_w
        rx = max(24.0, min(disc_w / 2 - 14,
                           (self.height - legend_h - 22) / 1.35, 108.0))
        ry = rx * 0.52
        depth = rx * 0.17
        cx = disc_w / 2
        cy = legend_h + (self.height - legend_h) / 2 + depth / 2

        # The biggest slice faces away, so the small ones are at the front
        # where the wall and the lift make them legible.
        biggest = max(range(len(parts)), key=lambda i: parts[i].value)
        start = math.pi / 2 - (parts[biggest].value / total) * math.pi

        angles = []
        angle = start
        for part in parts:
            sweep = part.value / total * math.tau
            angles.append((part, angle, angle + sweep, angle + sweep / 2))
            angle += sweep

        def point(ang: float, ox: float, oy: float, dz: float = 0.0):
            return (cx + ox + rx * math.cos(ang),
                    cy + oy + ry * math.sin(ang) + dz)

        def arc(path, a0: float, a1: float, ox: float, oy: float,
                dz: float = 0.0, steps: int = 48):
            """An elliptical arc as a polyline.

            reportlab's own `arcTo` works on a circle in a bounding box and
            cannot be given a rotation, so an ellipse drawn with it comes out
            as a circle. Forty-eight segments over a full turn is below the
            resolution of anything this will be printed or displayed on.
            """
            count = max(2, int(steps * abs(a1 - a0) / math.tau) + 2)
            for i in range(count + 1):
                ang = a0 + (a1 - a0) * i / count
                path.lineTo(*point(ang, ox, oy, dz))

        # The shadow the disc casts.
        canvas.saveState()
        canvas.setFillColor(_mix(brand.BODY, colors.white, 0.92))
        canvas.ellipse(cx - rx * 1.04, cy - ry * 0.92 - depth * 1.1,
                       cx + rx * 1.04, cy + ry * 0.92 - depth * 1.1,
                       fill=1, stroke=0)
        canvas.restoreState()

        # Painter's order: the slices whose middle points away from the
        # viewer are drawn first, so the near ones overlap them rather than
        # the other way round.
        ox = oy = 0.0
        for part, a0, a1, mid in sorted(angles, key=lambda s: math.sin(s[3])):
            hue = part.colour

            # The wall, under whichever part of this slice is at the front.
            # Only the half of the ellipse with sin > 0 has a visible wall.
            for base in (0.0, math.tau):
                w0 = max(a0, base)
                w1 = min(a1, base + math.pi)
                if w1 <= w0:
                    continue
                canvas.setFillColor(darker(hue, 0.32))
                path = canvas.beginPath()
                path.moveTo(*point(w0, ox, oy))
                arc(path, w0, w1, ox, oy)
                x1, y1 = point(w1, ox, oy)
                path.lineTo(x1, y1 - depth)
                arc(path, w1, w0, ox, oy, -depth)
                path.close()
                canvas.drawPath(path, fill=1, stroke=0)

            # The top.
            canvas.setFillColor(hue)
            path = canvas.beginPath()
            if a1 - a0 >= math.tau - 1e-6:
                path.moveTo(*point(a0, ox, oy))
                arc(path, a0, a1, ox, oy)
            else:
                path.moveTo(cx + ox, cy + oy)
                path.lineTo(*point(a0, ox, oy))
                arc(path, a0, a1, ox, oy)
            path.close()
            canvas.drawPath(path, fill=1, stroke=0)

            # A hairline where one slice meets the next, so two neighbouring
            # hues of similar weight are still two slices.
            if a1 - a0 < math.tau - 1e-6:
                canvas.setStrokeColor(colors.white)
                canvas.setLineWidth(0.9)
                for edge in (a0, a1):
                    canvas.line(cx, cy, *point(edge, 0, 0))

            # The share, inside the slice where it fits and outside where it
            # does not. A figure half over the edge of its own slice is a
            # figure the reader assigns to the wrong one.
            share = part.value / total * 100
            inside = (a1 - a0) > 0.55
            canvas.setFont("Manrope-Semibold", 7.6)
            if inside:
                canvas.setFillColor(colors.white)
                canvas.drawCentredString(
                    cx + ox + math.cos(mid) * rx * 0.58,
                    cy + oy + math.sin(mid) * ry * 0.58 - 2.6,
                    f"{share:.0f}%")
            elif share >= 1:
                canvas.setFillColor(brand.SOFT)
                canvas.drawCentredString(
                    cx + ox + math.cos(mid) * (rx + 13),
                    cy + oy + math.sin(mid) * (ry + 9) - 2.6,
                    f"{share:.0f}%")

        def key(x: float, y: float, part, room: float) -> None:
            canvas.setFillColor(part.colour)
            canvas.rect(x, y - 3.2, 7, 7, fill=1, stroke=0)
            canvas.setFillColor(brand.BODY)
            label = part.label
            while (label and canvas.stringWidth(label, "Manrope-Regular", 7.6)
                   > room):
                label = label[:-1]
            if label != part.label and len(label) > 1:
                label = label[:-1] + "…"
            canvas.drawString(x + 12, y - 2.4, label)

        canvas.setFont("Manrope-Regular", 7.6)
        if beside:
            step = 13.0
            first = cy + (len(parts) - 1) * step / 2
            for i, part in enumerate(parts):
                key(disc_w + 6, first - i * step, part, legend_w - 22)
        else:
            for i, part in enumerate(parts[:6]):
                key(2, legend_h - 8 - i * 11.5, part, self.width - 18)


class Trend(Flowable):
    """One measure over time, as a line with the ground shaded under it.

    A date is an order, not a category, so it gets a line: the reader's
    question about a series in time is where it turned, and a row of columns
    hides a turn inside the gaps between them.
    """

    def __init__(self, points: list[Bar], *, width: float, height: float,
                 money: bool = False, colour=None):
        super().__init__()
        self.points = points
        self.width = width
        self.height = height
        self.money = money
        self.colour = colour or SERIES[0]

    def wrap(self, *_args):
        return self.width, self.height

    def draw(self):                                           # noqa: C901
        canvas = self.canv
        brand.use_fonts()
        points = self.points
        if len(points) < 2:
            return

        values = [p.value for p in points]
        places = decimals(values, self.money)
        top, ticks = nice_ticks(max(values + [0]))
        bottom = 0.0
        if min(values) < 0:
            floor_v, _ = nice_ticks(abs(min(values)), 2)
            bottom = -floor_v
            ticks = [bottom] + ticks

        pad_l, pad_r, pad_b, pad_t = 34, 10, 22, 14
        plot_w = self.width - pad_l - pad_r
        plot_h = self.height - pad_b - pad_t
        if plot_w <= 20 or plot_h <= 20:
            return
        span = (top - bottom) or 1.0

        def x_of(i: int) -> float:
            if len(points) == 1:
                return pad_l + plot_w / 2
            return pad_l + plot_w * i / (len(points) - 1)

        def y_of(v: float) -> float:
            return pad_b + (v - bottom) / span * plot_h

        canvas.setLineWidth(0.6)
        canvas.setFont("Manrope-Regular", 7.2)
        for tick in ticks:
            y = y_of(tick)
            canvas.setStrokeColor(GRID)
            canvas.line(pad_l, y, pad_l + plot_w, y)
            canvas.setFillColor(brand.FAINT)
            canvas.drawRightString(pad_l - 6, y - 2.4,
                                   short(tick, self.money, places=places))

        # The area under the line, faintly, so the chart has a mass to it
        # rather than being one hairline across a lot of white.
        canvas.setFillColor(_mix(self.colour, colors.white, 0.86))
        path = canvas.beginPath()
        path.moveTo(x_of(0), y_of(bottom))
        for i, point in enumerate(points):
            path.lineTo(x_of(i), y_of(point.value))
        path.lineTo(x_of(len(points) - 1), y_of(bottom))
        path.close()
        canvas.drawPath(path, fill=1, stroke=0)

        canvas.setStrokeColor(self.colour)
        canvas.setLineWidth(1.6)
        canvas.setLineJoin(1)
        path = canvas.beginPath()
        path.moveTo(x_of(0), y_of(points[0].value))
        for i, point in enumerate(points[1:], start=1):
            path.lineTo(x_of(i), y_of(point.value))
        canvas.drawPath(path, fill=0, stroke=1)

        # A mark on every reading where they are few enough to be read as
        # readings, and none where the line is the only honest shape.
        if len(points) <= 32:
            for i, point in enumerate(points):
                canvas.setFillColor(colors.white)
                canvas.circle(x_of(i), y_of(point.value), 2.4,
                              fill=1, stroke=0)
                canvas.setFillColor(self.colour)
                canvas.circle(x_of(i), y_of(point.value), 1.5,
                              fill=1, stroke=0)

        # First, last, and the highest in between: three labels on a time axis
        # that somebody can place the rest against, rather than forty
        # overlapping ones.
        canvas.setFont("Manrope-Regular", 7.2)
        canvas.setFillColor(brand.SOFT)
        peak = max(range(len(points)), key=lambda i: points[i].value)
        for i in sorted({0, len(points) - 1, peak}):
            label = points[i].label
            anchor = (canvas.drawString if i == 0 else
                      canvas.drawRightString if i == len(points) - 1 else
                      canvas.drawCentredString)
            x = x_of(i)
            if i == 0:
                x = pad_l
            elif i == len(points) - 1:
                x = pad_l + plot_w
            anchor(x, pad_b - 11, label)

        canvas.setStrokeColor(AXIS)
        canvas.setLineWidth(0.8)
        canvas.line(pad_l, y_of(bottom), pad_l + plot_w, y_of(bottom))


# ------------------------------------------------------- what to draw, if any


NUMERIC_KINDS = {"money", "number", "int", "float", "quantity", "currency",
                 "percent"}


@dataclass
class Picked:
    """What this report can honestly be drawn as, and in what words."""
    form: str = "none"                  # columns | trend | none
    label_key: str = ""
    measure_key: str = ""
    measure_header: str = ""
    money: bool = False
    bars: list[Bar] = field(default_factory=list)
    parts: list[Slice] = field(default_factory=list)
    label_header: str = ""
    caption: str = ""
    why_not: str = ""


def _is_measure(column) -> bool:
    return (column.kind in NUMERIC_KINDS or column.total
            or (column.align == "right" and column.kind != "date"))


def _is_date(column) -> bool:
    key = (column.key or "").lower()
    return column.kind == "date" or any(
        word in key for word in ("date", "day", "month", "period", "when"))


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.replace(",", "").replace("%", "").strip()
        for cut in ("$", "USD", "ZWG", "ZWL"):
            text = text.replace(cut, "")
        text = text.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _text(value) -> str:
    """A category label, and a date written the way a person writes one."""
    if value is None:
        return ""
    if isinstance(value, (_dt.date, _dt.datetime)):
        return value.strftime("%d %b")
    text = str(value).strip()
    # MOST DATES HERE ARRIVE AS STRINGS. The database hands back an ISO date
    # and the report passes it through, so a chart about time was labelled in
    # the format a machine stores it in rather than the one it is read in.
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        for cut, shape in ((19, "%Y-%m-%dT%H:%M:%S"),
                           (19, "%Y-%m-%d %H:%M:%S"),
                           (10, "%Y-%m-%d")):
            try:
                return _dt.datetime.strptime(text[:cut], shape).strftime(
                    "%d %b")
            except ValueError:
                continue
    return text


def _wrapped(canvas, label: str, room: float, *, lines: int = 2,
             size: float = 7.2) -> list[str]:
    """A category label broken onto at most two lines, then cut.

    Broken at a space, never mid-word, because "Dispensa / ry revenue" is
    harder to read than either the cut or the whole. What will not fit in two
    lines is cut on the second with an ellipsis, so it still cannot reach its
    neighbour.
    """
    font = "Manrope-Regular"

    def fits(text: str) -> bool:
        return canvas.stringWidth(text, font, size) <= room

    if fits(label):
        return [label]
    out: list[str] = []
    rest = label.split()
    while rest and len(out) < lines:
        line = ""
        while rest and fits(f"{line} {rest[0]}".strip()):
            line = f"{line} {rest.pop(0)}".strip()
        if not line:                       # one word wider than the column
            line = rest.pop(0)
        out.append(line)
    if rest or not fits(out[-1]):
        last = out[-1]
        while last and not fits(last + "…"):
            last = last[:-1]
        out[-1] = (last + "…") if last else "…"
    return out


def _on(value) -> _dt.date | None:
    """The date a value is, or nothing if it is not a date at all."""
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    text = str(value or "").strip()
    if len(text) >= 10 and text[4:5] == "-" and text[7:8] == "-":
        try:
            return _dt.date(int(text[:4]), int(text[5:7]), int(text[8:10]))
        except ValueError:
            return None
    return None


def pick(report, rows: list[dict], *, noun: str = "report") -> Picked:
    """Which chart this report's own description allows.

    DERIVED FROM THE DEFINITION, NOT CHOSEN PER REPORT.

    Every report here declares its columns with a kind, an alignment and
    whether the column totals, and `frontend/src/components/ReportChart.tsx`
    has read exactly that to draw the screen's chart since there were
    eighty-eight of them. The same three rules decide this one, in the same
    order, so the document and the screen cannot disagree about what a report
    is about: the measure is a column worth summing, the label is the first
    date column or else the first text column, and the form is a line for
    time and columns for categories.

    A report with nothing to measure gets `form="none"` and a sentence saying
    so. That sentence is printed. A page with a gap where a chart was meant to
    be is a page somebody re-runs.
    """
    if not rows:
        return Picked(why_not="")

    measures = [c for c in report.columns if _is_measure(c)]
    if not measures:
        return Picked(
            why_not=f"This {noun} is a list rather than a measurement, "
                    "so there is no figure on it to chart. The table is "
                    "the whole of it.")

    # WHICH COLUMN THE REPORT IS ABOUT, IN THIS ORDER: money it totals, then
    # anything it totals, then the first figure it has. The order is not a
    # preference - a chart that measures one column while the table emphasises
    # another puts two true figures a centimetre apart and lets the reader
    # believe they disagree.
    measure = next(
        (c for c in measures if c.total and c.kind in ("money", "currency")),
        next((c for c in measures if c.total), measures[0]))

    dates = [c for c in report.columns if _is_date(c)]
    labels = [c for c in report.columns
              if c.kind in ("text", "") and not _is_measure(c)]
    if dates:
        label = dates[0]
        form = "trend"
    elif labels:
        label = labels[0]
        form = "columns"
    else:
        return Picked(
            why_not=f"{measure.header} is the figure on this {noun} and "
                    "nothing on it names what each figure belongs to, so "
                    "there is nothing to chart it against.")

    money = measure.kind in ("money", "currency")

    if form == "trend":
        # A DATE IS KEPT AS A DATE UNTIL IT IS DRAWN, AND TWO THINGS DEPENDED
        # ON IT THAT WERE BOTH WRONG.
        #
        # The points were gathered under their printed label and left in the
        # order the rows arrived in, under a caption that read "oldest first".
        # On a batch list sorted by product that is a false statement on a
        # document: the line wandered back and forth across four years while
        # the caption said it ran forwards. And the printed label was "13 Mar"
        # with no year, so a batch expiring in March 2027 and one expiring in
        # March 2028 were added together into one point that is neither.
        timed: dict[_dt.date, float] = {}
        undated = 0
        for row in rows:
            value = _number(row.get(measure.key))
            if value is None:
                continue
            when = _on(row.get(label.key))
            if when is None:
                undated += 1
                continue
            timed[when] = timed.get(when, 0.0) + value
        # THREE POINTS, NOT TWO. A line between two points is a ruler: it has
        # no shape to read, it implies every value in between that nothing
        # measured, and it fills a panel saying less than the two figures
        # would have said as columns. Two dated groups are drawn as a
        # comparison, which is what they are.
        if len(timed) >= 3:
            days = sorted(timed)
            # The year is printed only where it is needed. On a month of
            # trading it is six characters of noise on every label; across a
            # batch list that runs to 2029 it is the whole point.
            shape = ("%d %b %Y" if days[-1].year != days[0].year else "%d %b")
            points = [Bar(label=d.strftime(shape), value=timed[d])
                      for d in days]
            caption = (f"{measure.header} against {label.header.lower()}, "
                       f"{len(points)} of them, earliest first")
            if undated:
                caption += f", and {undated:,} with no date"
            return Picked(
                form="trend", label_key=label.key, measure_key=measure.key,
                measure_header=measure.header, label_header=label.header,
                money=money, bars=points, caption=caption)
        # Too few dates to be a line. Fall through and draw them as columns -
        # against the dates themselves when there are some, because "18 Sep,
        # 04 Nov" is the comparison the reader wants, and against whatever
        # else the report names when there is only one date and the date
        # therefore distinguishes nothing.
        form = "columns"
        if len(timed) < 2:
            label = next((c for c in report.columns
                          if c.kind in ("text", "") and not _is_measure(c)),
                         label)

    gathered: dict[str, float] = {}
    order: list[str] = []
    for row in rows:
        key = _text(row.get(label.key))
        if not key:
            key = "Not recorded"
        value = _number(row.get(measure.key))
        if value is None:
            continue
        if key not in gathered:
            gathered[key] = 0.0
            order.append(key)
        gathered[key] += value

    if not gathered:
        return Picked(
            why_not=f"Nothing on this {noun} carries a "
                    f"{measure.header.lower()} that could be added up, so "
                    "there is nothing to chart.")

    ranked = sorted(order, key=lambda k: gathered[k], reverse=True)

    # A COLUMN CHART IS A CLAIM ABOUT MAGNITUDE, AND SOME FIGURES CANNOT MAKE
    # ONE. Drawn from a product catalogue's stock on hand, this produced a
    # 14,100 bar, nine bars of nought, and a tenth of minus 861 hanging below
    # the axis with the axis itself labelled "-1k" - which is not a reading of
    # anything, next to a table that reads perfectly well. Each of these is
    # refused in words rather than drawn badly, and the sentence is printed
    # where the chart would have been.
    values = [gathered[k] for k in ranked]
    if sum(1 for v in values if v) < 2:
        only = next((k for k in ranked if gathered[k]), "")
        return Picked(
            why_not=(f"Every {measure.header.lower()} on this {noun} belongs "
                     f"to {only}, so a chart of it would be one column. The "
                     "table is the whole of it.")
            if only else
            f"Nothing on this {noun} carries a {measure.header.lower()}, "
            "so there is nothing to chart.")
    if any(v < 0 for v in values):
        return Picked(
            why_not=f"{measure.header} runs both ways on this {noun}, and a "
                    "column chart drawn from figures above and below nought "
                    "is read as sizes rather than as direction. The table "
                    "carries the signs.")
    if sum(1 for v in values if not v) > len(values) / 2:
        return Picked(
            why_not=f"More than half of these carry no {measure.header.lower()}"
                    " at all, so a chart of them would be mostly empty space. "
                    "The table says which.")

    kept = ranked[:MAX_CATEGORIES]
    tail = ranked[MAX_CATEGORIES:]
    bars = [Bar(label=key, value=gathered[key], colour=SERIES[i % len(SERIES)])
            for i, key in enumerate(kept)]
    parts = [Slice(label=key, value=gathered[key],
                   colour=SERIES[i % len(SERIES)])
             for i, key in enumerate(kept) if gathered[key] > 0]
    caption = f"{measure.header} by {label.header.lower()}"
    if tail:
        rest = sum(gathered[k] for k in tail)
        biggest = gathered[kept[0]] if kept else 0.0
        if rest > biggest:
            # A TAIL TALLER THAN THE HEAD IS NOT CONTEXT, IT IS THE SUBJECT.
            #
            # A hundred and fifty products with revenue spread thinly across
            # them put a grey column of 7.5k beside ten coloured ones between
            # 300 and 900, and at that scale the ten the chart exists to
            # compare are flat on the floor and cannot be read against each
            # other at all. The figure still has to be stated - leaving it out
            # would say the ten are the whole - so it goes into the caption,
            # where it is a sentence rather than a wall.
            caption += (f", the {len(kept)} largest. The remaining "
                        f"{len(tail)} come to "
                        f"{short(rest, money, places=decimals([rest], money))}"
                        " between them, more than any one drawn here")
        else:
            bars.append(Bar(label=f"{len(tail)} others", value=rest,
                            colour=REST))
            if rest > 0:
                parts.append(Slice(label=f"{len(tail)} others", value=rest,
                                   colour=REST))
            caption += (f", the {len(kept)} largest with the remaining "
                        f"{len(tail)} together")
    return Picked(form="columns", label_key=label.key,
                  measure_key=measure.key, measure_header=measure.header,
                  label_header=label.header,
                  money=money, bars=bars, parts=parts, caption=caption)


def pie_is_honest(parts: list[Slice]) -> bool:
    """Whether a share chart says anything about these figures.

    A pie is a claim that the parts make a whole. Two things break that and
    both are common on a report: a negative figure, which cannot be a share of
    anything, and a tail of slices too thin to see, where the ink says
    "several small things" and the reader cannot tell which. Nine is the most
    this draws, and nothing under two percent earns a slice of its own.
    """
    if not (2 <= len(parts) <= 9):
        return False
    if any(p.value < 0 for p in parts):
        return False
    total = sum(p.value for p in parts)
    if total <= 0:
        return False
    return all(p.value / total >= 0.02 for p in parts)


__all__ = ["Bar", "Columns3D", "Picked", "Pie3D", "SERIES", "Slice", "Trend",
           "darker", "lighter", "nice_ticks", "pick", "pie_is_honest", "short",
           "mm"]
