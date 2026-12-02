"""The claim form as characters on a grid, for the printer they actually own.

WHY A SECOND RENDERER FOR THE SAME FORM

The pharmacy prints onto a pre-printed, tractor-fed pad — "CERTIFIED COPY OF
DOCTOR'S PRESCRIPTION / MEDICAL AID DRUG CLAIM FORM" — on an Epson LX-350.
That is a nine-pin impact printer. It exists in that dispensary for two
reasons nothing else can replace: the pad is multi-part carbonless, so one
pass produces the copy the funder keeps and the copy the pharmacy files, and
the paper is continuous, so a hundred claims is a hundred forms and not a
hundred hand-feeds.

`claim_form.render` already produces an overlay for that pad, as a PDF. On
this printer a PDF is the wrong instruction, and it is wrong in a way that
cannot be calibrated out:

  - It goes to the printer as a BITMAP. The driver rasterises the page and
    sends it as graphics, at about forty seconds a form against under three
    in text, with a ribbon doing a full-page pass for twenty words.
  - Any scaling destroys it. "Fit to page" at 97%, which is what most print
    dialogues do by default to keep a margin, moves the bottom of the form
    six millimetres up the page while the pre-printed boxes stay exactly
    where they are. The page still looks right. Every figure is in the wrong
    box. `claim_form` says this in its own docstring: an offset shifts, it
    does not scale.
  - It fixes the paper size in the file, so a pad of a slightly different
    length is a new PDF rather than a number somebody changes.

RAW CHARACTERS HAVE NONE OF THOSE FAILURES, because there is nothing in the
path to scale. A position sent to the printer is a physical distance its own
stepper enforces, on every copy of the pad, whatever any driver thinks.

BUT NOT ON A 6-LPI GRID, and that correction cost a box of stationery. This
file used to round every position to the nearest line and character, on the
stated belief that "every one of these pads was designed around" 10 cpi and
6 lpi. THE PAD IS NOT. Measured off a photograph of a blank one on 19
November 2026, its drug table has a row pitch of 6.21mm; a line at 6 lpi is
4.233mm, and 6.21 is not a multiple of it. The five drug rows therefore
landed -1.57, +0.68, -1.29, +0.96 and -1.01mm from their boxes, wandering in
and out of the ruling with the sign changing every row - which no calibration
offset can straighten, because an offset shifts and does not re-pitch.

So the paper is walked down the form in 1/216 inch steps (`ESC J`) and the
head placed across it in 1/60 inch (`ESC $`), both core ESC/P and both on the
LX-350. A value now lands within about a tenth of a millimetre of where
`claim_form.FORM` puts it. `grid` below still rounds, because a page of text
is the readable form of this and what the tests read; what goes down the
cable comes from `placements`, which rounds nothing.

AND IT IS CALIBRATED THE WAY THE PRINTER ITSELF IS

The offsets here are WHOLE CHARACTERS AND WHOLE LINES, not millimetres. That
is not a loss of precision — it is the unit the machine works in. The LX-350's
own Micro Adjust moves the paper in line fractions and the operator sets the
top of form once with it; what is left for us is "everything is one line too
high" or "two characters too far left", which is exactly what somebody reading
a misprinted form can say out loud.

WHAT IT DOES NOT TRY TO DO

It does not draw the form. There is nothing to draw: the pad is pre-printed,
and drawing boxes on top of printed boxes is how you get a form that looks
like a photocopy of itself. The blank-paper version of this form is
`claim_form.render_full`, in PDF, on an ordinary printer, and it stays the
default — see `claimform.paper`.

It does not shrink text to fit. The PDF renderer can, because a PDF has
sub-character positioning; a grid has none. Text longer than its box is cut,
and cut at the box rather than allowed to run into the column beside it,
because a name overrunning into the scheme column is a claim somebody has to
re-key by hand.

EVERY PLACEMENT COMES FROM `claim_form.FORM`. There is no second set of
measurements in this file and there must never be one. The pad is one piece of
paper; two descriptions of it drift the first time anybody moves a field, and
the pharmacy would then have a PDF and a text print that disagree about where
the member's number goes.
"""
from __future__ import annotations

