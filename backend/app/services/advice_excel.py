"""Read a reconciliation schedule out of the spreadsheet a scheme sends.

WHY THIS IS A SEPARATE PROBLEM FROM THE PDF

A PDF advice has one layout per funder and changes about never. A spreadsheet
has whatever layout the person who built it chose, and it changes when they
get a new laptop. Two real files from one scheme already differ: one opens on
a title block with the table four rows down, the other starts on the header;
one splits its currencies across sheets, the other names the currency in a
column.

So this does not know a layout. It finds the header row, maps the columns it
recognises, and SAYS WHAT IT MAPPED — because the failure that matters here is
not a crash, it is a column read as the wrong thing. "Paid" read as "Claimed"
imports a file that looks perfectly sensible and is wrong in every row, and
nobody finds out until a funder disputes a figure.

WHAT IT REFUSES

A sheet it cannot find a script reference and a paid amount in. Those two are
the whole point: without the first the payment cannot be attached to anything,
and without the second there is no payment. Everything else is optional and
improves the matching when it is there.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

#: What a column may be called, in the order a guess should be preferred.
#: Lower-cased and stripped of punctuation before comparing, so "Script #",
#: "script no." and "SCRIPT" are one thing.
COLUMNS: dict[str, tuple[str, ...]] = {
    "claim_reference": ("script", "script no", "script number", "scriptno",
                        "invoice", "invoice number", "invoice no",
                        # NOT bare "claim" or "claims": a summary sheet heads
                        # its COUNT of claims that way, and read as a
                        # reference it turns "717 claims" into script 717.
                        "claim no", "claim number", "claim ref", "reference", "rx",
                        "rx number", "prescription"),
    "service_date": ("rx date", "date", "service date", "treatment date",
                     "date dispensed", "dispensed"),
    "scheme": ("medical aid", "scheme", "funder", "society", "payer"),
    "currency": ("currency", "ccy"),
    "surname": ("surname", "last name", "patient surname", "member surname"),
    "initials": ("initials", "initial"),
    "member_name": ("member", "member name", "patient", "patient name", "name"),
    "policy_number": ("member no", "member number", "membership no",
                      "membership number", "policy", "policy no",
                      "policy number", "medical aid no", "suffix"),
    "amount_claimed": ("claimed", "amount claimed", "claim amount", "gross",
                       "charged", "submitted"),
    "amount_paid": ("paid", "amount paid", "pay to you", "payment", "settled",
                    "net paid", "amount settled"),
    "outstanding": ("outstanding", "balance", "unpaid", "shortfall"),
    "reason": ("reason", "status", "remark", "remarks", "comment", "note",
               "message", "reason description"),
}

#: A header row has to look like one. Fewer recognised columns than this and
#: it is a title, a total, or a stray note.
LOOKS_LIKE_A_HEADER = 3


def _tidy(value) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _match_column(label) -> str | None:
    """Which field a column heading means, or nothing."""
    tidy = _tidy(label)
    if not tidy:
        return None
    for field_name, names in COLUMNS.items():
        if tidy in names:
            return field_name
    # A heading that CONTAINS a name it is not equal to: "total claimed",
    # "amount paid to you". Longest name first so "amount claimed" is not
    # matched by "claim".
    for field_name, names in COLUMNS.items():
        for name in sorted(names, key=len, reverse=True):
            if len(name) >= 5 and name in tidy:
                return field_name
    return None


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for shape in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d %b %Y"):
        try:
            return datetime.strptime(text, shape).date()
        except ValueError:
            continue
    return None


def _as_money(value) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^\d.\-]", "", str(value or ""))
    if not text or text in ("-", ".", "-."):
        return None
    try:
        return float(text)
    except ValueError:
        return None


@dataclass
class Sheet:
    """One sheet's worth of schedule, and how it was read."""
    name: str
    header_row: int
    mapping: dict[str, str] = field(default_factory=dict)
    currency: str = ""
    lines: list[dict] = field(default_factory=list)
    skipped: int = 0
    why_skipped: str = ""

    @property
    def readable(self) -> bool:
        return bool(self.lines)

    def as_dict(self) -> dict:
        return {"sheet": self.name, "header_row": self.header_row + 1,
                "mapping": self.mapping, "currency": self.currency,
                "lines": len(self.lines), "skipped": self.skipped,
                "why_skipped": self.why_skipped,
                "total_paid": round(sum(l["amount_paid"] for l in self.lines), 2),
                "total_claimed": round(
                    sum(l["amount_claimed"] for l in self.lines), 2),
                "sample": self.lines[:3]}


