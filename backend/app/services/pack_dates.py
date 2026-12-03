"""The expiry printed on the pack, asked for once and written onto the shelf.

Stock that carries no expiry date cannot be sold or dispensed. That is not a
technicality: the whole point of drawing First-Expiry-First-Out is that the
oldest pack leaves first and an out-of-date one never leaves at all, and a batch
with no date cannot be placed in that order or ruled out of it.

It matters because of how a pharmacy's first day works. An opening count says
how many of each medicine are on the shelf; it does not say what is printed on
each box, because nobody is going to read four thousand expiry dates into a
spreadsheet before they can open. So every opening batch arrives undated, and
without this the shop cannot sell a single thing.

The answer is to ask the one person who is holding the box. When a line can only
go out from undated stock, the counter is asked for the date on the pack, the
batch is dated with it, and the shelf dates itself one sale at a time. The next
person to reach for that medicine is not asked again.

Both doors ask the same question through this module: the dispensary, where the
quantity is in units, and the till, where it is in packs. They diverged once
already — dispensing learned to ask and the till did not, which left a pharmacy
whose every unit was undated able to dispense a script and unable to sell a
tube of cream.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from .. import helpers
from ..models import Product


def needed(db: Session, branch_id: int, lines: list[tuple[Product, int]]) -> list[dict]:
    """Which of these lines can only be met from stock with no expiry recorded.

    NOTHING, NOW, AND DELIBERATELY. Undated stock goes out - see
    `helpers.may_go_out` - so there is no line that can only be met by asking
    somebody to read a box first, and the question this answered was standing
    between a dispenser and a shelf full of medicine.

    Kept as a function, returning an empty list, rather than deleted along with
    its two endpoints and the panel on the console that reads them. The shape
    is the contract both doors are written against, `apply` below still writes
    a date that IS supplied, and the day a pharmacy wants the asking back it is
    this list that fills again. `lines` is still (product, quantity in units).
    """
    return []


def apply(db: Session, branch_id: int, user_id: int | None,
          products: dict[int, Product], given: dict[int, date] | None) -> int:
    """Write the dates the counter read off the packs onto this branch's stock.

    Called immediately before the stock is drawn, so that what the sale takes is
    the batch that has just been dated. Returns how many batches were dated,
    which is worth having for the audit trail rather than for the caller.

    Silently ignores a date for a product that is not in the basket, and a
    product that had nothing undated to date: both mean the counter answered a
    question that had already stopped being asked, which is what happens when
    two tills are on the same medicine at once.
    """
    if not given:
        return 0
    dated = 0
    for product_id, expiry in given.items():
        product = products.get(int(product_id))
        if product is None or expiry is None:
            continue
        dated += len(helpers.date_undated_stock(db, product, expiry, user_id,
                                                branch_id=branch_id))
    return dated
