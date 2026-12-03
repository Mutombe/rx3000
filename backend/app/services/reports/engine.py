"""The report engine: a report is a declaration, not a page.

The system we are replacing is four Windows applications with four Reports
menus and roughly a hundred and twenty reports between them. Every one of those
reports re-implements its own date range, its own totals row and its own export
button, which is why theirs are inconsistent — some export to Excel, some only
print, and the date control is in a different place on each.

Writing a hundred and twenty screens would reproduce exactly that. So a report
here declares *what it is*, its parameters, its columns, its query, and the
engine supplies everything a report needs but should never have to implement:

* parameter parsing, defaulting and validation, once
* a genuine total, from a separate count, never `len(rows)` — a page that
  reports its own length as the total looks complete and is not
* sorting, paging, and column totals
* CSV, Excel and JSON from the *same* query the screen ran, so an export can
  never disagree with what the person exporting it was looking at
* the column's type, so money, dates and quantities format identically on the
  screen, in the spreadsheet and on paper

The engine is the whole reason the catalogue is affordable. Each new report
after this is a declaration of a few dozen lines.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable, Literal

from sqlalchemy.orm import Session

ColumnKind = Literal["text", "money", "number", "date", "datetime", "percent", "code"]
ParamKind = Literal["date", "daterange", "text", "select", "branch", "bool"]


@dataclass
class Param:
    """One input a report accepts.

    Declared rather than hand-rolled so that every report's date range behaves
    the same way and a person who has learned one report has learned all of
    them.
    """
    key: str
    label: str
    kind: ParamKind = "text"
    required: bool = False
    default: Any = None
    # For `select`. A callable so the options can come from the database.
    options: Callable[[Session], list[dict]] | list[dict] | None = None
    help: str = ""


@dataclass
class Column:
    key: str
    header: str
    kind: ColumnKind = "text"
    align: str = ""
    # Include this column in the footer totals. Only meaningful for numbers.
    total: bool = False
    width: int = 0
    # TRUE FOR A COLUMN THAT DESCRIBES NOW, NOT THE PERIOD.
    #
    # "What the till is selling, and what is left" totals what is on the
    # shelf. Run over last month, the report still reads today's shelf - the
    # period chooses which products appear, not how many of them there are -
    # so comparing the two totals said the shelf was "up 83,228, 1,202.2%",
    # which is not a rise, it is a different list of products. A figure that
    # is true and a comparison of it that is false are not the same thing,
    # and the second one is the one people quote.
    #
    # Such a column is still totalled and still exported. It is left out of
    # "Measured against", because it has not moved; the period did.
    timeless: bool = False


@dataclass
class Report:
    key: str
    title: str
    module: str
    # What question this answers. Shown under the title, because a list of
    # eighty report names is unusable without it.
    purpose: str = ""
    params: list[Param] = field(default_factory=list)
    columns: list[Column] = field(default_factory=list)
    # (db, params) -> list of row dicts. Rows are plain dicts so a report can
    # be assembled from a raw query, an ORM query, or computed in Python.
    rows: Callable[[Session, dict], list[dict]] = None  # type: ignore
    # Optional: a link target for a row, so a total is never a dead end.
    drill: Callable[[dict], str] | None = None
    # Optional: (db, params, offset, limit) -> (total, rows), for reports whose
    # tables are large enough that materialising every row to page it in Python
    # is the slow part. A log of one entry per request reaches tens of thousands
    # of rows in a week, and the browser gives up before the answer arrives.
    #
    # A report that pages itself never sees its whole result, so it cannot have
    # the engine total across it. Where the totals matter — a journal's debits
    # and credits are the proof the ledger balances — it can compute them itself
    # in one aggregate query and return them alongside.
    paged_rows: Callable[[Session, dict, int, int], tuple[int, list[dict]]] | None = None
    paged_totals: Callable[[Session, dict], dict] | None = None
    # Sensitive reports demand a second person, not a second prompt.
    step_up: bool = False


REGISTRY: dict[str, Report] = {}


def register(report: Report) -> Report:
    if report.key in REGISTRY:
        raise ValueError(
            f"Two reports both claim the key '{report.key}'. Keys are what the "
            "front end routes on, so the second would silently shadow the first."
        )
    REGISTRY[report.key] = report
    return report


#: Columns that name a PERSON, so the universal "user" filter below knows
#: which cell to read. Matched together with a kind of "text", which is what
#: keeps `over_by` - a money amount whose name reads like a person - out of
#: it, and `layby_number`, which is a code.
PERSON_COLUMNS: frozenset[str] = frozenset({
    "approved_by", "by", "cashier", "changed_by", "cleared_by", "counted",
    "counted_by", "despatched_by", "pharmacist", "placed_by", "raised_by",
    "received_by", "transferred_by", "user", "username",
})


def _person_columns(report: "Report") -> list[str]:
    """Which of this report's columns name somebody."""
    return [c.key for c in report.columns
            if c.key in PERSON_COLUMNS and c.kind == "text"]