@dataclass
class Schedule:
    """A whole workbook, sheet by sheet."""
    sheets: list[Sheet] = field(default_factory=list)

    @property
    def lines(self) -> list[dict]:
        return [l for s in self.sheets for l in s.lines]

    def as_dict(self) -> dict:
        return {"sheets": [s.as_dict() for s in self.sheets],
                "lines": len(self.lines),
                "total_paid": round(
                    sum(l["amount_paid"] for l in self.lines), 2)}


def _find_header(rows: list[tuple]) -> tuple[int, dict[int, str]]:
    """The row that labels the columns, and what each column means.

    Searched rather than assumed: one of these files opens with a title block
    and puts its table four rows down, and the other starts on the header.
    """
    best_row, best_map = -1, {}
    for i, row in enumerate(rows[:25]):
        found = {}
        for c, cell in enumerate(row):
            field_name = _match_column(cell)
            if field_name and field_name not in found.values():
                found[c] = field_name
        if len(found) > len(best_map):
            best_row, best_map = i, found
    if len(best_map) < LOOKS_LIKE_A_HEADER:
        return -1, {}
    return best_row, best_map


def read(data: bytes) -> Schedule:
    """Read every sheet of a schedule workbook."""
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    schedule = Schedule()
    try:
        for ws in book.worksheets:
            rows = list(ws.iter_rows(values_only=True))
            header_row, mapping = _find_header(rows)
            sheet = Sheet(name=ws.title, header_row=header_row)
            if header_row < 0:
                sheet.why_skipped = ("no row in this sheet labels its columns, "
                                     "so there is nothing to read")
                schedule.sheets.append(sheet)
                continue
            sheet.mapping = {str(c): f for c, f in sorted(mapping.items())}
            fields = set(mapping.values())
            # A PAYMENT LINE IDENTIFIES A PATIENT OR A DAY. A SUMMARY DOES NOT.
            #
            # The first run of this read the Summary sheet as data: it has a
            # scheme, a count, a claimed and a paid, which is enough columns to
            # look like a schedule, and it imported four rows totalling eighty
            # thousand with the claim COUNT as the script number. Nothing about
            # it was malformed — it was the wrong table, read perfectly.
            #
            # What a real line has and a summary never does is somebody's name,
            # their membership number, or the day they were served.
            identifies = fields & {"policy_number", "service_date", "surname",
                                   "member_name"}
            if not identifies:
                sheet.why_skipped = (
                    "no column here names a patient or a date, so these rows "
                    "describe schemes rather than scripts — a summary rather "
                    "than a schedule.")
                schedule.sheets.append(sheet)
                continue
            if "claim_reference" not in fields or "amount_paid" not in fields:
                missing = [n for n in ("claim_reference", "amount_paid")
                           if n not in fields]
                sheet.why_skipped = (
                    "this sheet has no "
                    + " and no ".join("script reference"
                                      if m == "claim_reference" else "paid amount"
                                      for m in missing)
                    + ". Without the first a payment cannot be attached to "
                      "anything; without the second there is no payment.")
                schedule.sheets.append(sheet)
                continue

            for row in rows[header_row + 1:]:
                got: dict = {}
                for c, field_name in mapping.items():
                    got[field_name] = row[c] if c < len(row) else None
                reference = str(got.get("claim_reference") or "").strip()
                paid = _as_money(got.get("amount_paid"))
                claimed = _as_money(got.get("amount_claimed"))
                if not reference or paid is None:
                    # A total row, a blank, or a note under the table.
                    sheet.skipped += 1
                    continue
                name = " ".join(x for x in (
                    str(got.get("surname") or "").strip(),
                    str(got.get("initials") or "").strip()) if x) \
                    or str(got.get("member_name") or "").strip()
                sheet.lines.append({
                    "claim_reference": reference,
                    "policy_number": str(got.get("policy_number") or "").strip(),
                    "member_name": name,
                    "service_date": _as_date(got.get("service_date")),
                    "amount_claimed": claimed if claimed is not None else paid,
                    "amount_allowed": claimed if claimed is not None else paid,
                    "amount_paid": paid,
                    "reason": str(got.get("reason") or "").strip(),
                    "reason_code": "",
                })
                if not sheet.currency:
                    sheet.currency = str(got.get("currency") or "").strip().upper()
            # A sheet named for its currency where no column carries one.
            if not sheet.currency and re.fullmatch(r"[A-Z]{3}", ws.title.strip()):
                sheet.currency = ws.title.strip().upper()
            schedule.sheets.append(sheet)
    finally:
        book.close()
    return schedule
