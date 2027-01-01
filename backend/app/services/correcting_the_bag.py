"""A corrected script is the same bag re-priced, not a second one.

THE FAULT THIS EXISTS FOR, MEASURED

Reported from the counter: "after altering a script in the console she is
seeing that the prices are not changing, the altered version is inheriting the
prices from the previous script version", and "sometimes it creating a new
script completly after altering ... the scripts that has been altered is the
same script it doesnt have to duplicate or create another".

Both are one cause, reproduced here on 1 January 2027 against the local API.
A script for 10 units at 18.00 was dispensed, then altered to 40 units, then
sent again from the console the way Alter sends it:

  INSIDE TWO MINUTES   `already_at_the_till.is_the_same_press` was true, so
                       the standing sale was returned untouched: INV270100001,
                       10 units, 180.00. The script said 40. The till collected
                       180.00 for 720.00 of medicine and no screen said a word.

  AFTER TWO MINUTES    a 409 naming the standing sale, which the dispenser
                       overrules because the correction has to go through. Then
                       TWO pending sales stood against one script line -
                       180.00 and 720.00 - two dispensing rows, 10 and 40, and
                       the shelf down FIFTY units for a patient owed forty.

WHY IT HAPPENED, WHICH IS NOT A BUG IN THE DUPLICATE CHECK

`already_at_the_till` has exactly two answers: the same press arriving twice
(return the first sale) and a real further supply (ask, then allow a second).
A correction is neither. It is the same bag, with the money and the medicine
put right, and there is no third answer - so whichever of the two it fell into
was wrong, and which one it fell into depended on a stopwatch.

`altering` was already on the request. It reached one rule, the repeats check,
and nothing else knew a correction was happening.

WHAT THIS DOES

Supersedes the standing bag before the corrected one is built: the stock goes
back on the shelf as its own movement, the sale lines come off and the bill is
written again from what is left, the dispensing rows go, and a sale with
nothing left on it is voided. Then the ordinary dispense runs and produces one
sale carrying the corrected figures.

The order and the idioms are `_remove_line`'s in `dispensing_extras_router`,
deliberately - that function has been undoing exactly this since it was
written, under the same rule that an unpaid sale is a bill still being written.

WHAT IT REFUSES, AND WHY EACH ONE NAMES THE WAY OUT

  A SALE SOMEBODY HAS PAID. Money that has changed hands is not rewritten
  behind a counter. Credit it at the till and the correction goes through.

  A CONTROLLED MEDICINE ALREADY IN THE REGISTER. The register is a page an
  inspector reads and it is corrected by a signed entry, never by deleting
  what it refers to. Same refusal `_remove_line` makes, same words.

  A CLAIM THE FUNDER IS STILL HOLDING. Undoing the dispensing behind a live
  claim would leave the funder holding a claim against a sale that no longer
  exists. Reverse it first; `/alter` already returns `claim_to_amend` so the
  counter is told which.

A REFUSAL HERE IS NOT A WALL. Each says which invoice, which medicine or which
claim, and what to do about it - `a-hold-is-a-prediction-not-a-rule`.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import helpers
from ..models import (Claim, Dispensing, OwedItem, Sale, SaleItem,
                      ScriptChange)

#: Money is still owed on these, so the bill is still being written.
UNPAID = ("pending", "part_paid")

#: A claim in one of these is held by the funder and answers for the sale
#: underneath it. A rejected or reversed claim is held by nobody.
LIVE_CLAIM = ("APPROVED", "PARTIAL", "DEFERRED", "SUBMITTED")


def standing_bag(db: Session, item_ids: list[int]) -> Sale | None:
    """The unpaid sale these script lines are already sitting on."""
    wanted = [int(i) for i in (item_ids or []) if i]
    if not wanted:
        return None
    return (db.query(Sale)
            .join(SaleItem, SaleItem.sale_id == Sale.id)
            .filter(Sale.status.in_(UNPAID),
                    SaleItem.prescription_item_id.in_(wanted))
            .order_by(Sale.created_at.desc())
            .first())


def _refuse_if_the_register_holds_it(db: Session, items) -> None:
    from ..models import RegisterEntry

    named = [i for i in items
             if db.query(RegisterEntry)
                  .filter(RegisterEntry.prescription_item_id == i.id).first()]
    if not named:
        return
    what = ", ".join(sorted({(i.product.name if i.product else f"#{i.id}")
                             for i in named}))
    raise HTTPException(
        status_code=400,
        detail=f"{what} is written into the controlled register, so the "
               "dispensing behind this correction cannot be undone - the "
               "register is corrected by a signed entry, not by removing "
               "what it refers to. Reverse the dispensing from the history "
               "and the correction will go through.")


def _refuse_if_a_funder_holds_it(db: Session, sale: Sale) -> None:
    claim = (db.query(Claim)
             .filter(Claim.sale_id == sale.id,
                     Claim.status.in_(LIVE_CLAIM),
                     Claim.reversed_at.is_(None))
             .order_by(Claim.id.desc()).first())
    if claim is None:
        return
    raise HTTPException(
        status_code=400,
        detail=f"{sale.sale_number or f'Sale #{sale.id}'} is behind claim "
               f"{claim.claim_number or claim.id}, which the funder is still "
               "holding. Reverse that claim first, or this correction would "
               "leave them holding a claim against a bill that no longer "
               "exists.")


def supersede(db: Session, rx, items, sale: Sale, *, user, reason: str = "",
              ) -> dict:
    """Undo the bag that is being corrected, so the corrected one replaces it.

    Returns what was undone, for the note on the script and for the caller to
    hand back to the screen. Does not commit: the correction and its
    replacement are one act, and half of it written is a script nobody could
    describe.
    """
    if (sale.status or "") not in UNPAID:
        raise HTTPException(
            status_code=400,
            detail=f"{sale.sale_number or f'Sale #{sale.id}'} has been paid, "
                   "so it cannot be re-priced behind the counter. Credit it "
                   "at the till and the correction will go through.")
    _refuse_if_the_register_holds_it(db, items)
    _refuse_if_a_funder_holds_it(db, sale)

    by_id = {i.id: i for i in items}
    undone: list[str] = []

    # ------------------------------------------- what physically left, back
    #
    # Scoped to the dispensings THIS sale covers. A line supplied in two
    # parts, one paid for last month and one sitting at the till, must only
    # give back the part that is being corrected.
    for supplied in list(db.query(Dispensing)
                         .filter(Dispensing.sale_id == sale.id,
                                 Dispensing.prescription_item_id.in_(
                                     list(by_id)))
                         .all()):
        item = by_id.get(supplied.prescription_item_id)
        gone = supplied.quantity or 0
        if gone and item is not None and item.product is not None:
            name = item.product.name
            helpers.move_stock(
                db, item.product, gone, "adjustment", user.id,
                reference=rx.rx_number, prescription_id=rx.id,
                reason_code="script_altered",
                notes=(f"Back on the shelf: {name} x{gone} was taken off "
                       f"{rx.rx_number or 'this script'} before it was "
                       f"corrected. {reason}").strip())
            undone.append(f"{name} x{gone} back on the shelf")
            db.add(ScriptChange(
                prescription_id=rx.id, prescription_item_id=item.id,
                field="dispensing_superseded", old_value=f"{name} x{gone}",
                new_value="", reason=reason or "corrected and sent again",
                changed_at=datetime.utcnow(), changed_by_id=user.id))
        db.delete(supplied)

    # -------------------------------- the bill, written again from what is left
    #
    # Never patched by a subtraction: a total arrived at by taking figures
    # away drifts from the lines under it the first time one is rounded.
    for row in list(db.query(SaleItem)
                    .filter(SaleItem.sale_id == sale.id,
                            SaleItem.prescription_item_id.in_(list(by_id)))
                    .all()):
        db.delete(row)
    db.flush()

    rest = db.query(SaleItem).filter(SaleItem.sale_id == sale.id).all()
    if rest:
        sale.total = round(sum(float(r.line_total or 0) for r in rest), 2)
        sale.subtotal = round(sum(float(r.line_total or 0)
                                  / (1 + float(r.vat_rate or 0))
                                  for r in rest), 2)
        sale.vat_amount = round(sale.total - sale.subtotal, 2)
        undone.append(f"{sale.sale_number or f'#{sale.id}'} re-totalled at "
                      f"{sale.total:,.2f}")
    else:
        # NOTHING LEFT ON IT IS NOT A BILL FOR NOUGHT. A sale with no lines
        # sitting on the awaiting-payment list is the duplicate this whole
        # module exists to stop, wearing a zero.
        sale.status = "void"
        sale.notes = (f"{getattr(sale, 'notes', '') or ''}\nSuperseded by the "
                      f"correction of {rx.rx_number or 'this script'}. "
                      f"{reason}").strip()
        sale.total = 0.0
        sale.subtotal = 0.0
        sale.vat_amount = 0.0
        undone.append(f"{sale.sale_number or f'#{sale.id}'} voided")

    # A PROMISE OF STOCK BELONGS TO THE BAG THAT MADE IT. The corrected
    # dispensing raises its own where it is still short; one left standing
    # here would owe the patient twice.
    for owed in (db.query(OwedItem)
                 .filter(OwedItem.prescription_item_id.in_(list(by_id)),
                         OwedItem.status == "waiting").all()):
        owed.status = "cancelled"
        owed.cancelled_reason = (reason or "the script was corrected")[:200]

    return {"sale_id": sale.id,
            "sale_number": sale.sale_number or f"#{sale.id}",
            "undone": undone}