def universal_params(report: "Report") -> list[Param]:
    """The two filters every report gets, where they can mean anything.

    WHY THESE ARE INJECTED RATHER THAN DECLARED

    Of ninety-six reports, one took a branch and one took a user. Everything
    else was group-wide and everybody-wide, and the granularity a group
    actually asks for - this shop, this cashier, this week - could only be had
    by changing the branch in the header and reading the rest off the screen.
    Adding two params to ninety-six declarations by hand would mean ninety-six
    chances to spell one differently.

    A report NEVER declares these itself. One that already has its own `user`
    or `branch` param keeps it, and nothing is injected over the top: the
    report's own is more specific than a generic filter and it wins.

    WHAT EACH ONE ACTUALLY DOES, STATED PLAINLY

    `branch` narrows the session the rows are built in, exactly as the branch
    picker in the header does and by the same intersection rule - it can
    narrow what the person may already see and can never widen it. That bites
    on every table the branch filter governs and, honestly, on nothing else: a
    report reading a table that carries no branch is unchanged by it, which is
    already true of the header picker and is why the shop it ran for is
    returned with the result and printed on the document.

    `user` filters the rows that came back, on whichever of its columns names
    a person. It is offered only where such a column exists, because a filter
    that is present and cannot bite is worse than one that is absent.
    """
    out: list[Param] = []
    mine = {p.key for p in report.params}
    if "branch" not in mine:
        out.append(Param("branch", "Shop", "branch",
                         help="leave blank for every shop you can see"))
    if "user" not in mine and _person_columns(report):
        out.append(Param("user", "Person", "text",
                         help="a name or username, or leave blank for everybody"))
    return out


def params_of(report: "Report") -> list[Param]:
    """Everything this report accepts: its own, then the universal two."""
    return list(report.params) + universal_params(report)


def catalogue() -> list[dict]:
    """Every report, grouped by module, for the reports index."""
    return [
        {
            "key": r.key, "title": r.title, "module": r.module,
            "purpose": r.purpose, "step_up": r.step_up,
            "params": [
                {"key": p.key, "label": p.label, "kind": p.kind,
                 "required": p.required, "default": _serialise(_default_for(p)),
                 "help": p.help}
                for p in params_of(r)
            ],
        }
        for r in sorted(REGISTRY.values(), key=lambda r: (r.module, r.title))
    ]


def _serialise(value: Any) -> Any:
    """A default as the front end can put it in an input.

    `default` may be a callable — "the first of this month", evaluated when the
    report is opened rather than when the process started. Sending the callable
    itself reaches the browser as `[object Object]`, which then goes back to the
    server as a date and is refused. Resolved and formatted here instead.
    """
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _coerce(param: Param, raw: Any) -> Any:
    """Turn a query-string value into what the report's query expects.

    A date that will not parse is refused with the shape we wanted rather than
    silently becoming today, because a report quietly run for the wrong period
    is worse than one that did not run.
    """
    if raw in (None, ""):
        return _default_for(param)
    if param.kind == "date":
        if isinstance(raw, date):
            return raw
        try:
            return date.fromisoformat(str(raw))
        except ValueError:
            raise ValueError(f"{param.label}: '{raw}' is not a date. Use YYYY-MM-DD.")
    if param.kind == "bool":
        return str(raw).lower() in ("1", "true", "yes", "on")
    if param.kind == "branch":
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{param.label}: expected a branch, got '{raw}'.")
    return str(raw)


def _default_for(param: Param) -> Any:
    if callable(param.default):
        return param.default()
    return param.default


def resolve_params(report: Report, given: dict) -> dict:
    """Validate and fill in what the report was asked for."""
    out: dict = {}
    for param in params_of(report):
        value = _coerce(param, given.get(param.key))
        if param.required and value in (None, ""):
            raise ValueError(f"{param.label} is required.")
        out[param.key] = value
    return out


