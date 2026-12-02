"""How a claim with more medicines than the form holds is split across pages.

THE FAULT

`claim_form.FORM.table.rows` is **5**. Both renderers wrote

    for n in range(form.table.rows):
        row = lines[n] if n < len(lines) else {}

which walks the FORM's rows and not the claim's lines, so the sixth medicine
and everything after it was dropped - silently, on a document that goes to the
funder and is also what the pharmacist hands the patient. There was one
`showPage()` in each renderer, so there was never a second page to put them
on. A six-line script produced a five-line claim and nothing anywhere said so.

WHAT A CONTINUATION PAGE CARRIES

The ask was "in the next pages it wouldn't be filling anything other than just
more medicine", and that is nearly right. A page of medicines carrying no
member number is unidentifiable the moment it is separated from page one - and
these are posted, scanned and filed by hand at sixteen different
administrators. So a continuation page carries the IDENTITY block and nothing
else:

  carried over   who the patient is, the scheme, the membership and suffix,
                 the date of birth, the script number, the pharmacy, the
                 prescriber's number, the date
  NEVER repeated the postal address, the GROSS AMOUNT CLAIMED, and the
                 prescriber's name over the signature

The total is the one that would do real damage. `gross_claimed` repeated on
page two reads as a second claim for the same money, and a clerk keying two
pages would bill the scheme twice. It appears on the last page only, which is
where a total belongs.

The counselling notes are the script's as a whole, so they print once, on the
first page.

WHERE THE PAGE MARKER GOES

A funder holding one sheet of a three-sheet claim has to be able to tell. The
marker goes on the LAST counselling row, because that strip is the one part of
this layout already known to be blank - `claim_form` says so of it: "the blank
strip BELOW the NAME / DATE rule ... everything above it is the form's own
printed advice". Every other position on the overlay would be a guess about
somebody else's stationery, and a guess there prints over a caption.

The cost is one counselling line on a paginated claim, and only then: a single
page claim is laid out exactly as it was before this module existed.
"""
from __future__ import annotations

from math import ceil

#: What a continuation page still says about whose claim this is.
#:
#: Everything that identifies the patient, the membership, the script and the
#: dispensary. Not the address, because a continuation sheet is not posted on
#: its own; not the money; not the signature.
IDENTITY = (
    "patient_name",
    "medical_scheme",
    "member_surname",
    "member_initials",
    "member_number",
    "dependant_suffix",
    "birth_day",
    "birth_month",
    "birth_year",
    "prescription_no",
    "pharmacy_no",
    "pharmacy_name",
    "doctor_no",
    "claim_date",
)

#: Written once, on the last page, because a total on every page is a claim
#: made more than once.
LAST_PAGE_ONLY = ("gross_claimed",)


def how_many(lines: list[dict], per_page: int) -> int:
    """Pages needed. Always at least one, so an empty claim still prints."""
    if per_page <= 0:
        return 1
    return max(1, ceil(len(lines or []) / per_page))


def slice_for(lines: list[dict], page: int, per_page: int) -> list[dict]:
    """The medicines belonging on this page, counting pages from zero."""
    if per_page <= 0:
        return list(lines or [])
    return list((lines or [])[page * per_page:(page + 1) * per_page])


def values_for(values: dict, page: int, pages: int) -> dict:
    """What is written in the form's boxes on this page.

    Page one is untouched, which is what keeps a one-page claim identical to
    the claim this product has always printed.
    """
    whole = dict(values or {})
    last = page == pages - 1
    if page > 0:
        # THE TOTAL SURVIVES THE IDENTITY FILTER ON THE LAST SHEET.
        #
        # The first version filtered to `IDENTITY` alone and then tried to
        # drop the total from every sheet but the last, in that order - so on
        # a two-page claim the filter removed `gross_claimed` from page two
        # and the "keep it on the last page" line had nothing left to keep.
        # The claim printed with no amount on it at all, which a funder
        # rejects outright. Caught by printing one and counting the figure.
        keep = set(IDENTITY) | (set(LAST_PAGE_ONLY) if last else set())
        whole = {k: v for k, v in whole.items() if k in keep}
    if not last:
        for key in LAST_PAGE_ONLY:
            whole.pop(key, None)
    return whole


def line_number(page: int, row: int, per_page: int) -> str:
    """The number printed against a medicine, continuing across pages.

    Row three of page two is line 08 of the claim, not line 03 of the sheet.
    The pre-printed stationery numbers its own five rows, which is why the
    overlay never supplies one - but on blank paper, and on any page past the
    first, the count has to keep going or two medicines share a number.
    """
    return f"{page * per_page + row + 1:02d}"


def marker(page: int, pages: int, left: int) -> str:
    """The sentence that says this sheet is part of something larger.

    Empty on a claim that fits one page: a claim form reading "Page 1 of 1" is
    noise on every claim the dispensary has ever printed.

    `left` is how many medicines are on the pages after this one, so the words
    say what is missing rather than leaving a reader to work it out - and they
    say it in words, never as a dash.
    """
    if pages <= 1:
        return ""
    if left > 0:
        more = (f"{left} more medicine" if left == 1
                else f"{left} more medicines")
        return f"Page {page + 1} of {pages} - {more} on the next sheet."
    return f"Page {page + 1} of {pages} - the last sheet of this claim."


def counselling_for(counselling: list[str], page: int, pages: int,
                    rows: int) -> list[str]:
    """The counselling notes for this page: all of them on the first, none after.

    Trimmed by one row when there is a marker to make room for, so the note
    and the page marker never land on the same line.
    """
    said = list(counselling or [])
    if page > 0:
        return []
    if pages > 1:
        return said[:max(0, rows - 1)]
    return said[:rows]
