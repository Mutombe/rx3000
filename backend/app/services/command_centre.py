"""The one screen an owner opens first, answering what to do about today.

A dashboard of counts is a dashboard nobody reads twice. "Fourteen low stock
lines" is a fact; it becomes a decision only when it says what those lines are
worth and what happens if nothing is done. So every figure here is either money
or leads to money, and every one of them is attached to the screen that can act
on it.

Four questions, in the order an owner actually asks them:

  **Is today better or worse?**  Takings against the same day last week, not
  against nothing. A number with no comparison cannot be good or bad.

  **Which shop is working?**  Sales by branch, side by side, with the margin —
  because the branch taking the most money is not always the one earning it.

  **What am I losing without seeing it?**  The repeat book: what fell due, what
  was captured, and what the gap is worth. A repeat that was not filled leaves
  no record anywhere, so this is the only place it appears.

  **What is my money doing?**  Owed to us and by us, and how much of what is
  owed is late enough to be at risk.

  **How much are we actually making?**  Gross profit and margin at the cost
  frozen on each sale, which is a different question from what was taken. A
  fortnight that took ninety thousand on twenty per cent and one that took it
  on thirty-five are not the same business.

  **What is the stock doing?**  What moved, what it earned per dollar held,
  and what has stopped being money. Dead stock appears on no statement.

  **Who is doing the work?**  Takings and customers off whose sale it was,
  scripts off who dispensed them, never added together. Two facts about what
  happened - not a ranking of people.

Assembled from the services that already answer each of these, rather than
recomputing them here. Two screens giving different answers to the same
question is worse than one screen that is a little slower.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from .. import portable_sql
from ..models import Dispensing, Product, Sale, SaleItem, StockBatch, User
from . import branch_scorecard, movement, repeat_performance


def _money(v) -> float:
    return round(float(v or 0.0), 2)


def _drawers(branches: list[dict]) -> dict:
    """Every counted drawer in the group, added up the honest way."""
    counted = sum(b["cashup"]["shifts_counted"] or 0 for b in branches)
    exact = sum(b["cashup"]["exact"] or 0 for b in branches)
    over = round(sum(b["cashup"].get("over", 0.0) for b in branches), 2)
    short = round(sum(b["cashup"].get("short", 0.0) for b in branches), 2)
    out_by = round(sum(b["cashup"]["total_variance"] or 0.0
                       for b in branches), 2)
    worst = max(branches,
                key=lambda b: b["cashup"]["total_variance"] or 0.0,
                default=None)
    return {
        "counted": counted,
        "exact": exact,
        "out_by": out_by,
        "over": over,
        "short": short,
        "net": round(over - short, 2),
        # NONE, NOT NOUGHT, where nothing has been counted. A shop whose
        # tills have not been cashed up has not balanced perfectly; nobody
        # has looked, and those are different states.
        "accuracy": round(100.0 * exact / counted, 1) if counted else None,
        "worst_branch": (worst or {}).get("branch")
            if worst and (worst["cashup"]["total_variance"] or 0) > 0.005 else None,
        "worst_value": round((worst or {}).get("cashup", {})
                             .get("total_variance", 0.0) or 0.0, 2)
            if worst else 0.0,
        "said": (
            "No drawer has been counted in this window, so nothing here says "
            "the money is right - only that nobody has checked."
            if not counted else
            "Every counted drawer balanced to the cent."
            if out_by < 0.005 else
            "%d of %d counted drawers balanced to the cent. The rest are out "
            "by %.2f in total: %.2f over and %.2f short."
            % (exact, counted, out_by, over, short)),
    }


def _trend(now: float, before: float) -> dict:
    """This period against the last, said as a direction and a share.

    `None` where there is nothing to compare against: a first week in business
    has no trend, and rendering one as "+100%" is a number somebody could act
    on wrongly.
    """
    if before <= 0.005:
        return {"change": None, "direction": "flat", "was": _money(before)}
    change = round((now - before) / before, 4)
    return {
        "change": change,
        "direction": "up" if change > 0.02 else "down" if change < -0.02 else "flat",
        "was": _money(before),
    }


def _earned(db: Session, since: date, days: int) -> dict:
    """What was made on what was sold, and on whose cost figure.

    WHY THIS IS NOT TAKEN FROM `movement`. That service answers the same
    question and answers it the right way: it costs a line at
    `SaleItem.unit_cost`, the cost FROZEN when the line sold, because a
    product's cost price changes every time stock is bought and last month's
    margin computed from this month's cost is confidently wrong.

    On this estate that column was never filled in. Three sale lines of
    seventy thousand three hundred and eight carry a cost - 0.0% - because
    the sales were imported and the importer did not write it. So
    `movement` finds revenue, finds no cost, and reports a gross margin of
    100.0 on every window. That is not a missing figure, which a reader
    forgives; it is a confident wrong one, which a reader acts on.

    SO THE COST FALLS BACK, AND THE SCREEN IS TOLD THAT IT DID. Where the
    line carries its own cost that is used. Where it does not, the product's
    cost today stands in - 2,341 of 2,408 active products have one. The
    share of revenue resting on the fallback is returned as `at_todays_cost`
    so the page can say so in words. A margin built on today's prices for a
    fortnight that sold at last month's is an estimate, and an estimate
    labelled as one is worth having; an estimate dressed as a measurement is
    not.

    EX-VAT ON BOTH SIDES. `line_total` carries VAT and `unit_cost` does not,
    so dividing one by the other inflates the margin by the VAT rate before
    anything else goes wrong. Revenue is taken back to ex-VAT at the line's
    own `vat_rate` rather than at a constant, because the rate differs by
    line and a dispensary sells both.
    """
    start = datetime.combine(since, datetime.min.time())
    before = datetime.combine(since - timedelta(days=days), datetime.min.time())

    # The quantity that stayed sold. A line returned in full earned nothing
    # and cost nothing, and counting it both ways is how a margin survives a
    # bad week on paper.
    kept = SaleItem.quantity - func.coalesce(SaleItem.quantity_returned, 0)
    # Ex-VAT, at the line's own rate.
    net = (SaleItem.line_total
           / (1.0 + func.coalesce(SaleItem.vat_rate, 0.0)))
    # Pro-rated where part of the line came back.
    share = case((SaleItem.quantity > 0,
                  net * kept / SaleItem.quantity), else_=0.0)
    frozen = func.coalesce(func.nullif(SaleItem.unit_cost, 0), 0.0)
    fallback = func.coalesce(func.nullif(Product.average_cost, 0),
                             Product.cost_price, 0.0)
    unit = case((frozen > 0, frozen), else_=fallback)

    rows = (
        db.query(
            case((Sale.created_at >= start, 1), else_=0).label("half"),
            func.coalesce(func.sum(share), 0.0),
            func.coalesce(func.sum(unit * kept), 0.0),
            # How much of the revenue is costed at a frozen figure, so the
            # rest can be named as an estimate.
            func.coalesce(
                func.sum(case((frozen > 0, share), else_=0.0)), 0.0),
            func.count(SaleItem.id))
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .filter(Sale.status == "paid", Sale.created_at >= before)
        .group_by("half")
        .all())

    halves = {int(h): (_money(rev), _money(cost), _money(sure), int(n))
              for h, rev, cost, sure, n in rows}
    now_rev, now_cost, now_sure, lines = halves.get(1, (0.0, 0.0, 0.0, 0))
    was_rev, was_cost, _, _ = halves.get(0, (0.0, 0.0, 0.0, 0))

    profit = round(now_rev - now_cost, 2)
    was_profit = round(was_rev - was_cost, 2)
    margin = round(100.0 * profit / now_rev, 1) if now_rev else None
    # The share resting on today's cost rather than the sale's own.
    at_todays = (round(100.0 * (now_rev - now_sure) / now_rev, 1)
                 if now_rev else None)

    if not lines:
        said = "Nothing was sold in this window, so there is nothing to earn."
    elif at_todays is None:
        said = "Nothing was sold in this window, so there is nothing to earn."
    elif at_todays >= 99.5:
        said = (f"Every line in this window is costed at today's buying "
                f"price - none of them recorded what they cost when they "
                f"sold - so {margin}% is an estimate of the margin, not a "
                f"measurement of it.")
    elif at_todays >= 0.5:
        said = (f"{at_todays}% of this window's takings are costed at "
                f"today's buying price rather than the price at the time, "
                f"so {margin}% is close rather than exact.")
    else:
        said = (f"Every line carries what it cost when it sold, so {margin}% "
                f"is measured rather than estimated.")

    return {
        "revenue": now_rev,
        "cost": now_cost,
        "profit": profit,
        "margin": margin,
        "lines": lines,
        "at_todays_cost": at_todays,
        # THE SENTENCE HAS TO FINISH. `Move` on the page renders
        # "against {compared_with}", so a trend without one reads "12%
        # against " and trails off into a blank - which is the one thing
        # this product does not do with a missing value.
        "trend": {**_trend(profit, was_profit),
                  "compared_with": f"the {days} days before"},
        "said": said,
    }


def _people(db: Session, since: date, days: int,
            upto: date | None = None) -> dict:
    """Who is doing the work, and how much of it.

    TWO ATTRIBUTIONS, NEVER ADDED TOGETHER. `whose_sale` in
    `dispensary_performance` sets out why at length, and the same rule holds
    here: the money and the customers come off WHOSE SALE IT WAS
    (`cashier_id`, one sale one owner) and the scripts off WHO DISPENSED THEM
    (`Dispensing.dispensed_by_id`). Credit a dispensary sale to both the till
    operator who rang it up and the pharmacist who dispensed a line on it and
    one sale is counted twice, the per-person figures stop summing to the
    day, and the page's own headline no longer equals its parts.

    So a person has two figures and the screen says which is which. Somebody
    who serves all day and dispenses nothing is a till operator, not an idle
    pharmacist, and the shape of the pair is the thing worth reading.

    THIS IS NOT A LEAGUE TABLE AND MUST NOT BE READ AS ONE. A dispenser on
    the ward round, a locum covering two days of a fortnight and the person
    who was on the one Saturday the shop was quiet all produce a low number
    for reasons that are not performance. The figures say what happened;
    they do not say who is any good. `days_on` is carried for exactly that
    reason - it is the first thing that explains a small total.
    """
    start = datetime.combine(since, datetime.min.time())
    # AND AN END, which this never had. `created_at >= start` alone means
    # "from then until whenever", so once the Command Centre started anchoring
    # its window on the last day that took money, the people panel silently
    # went on counting everything after that window as well - a per-person
    # figure that does not belong to the period the page says it is showing.
    stop = (datetime.combine(upto, datetime.max.time()) if upto else None)

    # Sales, takings and days worked, off whose sale it was.
    sold = dict()
    rows = (
        db.query(Sale.cashier_id,
                 func.count(Sale.id),
                 func.coalesce(func.sum(Sale.total), 0.0),
                 func.count(func.distinct(func.date(Sale.created_at))))
        .filter(Sale.status == "paid", Sale.created_at >= start,
                *( [Sale.created_at <= stop] if stop else [] ),
                Sale.cashier_id.isnot(None))
        .group_by(Sale.cashier_id)
        .all())
    for who, n, value, on in rows:
        sold[int(who)] = {"sales": int(n or 0), "takings": _money(value),
                          "days_on": int(on or 0)}

    # Scripts, off who dispensed them. A separate query because it is a
    # separate fact about a different table, not a second column of the one
    # above.
    dispensed = dict()
    rows = (
        db.query(Dispensing.dispensed_by_id, func.count(Dispensing.id))
        .filter(Dispensing.dispensed_at >= start,
                *( [Dispensing.dispensed_at <= stop] if stop else [] ))
        .group_by(Dispensing.dispensed_by_id)
        .all())
    for who, n in rows:
        if who:
            dispensed[int(who)] = int(n or 0)

    everyone = set(sold) | set(dispensed)
    if not everyone:
        return {"people": [], "said": "Nobody has rung up a sale or "
                                      "dispensed anything in this window."}

    names = {u.id: (u.full_name or u.username)
             for u in db.query(User).filter(User.id.in_(everyone)).all()}

    people = []
    for who in everyone:
        mine = sold.get(who, {"sales": 0, "takings": 0.0, "days_on": 0})
        scripts = dispensed.get(who, 0)
        on = mine["days_on"]
        people.append({
            "user_id": who,
            # A person who has left still did the work, and a figure against
            # "Unknown" is a figure nobody can act on.
            "who": names.get(who) or f"User {who}",
            "sales": mine["sales"],
            "takings": mine["takings"],
            "scripts": scripts,
            "days_on": on,
            # Per day ON, not per day in the window. Somebody who worked four
            # of fourteen days is not a quarter as productive as somebody who
            # worked all of them, and dividing by the window says they are.
            "takings_a_day": round(mine["takings"] / on, 2) if on else None,
            "scripts_a_day": round(scripts / on, 1) if on else None,
        })
    people.sort(key=lambda r: (-r["takings"], -r["scripts"], r["who"]))

    busiest = people[0]
    took = round(sum(r["takings"] for r in people), 2)
    scripts = sum(r["scripts"] for r in people)
    sales = sum(r["sales"] for r in people)

    # THE SENTENCE IS BUILT FROM WHAT IS TRUE, not from one figure being
    # non-zero. Choosing it on takings alone said "none of them rang up a
    # sale" about somebody with three sales to their name, because those
    # three sales came to nothing - which is a fact about the sale totals
    # and not about whether anybody served anybody.
    head = (f"{len(people)} person" if len(people) == 1
            else f"{len(people)} people")
    if took:
        said = (f"{head} served a customer or dispensed something. "
                f"{busiest['who']} took the most, {busiest['takings']:,.2f} "
                f"over {busiest['days_on']} "
                f"day{'' if busiest['days_on'] == 1 else 's'} on.")
    elif sales:
        between = "" if len(people) == 1 else " between them"
        said = (f"{head} rang up {sales} "
                f"sale{'' if sales == 1 else 's'}{between} and they came to "
                f"nothing, so there is no money to attribute to anybody.")
    else:
        said = (f"{head} dispensed something and nobody rang up a sale in "
                f"this window.")

    return {
        "people": people,
        "days": days,
        "took": took,
        "scripts": scripts,
        "sales": sales,
        "said": said,
    }


def overview(db: Session, *, days: int = 14) -> dict:
    # THE WINDOW FOLLOWS THE TRADE, NOT THE CALENDAR.
    #
    # This anchored on `date.today()` and nothing else, so a pharmacy whose
    # last sale was four weeks ago opened the one screen that answers "how
    # much are we making" and read $0.00, under an empty chart, beside "no
    # branch took anything in this period". Measured on the CareXpress
    # snapshot on 02 Dec 2026: the most recent sale is 04 Nov, so every
    # headline on the page was nought and the page looked broken rather than
    # quiet. A screen that cannot tell "we sold nothing" from "you are
    # looking at the wrong fortnight" is not answering the question.
    #
    # So: ask when trade last happened. If the window the calendar gives has
    # none in it, move the window to end on that day and SAY SO - the page
    # prints the sentence under its title. It is not a control the user has
    # to find and set; the system knows the answer and works it out.
    today = date.today()
    anchored = None
    # THE LAST DAY THAT TOOK MONEY, not the last row written. Anchoring on
    # `max(created_at)` alone landed on 20 Sep, where the only three paid
    # sales on file total $0.00 - so the window moved and the page still read
    # nought, which is the worst of both: it had been told where the trade is
    # and went somewhere else. The last day with takings is 29 Aug, and the
    # fortnight before that holds about 1,700 sales.
    last_sale = (
        db.query(func.max(Sale.created_at))
        .filter(Sale.status == "paid", Sale.total > 0).scalar())
    if last_sale is not None:
        traded = (last_sale.date() if isinstance(last_sale, datetime)
                  else date.fromisoformat(str(last_sale)[:10]))
        if traded < today - timedelta(days=days - 1):
            anchored = traded
            today = traded

    since = today - timedelta(days=days - 1)
    prior = since - timedelta(days=days)

    # ---- takings, day by day, over twice the window ------------------------
    #
    # Twice, so the same length of time before it can be compared without a
    # second query. One grouped query for both halves.
    rows = (
        db.query(func.date(Sale.created_at).label("day"),
                 func.count(Sale.id),
                 func.coalesce(func.sum(Sale.total), 0.0))
        .filter(Sale.status == "paid",
                Sale.created_at >= datetime.combine(prior, datetime.min.time()))
        .group_by(func.date(Sale.created_at))
        .all())

    def as_date(v):
        return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])

    by_day = {as_date(d): (int(n), _money(v)) for d, n, v in rows if d}

    series, this_half, last_half = [], 0.0, 0.0
    for offset in range(days):
        when = since + timedelta(days=offset)
        count, value = by_day.get(when, (0, 0.0))
        this_half += value
        was = by_day.get(when - timedelta(days=days), (0, 0.0))[1]
        last_half += was
        series.append({
            "date": when,
            "sales": count,
            "value": value,
            # The same weekday a fortnight ago, so a Monday is compared with a
            # Monday. Comparing a Saturday with the Friday before it is how a
            # pharmacy convinces itself trade has collapsed every weekend.
            "before": was,
            "today": when == today,
        })

    todays = by_day.get(today, (0, 0.0))
    same_day_before = by_day.get(today - timedelta(days=7), (0, 0.0))

    # ---- what it earned, and what the stock did ----------------------------
    #
    # BOTH OFF `movement`, AND DELIBERATELY NOT RECOMPUTED HERE. It already
    # costs a line at the cost frozen on the sale rather than today's cost
    # price, and it already handles the trap that a dispensing with no sale
    # line behind it has a known quantity and an UNKNOWN price - costing
    # those at the product's average and leaving revenue at nothing read as a
    # 1.9 million loss on this very estate. Writing a second margin query
    # here is how two screens come to give different answers to the same
    # question.
    # `upto` so the stock panel reads the SAME fortnight as the headline
    # above it. Without it the two disagreed by three months and the page
    # said nineteen thousand came in and nothing moved to earn it.
    moved = movement.by_branch(db, days=days, upto=today)
    group = moved.get("group", {})

    # ---- which shop is working ---------------------------------------------
    board = branch_scorecard.scorecard(db, days=days, upto=today)
    branches = [{
        "branch_id": b["branch_id"],
        "branch": b["branch"],
        "value": b["sales"]["value"],
        "count": b["sales"]["count"],
        "average": b["sales"]["average"],
        # Cash-up accuracy is the one branch measure that is about people
        # rather than about trade, and the one an owner can do something about
        # this week.
        "cashup_accuracy": b["cashup"]["accuracy"],
        "variance": b["cashup"]["total_variance"],
        "over": b["cashup"].get("over", 0.0),
        "short": b["cashup"].get("short", 0.0),
        "scripts": b["dispensing"]["items"],
        "claims_recovered": b["claims"]["recovery"],
    } for b in board.get("branches", [])]
    branches.sort(key=lambda r: -r["value"])
    board_total = sum(b["value"] for b in branches)
    for b in branches:
        b["share"] = round(b["value"] / board_total, 4) if board_total > 0.005 else 0.0

    # ---- the repeat book ----------------------------------------------------
    repeats = repeat_performance.performance(db, days=days)

    # ---- money -------------------------------------------------------------
    owed_to_us = (
        db.query(func.coalesce(func.sum(Sale.total), 0.0))
        .filter(Sale.status.in_(("pending", "part_paid"))).scalar() or 0.0)
    owed_count = (db.query(func.count(Sale.id))
                  .filter(Sale.status.in_(("pending", "part_paid"))).scalar() or 0)

    # ---- the shelf ----------------------------------------------------------
    short = (
        db.query(func.count(Product.id),
                 func.coalesce(
                     # Per unit. `reorder_level` is compared against
                     # `quantity_on_hand`, which counts dispensable units,
                     # so the quantity beside it is units and the cost must
                     # be divided to match.
                     func.sum(
                         Product.cost_price
                         / portable_sql.at_least(Product.units_per_pack)
                         * Product.reorder_quantity), 0.0))
        .filter(Product.active,
                Product.quantity_on_hand <= Product.reorder_level).first())
    expiring = (
        db.query(func.count(StockBatch.id),
                 func.coalesce(func.sum(StockBatch.quantity_remaining
                                        * StockBatch.unit_cost), 0.0))
        .filter(StockBatch.quantity_remaining > 0,
                StockBatch.expiry_date <= today + timedelta(days=90),
                StockBatch.expiry_date >= today).first())

    return {
        "as_at": today,
        "days": days,
        # WHERE THE WINDOW ACTUALLY SITS, and whether it had to move.
        # `ends` is always the last day counted, so the page can name it
        # rather than saying "the last 14 days" and being wrong by a month.
        # `anchored` is the sentence, and it is null on the ordinary day -
        # a screen that explains itself when there is nothing to explain is
        # noise, and the counter stops reading the line that is always there.
        "ends": today.isoformat(),
        "anchored": (
            f"Nothing has been taken since {anchored:%d %b %Y}, so this is "
            f"the {days} days to then, not the {days} days to today."
            if anchored else None),
        "today": {
            "value": todays[1],
            "sales": todays[0],
            **_trend(todays[1], same_day_before[1]),
            "compared_with": "the same day last week",
        },
        "period": {
            "value": _money(this_half),
            **_trend(this_half, last_half),
            "compared_with": f"the {days} days before",
        },
        "series": series,
        "branches": branches,
        "repeats": {
            "due": repeats["due"],
            "due_value": repeats["due_value"],
            "captured": repeats["captured"],
            "captured_value": repeats["captured_value"],
            "lost": repeats["lost"],
            "lost_value": repeats["lost_value"],
            "value_loss_rate": repeats["value_loss_rate"],
            "on_time": repeats.get("on_time"),
            "on_time_rate": repeats.get("on_time_rate"),
            "due_today": repeats["due_today"],
            "due_today_value": repeats["due_today_value"],
            "split": repeats.get("loss_split", []),
            "average_value": repeats["average_value"],
        },
        "money": {
            "owed_to_us": _money(owed_to_us),
            "owed_to_us_count": int(owed_count),
            "claims_recovered": board.get("claims_recovery"),
        },
        # ---- WHAT THE DRAWERS ARE OUT BY --------------------------------
        #
        # Asked for by name. The branch table has carried a cash-up ACCURACY
        # percentage for a while, which answers "are they careful" and does
        # not answer "how much money is unaccounted for" - and the money
        # figure was computed by the scorecard and drawn nowhere.
        #
        # Three figures, never one. Over and short do not cancel: a till
        # forty over and another forty short is two mistakes worth eighty
        # dollars and a net of nought, and the net is the number that would
        # have been on the screen. `out_by` is the sum of the sizes, which is
        # the one that cannot flatter, and it is the headline.
        # HOW MUCH ARE WE MAKING - which is not what we took. A pharmacy
        # taking ninety thousand a fortnight on a twenty per cent margin is a
        # different business from one taking the same on thirty-five, and
        # turnover alone cannot tell them apart.
        # HOW MUCH ARE WE MAKING - and `_earned` says on whose cost figure,
        # because on this estate the answer is "today's", not the sale's.
        "earning": _earned(db, since, days),
        # WHAT STOCK IS MOVING, and what is not. Dead money is the leak
        # nobody sees: it does not appear on any statement, it is just
        # shelves that have stopped being money.
        # WHAT MOVED, AND WHAT IT EARNED. What is NOT here is what is
        # sitting still, and leaving it out is deliberate.
        #
        # `movement` reports `dead_money`, `held_at_cost` and `gmroi`, and on
        # this estate none of the three can be shown per branch or trusted as
        # a total:
        #
        #   PER BRANCH THEY ARE THE GROUP'S. `analyse` reads `on_hand` off
        #   `Product.quantity_on_hand`, which is the whole pharmacy's stock,
        #   while the profit beside it IS filtered to the branch. All three
        #   Care Xpress shops therefore reported dead money identical to the
        #   cent, and a branch's GMROI - profit per dollar held - is
        #   understated by however many branches there are.
        #
        #   THE TOTAL IS WRONG TOO, for a different reason that is not code.
        #   It came to 12,545,782, of which 5.5 million is one line:
        #   METOCLOPRAMIDE 10MG TABS 500S, on hand 292,648 packs - a hundred
        #   and forty six million tablets. That is one of the known pack-size
        #   disagreements, not a dispensary that has lost twelve million
        #   dollars.
        #
        # A figure that wrong on the screen an owner opens first is worse
        # than no figure, so this carries only what is sound: counts, and the
        # per-branch money that really is per branch.
        "stock": {
            "lines_moved": group.get("lines_moved"),
            "lines_stocked": group.get("lines_stocked"),
            "a_lines": group.get("a_lines"),
            "branches": [
                {"branch": b.get("branch"), "branch_id": b.get("branch_id"),
                 "profit": _money(b.get("profit")), "margin": b.get("margin"),
                 "lines_moved": b.get("lines_moved"),
                 "top": b.get("top", [])}
                for b in moved.get("branches", [])],
        },
        # ARE MY EMPLOYEES PRODUCTIVE - with the standing warning that this
        # is two facts about what happened, not a ranking of people.
        "people": _people(db, since, days, upto=today),
        "drawers": _drawers(board.get("branches", [])),
        "shelf": {
            "short_lines": int(short[0] or 0),
            "reorder_cost": _money(short[1]),
            "expiring_batches": int(expiring[0] or 0),
            "expiring_value": _money(expiring[1]),
        },
    }


def actions(overview_data: dict) -> list[dict]:
    """What to do about it, worth first.

    A dashboard's job is finished when somebody knows what to do next, so this
    ranks by money rather than by category. Everything here is derived from
    figures already on the page — nothing is computed twice, and nothing
    appears that the reader cannot see the basis for.
    """
    out: list[dict] = []
    r = overview_data["repeats"]
    shelf = overview_data["shelf"]
    money = overview_data["money"]

    # The repeat split names its own fix; carry those through rather than
    # inventing new wording for the same thing.
    for part in r.get("split", []):
        if part["value"] < 0.005 or part["reason"] == "still in hand":
            continue
        out.append({
            "what": f"{part['count']} repeat{'' if part['count'] == 1 else 's'} "
                    f"{part['reason']}",
            "worth": part["value"],
            "do": part["fix"],
            "to": "/repeats?tab=value",
            "tone": "bad" if part["reason"] == "cannot supply" else "warn",
        })

    if money["owed_to_us"] > 0.005:
        out.append({
            "what": f"{money['owed_to_us_count']} sale"
                    f"{'' if money['owed_to_us_count'] == 1 else 's'} dispensed "
                    f"and never settled",
            "worth": money["owed_to_us"],
            "do": "Chase them, or put them on account so they age where "
                  "somebody looks.",
            "to": "/money-owed",
            "tone": "warn",
        })

    if shelf["short_lines"]:
        out.append({
            "what": f"{shelf['short_lines']} line"
                    f"{'' if shelf['short_lines'] == 1 else 's'} at or below "
                    f"reorder level",
            "worth": shelf["reorder_cost"],
            "do": "Raise an order. What is not on the shelf cannot be "
                  "dispensed, and a repeat that cannot be supplied is the one "
                  "loss the pharmacy causes itself.",
            "to": "/orders",
            "tone": "warn",
        })

    if shelf["expiring_batches"]:
        out.append({
            "what": f"{shelf['expiring_batches']} batch"
                    f"{'' if shelf['expiring_batches'] == 1 else 'es'} expiring "
                    f"within 90 days",
            "worth": shelf["expiring_value"],
            "do": "Move it, return it, or write it off, the value falls to "
                  "nothing on a date that is already known.",
            "to": "/stock?tab=batches",
            "tone": "warn",
        })

    # A branch counting badly is money leaving the till, and it is the one item
    # here that is about people rather than about trade.
    for b in overview_data["branches"]:
        if b["variance"] and abs(b["variance"]) > 0.005:
            out.append({
                "what": f"{b['branch']} is out by {abs(b['variance']):,.2f} "
                        f"across its cash-ups",
                "worth": abs(b["variance"]),
                "do": "Read the shifts. A drawer that is never exactly right "
                      "is either a process nobody follows or a person worth "
                      "watching.",
                "to": "/shifts",
                "tone": "bad" if abs(b["variance"]) > 50 else "warn",
            })

    out.sort(key=lambda a: -a["worth"])
    return out
