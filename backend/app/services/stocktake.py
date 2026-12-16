"""What counting a pharmacy's shelves actually involves.

THE PROBLEM WITH STOCK TAKES IS NOT ACCURACY, IT IS COVERAGE.

Every pharmacy means to count. What happens instead is that the front shop -
which is easy, well lit, and in neat rows - gets counted every month, and the
back of the dispensary has not been counted since the shop opened. Nobody
decides this; it is just what happens when "do a stock take" is one button.

So the scope is the feature, and there are four dimensions to it, not two:

    THE DEPARTMENT      one aisle on a Tuesday.
    THE SHELF           the unit somebody physically walks.
    THE SCHEDULE        a controlled drug is not on the same cycle as
                        paracetamol. The controlled register has to tie to
                        the shelf and that is a weekly exercise where the
                        front shop is quarterly - so it is a scope, not
                        something a counter picks out by eye.
    HOW LONG SINCE      "nothing counted in ninety days". This is cycle
                        counting, and it is the only kind a busy pharmacy
                        keeps up, because it always points at the shelf that
                        has been ignored longest instead of the easy one.

AND THE SHEET IS THE PRODUCT.

Somebody is up a ladder with a pen. Whatever is on the screen, the count
happens on paper and is typed in afterwards - so a sheet that is not in
walking order, or that covers the whole catalogue when the count is one
department, or that prints the system's own figure next to the blank box, is
the whole feature failing. In order:

    BIN ORDER, NOT NAME ORDER. A sheet in alphabetical order is walked three
    times, because the shelf is not in alphabetical order.

    THE SCOPE, NOT THE CATALOGUE. A sheet of 4,000 lines handed to somebody
    counting one aisle is not a sheet, it is a reason to count from memory.

    BLIND BY DEFAULT. A counter who can see 40 printed beside the box writes
    40. That is not cynicism, it is what counting is: the eye finds the
    number it was given. The figure is available, because a manager
    reconciling afterwards needs it, but it is a decision somebody makes
    rather than the default.

    THE BATCHES AND THEIR EXPIRY DATES. A stock take is the only occasion
    anybody looks at every box on a shelf, so it is when out-of-date stock is
    found. A sheet that asks for one number per product throws that away.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import bins as bins_svc
from . import branches as branch_svc
from ..models import (Product, StockBatch, StockCategory, StockTake,
                      StockTakeBatch, StockTakeLine)

#: How near expiry a batch has to be before the sheet says so. A pharmacy
#: counting today wants to know what will be dead before the next count, and
#: a quarter is the usual gap between counts on a shelf that is not
#: controlled.
SHORT_DATED_DAYS = 90


# ---------------------------------------------------------------------------
#  Scope
# ---------------------------------------------------------------------------

def in_scope(db: Session, *, category: str = "", bin_name: str = "",
             schedule: str = "", stale_days: int = 0,
             branch_id: int | None = None):
    """The products a count with this scope is supposed to cover.

    Every dimension narrows; an empty one does not. All four empty is a full
    count of the active catalogue, which is what the screen implies by
    leaving the boxes alone.
    """
    query = db.query(Product).filter(Product.active)

    if bin_name:
        query = query.filter(func.lower(func.trim(Product.bin_location))
                             == bin_name.strip().lower())
    if category:
        # THE DEPARTMENT IS `category_id`, NOT `category`.
        #
        # This matched the text column alone. At CareXpress that column holds
        # exactly two values - `medicine` and `front_shop` - while the
        # department picker offers the twelve names in `stock_categories`,
        # which is what every product is actually filed under: 16,081 of
        # 17,407 carry a `category_id`, and DISPENSARY alone holds 2,817.
        #
        # So NOUGHT of the twelve departments on offer matched a single
        # product, and every count opened over a department covered nothing
        # at all. ST261200003 was opened over DISPENSARY and was empty on
        # arrival. That is the other half of "i press start stocktake, seems
        # like nothing is happening" - the count opened, correctly, over
        # nothing.
        #
        # Both are accepted, because the text column is what a jurisdiction
        # pack and the demonstration tenant fill in, and a pharmacy that
        # files by one must not lose the other.
        wanted = category.strip().lower()
        by_name = (db.query(StockCategory.id)
                   .filter(func.lower(func.trim(StockCategory.name)) == wanted))
        query = query.filter(
            Product.category_id.in_(by_name.subquery().select())
            | (func.lower(Product.category) == wanted))
    if schedule:
        # A RANGE, NOT A NUMBER. "Controlled" in Zimbabwe is the top of the
        # scale rather than one rung of it, and a count of the cabinet is a
        # count of everything in it. Written as a range so the scope survives
        # a jurisdiction pack that numbers its schedules differently.
        wanted = str(schedule).strip().lower()
        if wanted in ("controlled", "cabinet"):
            query = query.filter(Product.schedule >= 5)
        elif wanted.isdigit():
            query = query.filter(Product.schedule == int(wanted))

    if stale_days and int(stale_days) > 0:
        # NOT COUNTED SINCE. Measured off the last line that counted this
        # product in a take that was actually closed - a count somebody
        # abandoned is not evidence that the shelf was checked.
        cutoff = datetime.utcnow() - timedelta(days=int(stale_days))
        recent = (db.query(StockTakeLine.product_id)
                  .join(StockTake, StockTakeLine.stock_take_id == StockTake.id)
                  .filter(StockTake.status == "closed")
                  .filter(StockTakeLine.counted_at >= cutoff))
        if branch_id:
            recent = recent.filter(StockTakeLine.branch_id == branch_id)
        query = query.filter(~Product.id.in_(recent.subquery().select()))

    return query


def scope_of(take: StockTake) -> dict:
    """A take's own scope, as the service's keywords."""
    return {
        "category": take.scope_category or "",
        "bin_name": take.scope_bin or "",
        "schedule": take.scope_schedule or "",
        "stale_days": take.scope_stale_days or 0,
    }


def says(scope: dict) -> str:
    """The scope in words, for a heading and for the top of the sheet.

    In WORDS rather than as "Category: — / Bin: —". A sheet whose header
    reads as a form with nothing filled in tells the person holding it
    nothing about what they are supposed to be counting.
    """
    bits = []
    if scope.get("category"):
        bits.append(f"the {scope['category']} department")
    if scope.get("bin_name"):
        bits.append(f"shelf {scope['bin_name']}")
    if scope.get("schedule"):
        wanted = str(scope["schedule"]).lower()
        bits.append("the controlled cabinet" if wanted in ("controlled",
                                                           "cabinet")
                    else f"schedule {scope['schedule']}")
    if scope.get("stale_days"):
        bits.append(f"nothing counted in the last {scope['stale_days']} days")
    if not bits:
        return "every active line in the shop"
    return " and ".join(bits) if len(bits) < 3 \
        else ", ".join(bits[:-1]) + " and " + bits[-1]


# ---------------------------------------------------------------------------
#  The sheet
# ---------------------------------------------------------------------------

def _batches_for(db: Session, product_ids: list[int],
                 branch_id: int | None) -> dict[int, list[dict]]:
    """Every batch still holding stock, per product, in ONE query.

    Asked per product this was a round trip per line, and a sheet is hundreds
    of lines. The shape of the question is per product; the shape of the
    answer has to be per sheet.
    """
    if not product_ids:
        return {}
    query = (db.query(StockBatch)
             .filter(StockBatch.product_id.in_(product_ids))
             .filter(StockBatch.quantity_remaining > 0))
    if branch_id:
        query = query.filter(StockBatch.branch_id == branch_id)
    today = date.today()
    out: dict[int, list[dict]] = {}
    for batch in query.order_by(StockBatch.expiry_date.asc().nullslast()):
        days = ((batch.expiry_date - today).days
                if batch.expiry_date else None)
        out.setdefault(batch.product_id, []).append({
            "batch": batch.batch_number or "",
            "expires": batch.expiry_date.isoformat() if batch.expiry_date
                       else "",
            "left": int(batch.quantity_remaining or 0),
            # SAID IN WORDS, not left as a date for somebody on a ladder to
            # do arithmetic on. Three states, because "expired" and "nearly"
            # are different actions: one comes off the shelf now and the
            # other is a reason to push it to the front.
            "standing": ("no expiry recorded" if days is None
                         else "EXPIRED" if days < 0
                         else "short dated" if days <= SHORT_DATED_DAYS
                         else ""),
            "days": days,
        })
    return out


def sheet(db: Session, *, category: str = "", bin_name: str = "",
          schedule: str = "", stale_days: int = 0,
          branch_id: int | None = None, take: StockTake | None = None,
          blind: bool = True, with_batches: bool = True) -> dict:
    """What to walk, in the order somebody walks it.

    Works with or without an open count, which is the point: a pharmacy
    decides to count a department, prints the sheet, and walks it. Being made
    to open a session first in order to get a piece of paper is the kind of
    thing that makes people count from memory.
    """
    if take is not None:
        scope = scope_of(take)
        branch_id = take.branch_id
    else:
        scope = {"category": category, "bin_name": bin_name,
                 "schedule": schedule, "stale_days": stale_days}

    products = in_scope(db, branch_id=branch_id, **scope).all()
    counted = {l.product_id: l for l in (take.lines if take else [])}
    batches = (_batches_for(db, [p.id for p in products], branch_id)
               if with_batches else {})

    rows = []
    for product in products:
        line = counted.get(product.id)
        mine = batches.get(product.id, [])
        rows.append({
            "product_id": product.id,
            "product": f"{product.name} {product.strength or ''}".strip(),
            "stock_code": product.stock_code or "",
            "nappi_code": product.nappi_code or "",
            "bin": product.bin_location or "",
            "pack_size": product.pack_size or "",
            "schedule": product.schedule or 0,
            # WITHHELD UNLESS ASKED FOR. A counter who can see 40 printed
            # beside the box writes 40.
            "expected": (None if blind
                         else branch_svc.on_hand(db, product.id, branch_id)),
            "counted": line.counted if line else None,
            "variance": line.variance if line else None,
            "expired_units": (line.expired_units or 0) if line else None,
            "batches": mine,
            # The one thing a sheet should shout about, hoisted onto the line
            # so it survives a spreadsheet with no room for a sub-table.
            "expiry_warning": next(
                (f"{b['batch'] or 'a batch'} {b['standing'].lower()}"
                 f"{' ' + b['expires'] if b['expires'] else ''}"
                 for b in mine if b["standing"] in ("EXPIRED", "short dated")),
                ""),
        })

    # BIN ORDER. A sheet in alphabetical order is walked three times.
    rows.sort(key=lambda r: (bins_svc.sort_key(r["bin"]),
                             r["product"].upper()))
    done = sum(1 for r in rows if r["counted"] is not None)
    unbinned = sum(1 for r in rows if not r["bin"])

    return {
        "reference": take.reference if take else "",
        "scope": scope,
        "says": says(scope),
        "blind": blind,
        "branch_id": branch_id,
        "lines": rows,
        "expected_lines": len(rows),
        "counted_lines": done,
        "outstanding": len(rows) - done,
        "expiring": sum(1 for r in rows if r["expiry_warning"]),
        # SAID, not left for somebody to notice. A line with no shelf against
        # it cannot be walked to, and on a sheet in bin order it lands in a
        # heap at one end with no explanation.
        "unbinned": unbinned,
        "nothing": "" if rows else (
            "No active line matches that scope, so there is nothing to count "
            "and nothing to print. Widen it, or check whether these lines "
            "were retired."),
    }


# ---------------------------------------------------------------------------
#  Coverage - the question nobody was asking and should have been
# ---------------------------------------------------------------------------

def coverage(db: Session, *, branch_id: int | None = None,
             by: str = "bin") -> dict:
    """When each shelf, or each department, was last counted.

    THE SCREEN THIS PRODUCT DID NOT HAVE. Everything about stock taking was
    about the count in progress; nothing anywhere said which parts of the
    shop have not been counted. So the easy aisle was counted repeatedly and
    nobody could have known, because the information existed only as a list
    of past takes nobody cross-referenced against the shelves.

    Oldest first, deliberately: the top of this list is what to count next,
    and that is the only decision it exists to support.
    """
    field = Product.bin_location if by == "bin" else Product.category
    label = "shelf" if by == "bin" else "department"

    rows = (db.query(field, func.count(Product.id))
            .filter(Product.active)
            .group_by(field).all())

    last = (db.query(StockTakeLine.product_id,
                     func.max(StockTakeLine.counted_at))
            .join(StockTake, StockTakeLine.stock_take_id == StockTake.id)
            .filter(StockTake.status == "closed"))
    if branch_id:
        last = last.filter(StockTakeLine.branch_id == branch_id)
    when_counted = {pid: at for pid, at in last.group_by(
        StockTakeLine.product_id).all()}

    # Which products sit in which group, in one pass rather than a query per
    # group.
    where = {}
    for pid, group in db.query(Product.id, field).filter(Product.active).all():
        where.setdefault((group or "").strip(), []).append(pid)

    today = datetime.utcnow()
    out = []
    for group, lines in rows:
        name = (group or "").strip()
        ids = where.get(name, [])
        dates = [when_counted[i] for i in ids if i in when_counted]
        newest = max(dates) if dates else None
        age = (today - newest).days if newest else None
        out.append({
            "group": name,
            "label": name or f"no {label} recorded",
            "lines": int(lines or 0),
            "counted_lines": len(dates),
            "last_counted": newest.date().isoformat() if newest else "",
            "days_since": age,
            # NEVER A DASH. A shelf nobody has ever counted is not a shelf
            # counted nought days ago, and the difference is the entire point
            # of this screen.
            "says": ("never counted" if newest is None
                     else "counted today" if age == 0
                     else f"{age} days ago"),
            "never": newest is None,
            # Part-counted is its own state and the most misleading one: the
            # paperwork says the shelf was done.
            "partial": bool(dates) and len(dates) < int(lines or 0),
        })

    # Never-counted first, then oldest. The top of the list is what to count
    # next.
    out.sort(key=lambda r: (0 if r["never"] else 1,
                            -(r["days_since"] or 0), -r["lines"]))
    return {
        "by": by,
        "groups": out,
        "never": sum(1 for r in out if r["never"]),
        "stale": sum(1 for r in out
                     if r["days_since"] is not None and r["days_since"] > 90),
        "nothing": "" if out else (
            f"No {label} is recorded against any active line, so there is "
            f"nothing to measure coverage over yet."),
    }


# ---------------------------------------------------------------------------
#  Recounts
# ---------------------------------------------------------------------------

def batch_total(line: StockTakeLine) -> int:
    """What the batches on this line add up to."""
    return sum(int(b.counted or 0) for b in (line.batches or []))


def batch_standing(line: StockTakeLine) -> dict:
    """Do the batches account for the count, and what did they turn up?

    TWO ANSWERS TO "HOW MANY WERE ON THE SHELF" IS A FAULT, NOT A FIGURE.

    A line carries a total and may carry the batches that make it up. When
    they disagree, something was missed off a box or typed twice, and the
    only wrong thing to do is pick one silently. So this reports the gap and
    lets the screen say it; `line.counted` remains what the variance is
    posted from, because that is the figure somebody committed to.

    `expiring` is the point of counting by batch at all. A product total can
    tell you ten are missing. Only the batches can tell you that thirty of
    what IS there goes out of date in March, which is money still on the
    shelf and not yet lost - the one finding a count can act on in time.
    """
    rows = list(line.batches or [])
    counted = batch_total(line)
    today = date.today()
    expired = short = 0
    unknown = 0
    for b in rows:
        if b.stock_batch_id is None:
            unknown += int(b.counted or 0)
        if not b.expiry_date:
            continue
        days = (b.expiry_date - today).days
        if days < 0:
            expired += int(b.counted or 0)
        elif days <= SHORT_DATED_DAYS:
            short += int(b.counted or 0)
    gap = counted - int(line.counted or 0)
    return {
        "rows": len(rows),
        "counted": counted,
        "gap": gap,
        # SAID IN WORDS at the moment it can still be fixed, by the person
        # holding the boxes. A reconciliation discovered at close is a
        # reconciliation nobody can do.
        "says": ("" if not rows or gap == 0 else
                 f"The batches add up to {counted}, and the count says "
                 f"{int(line.counted or 0)}. "
                 + ("A box has been left off." if gap < 0
                    else "A box has been counted twice, or the total is low.")),
        "expired_units": expired,
        "short_dated_units": short,
        "unrecorded_units": unknown,
    }


def needs_recount(line: StockTakeLine, threshold: float) -> bool:
    """Whether this line's difference is big enough to be worth counting again.

    A RECOUNT IS THE CONTROL, AND IT WAS MISSING. A variance went straight
    from one person's first count to a posted stock movement behind a
    password - so a mistyped 400 for 40 adjusted the shelf by 360 units and
    the only evidence was a step-up somebody had already given.

    Counting again is cheap, costs one walk back to the shelf, and catches
    almost every data-entry error there is. Measured in money rather than
    units, because 2 units of one thing and 2 units of another are not the
    same event.

    A threshold of nought means nothing is held, which is what this product
    did before and stays the default. `a hold is a prediction, not a rule`:
    this decides what is QUEUED, never what is allowed.
    """
    if threshold <= 0:
        return False
    if line.recounted_at is not None:
        return False
    return abs(line.variance) * (line.unit_cost or 0.0) > threshold
