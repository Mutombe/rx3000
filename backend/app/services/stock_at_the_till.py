"""The shelf is touched once, and it is touched where the money is.

WHAT WAS WRONG

Dispensing took the medicine off the shelf the moment the dispenser pressed
the button, and nothing afterwards ever looked back. A claim the funder then
REFUSED left the stock deducted anyway: the sale sat at the till unpaid, the
patient quite often declined to pay for it, the bag went back on the shelf by
hand, and the figure the software held was wrong until the next count found
it.

Reported from the counter, and it is the right complaint:

    "stop deducting stock when the claim is rejected, unless it gets BILLED at
    the till, note that i said 'billed' not 'sent', because sometimes things
    can be sent there and because they are wrong they wont be billed."

THE RULE THIS FILE IMPLEMENTS

  * An ordinary dispensing still deducts when it is dispensed. The medicine
    went into a bag; that is a real movement and pretending otherwise would
    make the shelf wrong in the other direction.
  * A dispensing whose claim came back REFUSED does not. What was taken is put
    straight back, and `Sale.stock_taken` goes to False to say so.
  * When the till BILLS that sale - money taken, or the scheme settling it in
    full, or a driver handing in what they collected - the stock comes off
    then, through `bill_the_stock` below.

"Billed" and "sent to the till" are deliberately different. A sale is sent the
moment it is dispensed; it is billed only when somebody settles it. Everything
that settles a sale calls this, and nothing else is allowed to turn the flag.

WHY NOT SIMPLY DEDUCT LATER FOR EVERYTHING

Because the shelf would then claim to hold medicine that is physically in a
bag behind the counter, which is a worse lie and a busier one - it would be
true of every script between dispensing and payment, all day. The refused
claim is the case where the goods genuinely may not be going anywhere, and it
is the case that was asked about.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from .. import helpers
from ..models import Product, Sale

log = logging.getLogger(__name__)

#: The claim answers that mean the pharmacy is not being paid by the funder
#: and may not be paid at all. `deferred` is NOT here: a held claim is one
#: nobody has answered yet, and the patient has usually taken the medicine.
REFUSED = ("rejected",)


def put_the_stock_back(db: Session, sale: Sale, user_id: int | None,
                       why: str) -> int:
    """Undo this sale's deduction, and record that it is undone.

    Returns how many units went back. Writes real movements rather than
    editing a balance: a shelf that changes with no row behind it is the thing
    every stock investigation founders on.
    """
    if sale is None or not sale.id:
        return 0
    if sale.stock_taken is False:
        return 0                      # already back; never twice

    put_back = 0
    for item in (sale.items or []):
        product = db.get(Product, item.product_id)
        if product is None or product.category == "airtime":
            continue
        # BACK TO THE EXACT BATCHES IT CAME FROM, through the door a void and
        # a credit note already use. Anything else loses the expiry dates: a
        # flat `move_stock` puts the units back as undated stock, and a shelf
        # of undated stock is a shelf that cannot be sold from. `helpers`
        # keeps this in one place for exactly that reason.
        restored = helpers.restore_allocations(
            db, product, item.id, user_id, reference=sale.sale_number)
        if restored <= 0:
            continue
        put_back += restored
    sale.stock_taken = False
    db.flush()
    if put_back:
        log.info("%s: %s unit(s) put back because %s",
                 sale.sale_number, put_back, why or "the claim was refused")
    return put_back


def bill_the_stock(db: Session, sale: Sale, user_id: int | None) -> int:
    """Take the stock off now, because the sale has been billed.

    THE ONE PLACE `stock_taken` IS TURNED BACK ON. Every path that settles a
    sale calls this, and it does nothing at all for the ordinary sale whose
    stock came off when it was dispensed - which is almost all of them - so it
    is safe to call from anywhere that marks a sale paid.
    """
    if sale is None or sale.stock_taken is not False:
        return 0

    taken = 0
    for item in (sale.items or []):
        product = db.get(Product, item.product_id)
        if product is None:
            continue
        want = int(item.quantity or 0)
        if want <= 0:
            continue
        # FEFO, exactly as a dispensing does it, because this IS the
        # dispensing's deduction - only happening now instead of then.
        helpers.consume_stock_fefo(
            db, product, want, "sale", user_id,
            reference=sale.sale_number, sale_item_id=item.id,
            override_note="Taken when the sale was billed: the claim had been "
                          "refused, so the shelf was not touched at dispensing.")
        taken += want
    sale.stock_taken = True
    db.flush()
    if taken:
        log.info("%s: %s unit(s) came off the shelf at billing",
                 sale.sale_number, taken)
    return taken


def refused(claim) -> bool:
    """Whether a funder's answer means the pharmacy is not being paid."""
    return str(getattr(claim, "status", "") or "").strip().lower() in REFUSED