from . import claim_pages
from .claim_form import FORM, Box, Form

#: One character at 10 cpi, in millimetres. The LX-350's pica pitch.
CHAR_MM = 25.4 / 10.0
#: One line at 6 lpi, in millimetres. `ESC 2` selects it; it is also the
#: printer's power-on default.
LINE_MM = 25.4 / 6.0

# --- ESC/P, the whole of what this needs -----------------------------------
#
# WHY THIS LIST GREW, AND WHY IT IS STILL SHORT.
#
# It used to be four commands, on the argument that every extra one is a thing
# that behaves differently on the next impact printer somebody buys. The
# argument is right and the four were not enough, because of one measurement:
#
#     THE PAD'S DRUG TABLE HAS A ROW PITCH OF 6.21mm. A LINE AT 6 LPI IS
#     4.233mm. 6.21 IS NOT A MULTIPLE OF 4.233 AND NEVER WILL BE.
#
# So on a plain 6-lpi grid the five drug lines land -1.57, +0.68, -1.29, +0.96
# and -1.01mm from their boxes: they wander in and out of the ruling down the
# page, and nothing can be calibrated away because the error changes sign
# every row. Across the page it is the same story at 2.54mm a character.
#
# `ESC J` and `ESC $` are the answer and they are not exotic: both are core
# ESC/P, on every Epson impact printer since the 1980s and on the LX-350 in
# front of us. They take the vertical step from 4.233mm to 0.118mm and the
# horizontal from 2.54mm to 0.423mm, which is a twentieth of a character.
ESC = b"\x1b"
RESET = ESC + b"@"           #: initialise - clears whatever the last job left
PICA = ESC + b"P"            #: 10 cpi
SIX_LPI = ESC + b"2"         #: 1/6 inch line spacing, the base grid
#: Letter quality. The head makes a second pass at a half-dot offset, so the
#: characters are solid instead of a dotted outline. Reported from the counter
#: as "MAKE SURE OUR TEXT IS CLEAR AND PERFECT, NO MATTERED GIBERISH", and
#: this is most of that: a draft-quality nine-pin character at 10 cpi is barely
#: readable on carbonless paper, and the copy underneath is worse than the top.
#: It halves the printing speed of a page that carries about twenty words.
LETTER_QUALITY = ESC + b"x\x01"
#: One direction only. Printing right-to-left on alternate passes leaves the
#: two sets of characters a fraction of a millimetre apart, which on a form is
#: a column that does not line up with itself.
UNIDIRECTIONAL = ESC + b"U\x01"
RETURN = b"\x0d"           #: back to the left margin, no feed
FORM_FEED = b"\x0c"


def _form_length(inches: int = 11) -> bytes:
    """`ESC C NUL n` - the form length in INCHES.

    Set explicitly so the form feed at the end lands on the next form's top
    rather than wherever the printer was last told a page ended. A pad loaded
    after a job that set 12 inches tears off in the wrong place otherwise, and
    the operator blames the tractor.
    """
    return ESC + b"C\x00" + bytes([max(1, min(22, int(inches)))])


def _advance(sixths: int) -> bytes:
    """`ESC J n` - feed n/216 inch WITHOUT a carriage return.

    n is one byte, so a long gap is several commands. Forward only, which is
    all this needs: the form is emitted top to bottom.
    """
    out = bytearray()
    left = max(0, int(sixths))
    while left > 0:
        step = min(255, left)
        out += ESC + b"J" + bytes([step])
        left -= step
    return bytes(out)