#: The lower and upper end of a bounded period, by the names the catalogue
#: actually uses. Named rather than guessed from the kind: `as_at` is also a
#: date and widening it means nothing, because a balance sheet with no rows as
#: at a date is not a balance sheet whose data is somewhere else.
PERIOD_START = ("date_from", "start", "from")
PERIOD_END = ("date_to", "upto", "to")

#: How far either side of the asked period to look, narrowest first. Narrowest
#: first because the answer is more useful the closer it is — "there is
#: something a fortnight either side" is a different instruction from "there is
#: something within three years" — and because stopping early is what keeps
#: this cheap. Measured: the all-time run of the largest report in the
#: catalogue takes five and a half seconds, which is far too long to add to a
#: screen that is otherwise instant, while these windows hit on the first or
#: second try for any report whose data is live.
LOOK_OUT = (30, 90, 365, 1095)


def _period_keys(report: Report) -> tuple[str, str] | None:
    """The two params that bound this report's period, if it has them."""
    keys = {p.key for p in report.params if p.kind == "date"}
    lo = next((k for k in PERIOD_START if k in keys), None)
    hi = next((k for k in PERIOD_END if k in keys), None)
    return (lo, hi) if lo and hi else None


def _latest_date_in(report: Report, rows: list[dict]) -> str | None:
    """The most recent date any row carries, as the report would print it.

    Reports group by all sorts of things and plenty have no date column at all
    — purchases by supplier is one row per supplier. Those can still be
    counted, just not dated, and saying how many there are without claiming a
    date is the honest half of the answer.
    """
    dated = [c.key for c in report.columns if c.kind in ("date", "datetime")]
    best = None
    for row in rows:
        for key in dated:
            value = row.get(key)
            if not value:
                continue
            text = value.isoformat() if isinstance(value, (date, datetime))                 else str(value)
            if best is None or text > best:
                best = text
    return best[:10] if best else None


def _where_it_is(db: Session, report: Report, params: dict) -> dict | None:
    """A report came back empty. Say where its rows actually are.

    WHY THE ENGINE DOES THIS AND NOT THE PERSON READING IT

    The empty state used to read "Nothing matched. Try a wider date range." —
    which hands the work back. Of the ninety-six reports in this catalogue,
    twenty-four open empty on their own defaults, every one of them because
    the default period is this month to date and their last activity was in the
    month before. A dispenser opening the controlled-drugs register sees an
    empty screen and no way to tell a quiet month from a broken report, and
    the difference matters: one is a fact and the other is a fault.

    The system knows the answer. It has the query and it has the dates, so it
    looks, and reports what it found rather than suggesting the person go
    guessing. The widened period comes back with it so the screen can offer to
    jump there in one press instead of asking somebody to pick dates until
    something appears.

    None where there is nothing to say: a report with no bounded period, or one
    that has no rows anywhere, in which case empty is the whole truth.
    """
    pair = _period_keys(report)
    if not pair:
        return None
    lo_key, hi_key = pair
    asked_lo, asked_hi = params.get(lo_key), params.get(hi_key)
    if not isinstance(asked_lo, date) or not isinstance(asked_hi, date):
        return None

    for days in LOOK_OUT:
        wider = dict(params)
        wider[lo_key] = asked_lo - timedelta(days=days)
        wider[hi_key] = asked_hi + timedelta(days=days)
        try:
            if report.paged_rows:
                found, rows = report.paged_rows(db, wider, 0, 200)
            else:
                rows = report.rows(db, wider)
                found = len(rows)
        except Exception:
            # A report that will not run over a different period is not a
            # reason to fail the one that ran. The screen simply says less.
            return None
        if found:
            return {
                "found": found,
                "latest": _latest_date_in(report, rows[:200]),
                "from": wider[lo_key].isoformat(),
                "to": wider[hi_key].isoformat(),
                "widened_by": days,
            }
    return None


class in_one_shop:
    """Build the rows as though standing in one shop, where one was asked for.

    An INTERSECTION with what the person may already see, never an assignment.
    The same rule the `X-Branch` header follows and for the same reason: a
    validation step is something a later edit can forget to keep, while an
    intersection cannot grant a branch that was not already in the set. Asking
    for a shop you do not work in narrows you to nothing rather than letting
    you read it.

    Does nothing at all when no shop was asked for, so the overwhelming
    majority of runs pay no cost and behave exactly as before.
    """

    def __init__(self, branch_id: Any):
        self.branch_id = branch_id
        self._token = None

    def __enter__(self) -> "in_one_shop":
        if not self.branch_id:
            return self
        from ... import branch_scope
        wanted = frozenset({int(self.branch_id)})
        already = branch_scope.visible_branch_ids()
        self._token = branch_scope.set_visible_branches(
            wanted if already is None else (already & wanted))
        return self

    def __exit__(self, *exc) -> None:
        if self._token is not None:
            from ... import branch_scope
            branch_scope.reset_visible_branches(self._token)
            self._token = None


