"""Months that happened before this software, loaded from the old system's file.

FUNGI'S LINE: "Load up September and October data into performance tracker"

Care Xpress went live on 12 November 2026 and has been trading for years.
Every tracker in this product measures `sales`, `dispensings` and
`goods_receipts`, so every one of them begins in November - which makes the
first month look like the best month this business has ever had and makes a
September comparison impossible.

WHY NOT IMPORT THE OLD SALES AS SALES

Because it cannot be undone and it poisons everything downstream. Invented
sale rows need invented lines, invented batches, invented stock movements and
an invented tender split. They would appear in the VAT return, in the fiscal
day, in the debtors' ledger, in every audit trail and in the stock valuation,
they reconcile to nothing, and no later reader could tell them from the real
ones. A pharmacy would be one query away from filing a return against sales
that never passed through a till.

So a historic month is its own kind of fact, in its own table, and it says
what it is: a HEADLINE for a month nobody here measured. It draws beside a
measured month and it can never be mistaken for one.

WHAT THIS READS

Whatever the old system exported, within reason. Nothing can be assumed
about the headings - Propharm, a bookkeeper's workbook and a monthly
management pack all name these columns differently - so headings are matched
against the spellings below, case and punctuation ignored, and ANYTHING NOT
RECOGNISED IS REPORTED RATHER THAN DROPPED. A column this cannot place is
named back to whoever uploaded the file, which is the difference between an
importer and a guess.

A load is PREVIEWED first. Nothing is written until somebody has read what
was understood, because a month loaded wrongly is a month that silently
disagrees with the business's own records for ever.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Branch, HistoricMonth
from .spreadsheet import read_any

#: What a column may be called, in whatever the old system calls it. The key
#: is our own field; the values are spellings seen in the wild and the
#: obvious near ones. Matched after lowercasing and stripping anything that
#: is not a letter or a digit, so "Turnover ($)" and "turnover" are one.
COLUMNS: dict[str, tuple[str, ...]] = {
    "period_code": ("month", "period", "monthyear", "date", "months",
                    "monthending", "periodcode"),
    "branch": ("branch", "shop", "store", "site", "location", "branchname"),
    "turnover": ("turnover", "sales", "totalsales", "revenue", "takings",
                 "grosssales", "totalturnover", "totalrevenue"),
    "dispensary": ("dispensary", "rx", "scriptsales", "dispensarysales",
                   "ethical", "rxsales"),
    "pos": ("pos", "frontshop", "otc", "counter", "frontshopsales",
            "otcsales", "possales"),
    "cost": ("cost", "costofsales", "cos", "cogs", "costofgoods",
             "costofgoodssold"),
    "gross_profit": ("grossprofit", "gp", "profit", "grossmargin",
                     "gpvalue", "margin"),
    "scripts": ("scripts", "scriptcount", "prescriptions", "rxcount",
                "noofscripts", "scriptsdispensed"),
    "purchases": ("purchases", "stockpurchases", "goodsreceived", "buying",
                  "purchasesvalue", "grv"),
}

NUMBERS = ("turnover", "dispensary", "pos", "cost", "gross_profit",
           "purchases")

#: Month names, because a column headed "Month" very often holds one.
MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], start=1)}
MONTHS.update({m[:3].lower(): i for m, i in list(MONTHS.items())})


class LoadError(ValueError):
    """Refused, with a sentence saying what to do about the file."""


def _key(heading: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (heading or "").lower())


def _field_of(heading: str) -> str:
    key = _key(heading)
    if not key:
        return ""
    for field, spellings in COLUMNS.items():
        if key in spellings:
            return field
    return ""


def _number(raw: str) -> float | None:
    """A figure out of a cell, or None where the cell said nothing.

    NONE IS NOT NOUGHT and this is the one place that distinction is created
    for the whole feature: a blank purchases cell means the old system did
    not export purchases, and a tracker that stored it as 0.0 would report
    that this pharmacy bought nothing in September.
    """
    text = (raw or "").strip()
    if not text or text in ("-", "--", "n/a", "N/A", "NA"):
        return None
    # Accounting negatives, currency marks, thousands separators.
    negative = text.startswith("(") and text.endswith(")")
    text = re.sub(r"[^0-9.\-]", "", text)
    if not text or text in ("-", "."):
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return -value if negative else value


def _period(raw: str, fallback_year: int | None = None) -> str:
    """YYYY-MM out of whatever the file holds in its month column."""
    text = (raw or "").strip()
    if not text:
        return ""
    # 2026-09, 2026/09, 09-2026, 09/2026
    m = re.match(r"^(\d{4})[-/\.](\d{1,2})", text)
    if m:
        return "%04d-%02d" % (int(m.group(1)), int(m.group(2)))
    m = re.match(r"^(\d{1,2})[-/\.](\d{4})$", text)
    if m:
        return "%04d-%02d" % (int(m.group(2)), int(m.group(1)))
    # 30/09/2026, 2026-09-30
    m = re.match(r"^(\d{1,2})[-/\.](\d{1,2})[-/\.](\d{2,4})$", text)
    if m:
        year = int(m.group(3))
        year += 2000 if year < 100 else 0
        return "%04d-%02d" % (year, int(m.group(2)))
    # September 2026, Sep-26, September
    m = re.match(r"^([A-Za-z]+)[\s\-/]*(\d{2,4})?$", text)
    if m:
        month = MONTHS.get(m.group(1).lower()[:9]) or MONTHS.get(
            m.group(1).lower()[:3])
        if month:
            year = int(m.group(2)) if m.group(2) else (fallback_year or 0)
            if year and year < 100:
                year += 2000
            if year:
                return "%04d-%02d" % (year, month)
    return ""


def read(data: bytes, filename: str, *, sheet: str = "",
         year: int | None = None) -> dict:
    """What the file says, understood but not yet written.

    Returns the rows it could read, the columns it could place, the columns
    it could not, and every row it had to refuse with the reason. Nothing is
    written. See the note at the top: a month loaded wrongly disagrees with
    the business's own records for ever, so somebody reads this first.
    """
    text, used_sheet, _ = read_any(data, filename, sheet=sheet)
    reader = csv.reader(io.StringIO(text))
    try:
        headings = next(reader)
    except StopIteration:
        raise LoadError("That file has nothing in it.")

    placed: dict[int, str] = {}
    unplaced: list[str] = []
    for i, heading in enumerate(headings):
        field = _field_of(heading)
        if field and field not in placed.values():
            placed[i] = field
        elif (heading or "").strip():
            unplaced.append(heading.strip())

    if "period_code" not in placed.values():
        raise LoadError(
            "No column in that file says which month each row is. One of the "
            "headings has to be Month, Period or Date - it can hold "
            "\"September 2026\", \"2026-09\" or \"30/09/2026\". "
            + ("The headings read: %s." % ", ".join(
                h.strip() for h in headings if (h or "").strip())
               if any((h or "").strip() for h in headings) else ""))
    if not any(f in NUMBERS or f == "scripts" for f in placed.values()):
        raise LoadError(
            "That file has a month column and no figures this can use. It "
            "needs at least one of: turnover, dispensary, front shop, cost, "
            "gross profit, scripts or purchases.")

    rows: list[dict] = []
    refused: list[dict] = []
    for n, raw in enumerate(reader, start=2):
        if not any((cell or "").strip() for cell in raw):
            continue
        row: dict = {"line": n}
        for i, field in placed.items():
            cell = raw[i] if i < len(raw) else ""
            if field == "period_code":
                row[field] = _period(cell, year)
            elif field == "branch":
                row[field] = (cell or "").strip()
            elif field == "scripts":
                value = _number(cell)
                row[field] = int(value) if value is not None else None
            else:
                row[field] = _number(cell)
        if not row.get("period_code"):
            refused.append({"line": n, "why": "No month could be read from "
                                              "%r." % (raw[0] if raw else "")})
            continue
        figures = [row.get(f) for f in NUMBERS] + [row.get("scripts")]
        if all(v is None for v in figures):
            refused.append({"line": n, "why": "Every figure on this row is "
                                              "empty, so there is nothing to "
                                              "load for %s."
                                              % row["period_code"]})
            continue
        rows.append(row)

    if not rows:
        raise LoadError(
            "Nothing in that file could be read as a month with figures on "
            "it." + (" %d row(s) were refused; the first says: %s"
                     % (len(refused), refused[0]["why"]) if refused else ""))

    return {
        "file": filename,
        "sheet": used_sheet,
        "columns": {headings[i]: field for i, field in sorted(placed.items())},
        # NAMED, NOT DROPPED. A column this could not place may be the one
        # that mattered, and the person who made the file is the only one who
        # can say.
        "ignored": unplaced,
        "rows": rows,
        "refused": refused,
        "months": sorted({r["period_code"] for r in rows}),
        "branches": sorted({r["branch"] for r in rows if r.get("branch")}),
    }


def load(db: Session, said: dict, *, user_id: int | None = None,
         source: str = "") -> dict:
    """Write what `read` understood. One row per branch per month.

    A month already loaded is REPLACED rather than added to, because loading
    the same file twice is what people do when they are not sure it worked,
    and a tracker that doubled September for it would be worse than one that
    refused.
    """
    by_name = {b.name.strip().lower(): b for b in db.query(Branch).all()}
    by_code = {(b.code or "").strip().lower(): b for b in db.query(Branch).all()}

    written, replaced, unknown_branches = 0, 0, set()
    for row in said.get("rows", []):
        branch_id = None
        name = (row.get("branch") or "").strip()
        if name:
            branch = by_name.get(name.lower()) or by_code.get(name.lower())
            if branch is None:
                # NOT GUESSED AT. A figure filed under the wrong shop is worse
                # than one filed under the group, and the name is reported
                # back so somebody can rename the branch or fix the file.
                unknown_branches.add(name)
            else:
                branch_id = branch.id

        held = (db.query(HistoricMonth)
                .filter(HistoricMonth.period_code == row["period_code"],
                        HistoricMonth.branch_id == branch_id).first())
        if held is None:
            held = HistoricMonth(period_code=row["period_code"],
                                 branch_id=branch_id)
            db.add(held)
            written += 1
        else:
            replaced += 1
        for field in NUMBERS:
            if row.get(field) is not None:
                setattr(held, field, round(float(row[field]), 2))
        if row.get("scripts") is not None:
            held.scripts = int(row["scripts"])
        # Worked out where the file gave the two halves and not the total, and
        # never the other way round: a file that states its own turnover is
        # the authority on it.
        if held.turnover is None and (held.dispensary is not None
                                      or held.pos is not None):
            held.turnover = round((held.dispensary or 0.0) + (held.pos or 0.0), 2)
        if held.gross_profit is None and (held.turnover is not None
                                          and held.cost is not None):
            held.gross_profit = round(held.turnover - held.cost, 2)
        held.source = (source or said.get("file") or "")[:160]
        held.loaded_by_id = user_id
        held.loaded_at = datetime.utcnow()
    db.commit()
    return {
        "written": written,
        "replaced": replaced,
        "months": said.get("months", []),
        "unknown_branches": sorted(unknown_branches),
        "said": _loaded_said(written, replaced, sorted(unknown_branches)),
    }


def _loaded_said(written: int, replaced: int, unknown: list[str]) -> str:
    parts = []
    if written:
        parts.append("%d month%s loaded" % (written, "" if written == 1 else "s"))
    if replaced:
        parts.append("%d already here and replaced"
                     % replaced)
    said = ", ".join(parts) + "." if parts else "Nothing was loaded."
    if unknown:
        said += (" These names are not a branch on this pharmacy, so their "
                 "figures were filed against the whole business: %s."
                 % ", ".join(unknown))
    return said


def months(db: Session, *, branch_id: int | None = None) -> list[dict]:
    """Every loaded month, newest first, saying where each figure came from."""
    query = db.query(HistoricMonth).order_by(HistoricMonth.period_code.desc())
    if branch_id:
        query = query.filter(HistoricMonth.branch_id == int(branch_id))
    names = {b.id: b.name for b in db.query(Branch).all()}
    return [{
        "id": r.id,
        "period": r.period_code,
        "branch": names.get(r.branch_id) if r.branch_id else "The whole pharmacy",
        "branch_id": r.branch_id,
        "turnover": r.turnover, "dispensary": r.dispensary, "pos": r.pos,
        "cost": r.cost, "gross_profit": r.gross_profit,
        "scripts": r.scripts, "purchases": r.purchases,
        "margin": (round(r.gross_profit / r.turnover * 100, 1)
                   if r.gross_profit is not None and r.turnover else None),
        "source": r.source,
        "loaded_at": r.loaded_at.isoformat() if r.loaded_at else None,
        # SAID ON EVERY ROW. This figure was not measured here and a reader
        # has to be able to tell at a glance, wherever the row ends up.
        "measured_here": False,
    } for r in query.all()]


def forget(db: Session, *, period: str, branch_id: int | None = None) -> int:
    """Drop a loaded month. Only ever loaded months: nothing measured here can
    be reached from this module at all."""
    query = db.query(HistoricMonth).filter(HistoricMonth.period_code == period)
    query = query.filter(HistoricMonth.branch_id == branch_id)
    n = query.count()
    query.delete(synchronize_session=False)
    db.commit()
    return n
