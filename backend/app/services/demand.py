"""What a line will need, by when, and therefore what to buy.

WHAT THIS REPLACES

Reordering asked one question: is the count on the shelf at or below a number
somebody typed into the product record. That number is a min-max level, it is
the same in December as in June, it knows nothing about how long the wholesaler
takes, and nobody has revisited it since the line was created. Every other
system in this market works the same way, which is why the buying screens in
all of them are reports a person has to remember to run.

The pharmacy already holds the three things that make a level obsolete, and
none of them reached the order:

    what has actually been leaving the shelf      services/movement.py
    whether this month differs from a typical one services/seasonality.py
    how long this supplier actually takes         the orders already placed

So the question becomes "how much will have left the shelf by the time more of
it could arrive, and is that more than we hold". That is a forecast, and a
forecast has to be honest about which of its inputs it actually used.

FOUR DECISIONS WORTH ARGUING WITH

1.  THE HORIZON IS THE SUPPLIER'S, NOT A ROUND NUMBER. Cover is needed until
    the next delivery could arrive, which is this supplier's lead time plus
    however long until somebody next raises an order. A thirty day horizon
    over-buys from a wholesaler who delivers next day and starves a shop
    waiting three weeks on an import.

2.  A PROMISED REPEAT IS A FLOOR, NOT AN ADDITION. A repeat falling due in
    nine days for a named patient is a commitment rather than a forecast. The
    tempting thing is to add it to the forecast, and that double counts: those
    same repeats are already inside the history the run rate is measured from.
    So it raises the answer where the forecast is below it and changes nothing
    where the forecast already covers it.

3.  A SEASON NOBODY HAS SEEN TWICE IS NOT A SEASON. `seasonality` already
    refuses to call a month seasonal on one year's evidence, and this refuses
    to spend money on one. On an estate with sixteen months of history that
    means the seasonal input is inert, and the answer SAYS it is inert rather
    than quietly doing nothing — the machinery is right and the data is not
    there yet, and those are different states.

4.  STOCK ON ORDER IS STOCK. An order raised on Monday and not yet delivered
    is why Tuesday must not raise it again. Where the wholesaler has confirmed
    what they will actually send, that is what counts, because a confirmed
    sixty against an ordered hundred means forty still have to come from
    somewhere.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (GoodsReceipt, PrescriptionItem, Product, PurchaseOrder,
                      PurchaseOrderItem)
from . import levels, movement, seasonality

#: How long before somebody raises an order again. Cover has to last until the
#: delivery AFTER the next one could be ordered, or a line is short for the
#: whole gap between two order days.
REVIEW_DAYS = 7

#: Where a supplier has never delivered against an order, so there is nothing
#: to measure. A week is the common case in Harare for a line a wholesaler
#: stocks; an import is slower and will say so once it has been bought once.
DEFAULT_LEAD_DAYS = 7

#: Deliveries behind this are not a lead time, they are an anecdote.
ORDERS_FOR_A_LEAD_TIME = 2

#: How far back the run rate is measured. Ninety days is four buying cycles on
#: most lines: long enough that one quiet fortnight does not halve the answer,
#: short enough that a line the shop has stopped selling stops being ordered.
HISTORY_DAYS = 90


def _lead_days(db: Session) -> dict[int, float]:
    """How long each supplier actually takes, from the orders already placed.

    Per SUPPLIER rather than per line, deliberately. A wholesaler's van does
    not come sooner for amoxicillin than for paracetamol; what differs by line
    is whether they had it, and that is a fill rate, which `sourcing` reports
    and this does not need.

    Measured to the GOODS RECEIPT rather than to the order's own `received_at`,
    because an order is marked received by a person and a receipt is booked
    against stock arriving. Where both exist they agree; where they differ the
    stock is the fact.
    """
    rows = (
        db.query(PurchaseOrder.supplier_id,
                 PurchaseOrder.created_at,
                 func.min(GoodsReceipt.received_at))
        .join(GoodsReceipt, GoodsReceipt.order_id == PurchaseOrder.id)
        .filter(PurchaseOrder.created_at.isnot(None))
        .group_by(PurchaseOrder.id, PurchaseOrder.supplier_id,
                  PurchaseOrder.created_at)
        .all())

    seen: dict[int, list[float]] = defaultdict(list)
    for supplier_id, placed, arrived in rows:
        if not supplier_id or not placed or not arrived:
            continue
        days = (arrived - placed).days
        # A delivery that reads as arriving before it was ordered is a date
        # somebody typed, not a lead time.
        if 0 <= days <= 120:
            seen[supplier_id].append(float(days))

    out: dict[int, float] = {}
    for supplier_id, days in seen.items():
        if len(days) < ORDERS_FOR_A_LEAD_TIME:
            continue
        # The median, for the same reason the seasonal index uses one: a single
        # delivery held up over a public holiday must not become the figure
        # every future order is padded by.
        days.sort()
        middle = len(days) // 2
        out[supplier_id] = (days[middle] if len(days) % 2
                            else (days[middle - 1] + days[middle]) / 2)
    return out


def _on_order(db: Session) -> dict[int, int]:
    """Units already bought and not yet on a shelf.

    Confirmed where the wholesaler has said what they will send, ordered where
    they have not. `quantity_confirmed` is nullable precisely so that "they
    have not answered" is not read as "they are sending nothing".
    """
    rows = (
        db.query(PurchaseOrderItem.product_id,
                 PurchaseOrderItem.quantity_ordered,
                 PurchaseOrderItem.quantity_confirmed,
                 PurchaseOrderItem.quantity_received)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.order_id)
        .filter(PurchaseOrder.status.in_(("draft", "sent")))
        .all())
    out: dict[int, int] = defaultdict(int)
    for product_id, ordered, confirmed, received in rows:
        coming = (confirmed if confirmed is not None else ordered) or 0
        still = max(0, int(coming) - int(received or 0))
        if still:
            out[product_id] += still
    return dict(out)


def _promised(db: Session, *, within_days: int) -> dict[int, int]:
    """Units already owed to a named patient inside the horizon.

    A repeat with a date on it is not a prediction. Counted in dispensable
    units, which is what the shelf is counted in: `quantity` on the script line
    is the prescribed figure.
    """
    horizon = date.today() + timedelta(days=max(0, within_days))
    rows = (
        db.query(PrescriptionItem.product_id, func.sum(PrescriptionItem.quantity))
        .filter(PrescriptionItem.next_repeat_date.isnot(None))
        .filter(PrescriptionItem.next_repeat_date <= horizon)
        .filter(PrescriptionItem.repeats_used < PrescriptionItem.repeats_allowed)
        .group_by(PrescriptionItem.product_id)
        .all())
    return {pid: int(n or 0) for pid, n in rows}


def _season_over(index: list, observed: list[int], confident: bool,
                 window_days: int) -> tuple[float | None, str]:
    """The multiplier for the months a horizon crosses, or nothing and why.

    A horizon of eleven days starting on 25 November is two thirds November and
    one third December, so the index is weighted by the days falling in each
    month rather than taken from whichever month it starts in.
    """
    if not confident:
        return None, ("the season was left out: no month of this line has been "
                      "seen in two different years yet")
    today = date.today()
    weight: dict[int, int] = defaultdict(int)
    for step in range(max(1, window_days)):
        weight[(today + timedelta(days=step)).month] += 1

    total = sum(weight.values())
    got = 0.0
    covered = 0
    for month, days in weight.items():
        value = index[month - 1] if 0 <= month - 1 < len(index) else None
        if value is None or not observed[month - 1]:
            continue
        got += float(value) * days
        covered += days
    if not covered:
        return None, "the season was left out: these months have never been seen"
    # Months with no observation are left at a typical month rather than
    # dragging the average to nothing.
    factor = (got + (total - covered) * 1.0) / total
    return round(factor, 2), ""


def for_branch(db: Session, *, branch_id: int | None = None,
               history_days: int = HISTORY_DAYS) -> dict[int, dict]:
    """Every active line, what it will need, and what to buy.

    One pass over the catalogue. Every input is fetched in bulk first, because
    the alternative is a query per line and this runs over a few thousand of
    them.
    """
    usage = movement.units_out(db, days=history_days, branch_id=branch_id)
    seasons = seasonality.monthly_index(db, branch_id=branch_id)
    lead = _lead_days(db)
    on_order = _on_order(db)

    # The widest horizon anybody could need, so repeats are counted once.
    widest = int(max([float(DEFAULT_LEAD_DAYS), *lead.values()])) + REVIEW_DAYS
    promised_all = _promised(db, within_days=widest)

    products = (db.query(Product)
                .filter(Product.active, Product.category != "airtime")
                .all())

    out: dict[int, dict] = {}
    for product in products:
        want = levels.for_product(db, product, branch_id)
        lead_days = lead.get(product.supplier_id or -1)
        lead_known = lead_days is not None
        if lead_days is None:
            lead_days = float(DEFAULT_LEAD_DAYS)
        window = int(round(lead_days)) + REVIEW_DAYS

        moved = float(usage.get(product.id, 0.0))
        rate = moved / max(1.0, float(history_days))
        from_rate = rate * window

        season = seasons.get(product.id)
        factor, withheld = (
            _season_over(season["index"], season["observed"],
                         season["confident"], window)
            if season else (None, "this line has no shape to its year yet"))
        forecast = from_rate * (factor or 1.0)

        # The floor. See decision 2 at the top of this file.
        promised = int(promised_all.get(product.id, 0))
        expected = max(forecast, float(promised))

        # A SHELF CANNOT HOLD LESS THAN NOTHING, AND A COUNT THAT SAYS IT DOES
        # MUST NOT BUY STOCK.
        #
        # Products are allowed to drift negative — a write off against a count
        # that was already wrong, an import that booked out more than it booked
        # in — and this estate has them. Taken at face value a count of minus
        # eighty-four adds eighty-four units to the order, which is money spent
        # on an error in a spreadsheet. It is read as nothing on the shelf, the
        # fact is carried out on the row, and the buyer is told rather than the
        # number being quietly repaired underneath them: the count is what
        # needs fixing, not the order.
        counted = int(product.quantity_on_hand or 0)
        on_hand = max(0, counted)
        coming = int(on_order.get(product.id, 0))
        short = expected - on_hand - coming

        out[product.id] = {
            "product_id": product.id,
            "product": product.name,
            "supplier_id": product.supplier_id,
            "window_days": window,
            "lead_days": round(lead_days, 1),
            "lead_known": lead_known,
            "run_rate_a_day": round(rate, 3),
            "moved_in_history": round(moved, 1),
            "from_rate": round(from_rate, 1),
            "season_factor": factor,
            "season_withheld": withheld,
            "promised": promised,
            "expected": round(expected, 1),
            "on_hand": on_hand,
            #: What the product record actually says, where that is below
            #: nothing. None when the count is sane, so a screen can show the
            #: warning only where there is one.
            "counted_below_nothing": counted if counted < 0 else None,
            "on_order": coming,
            "short": round(short, 1),
            "reorder_level": want.get("reorder_level") or 0,
            "max_level": want.get("max_level") or 0,
        }
    return out


def because(row: dict) -> str:
    """Why this line is on the list, in a sentence a buyer can argue with.

    Every number a decision rested on, named. A reorder nobody can argue with
    is one nobody trusts, and the first thing a buyer does with a suggested
    order is look for the line they think is wrong.
    """
    parts = []
    if row["moved_in_history"]:
        parts.append(f"{row['moved_in_history']:g} left the shelf in "
                     f"{HISTORY_DAYS} days")
    else:
        parts.append(f"nothing has left the shelf in {HISTORY_DAYS} days")
    parts.append(
        f"cover is wanted for {row['window_days']} days "
        + (f"({row['lead_days']:g} days is what this supplier actually takes, "
           f"plus {REVIEW_DAYS} until the next order)"
           if row["lead_known"] else
           f"(no delivery has been timed from this supplier, so "
           f"{DEFAULT_LEAD_DAYS} days is assumed, plus {REVIEW_DAYS} until the "
           f"next order)"))
    if row["season_factor"] and row["season_factor"] != 1.0:
        parts.append(f"these months run at {row['season_factor']:g} times a "
                     f"typical one")
    elif row["season_withheld"]:
        parts.append(row["season_withheld"])
    if row["promised"] and row["promised"] >= row["from_rate"]:
        parts.append(f"{row['promised']} are already promised to named "
                     f"patients in that time, which is more than the rate "
                     f"predicts, so that is the figure used")
    elif row["promised"]:
        parts.append(f"{row['promised']} are already promised to named "
                     f"patients, inside what the rate predicts")
    if row.get("counted_below_nothing") is not None:
        parts.append(f"the count on this line reads "
                     f"{row['counted_below_nothing']}, which a shelf cannot "
                     f"hold, so it is treated as empty and the count needs "
                     f"correcting")
    else:
        parts.append(f"{row['on_hand']} on the shelf")
    if row["on_order"]:
        parts.append(f"{row['on_order']} already on order")
    return "; ".join(parts) + "."
