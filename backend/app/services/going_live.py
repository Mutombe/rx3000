# -*- coding: utf-8 -*-
"""Which of this shop's history is real trading, and which was rehearsal.

WHY THIS IS ONE MODULE AND NOT A FLAG ON EVERY ROW

A pharmacy learns this software before it trades on it. Staff ring up
fictional baskets to practise the till, a trainer dispenses to a made-up
patient, somebody puts a claim through a funder's sandbox. Every one of those
lands in the same tables as the real thing, because it *is* the same software.
So on the morning the doors open, the shop's own history is mostly rehearsal
and nothing anywhere says so.

Care Xpress went live on 14 November 2026 with about 45,000 practice sales
behind it. Sixteen rehearsal bags were sitting in the awaiting-payment queue -
$660 of money no cashier could ever collect, offered to all three counters,
every day, indefinitely. A takings report for "this month" averaged one real
morning against a fortnight of training. Neither was a fault in the report:
both were the report faithfully adding up two different kinds of row.

The fix is ONE RECORDED MOMENT per shop, `Pharmacy.went_live_at`, and
everything else derived from it. Not a column on sales, dispensings, claims,
shifts, stock movements and audit rows - that is six backfills that can only
guess, and a seventh next month. A single moment answers it for every table
that carries a date, including rows written long before anybody thought to
ask, and including the ones written tomorrow.

NULL IS NOT "ALL REHEARSAL"

A shop that has never recorded going live is read as entirely real. That is
what every pharmacy on this system was the day before this existed, and a
column must not rewrite anybody's history merely by appearing. The question
this module answers is therefore not "is this row real" but "do we KNOW this
row predates trading", and the honest answer is usually no.

WHAT CALLERS DO WITH IT

Two different things, and they must not be confused:

* **The till's queue hides pre-live bags.** Money that cannot be collected is
  not a job of work, and leaving it there is how a counter learns to ignore
  its own queue.
* **Histories and reports KEEP pre-live rows and say what they are.** A
  dispensing that happened is a fact about a shelf, and hiding it would make
  the stock on hand unexplainable. So it is shown, and labelled, in words -
  never silently mixed, and never a dash.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from .. import models

#: What a screen says about a row that predates trading. One sentence, used
#: everywhere, so the product says it the same way on every screen.
SAID = "before this pharmacy went live"

#: The longer form, for a report's own note where there is room to explain why
#: a figure is smaller than somebody expected.
EXPLAINED = (
    "Rows from before this pharmacy went live are kept and marked. They are "
    "training and setup entries rather than trade, so they are left out of "
    "the figures this report totals."
)


def went_live_at(db: Session, pharmacy_id: int | None) -> datetime | None:
    """The moment this shop started trading, or None if nobody has said.

    Reads the pharmacy row rather than taking a cached value, because this is
    asked once per request at most and a stale answer here mislabels money.
    """
    if not pharmacy_id:
        return None
    shop = db.get(models.Pharmacy, int(pharmacy_id))
    return getattr(shop, "went_live_at", None) if shop else None


def is_rehearsal(when: datetime | None, live_from: datetime | None) -> bool:
    """Whether a row dated `when` predates trading.

    False when either is unknown, which is the conservative answer in both
    directions: a shop that has not said is read as entirely live, and a row
    with no date is never labelled on a guess.
    """
    if live_from is None or when is None:
        return False
    return when < live_from


def only_live(query, model, live_from: datetime | None, column: str = "created_at"):
    """Narrow `query` to rows from trading onwards.

    A no-op where the shop has not recorded going live, so a caller can apply
    it unconditionally and every existing pharmacy keeps the result it had.
    """
    if live_from is None:
        return query
    dated = getattr(model, column, None)
    if dated is None:
        return query
    return query.filter(dated >= live_from)


def mark(when: datetime | None, live_from: datetime | None) -> str:
    """`SAID` for a rehearsal row, or "" - what a history column renders.

    Returns a sentence rather than a boolean so that a screen cannot invent
    its own wording for this, and so the one place it is written is here.
    """
    return SAID if is_rehearsal(when, live_from) else ""
