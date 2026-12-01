"""What a downloaded file is called, in one place.

A NAME IS THE ONLY LABEL A FILE HAS IN A FOLDER OF FORTY.

Asked for directly: *"all exported files should have title cases for each
word and dashes, together with the date and pharmacy branch name"*. Three
things, and the product did none of them the same way twice. Measured across
the routers, a download could be called any of:

    Payment mix - 01 Nov 2026 to 30 Nov 2026 - Care Xpress Chinamano.xlsx
    unpaid-scripts-20261201.xlsx
    cash-up-run-412.pdf
    claims-reconciliation-20261201.xlsx

Three casings, two separators, and only the first naming the branch at all.
Open a folder holding one of each and they do not read as having come from
the same program.

So every download now reads:

    Payment-Mix-01-Nov-2026-to-30-Nov-2026-Care-Xpress-Chinamano.xlsx
    Unpaid-Scripts-Care-Xpress-Chinamano-01-Dec-2026.xlsx

THE SPACES WENT, AND THEY WENT DELIBERATELY. `report_doc.filename` used to
say: *"Spaces stay: a name somebody has to read is not improved by hyphens
between every word, and every system this runs on has handled them for
twenty years."* That reasoning is sound on its own and it was overruled on
purpose - a name with spaces is quoted by a shell, broken across a line by a
mail client, and percent-escaped in a URL, and a pharmacy mailing these to a
funder sees all three. One rule everywhere beats a better rule in one place.

WHAT IS NOT RENAMED, AND MUST NOT BE. `claim-copy-CLM….pdf` in
`claim_switch` is not a download - it is the file UPLOADED to NH263 as a
claim's supporting document, and its name is part of what they receive and
what we quote back when a document has to be re-offered. Renaming it is a
change to a live funder integration dressed as a cosmetic sweep. The same
goes for anything else whose name leaves this building for a machine rather
than a person.
"""
from __future__ import annotations

import datetime as _dt
import re

#: Kept lowercase inside a name, capitalised when first or last. The usual
#: set: articles, co-ordinating conjunctions and short prepositions.
SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in",
         "into", "nor", "of", "on", "or", "over", "per", "the", "to", "via",
         "vs", "with", "within"}

#: Spellings that are already right. Re-casing "AHFoZ" to "Ahfoz" or "VAT" to
#: "Vat" makes a name look like a mistake, and these are the ones that turn
#: up in a report title.
KEEP = {"RX5000", "NH263", "AHFoZ", "VAT", "POS", "SMS", "USD", "ZWG", "GP",
        "HR", "ID", "PIN", "QR", "OTP", "PAYE", "NSSA", "ZIMRA", "CSV", "PDF"}

#: Anything a file system, a shell or a mail client would argue about. The
#: per cent sign is in here because a browser decodes this name as a URI
#: component and a stray "%" is not an escape sequence.
_BAD = re.compile(r'[\\/:*?"<>|%;\r\n\t]+')

#: A year already in the parts, which means the name says when by itself.
#: Bounded on both sides so a run number or a quantity is not read as one -
#: testing the whole stem instead read the 5000 in "RX5000 Pharmacy Central"
#: as a year and left that pharmacy's files with no date at all.
_YEAR = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")


def word(w: str) -> str:
    """One word, cased."""
    if w in KEEP or w.upper() in KEEP:
        return w if w in KEEP else w.upper()
    # A word already carrying inner capitals is somebody's spelling of it.
    if w[1:] != w[1:].lower():
        return w
    return w[:1].upper() + w[1:]


def titled(text: str) -> str:
    """Title Case, with the small words left down in the middle."""
    words = [w for w in re.split(r"[\s_]+", text.strip()) if w]
    if not words:
        return ""
    out = []
    for i, w in enumerate(words):
        low = w.lower()
        if low in SMALL and 0 < i < len(words) - 1:
            out.append(low)
        else:
            # Each half of a hyphenated word takes a capital.
            out.append("-".join(word(p) for p in w.split("-") if p))
    return "-".join(out)


def export_filename(
    *parts: str,
    extension: str,
    branch: str = "",
    when: _dt.date | _dt.datetime | None = None,
    limit: int = 150,
) -> str:
    """Title-Cased-Words-Joined-By-Dashes, with the branch and the date.

    `parts` are what the file is and what it covers, most important first.
    Empty parts are dropped, so a caller can pass an optional period without
    testing it.

    `when` is the date the file is ABOUT where a caller knows it, and the day
    it was made otherwise. It is appended only when the parts do not already
    carry a date: a report named for the period it covers does not want the
    day somebody pressed the button stuck on the end as well, which is the
    fault `report_doc.filename` was written to fix.
    """
    bits = [titled(_BAD.sub(" ", str(p))) for p in parts if p and str(p).strip()]
    said = "-".join(b for b in bits if b)
    if branch:
        bits.append(titled(_BAD.sub(" ", str(branch))))

    stem = "-".join(b for b in bits if b)

    # A date already in the name is not improved by a second one - but only
    # the PARTS can carry one. Testing the whole stem read the 5000 in
    # "RX5000 Pharmacy Central" as a year and left that branch's files with
    # no date at all, which is the one thing this is here to guarantee. And
    # it is a year that counts, not any four digits: "Cash Up Run 4120" is a
    # run number.
    if not _YEAR.search(said):
        day = when or _dt.date.today()
        if isinstance(day, _dt.datetime):
            day = day.date()
        stem = f"{stem}-{day:%d-%b-%Y}" if stem else f"{day:%d-%b-%Y}"

    # Collapse any run of dashes the cleaning left behind, and never start or
    # end on one.
    stem = re.sub(r"-{2,}", "-", stem).strip("-. ")[:limit].strip("-. ")
    return f"{stem or 'Export'}.{extension}"


def where(db) -> str:
    """The branch to put in a filename, or nothing.

    A NAME MUST NEVER BE THE THING THAT FAILS. A download is the end of a
    piece of work somebody has already waited for, and refusing to hand it
    over because the branch lookup raised is the worst possible trade. So
    this swallows everything and gives back an empty string, which
    `export_filename` simply leaves out.
    """
    try:
        from . import branches
        return (branches.default_branch(db).name or "").strip()
    except Exception:
        return ""


def disposition(filename: str, *, inline: bool = False) -> dict:
    """The header, so no caller has to remember the quoting again."""
    how = "inline" if inline else "attachment"
    return {"Content-Disposition": f'{how}; filename="{filename}"'}
