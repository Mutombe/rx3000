"""A bag the dispensary has already sent to the till.

THE FAULT THIS EXISTS FOR

Measured on the live estate, 194 sales were awaiting payment and 11 pairs of
them were the same bag rung up twice - same patient, same total, same day. The
counter had been seeing it for weeks. Grouping them by the gap between one
copy and the next is the whole diagnosis, because the causes are different:

  under 2 seconds   4 pairs (36%)  one press that reached the server more than
                                   once. KUSANGAYA TSITSI has THREE copies, at
                                   09:12:32, :34 and :35, invoices 761, 762 and
                                   763, all from one person.
  1 to 60 minutes   6 pairs (55%)  rung again by hand. TASARIROONA MAKASI at
                                   10:18 and 10:47, five lines each time.
  over an hour      1 pair ( 9%)

Ten of the eleven pairs were the same cashier, so this is one person pressing
twice, not two people serving one patient.

AND IT IS NOT A COSMETIC DUPLICATE. `POST /prescriptions/{id}/dispense` moves
stock, writes register entries for controlled medicines, spends a repeat and
can raise a claim. Three copies of KUSANGAYA's bag took three lots off the
shelf for one patient who went home with one.

WHY A TIME WINDOW, AND WHY NOT ONLY A TIME WINDOW

`client_ref` already gives the till an idempotency key, and `pos_router` has
honoured it since it was written - but the FRONT END sends one only from the
offline queue, so an online press has never had one. Rather than ask every
caller to mint a key correctly, the duplicate is recognised from what it is:
the same script's items going to the till while the last lot is still unpaid.

Two mechanisms, because two causes:

  WITHIN `COLLAPSE_SECONDS`   the existing sale is returned, and nothing new
                              is created. A second press inside two minutes
                              cannot be a decision; it is the same decision
                              arriving twice, and the caller wants the result.

  AFTER IT                    a refusal that NAMES the sale already waiting,
                              which the dispenser can overrule by sending
                              `send_anyway`. A part-supply hours later IS a
                              real second bag, and a wall in front of it would
                              send somebody looking for a way round - see
                              `a-hold-is-a-prediction-not-a-rule`. So this
                              predicts, says what it found, and gets out of
                              the way when told to.

A PAID SALE IS NEVER IN THE WAY. The money having been taken is what makes a
second dispensing a real one - a repeat collected next month, a balance
supplied when stock came in. Only an unpaid bag blocks, and only for the items
it actually holds.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..models import Sale, SaleItem

#: Inside this, the same request is the same press and the first sale is the
#: answer. Two minutes rather than two seconds because the measured middle
#: band is a cashier who was TOLD the sale failed when it had not - the
#: `_filing_step` fault in `pos_router`, marks 57990786 and 58472785 on 14
#: November - and rang it again straight away. That retry wants the first
#: sale just as much as a double-click does.
COLLAPSE_SECONDS = 120

#: The states that mean money is still owed. `part_paid` counts: a part
#: payment leaves the bag on the awaiting-payment list, which is where the
#: duplicates were seen.
UNPAID = ("pending", "part_paid")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def waiting_for(db: Session, item_ids: list[int]) -> Sale | None:
    """The unpaid sale that already holds any of these script items.

    The newest one, where there is more than one - that is the copy the
    dispenser is most likely to be looking at, and on a shelf this deep the
    oldest would be a bag from weeks ago.
    """
    wanted = [int(i) for i in (item_ids or []) if i]
    if not wanted:
        return None
    return (db.query(Sale)
            .join(SaleItem, SaleItem.sale_id == Sale.id)
            .filter(Sale.status.in_(UNPAID),
                    SaleItem.prescription_item_id.in_(wanted))
            .order_by(Sale.created_at.desc())
            .first())


def _age(sale: Sale) -> float | None:
    """Seconds since it was rung up, or None where there is no timestamp.

    `created_at` can be naive, depending on how the row was written, and
    subtracting a naive datetime from an aware one raises. A duplicate is not
    worth a 500, so an unreadable timestamp is treated as old: the dispenser
    is asked rather than overruled.
    """
    when = getattr(sale, "created_at", None)
    if when is None:
        return None
    try:
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return (_now() - when).total_seconds()
    except Exception:                                      # noqa: BLE001
        return None


def is_the_same_press(sale: Sale) -> bool:
    """Whether this is the same press arriving again, rather than a decision."""
    age = _age(sale)
    return age is not None and 0 <= age <= COLLAPSE_SECONDS


def said(sale: Sale) -> str:
    """What the dispenser is told, when they are told anything.

    Names the sale, its size and its age, because "this looks like a
    duplicate" is not something a person can act on and "INV261100082, five
    lines, 149.00, rung up 28 minutes ago" is. No dash anywhere: where a
    figure is missing this says so in words.
    """
    lines = len(sale.items or [])
    total = sale.total
    age = _age(sale)
    if age is None:
        when = "and the time it was rung up was not recorded"
    elif age < 90:
        when = f"{int(age)} seconds ago"
    elif age < 5400:
        when = f"{round(age / 60)} minutes ago"
    else:
        when = f"{round(age / 3600)} hours ago"
    much = "its total was not recorded" if total is None else f"{float(total):,.2f}"
    return (f"This script is already at the till on {sale.sale_number}, "
            f"{lines} line{'' if lines == 1 else 's'}, {much}, "
            f"rung up {when} and not yet paid for. Sending it again would "
            f"take the stock off the shelf a second time. Send it anyway "
            f"only if this is a further supply.")
