"""A month's target, split across the shops that have to meet it.

ASKED FOR AS "TARGET DISBURSEMENT END OF MONTH"

One line on a list of nine, and the only one on it that is about a promise
rather than a measurement. What a group does at the end of a month is decide
what the next one is expected to bring in, and then say so shop by shop -
because "forty thousand" is a number for head office and the shop that takes
six per cent of the group's trade cannot act on it.

WHAT WAS THERE BEFORE

Seven `config` rows, one figure each, for the whole pharmacy:

    dispensary.target.turnover_month = 40000

That is right for a single-shop pharmacy and wrong in two separate ways for a
group. It grades the smallest shop against the largest shop's figure, and it
is REWRITTEN IN PLACE, so setting December's target destroys the record of
what November's was - and a month closed at ninety-four per cent of target
quietly becomes a month closed at ninety-four per cent of whatever the number
happens to be now.

THE SPLIT, AND WHY IT IS A PROPOSAL AND NOT AN ANSWER

A group total is divided by each shop's share of what the group actually took
over the three months before the one being planned. Not equally: four shops
taking 60/25/10/5 per cent of the trade given a quarter each is four targets
nobody believes, and a target nobody believes is not a control, it is a
number on a wall.

But it is a PROPOSAL. The arithmetic knows what each shop took and cannot
know that one of them is opening a second till in January, that another lost
its anchor prescriber in October, or that the third is being refitted. So the
split lands in a form, every figure in it is typed over, and what is saved is
what a person agreed to - marked `shared` where they accepted the split and
`typed` where they did not.

A shop with no trade behind it gets an equal share of what is left rather
than nought, because a new shop with a target of nought is a shop nobody is
asking anything of.

NOTHING IS OVERWRITTEN. Each month is its own set of rows, so last month's
promise survives this month's planning, which is the whole point of the
table.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Branch, BranchTarget, Sale, User
from . import config
from .dispensary_performance import TARGET_KEYS, TARGETS

#: Months of trade the split is weighed on. Three, because one month is a
#: month somebody was on leave and twelve is a year in which a shop opened.
LOOK_BACK = 3


def this_month() -> str:
    today = date.today()
    return "%04d-%02d" % (today.year, today.month)


def next_month(period: str = "") -> str:
    """The month after the one given, which at month end is the one being set."""
    year, month = _parse(period or this_month())
    return "%04d-%02d" % (year + (1 if month == 12 else 0),
                          1 if month == 12 else month + 1)


def _parse(period: str) -> tuple[int, int]:
    try:
        year, month = period.split("-")
        return int(year), max(1, min(12, int(month)))
    except Exception:
        today = date.today()
        return today.year, today.month


def _bounds(period: str) -> tuple[date, date]:
    year, month = _parse(period)
    return (date(year, month, 1),
            date(year, month, calendar.monthrange(year, month)[1]))


def shops(db: Session) -> list[Branch]:
    """Every open shop, in the order a person reads them."""
    return (db.query(Branch)
            .filter(Branch.active.is_(True))
            .order_by(Branch.name).all())


# ------------------------------------------------------------- what is set

def group_value(db: Session, key: str) -> float:
    """The pharmacy-wide figure, which is still where a single shop reads its
    target from and is what a group total starts at."""
    spec = TARGET_KEYS.get(key)
    if not spec:
        return 0.0
    return config.number(db, "dispensary.target.%s" % key, spec["seed"])


def rows_for(db: Session, period: str, key: str = "") -> list[BranchTarget]:
    query = db.query(BranchTarget).filter(BranchTarget.period_code == period)
    if key:
        query = query.filter(BranchTarget.key == key)
    return query.all()


def effective(db: Session, key: str, *, branch_id: int | None,
              period: str = "") -> tuple[float, str]:
    """The target this branch is graded against this month, and where it came from.

    A branch with its own row is graded against it. A branch without one falls
    back to the pharmacy-wide figure, and the caller is TOLD it fell back:
    "every shop is being graded against the same number" is a fact a scorecard
    must be able to say out loud, because it is usually a sign that nobody has
    done the month-end split yet.
    """
    period = period or this_month()
    if branch_id:
        row = (db.query(BranchTarget)
               .filter(BranchTarget.branch_id == int(branch_id),
                       BranchTarget.period_code == period,
                       BranchTarget.key == key).first())
        if row is not None:
            return float(row.value or 0.0), row.basis or "typed"
    return group_value(db, key), "group"


# ------------------------------------------------------------- the proposal

def _took(db: Session, period: str) -> dict[int, float]:
    """What each shop took over the months before the one being planned."""
    year, month = _parse(period)
    back = month - LOOK_BACK
    start_year, start_month = year, back
    while start_month < 1:
        start_month += 12
        start_year -= 1
    start = date(start_year, start_month, 1)
    through = _bounds(period)[0]     # up to, not including, the month planned
    day = func.date(Sale.created_at)
    rows = (db.query(Sale.branch_id, func.coalesce(func.sum(Sale.total), 0.0))
            .filter(day >= start, day < through)
            .filter(Sale.status.notin_(("void", "credited")))
            .group_by(Sale.branch_id).all())
    return {int(b): float(v or 0.0) for b, v in rows if b}


def propose(db: Session, *, period: str, key: str,
            total: float | None = None) -> dict:
    """Split a group total across the shops, by what each of them takes.

    Returns the whole shape the form needs: the total, each shop's share, its
    proposed figure, and what it is already set to - so the screen can show
    what is changing rather than only what it is about to be.
    """
    spec = TARGET_KEYS.get(key)
    if not spec:
        raise ValueError("There is no target called %r." % key)
    group = float(total if total is not None else group_value(db, key))
    branches = shops(db)
    took = _took(db, period)
    already = {r.branch_id: r for r in rows_for(db, period, key)}

    traded = {b.id: took.get(b.id, 0.0) for b in branches}
    turnover = sum(traded.values())

    # A PERCENTAGE TARGET IS NOT SHARED OUT, IT IS REPEATED.
    #
    # Splitting a 50% gross margin across four shops as 12.5% each is the
    # arithmetic working perfectly on a question nobody asked. Only the money
    # and the counts divide; a rate is the same promise at every counter.
    divides = spec["kind"] in ("money", "number") and not spec.get("ceiling")

    out = []
    untraded = [b for b in branches if traded.get(b.id, 0.0) <= 0.005]
    # What is left for the shops with no trade behind them, so a new shop is
    # asked for something rather than for nothing.
    spare = (group / max(1, len(branches))) if untraded else 0.0

    for b in branches:
        mine = traded.get(b.id, 0.0)
        if not divides:
            figure = group
            share = None
        elif turnover > 0.005 and mine > 0.005:
            share = mine / turnover
            # The untraded shops take their equal slice off the top, so the
            # shares still add to the total rather than over-committing it.
            figure = (group - spare * len(untraded)) * share
        else:
            share = 0.0
            figure = spare
        held = already.get(b.id)
        out.append({
            "branch_id": b.id,
            "branch": b.name,
            "code": b.code,
            "took": round(mine, 2),
            "share": round(share, 4) if share is not None else None,
            "proposed": round(figure, 2),
            "current": round(float(held.value), 2) if held else None,
            "basis": held.basis if held else None,
        })
    return {
        "period": period,
        "key": key,
        "label": spec["label"],
        "kind": spec["kind"],
        "hint": spec["hint"],
        "divides": divides,
        "group": round(group, 2),
        "measured_over": LOOK_BACK,
        "turnover_behind_it": round(turnover, 2),
        "branches": out,
        # Said rather than left to be worked out from the rows: a split made
        # with no trade behind it is an equal split wearing a formula's
        # clothes, and the screen has to be able to say so.
        "said": (
            "Shared out by what each shop took over the %d months before %s."
            % (LOOK_BACK, period) if turnover > 0.005 and divides
            else "No trade is recorded in the months before %s, so this is an "
                 "equal share. It is a starting point, not a measurement."
                 % period if divides
            else "A rate is the same promise at every counter, so this one is "
                 "not divided: every shop carries the whole figure."),
    }


# ------------------------------------------------------------- what is kept

def save(db: Session, *, period: str, key: str, values: dict,
         user_id: int | None = None, group: float | None = None,
         basis: str = "shared") -> list[dict]:
    """Write one month's figures. `values` is {branch_id: figure}.

    A branch whose figure is blank or absent is LEFT ALONE rather than set to
    nought, because "I did not type anything for Borrowdale" and "Borrowdale
    is expected to take nothing" are different statements and only one of them
    should ever reach a scorecard.
    """
    if key not in TARGET_KEYS:
        raise ValueError("There is no target called %r." % key)
    known = {b.id for b in shops(db)}
    now = datetime.utcnow()
    for raw_id, raw_value in (values or {}).items():
        try:
            branch_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if branch_id not in known:
            continue
        if raw_value in (None, ""):
            continue
        try:
            figure = float(raw_value)
        except (TypeError, ValueError):
            continue
        row = (db.query(BranchTarget)
               .filter(BranchTarget.branch_id == branch_id,
                       BranchTarget.period_code == period,
                       BranchTarget.key == key).first())
        if row is None:
            row = BranchTarget(branch_id=branch_id, period_code=period, key=key)
            db.add(row)
        row.value = round(figure, 2)
        row.basis = basis
        row.group_value = round(float(group), 2) if group is not None else None
        row.set_by_id = user_id
        row.set_at = now
    db.commit()
    return current(db, period=period, key=key)


def carry_forward(db: Session, *, period: str, key: str,
                  user_id: int | None = None) -> list[dict]:
    """Last month's figures, kept for this one.

    The commonest month end of all: nothing has changed, and typing eight
    numbers again to say so is how month-end planning stops happening.
    """
    year, month = _parse(period)
    before = "%04d-%02d" % (year - (1 if month == 1 else 0),
                            12 if month == 1 else month - 1)
    was = {r.branch_id: float(r.value or 0.0) for r in rows_for(db, before, key)}
    if not was:
        raise ValueError("Nothing was set for %s, so there is nothing to carry "
                         "into %s." % (before, period))
    return save(db, period=period, key=key, values=was, user_id=user_id,
                basis="carried")


def current(db: Session, *, period: str, key: str = "") -> list[dict]:
    """What is set for this month, shop by shop, including the shops that have
    nothing set - which is the half of the answer a list of rows cannot give."""
    held = {(r.branch_id, r.key): r for r in rows_for(db, period, key)}
    keys = [TARGET_KEYS[key]] if key else TARGETS
    who = {u.id: u.full_name or u.username
           for u in db.query(User).all()} if held else {}
    out = []
    for b in shops(db):
        for spec in keys:
            row = held.get((b.id, spec["key"]))
            out.append({
                "branch_id": b.id, "branch": b.name, "code": b.code,
                "key": spec["key"], "label": spec["label"],
                "kind": spec["kind"],
                "value": round(float(row.value), 2) if row else None,
                "basis": row.basis if row else None,
                "set_by": who.get(row.set_by_id) if row else None,
                "set_at": row.set_at.isoformat() if row and row.set_at else None,
                # THE GROUP'S OWN FIGURE, BESIDE EACH SHOP'S, so a reader can
                # see at a glance that nobody has done the split - every shop
                # showing the same number as the group is exactly what that
                # looks like.
                "group": round(group_value(db, spec["key"]), 2),
            })
    return out


def month_summary(db: Session, *, period: str = "") -> dict:
    """What has and has not been set for a month, in one answer.

    The question the hub card asks: is this month planned, and do the shops'
    figures add up to the group's. A split that does not add up is not a
    rounding complaint - it is somebody having typed over two shops and left
    the other six carrying the original share.
    """
    period = period or this_month()
    rows = current(db, period=period)
    by_key: dict[str, dict] = {}
    for row in rows:
        held = by_key.setdefault(row["key"], {
            "key": row["key"], "label": row["label"], "kind": row["kind"],
            "group": row["group"], "set": 0, "shops": 0, "total": 0.0,
        })
        held["shops"] += 1
        if row["value"] is not None:
            held["set"] += 1
            held["total"] = round(held["total"] + row["value"], 2)

    keys = list(by_key.values())
    money_keys = [k for k in keys
                  if TARGET_KEYS[k["key"]]["kind"] in ("money", "number")
                  and not TARGET_KEYS[k["key"]].get("ceiling")]
    planned = sum(1 for k in keys if k["set"] and k["set"] == k["shops"])
    shops_now = len(shops(db))
    return {
        "period": period,
        "shops": shops_now,
        "measures": len(keys),
        "planned": planned,
        "keys": keys,
        # The headline, in words. See `never a dash`: a month nobody has
        # planned says so rather than showing zeroes.
        "said": ("Nothing has been set for %s yet, so every shop is being "
                 "graded against the pharmacy's own figure." % period
                 if planned == 0
                 else "%d of %d measures are set for every shop."
                      % (planned, len(keys))),
        "adds_up": all(
            abs(k["total"] - k["group"]) < max(1.0, k["group"] * 0.01)
            for k in money_keys if k["set"] == k["shops"] and k["shops"]),
    }
