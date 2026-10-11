"""Writing a document the way one wholesaler wants it.

ONE RENDERER, NOT ONE PER WHOLESALER

The system this competes with has a menu item per wholesaler and a function
behind each. That is why it took twenty years to accumulate seven of them and
why the eighth is a release.

What actually differs between those files is small and entirely describable:
which facts appear, in what order, separated by what, padded how, with or
without a heading. `StockFileFormat` describes it and this writes it. Adding a
wholesaler is a row.

WHAT THIS DELIBERATELY CANNOT DO

Conditions. The moment a format needs "if the line is a controlled drug
then", a description becomes a programming language with no debugger, which is
a worse way to write code than code. A wholesaler needing logic gets a
renderer with their name on it — and the fact that none does yet is the point
rather than an accident.

Arithmetic, for the same reason. A column that is a quantity times a cost is a
fact the document already settles; if a format wants one the document does not
have, the answer is a new fact in `order_document.FACTS`, where every format
can use it and every renderer agrees about it.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime

from ..models import StockFileField, StockFileFormat
from . import order_document
from .order_document import Document, Line


def _cased(text: str, how: str) -> str:
    if how == "upper":
        return text.upper()
    if how == "lower":
        return text.lower()
    return text


def _padded(text: str, field: StockFileField) -> str:
    """A fixed width column, cut as well as padded.

    Cut, because a parser reading columns by position is thrown by one long
    description for the rest of the line — every field after it shifts, and
    the error it reports names the wrong column.
    """
    width = int(field.width or 0)
    if width <= 0:
        return text
    if len(text) > width:
        return text[:width]
    return (text.rjust(width) if (field.align or "left") == "right"
            else text.ljust(width))


def one(document: Document, line: Line | None, field: StockFileField) -> str:
    """One cell, as this format wants it."""
    if field.literal:
        return _padded(field.literal, field)

    value = order_document.fact(document, line, field.source)

    if value is None or value == "":
        # A blank, or whatever this wholesaler's parser prefers instead. Not
        # the word "None", which is what a naive f-string would write and what
        # the other end would store as a catalogue number.
        return _padded(field.when_missing or "", field)

    if isinstance(value, (datetime, date)):
        text = value.strftime(field.date_format or "%Y-%m-%d")
    elif isinstance(value, bool):
        text = "1" if value else "0"
    elif isinstance(value, (int, float)):
        decimals = field.decimals
        text = (f"{float(value):.{int(decimals)}f}" if decimals is not None
                else str(value))
    else:
        text = str(value)

    return _padded(_cased(text, field.letter_case or "none"), field)


def _row(cells: list[str], spec: StockFileFormat) -> str:
    """Cells joined the way this format joins them.

    Quoted through the csv module where a quote character AND a delimiter are
    set, because getting embedded quotes and delimiters right by hand is how a
    file comes out valid for every line until the one medicine with a comma in
    its name. Joined plainly otherwise, which is what a fixed width or tab
    separated file wants and what quoting would corrupt.

    NOTHING BETWEEN FIELDS IS AN ANSWER, NOT AN ABSENCE.

    `spec.delimiter or ","` reads an empty delimiter as "not set" and falls
    back to a comma, which is precisely wrong for the one kind of file that
    says nothing goes between its fields: every fixed width row came out two
    characters long for each column boundary, and a parser reading by position
    found the wrong thing in every field after the first. An empty string is
    this format saying so.
    """
    delimiter = "," if spec.delimiter is None else spec.delimiter
    if not spec.quote or not delimiter:
        return delimiter.join(cells)
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter[0],
               quotechar=spec.quote[0], quoting=csv.QUOTE_MINIMAL,
               lineterminator="").writerow(cells)
    return out.getvalue()


def render(document: Document, spec: StockFileFormat) -> str:
    """The whole file, as text.

    Text rather than bytes, because the caller knows whether it is writing a
    response, an attachment or a file on disk, and `encoding` on the format is
    applied at the moment it becomes bytes. A string that has already been
    encoded once is a string nobody can look at.
    """
    fields = sorted(spec.fields or [], key=lambda f: (f.position or 0, f.id or 0))
    ending = spec.line_ending or "\r\n"
    rows: list[str] = []

    if spec.preamble:
        rows.extend(spec.preamble.splitlines())

    if spec.has_header:
        rows.append(_row([
            field.heading or _default_heading(field.source) for field in fields
        ], spec))

    for line in document.lines:
        rows.append(_row([one(document, line, field) for field in fields], spec))

    if spec.postamble:
        rows.extend(spec.postamble.splitlines())

    # A trailing line ending, because a parser that reads line by line drops
    # the last record without one often enough that it is worth a byte.
    return ending.join(rows) + ending


def _default_heading(source: str) -> str:
    """What a column is called when nobody has said.

    The first clause of the fact's own description, which is written for a
    person choosing a column and reads correctly as a heading.
    """
    said = order_document.FACTS.get(source, source)
    return said.split(",")[0].strip()


def filename_for(document: Document, spec: StockFileFormat) -> str:
    """What to call the file, with the stand-ins filled in."""
    pattern = spec.filename or "{kind}-{number}.csv"
    return (pattern
            .replace("{kind}", spec.kind or "order")
            .replace("{number}", document.number or "order")
            .replace("{supplier}", (document.supplier or "").replace(" ", ""))
            .replace("{date}", document.raised_on.strftime("%Y%m%d")))


def as_bytes(text: str, spec: StockFileFormat) -> bytes:
    """Encoded the way this wholesaler's system reads it.

    `errors="replace"` rather than failing: a medicine with an accent in its
    name must not stop an order going out, and a question mark in a
    description is visible to the person reading it while a refused order is
    a van that does not come.
    """
    return text.encode(spec.encoding or "utf-8", errors="replace")


#: The format every pharmacy has without anybody describing one.
#:
#: A spreadsheet is not a wholesaler's format and is not meant to be. It is
#: the floor: an order desk anywhere can open it, and it needs nobody's
#: permission, documentation or sample file. A pharmacy whose supplier has no
#: ordering system at all is better served by this than by the plain text
#: email, because a column of codes can be pasted and a paragraph cannot.
SPREADSHEET = [
    ("line.number", "Line", 0, None),
    ("line.their_code", "Supplier code", 0, None),
    ("line.code", "Our code", 0, None),
    ("line.barcode", "Barcode", 0, None),
    ("line.name", "Medicine", 0, None),
    ("line.pack_size", "Pack", 0, None),
    ("line.quantity", "Quantity", 0, None),
    ("line.their_quantity", "In their packs", 0, None),
    ("line.unit_cost", "Cost each", 0, 2),
    ("line.line_total", "Line total", 0, 2),
]


def spreadsheet_format() -> StockFileFormat:
    """The floor format, built rather than stored.

    Not a row in the table, deliberately. It belongs to no supplier, nobody
    should be able to edit it into something unreadable, and a pharmacy that
    has never opened the formats screen still has it.
    """
    spec = StockFileFormat(
        name="Spreadsheet", kind="order", direction="out",
        delimiter=",", quote='"', line_ending="\r\n", encoding="utf-8",
        has_header=True, filename="{kind}-{number}.csv",
        source="built in")
    spec.fields = [
        StockFileField(position=n, source=source, heading=heading,
                       width=width, decimals=decimals)
        for n, (source, heading, width, decimals) in enumerate(SPREADSHEET)
    ]
    return spec