def _only_this_person(report: "Report", rows: list[dict], who: str) -> list[dict]:
    """The rows naming this person, on whichever column names one.

    Matched loosely and deliberately: a report prints a full name, the person
    asking knows a username, and the two are different strings for the same
    human. Anything containing what was typed, case-ignored, counts - which is
    the behaviour of every search box in this product and is what somebody
    typing "chenj" expects.
    """
    wanted = (who or "").strip().lower()
    if not wanted:
        return rows
    columns = _person_columns(report)
    if not columns:
        return rows
    return [r for r in rows
            if any(wanted in str(r.get(c) or "").lower() for c in columns)]


def run(
    db: Session, key: str, given: dict, *,
    page: int = 1, per_page: int = 100, sort: str = "", desc: bool = False,
) -> dict:
    """Run a report and return one page of it, plus the totals for all of it."""
    report = REGISTRY.get(key)
    if not report:
        raise KeyError(f"There is no report called '{key}'.")
    params = resolve_params(report, given)

    per_page = max(1, min(int(per_page or 100), 1000))

    if report.paged_rows:
        # The report knows how to page in the database. Sorting is left to its
        # own ordering: re-sorting one page of a large table would order the
        # page rather than the report, which looks like sorting and is not.
        total = 0
        page = max(1, int(page or 1))
        with in_one_shop(params.get("branch")):
            total, window = report.paged_rows(
                db, params, (page - 1) * per_page, per_page)
            last = max(1, -(-total // per_page))
            if page > last:
                page = last
                total, window = report.paged_rows(
                    db, params, (page - 1) * per_page, per_page)
        # A report that pages itself is paged in the database, so filtering by
        # person here would filter the PAGE and call it the report. Those
        # reports carry their own user param instead - `audit_log` does - and
        # `universal_params` does not add a second one over the top.
        if report.drill:
            window = [dict(r) for r in window]
            for row in window:
                try:
                    row["_drill"] = report.drill(row)
                except Exception:
                    pass
        return {
            "key": report.key, "title": report.title, "purpose": report.purpose,
            "columns": [
                {"key": c.key, "header": c.header, "kind": c.kind,
                 "align": c.align or ("right" if c.kind in ("money", "number", "percent") else ""),
                 # A column is only marked as totalled if the report actually
                 # supplies totals, or the footer promises a figure it has not
                 # got.
                 "total": bool(report.paged_totals) and c.total}
                for c in report.columns
            ],
            "rows": window,
            "totals": report.paged_totals(db, params) if report.paged_totals else {},
            "params": {k: (v.isoformat() if isinstance(v, (date, datetime)) else v)
                       for k, v in params.items()},
            "page": page, "per_page": per_page, "total": total, "pages": last,
            # Where the rows are, when the period asked for has none.
            "elsewhere": _where_it_is(db, report, params) if not total else None,
            "generated_at": datetime.utcnow().isoformat(),
        }

    with in_one_shop(params.get("branch")):
        rows = report.rows(db, params)
    rows = _only_this_person(report, rows, params.get("user") or "")

    if sort:
        rows = sorted(
            rows,
            key=lambda r: (r.get(sort) is None, r.get(sort)),
            reverse=desc,
        )

    # Totals are computed across every row, not across the page. A footer that
    # only totals what is on screen is the most quietly misleading thing a
    # report can do.
    totals = {
        c.key: round(sum(float(r.get(c.key) or 0) for r in rows), 2)
        for c in report.columns if c.total
    }

    total = len(rows)
    last = max(1, -(-total // per_page))
    page = max(1, min(int(page or 1), last))
    start = (page - 1) * per_page
    window = rows[start:start + per_page]

    # Where a row leads, computed for the page being sent rather than for every
    # row. A report that names a product and then makes you go and search for it
    # has answered half a question; this is what stops a total being a dead end.
    # Only the visible page pays for it, and a drill that raises is skipped
    # rather than taking the whole report down with it.
    if report.drill:
        window = [dict(row) for row in window]
        for row in window:
            try:
                row["_drill"] = report.drill(row)
            except Exception:
                pass

    return {
        "key": report.key,
        "title": report.title,
        "purpose": report.purpose,
        "columns": [
            {"key": c.key, "header": c.header, "kind": c.kind,
             "align": c.align or ("right" if c.kind in ("money", "number", "percent") else ""),
             "total": c.total}
            for c in report.columns
        ],
        "rows": window,
        "totals": totals,
        "params": {k: (v.isoformat() if isinstance(v, (date, datetime)) else v)
                   for k, v in params.items()},
        "page": page, "per_page": per_page, "total": total, "pages": last,
        # Where the rows are, when the period asked for has none.
        "elsewhere": _where_it_is(db, report, params) if not total else None,
        "generated_at": datetime.utcnow().isoformat(),
    }




# ---------------------------------------------------------------- comparatives
#
# A FIGURE WITH NOTHING BESIDE IT IS A NUMBER, NOT A MEASUREMENT.
#
# Every report in this catalogue answered "how much" for one stretch of time
# and stopped there. $12,437 of revenue is not good or bad, rising or falling,
# ordinary or alarming - it is a quantity, and a pharmacy manager reading it
# has to go and run the report again for last month to find out which. So the
# comparison that makes the figure mean something was work the reader did by
# hand, every time, on every report.
#
# WHAT IS COMPARED, AND WHY NOT A TARGET
#
# The same report over the stretch immediately before, and over the same
# stretch a year earlier. Both are facts this system already holds. A target
# is not: there is no table of them, nobody has set any, and a figure this
# software invented and printed as an expectation would be a number a
# pharmacy might make a decision against. The period before answers "is this
# moving", the year before answers "is this the season", and between them they
# are what a budget would have told you anyway.
#
# WHAT IT COSTS, AND WHEN IT IS NOT PAID
#
# Two more runs of the same query. That is real, so it is asked for rather
# than assumed, it is skipped where there is nothing to compare - a report
# with no period, or none that totals a column - and a failure on either
# window is swallowed: a comparison is context, and a report that will not
# open because last year would not load is a worse report than one without
# context.


def _back_a_year(day: date) -> date:
    """The same day last year, and the 28th when it was a leap day."""
    try:
        return day.replace(year=day.year - 1)
    except ValueError:
        return day.replace(year=day.year - 1, day=28)


def _totals_for(db: Session, report: Report, params: dict) -> dict:
    """What this report's totalled columns come to, under these inputs."""
    if report.paged_totals:
        return report.paged_totals(db, params)
    if report.paged_rows:
        total, _ = report.paged_rows(db, params, 0, 1)
        _n, rows = report.paged_rows(db, params, 0, max(total, 1))
    else:
        with in_one_shop(params.get("branch")):
            rows = report.rows(db, params)
        rows = _only_this_person(report, rows, params.get("user") or "")
    return {c.key: round(sum(float(r.get(c.key) or 0) for r in rows), 2)
            for c in report.columns if c.total}


def compare(db: Session, key: str, given: dict, totals: dict | None = None
            ) -> dict | None:
    """This report's totals, beside the same report over two earlier stretches.

    Returns `None` where there is nothing honest to say: a report with no
    bounded period cannot be moved backwards, and one that totals no column
    has no figure to put a change against.
    """
    report = REGISTRY.get(key)
    if report is None:
        return None
    bounds = _period_keys(report)
    totalled = [c for c in report.columns if c.total]
    if not bounds or not totalled:
        return None
    # A REPORT THAT PAGES ITSELF SAID WHY IT DOES. `paged_rows` exists for the
    # reports whose results are large enough that materialising them in Python
    # is the slow part - a log of one entry per request reaches tens of
    # thousands of rows in a week. Running two more of those to put a
    # percentage beside a total would be paying the cost the declaration was
    # written to avoid, three times over. Where such a report also computes
    # its own totals in one aggregate query, that is cheap and it is compared.
    if report.paged_rows and not report.paged_totals:
        return None
    lo, hi = bounds
    params = resolve_params(report, given)
    start, end = params.get(lo), params.get(hi)
    if not isinstance(start, date) or not isinstance(end, date):
        return None
    span = (end - start).days + 1
    if span < 1:
        return None

    windows = {
        "before": (start - timedelta(days=span), start - timedelta(days=1)),
        "year_ago": (_back_a_year(start), _back_a_year(end)),
    }
    if totals is None:
        totals = _totals_for(db, report, params)

    earlier: dict[str, dict] = {}
    for name, (was_start, was_end) in windows.items():
        moved = dict(params)
        moved[lo], moved[hi] = was_start, was_end
        try:
            earlier[name] = _totals_for(db, report, moved)
        except Exception:      # context must never cost somebody the report
            earlier[name] = {}

    def movement(now, then):
        if then in (None, "") or now in (None, ""):
            return None, None
        now, then = float(now), float(then)
        if then == 0:
            # A rise from nothing has no percentage. Said as the amount, and
            # the screen and the document both say "from nothing" in words.
            return round(now - then, 2), None
        return round(now - then, 2), round(100.0 * (now - then) / abs(then), 1)

    lines = []
    for column in totalled:
        # See Column.timeless: a figure about today has not moved between two
        # periods, so putting it in a panel headed "Measured against" states a
        # change that did not happen.
        if column.timeless:
            continue
        now = totals.get(column.key)
        row = {"key": column.key, "header": column.header, "kind": column.kind,
               "now": now}
        for name in windows:
            was = earlier[name].get(column.key)
            change, percent = movement(now, was)
            row[name] = was
            row[f"{name}_change"] = change
            row[f"{name}_percent"] = percent
        lines.append(row)

    # A PANEL THAT SAYS "NONE THEN" EIGHTEEN TIMES IS NOT A COMPARISON.
    #
    # "The counter against the bench" over six months drew a full-page panel
    # of nine measures by two periods, and every one of the eighteen cells
    # read "none then", because this pharmacy's data does not reach back that
    # far. Eighteen cells of nothing is not context; it is a page of furniture
    # that pushed the table itself onto page three, and a reader who sees it
    # on one report trusts it less on the one where it has something to say.
    #
    # Where NOTHING earlier has a figure, this has nothing honest to say -
    # which is the contract this function already states - so it says nothing
    # at all. One measure with a figure is enough to be worth drawing.
    if not any(line.get(name) not in (None, "")
               for line in lines for name in windows):
        return None

    return {
        "span_days": span,
        "periods": {
            "now": [start.isoformat(), end.isoformat()],
            "before": [windows["before"][0].isoformat(),
                       windows["before"][1].isoformat()],
            "year_ago": [windows["year_ago"][0].isoformat(),
                         windows["year_ago"][1].isoformat()],
        },
        "columns": lines,
    }


#: The most rows an export will put in one file.
#:
#: NOT A PREFERENCE. A paged report is paged because it is too large to hold,
#: and this function used to ask one for `total` rows in a single call - the
#: exact thing the paging exists to prevent. On 3 December 2026 that took the
#: production API down: memory went from 400 MB to the 2 GB instance limit
#: between two samples of the metrics graph, so the graph showed one vertical
#: line and no climb, and the request died before uvicorn could log it. Every
#: till read "No connection to the server" and dispensing was closed.
#:
#: A hundred thousand rows is past any spreadsheet somebody reads and inside
#: what Excel will open. Beyond it the honest answer is to say how many there
#: are and let them narrow the dates - which is a sentence, not an outage.
EXPORT_CEILING = 100_000


def _too_many(count: int, report: "Report") -> ValueError:
    """What to say instead of dying. Counted, not rounded, and actionable."""
    return ValueError(
        f"{report.title} covers {count:,} rows for the period you chose, and "
        f"an export holds {EXPORT_CEILING:,}. Narrow the dates - or a branch, "
        "or a person - and run it again. Nothing is wrong with the report."
    )


#: How many rows to fetch from a paged report at a time while building a file.
#: Windowed rather than one call so the database never has to hold the whole
#: answer either, and so a report that grows past the ceiling is stopped by the
#: count below before any of it is fetched.
EXPORT_WINDOW = 5_000


def _all_rows(db: Session, key: str, given: dict, sort: str = "", desc: bool = False):
    """Every row, for export. Deliberately shares `run`'s query.

    Exports that re-implement the query are exports that disagree with the
    screen, and the person holding the spreadsheet is the one who finds out.
    """
    report = REGISTRY[key]
    params = resolve_params(report, given)
    if report.paged_rows:
        # ASK HOW MANY FIRST. A spreadsheet of one page is not an export, but
        # neither is one the server cannot survive building: see
        # `EXPORT_CEILING`.
        total, _first = report.paged_rows(db, params, 0, 1)
        if total > EXPORT_CEILING:
            raise _too_many(total, report)
        rows = []
        for offset in range(0, max(total, 1), EXPORT_WINDOW):
            _t, window = report.paged_rows(db, params, offset, EXPORT_WINDOW)
            if not window:
                break
            rows.extend(window)
    else:
        with in_one_shop(params.get("branch")):
            rows = report.rows(db, params)
        rows = _only_this_person(report, rows, params.get("user") or "")
        # The same ceiling for a report that is not paged. Later than for one
        # that is - these have already been materialised, and bounding them at
        # the query would mean changing a hundred and one definitions - but it
        # still stops the file being built, which is where the cost multiplies.
        if len(rows) > EXPORT_CEILING:
            raise _too_many(len(rows), report)
    if sort:
        rows = sorted(rows, key=lambda r: (r.get(sort) is None, r.get(sort)), reverse=desc)
    return report, params, rows


def to_csv(db: Session, key: str, given: dict, **kw) -> str:
    report, _, rows = _all_rows(db, key, given, **kw)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([c.header for c in report.columns])
    for row in rows:
        writer.writerow([row.get(c.key, "") for c in report.columns])
    return buffer.getvalue()


def to_pdf(db: Session, key: str, given: dict, **kw) -> bytes:
    """The same rows, as a document somebody can send to a person.

    WHY A THIRD FORMAT

    Excel is for working the numbers and CSV is for feeding another system.
    Neither is what you attach to an email for a funder, hand to an inspector,
    or file against a month - those want something that looks the same on every
    machine it opens on, carries the pharmacy's own letterhead, and cannot be
    edited by accident on the way.

    WHAT IS ON IT, AND WHERE THAT IS DECIDED

    Not here. `services/report_doc` holds the shape of an RX5000 report - the
    title block with this report's own purpose on it, the figures it totals,
    the chart drawn from its own column kinds, the grid in columns measured
    against their contents, and the note at the end saying what the reader is
    holding. This function's whole job is to hand it the rows and the money
    symbol, because the alternative is ninety seven reports each with an
    opinion about what a page looks like.
    """
    from ...config import settings
    from .. import report_doc

    report, params, rows = _all_rows(db, key, given, **kw)

    # ACROSS EVERY ROW, NOT ACROSS A PAGE. The same rule `run` states: a
    # footer that totals what was on screen is the most quietly misleading
    # thing a report can do, and an export is read by somebody who was not
    # looking at the screen.
    if report.paged_totals:
        totals = report.paged_totals(db, params)
    else:
        # ONLY THE CELLS THAT ARE ACTUALLY NUMBERS. `float()` over whatever
        # a column happens to hold is how the dispensing export answered 500:
        # one column of datetimes that a totals rule thought was money, and
        # the whole document was lost rather than one figure. A total is a
        # convenience; the rows are the report. See dataset_doc._added, which
        # is the same rule on the other renderer.
        totals = {c.key: _added(rows, c.key)
                  for c in report.columns if c.total}

    branch = ""
    try:
        from .. import branches
        branch = branches.default_branch(db).name or ""
    except Exception:          # a provenance line must never fail an export
        branch = ""

    # WHAT THE FIGURES MEAN, NOT JUST WHAT THEY ARE. See `compare`: the same
    # report over the stretch before this one and over the same stretch a year
    # ago, which is the work the reader was doing by hand on every report. It
    # returns None where there is nothing honest to say, and a failure inside
    # it is swallowed there, because context must never cost somebody the
    # document.
    try:
        against = compare(db, key, given, totals)
    except Exception:
        against = None

    return report_doc.build(report, params, rows, totals,
                            symbol=settings.CURRENCY, branch=branch,
                            comparison=against)


def _added(rows: list[dict], key: str) -> float:
    """Sum a column, skipping anything that is not a number.

    A cell that cannot be added is not an error worth losing a document over.
    `True` is excluded deliberately: Python will happily add it as 1 and a
    column of yes/no would total to a count of the yeses, which is a figure
    nobody asked for and would be believed.
    """
    out = 0.0
    for row in rows:
        value = row.get(key)
        if value is None or value == "" or isinstance(value, bool):
            continue
        try:
            out += float(value)
        except (TypeError, ValueError):
            continue
    return round(out, 2)


def to_xlsx(db: Session, key: str, given: dict, **kw) -> bytes:
    """A real spreadsheet, not a CSV with the wrong extension.

    Every one of the incumbent's report screens has an Excel button and the
    pharmacy's taskbar has a spreadsheet permanently open. This is not a
    nice-to-have; it is how the finance work actually gets done, so the output
    has to arrive formatted - money as money, dates as dates, a frozen header
    and a totals row - rather than as text that needs cleaning up first.

    WRITE-ONLY, AND THAT IS THE WHOLE POINT OF THIS FUNCTION'S SHAPE.

    openpyxl's ordinary `Workbook` keeps a live Python object for every cell,
    roughly a kilobyte each. A report of a quarter of a million rows across ten
    columns is two and a half million of them, so the workbook alone wanted
    more than the whole instance had, and it wanted it in one go: on
    3 December 2026 the hosted API went from 400 MB to its 2 GB limit between
    two samples of the metrics graph, and every till in the pharmacy read "No
    connection to the server".

    `Workbook(write_only=True)` streams each row to the file and keeps none of
    them. The cost is the API: rows may only be `append`ed, in order, so
    anything that needs to look at the sheet as a whole - column widths, the
    totals row - has to be worked out from the rows BEFORE they are written,
    which is what the two passes below are. `rows` is already bounded by
    `EXPORT_CEILING`, so holding it is affordable; holding the workbook was not.
    """
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    report, params, rows = _all_rows(db, key, given, **kw)
    book = Workbook(write_only=True)
    sheet = book.create_sheet(report.title[:31] or "Report")

    money_format = '#,##0.00'
    thin = Side(style="thin", color="DDDDDD")
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="2F2F3A")
    centred = Alignment(horizontal="center")
    left = Alignment(horizontal="left")

    def styled(value, **attrs):
        cell = WriteOnlyCell(sheet, value=value)
        for name, setting in attrs.items():
            setattr(cell, name, setting)
        return cell

    # FIRST PASS: everything that has to be decided before a row is written.
    # Widths come from the first four hundred rows, as they always did - a
    # column sized by the longest value in a quarter of a million is sized by
    # its worst outlier.
    for i, column in enumerate(report.columns, start=1):
        longest = max(
            [len(str(column.header))]
            + [len(str(r.get(column.key, ""))) for r in rows[:400]]
        )
        sheet.column_dimensions[get_column_letter(i)].width = min(
            max(column.width or longest + 3, 10), 46)

    header_row = 4
    # So the header stays put on a report that runs to hundreds of rows.
    sheet.freeze_panes = f"A{header_row + 1}"

    # SECOND PASS: write, in order, because write-only allows no other order.
    sheet.append([styled(report.title, font=Font(bold=True, size=13))])
    stamp = ", ".join(
        f"{k}: {v.isoformat() if isinstance(v, (date, datetime)) else v}"
        for k, v in params.items() if v not in (None, "")
    )
    sheet.append([styled(
        f"{stamp}    generated {datetime.now():%Y-%m-%d %H:%M}",
        font=Font(size=9, italic=True, color="777777"))])
    sheet.append([])
    sheet.append([styled(c.header, font=head_font, fill=head_fill,
                         alignment=centred) for c in report.columns])

    # Totals are accumulated on the way past rather than summed afterwards:
    # afterwards would mean a second walk of every row, and the point of this
    # function is to touch each one once.
    totals = {c.key: 0.0 for c in report.columns if c.total}
    for row in rows:
        line = []
        for column in report.columns:
            value = row.get(column.key)
            if column.kind in ("money", "number", "percent") and value is not None:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    pass
            if column.key in totals:
                try:
                    totals[column.key] += float(row.get(column.key) or 0)
                except (TypeError, ValueError):
                    pass
            cell = styled(value, border=Border(bottom=thin))
            if column.kind == "money":
                cell.number_format = money_format
            elif column.kind == "percent":
                cell.number_format = '0.0"%"'
            elif column.kind in ("date", "datetime"):
                cell.number_format = "yyyy-mm-dd"
            elif column.kind == "code":
                cell.alignment = left
            line.append(cell)
        sheet.append(line)

    if totals:
        double = Border(top=Side(style="double"))
        bold = Font(bold=True)
        line = []
        for i, column in enumerate(report.columns, start=1):
            if column.key in totals:
                cell = styled(round(totals[column.key], 2), font=bold,
                              border=double)
                cell.number_format = money_format
            elif i == 1:
                cell = styled("Total", font=bold)
            else:
                cell = styled(None)
            line.append(cell)
        sheet.append(line)

    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- defaults
def month_start() -> date:
    today = date.today()
    return today.replace(day=1)


def today() -> date:
    return date.today()


def days_ago(n: int) -> Callable[[], date]:
    return lambda: date.today() - timedelta(days=n)
