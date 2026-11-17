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

A CHARACTER GRID HAS NONE OF THOSE FAILURES, because there is nothing in it
to scale. At 10 characters per inch and 6 lines per inch — the LX-350's
default pica, and what every one of these pads was designed around — a
character is 2.54mm wide and a line is 4.233mm high, and those are physical
distances the printer enforces with its own stepper. Row 24, column 31 is the
same place on the paper every time, on every copy of the pad, whatever any
driver thinks.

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

from .claim_form import FORM, Box, Form

#: One character at 10 cpi, in millimetres. The LX-350's pica pitch.
CHAR_MM = 25.4 / 10.0
#: One line at 6 lpi, in millimetres. `ESC 2` selects it; it is also the
#: printer's power-on default.
LINE_MM = 25.4 / 6.0

# --- ESC/P, the whole of what this needs -----------------------------------
#
# Deliberately four commands. Every additional one is a thing that behaves
# differently on the next impact printer somebody buys, and this form needs
# none of them: it is upright text at the default pitch on continuous paper.
ESC = b"\x1b"
RESET = ESC + b"@"           #: initialise — clears whatever the last job left
PICA = ESC + b"P"            #: 10 cpi
SIX_LPI = ESC + b"2"         #: 1/6 inch line spacing
FORM_FEED = b"\x0c"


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


def render(values: dict, lines: list[dict], counselling: list[str], *,
           form: Form = FORM, offset: tuple[int, int] = (0, 0)) -> bytes:
    """The claim form as a byte stream to send straight at the printer.

    Sent RAW — no driver, no rendering, no page setup. That is the point: the
    moment a driver is in the path it is entitled to scale the page, and a
    scaled overlay is the failure this renderer exists to remove.

    Ends with a form feed, so the next claim starts at the top of the next
    form and the pad stays in register across a run of forty.
    """
    out = bytearray()
    out += RESET + PICA + SIX_LPI
    # CP437 is what every one of these printers has in ROM, and anything it
    # cannot express is replaced rather than allowed to abort the print: a
    # claim that does not come out because a patient's name has an accent in
    # it is worse than one that spells it without.
    for row in grid(values, lines, counselling, form=form, offset=offset):
        out += row.encode("cp437", "replace") + b"\r\n"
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