def _across(sixtieths: int) -> bytes:
    """`ESC $ nL nH` - absolute position from the left margin, in 1/60 inch."""
    v = max(0, min(65535, int(sixtieths)))
    return ESC + b"$" + bytes([v % 256, v // 256])


def _col(x_mm: float) -> int:
    """A millimetre position across the page, as a character column."""
    return max(0, int(round(x_mm / CHAR_MM)))


def _row(y_mm: float) -> int:
    """A millimetre position down the page, as a line.

    `claim_form` measures from the TOP of the form, which is also the
    direction paper feeds, so this one is a straight division — the flip the
    PDF renderer has to do is a PDF problem, not a printer one.
    """
    return max(0, int(round(y_mm / LINE_MM)))


def _place(page: list[list[str]], text: str, box: Box, *,
           row_offset: int, col_offset: int, y_mm: float | None = None) -> None:
    """Put one value on the grid, inside its own box and nowhere else."""
    said = str(text or "").strip()
    if not said:
        return
    width = max(1, int(box.width / CHAR_MM))
    said = said[:width]
    if box.align == "right":
        said = said.rjust(width)[-width:]
    elif box.align in ("centre", "center"):
        said = said.center(width)[:width]

    row = _row(box.y if y_mm is None else y_mm) + row_offset
    col = _col(box.x) + col_offset
    if row < 0 or row >= len(page):
        return
    for i, ch in enumerate(said):
        at = col + i
        if 0 <= at < len(page[row]):
            page[row][at] = ch


def grid(values: dict, lines: list[dict], counselling: list[str], *,
         form: Form = FORM, offset: tuple[int, int] = (0, 0)) -> list[str]:
    """The filled form as plain text rows, before any printer codes.

    `offset` is (columns, lines) — across first, to match the (x, y) order the
    PDF renderer's own offset uses, so a pharmacy that has calibrated one does
    not have to think in a different order for the other.

    Returned as text so it can be read, diffed and tested without a printer in
    the room. `render` below is this plus four escape codes.
    """
    col_offset, row_offset = int(offset[0]), int(offset[1])
    rows = _row(form.height)
    across = _col(form.width) + 8          # a little slack for a right nudge
    page = [[" "] * across for _ in range(rows)]

    for key, box in form.fields.items():
        _place(page, values.get(key, ""), box,
               row_offset=row_offset, col_offset=col_offset)

    # The drug table. One grid row is one printed line where the pad's row
    # pitch is close to 1/6 inch, and two where it is not — `_row` decides
    # that from the measurement rather than this loop assuming it.
    for n in range(form.table.rows):
        line = lines[n] if n < len(lines) else {}
        y = form.table.top + n * form.table.row_height
        for key, col in form.table.columns.items():
            _place(page, line.get(key, ""),
                   Box(x=col.x, y=y, width=col.width, size=col.size,
                       align=col.align),
                   row_offset=row_offset, col_offset=col_offset, y_mm=y)

    body = form.counselling.columns["line"]
    for n in range(form.counselling.rows):
        y = form.counselling.top + n * form.counselling.row_height
        _place(page, counselling[n] if n < len(counselling) else "",
               Box(x=body.x, y=y, width=body.width, size=body.size),
               row_offset=row_offset, col_offset=col_offset, y_mm=y)

    # Trailing spaces are thrown away: an impact printer walks the head across
    # every one of them, and a page of 80-column lines with twenty characters
    # on each takes four times as long to print as it needs to.
    return ["".join(r).rstrip() for r in page]


#: Where a printed character's BASELINE sits below the paper position the
#: printer was left at. A nine-pin character cell is printed downward from the
#: current line, so to land a baseline the paper stops short by this much. It
#: is a property of the font the printer has in ROM, not of the form, and what
#: is left of it after a pad change is what `claimform.escp_lines` is for.
CAP_MM = 2.6


def _cut(text, box: Box) -> tuple[str, float] | None:
    """One value trimmed to its box, and the millimetre it starts at.

    Alignment is done by MOVING THE HEAD, not by padding with spaces. A space
    printed into a neighbouring box is indistinguishable from a space that
    belongs there, and on an impact printer every padded space is also a
    hundredth of a second of head travel for nothing.
    """
    said = str(text or "").strip()
    if not said:
        return None
    room = max(1, int(box.width / CHAR_MM))
    said = said[:room]
    used = len(said) * CHAR_MM
    if box.align == "right":
        return said, box.x + box.width - used
    if box.align in ("centre", "center"):
        return said, box.x + (box.width - used) / 2
    return said, box.x


def placements(values: dict, lines: list[dict], counselling: list[str], *,
               form: Form = FORM,
               offset: tuple[int, int] = (0, 0),
               #: Which sheet of the claim this is, and how many there are.
               #: Defaulted so every existing caller gets the single sheet it
               #: has always got.
               page: int = 0,
               pages: int = 1) -> list[tuple[float, float, str]]:
    """Every value as (millimetres down, millimetres across, text).

    THE WHOLE POINT OF THIS FUNCTION is that neither number is rounded to a
    character or a line. `grid` below still exists and still rounds, because a
    page of text is the readable form of this and what the tests compare; but
    what goes to the printer comes from here, where the drug table's 6.21mm
    row pitch is 6.21mm and not the nearest multiple of 4.233.

    `offset` stays in WHOLE characters and lines, because that is what the
    pharmacy is asked for and what somebody holding a misprinted form can say
    out loud: "two characters left, one line down".
    """
    dx = int(offset[0]) * CHAR_MM
    dy = int(offset[1]) * LINE_MM
    out: list[tuple[float, float, str]] = []

    def add(text, box: Box, y_mm: float) -> None:
        got = _cut(text, box)
        if got:
            said, x = got
            out.append((y_mm + dy, x + dx, said))

    # ONE SHEET OF A CLAIM THAT MAY RUN TO SEVERAL.
    #
    # This walked `range(form.table.rows)` against a pad holding FIVE rows, so
    # a sixth medicine never reached the printer. `page` says which sheet of
    # the claim this is; `render` below feeds the paper and calls again. See
    # `services/claim_pages.py`.
    per = form.table.rows
    here = claim_pages.slice_for(lines, page, per)
    mine = claim_pages.values_for(values, page, pages)
    notes = claim_pages.counselling_for(counselling, page, pages,
                                        form.counselling.rows)

    for key, box in form.fields.items():
        add(mine.get(key, ""), box, box.y)

    for n in range(per):
        row = here[n] if n < len(here) else {}
        y = form.table.top + n * form.table.row_height
        for key, col in form.table.columns.items():
            add(row.get(key, ""), col, y)

    body = form.counselling.columns["line"]
    for n in range(form.counselling.rows):
        y = form.counselling.top + n * form.counselling.row_height
        said = notes[n] if n < len(notes) else ""
        if n == form.counselling.rows - 1:
            left = max(0, len(lines or []) - (page + 1) * per)
            said = claim_pages.marker(page, pages, left) or said
        add(said, body, y)

    out.sort(key=lambda p: (round(p[0], 2), p[1]))
    return out


def collisions(places: list[tuple[float, float, str]]) -> list[str]:
    """Two values that would print on top of each other.

    Nothing here throws on one: a claim that refuses to print at the counter
    is worse than one with a figure to check. It is for the guard, which can
    say so before the stationery is in the printer.
    """
    bad = []
    for i, (y1, x1, t1) in enumerate(places):
        for y2, x2, t2 in places[i + 1:]:
            if y2 - y1 > LINE_MM * 0.8:
                break
            if abs(y2 - y1) > LINE_MM * 0.8:
                continue
            if x1 < x2 + len(t2) * CHAR_MM and x2 < x1 + len(t1) * CHAR_MM:
                bad.append(f"{t1!r} at {x1:.1f},{y1:.1f}mm and {t2!r} at "
                           f"{x2:.1f},{y2:.1f}mm print over each other")
    return bad


def render(values: dict, lines: list[dict], counselling: list[str], *,
           form: Form = FORM, offset: tuple[int, int] = (0, 0)) -> bytes:
    """The claim form as a byte stream to send straight at the printer.

    Sent RAW - no driver, no rendering, no page setup. That is the point: the
    moment a driver is in the path it is entitled to scale the page, and a
    scaled overlay is the failure this renderer exists to remove.

    The paper is walked DOWN THE FORM ONCE, in 1/216 inch steps, and the head
    is placed across it in 1/60 inch steps. Nothing is rounded to a line or a
    character, so a value lands where `claim_form.FORM` says it does to about
    a tenth of a millimetre - against 4.2mm of vertical rounding before, which
    is a quarter of the drug table's row.

    Ends with a form feed, so the next claim starts at the top of the next
    form and the pad stays in register across a run of forty.
    """
    out = bytearray()
    out += RESET + PICA + SIX_LPI + LETTER_QUALITY + UNIDIRECTIONAL
    out += _form_length(int(round(form.height / 25.4)))

    #: 1/216 inch, the unit `ESC J` feeds in.
    step = 25.4 / 216.0

    # A SHEET PER FIVE MEDICINES, AND A FORM FEED BETWEEN THEM.
    #
    # The pad is continuous and the printer's own stepper advances it, so a
    # second sheet costs a form feed and nothing else - which is why the
    # tractor feed was chosen in the first place. `at` is reset per sheet
    # because the paper position is measured from the top of the form, and the
    # form feed has just put a new top of form under the head.
    sheets = claim_pages.how_many(lines, form.table.rows)
    for sheet in range(sheets):
        at = 0.0                     # where the paper is, in millimetres
        places = placements(values, lines, counselling, form=form,
                            offset=offset, page=sheet, pages=sheets)

    # ONE PASS PER DISTINCT POSITION, and not one per 6 lpi line.
    #
    # Grouping anything within half a line into one pass looked harmless and
    # was not: the patient's name sits at 13.8mm and the scheme beside it at
    # 14.6, so the scheme was printed 0.8mm high to share the name's pass.
    # They are in different columns and the paper costs nothing to feed, so
    # they get a pass each. A form has about thirty of them.
        from itertools import groupby

        for y, items in groupby(places, key=lambda p: round(p[0], 2)):
            want = max(0.0, y - CAP_MM)
            # Forward only, and the paper's position is tracked in the
            # printer's OWN units: rounding each gap on its own would drift a
            # tenth of a millimetre a line down a form with thirty of them.
            ticks = int(round((want - at) / step))
            if ticks > 0:
                out += _advance(ticks)
                at += ticks * step
            out += RETURN
            for _, x_mm, said in items:
                out += _across(int(round(x_mm / 25.4 * 60.0)))
                # CP437 is what every one of these printers has in ROM, and
                # anything it cannot express is replaced rather than allowed
                # to abort the print: a claim that does not come out because
                # a patient's name has an accent in it is worse than one
                # that spells it without.
                out += said.encode("cp437", "replace")
        out += FORM_FEED
    return bytes(out)


def calibration(form: Form = FORM, *, offset: tuple[int, int] = (0, 0)) -> bytes:
    """A sheet to line the pad up with, printed on the pad itself.

    Every box gets its own name in it, cut to the box, so the operator reads
    the form and says "MEMBER_NO is one line high and two characters left" —
    which is an instruction, unlike "it looks out".
    """
    marks = {key: key.upper() for key in form.fields}
    table = [{key: key[:4].upper() for key in form.table.columns}
             for _ in range(form.table.rows)]
    return render(marks, table,
                  [f"counselling line {n + 1}"
                   for n in range(form.counselling.rows)],
                  form=form, offset=offset)
