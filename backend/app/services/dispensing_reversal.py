"""Medicine that left the pharmacy and came back.

WHY THIS IS A SECOND ROUTE AND NOT THE ONE THAT ALREADY EXISTS

There is already a reversal: `claim_capture.reverse_claim`. It deletes the
dispensing rows outright, puts the script line back to undispensed, and
refuses outright if anybody has collected the bag or paid for it. That is
exactly right for what it is for — a claim sent in error, caught at the
counter before the patient left — and its own comment says why the rows are
deleted rather than flagged: *"medicine that came straight back over the
counter did not go out."*

This is the other case, and it is the opposite of that one.

A pharmacy next to a hospital gets a call from a ward, sends supplies across,
and some of it comes back that afternoon — the ward over-ordered, the patient
was discharged, the consultant changed the order. The medicine DID leave. A
named person dispensed it on a named day, it was collected, the bill may
already be settled, and on a schedule 5 the register has already recorded it
going out. Deleting that would make the record claim it never happened, which
is false, and false in a book an inspector reads.

SO: SUPPLIED, THEN RETURNED. TWO FACTS, BOTH KEPT.

The dispensing stands and gains a return. The script line is NOT re-opened —
it was filled, and what happened afterwards is a separate event. The stock
goes back to the batches it came from so it keeps its expiry dates. The money
and the ledger come back through the machinery the till already uses, because
a second implementation of "give it back" is a second answer to the same
question.

WHAT THIS DELIBERATELY DOES NOT DECIDE

It never chooses a figure. The refund is whatever `returns.plan` computes from
the sale's own lines, and it is shown before anything moves.

It never puts a controlled medicine back on a saleable shelf. `returns`
already refuses that by schedule and records it as returned-and-destroyed
instead; that rule is not restated here, it is inherited, which is the point
of going through that service at all.

THE COST, STATED PLAINLY

A kept row with a flag on it has to be understood by everything that reads
dispensings — the will-call shelf, the worklists, the counts on the rail. The
existing deletion-based reversal avoided that cost by having nothing left to
read. We are paying it instead, because the alternative is a record that lies.
`reversed_fully()` is the one predicate those readers use, and
qa/a-returned-supply-is-not-still-on-the-shelf.py is what stops the next
reader forgetting.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Dispensing, Sale, SaleItem

#: Sale states where no money has been taken yet, so undoing the sale is a
#: withdrawal rather than a refund.
NOT_YET_PAID = ("pending", "held", "parked")


class ReversalError(Exception):
    """Said to the person, so it says what to do instead."""

    def __init__(self, said: str, status: int = 400):
        super().__init__(said)
        self.said = said
        self.status = status


def outstanding(dispensing: Dispensing) -> int:
    """How many units of this dispensing have not come back yet."""
    return max(0, int(dispensing.quantity or 0)
               - int(getattr(dispensing, "returned_quantity", 0) or 0))


def reversed_fully(dispensing: Dispensing) -> bool:
    """THE PREDICATE EVERY OTHER SCREEN SHOULD ASK.

    A dispensing with nothing left outstanding is not on the shelf, not owed
    for, and not waiting to be collected. Asked as one question in one place
    so a reader cannot get half of it right — checking `reversed_at` alone
    treats a ward that sent back two of ten as though it sent back all ten.
    """
    return bool(dispensing.reversed_at) and outstanding(dispensing) == 0


def _line_for(db: Session, dispensing: Dispensing, sale: Sale) -> SaleItem | None:
    """The sale line this dispensing was billed on.

    Matched on the product rather than stored, because the link has never
    existed on older rows and inventing one now would leave every dispensing
    before today unreversible. A sale carrying the same medicine twice is not
    a thing a dispensary produces — the quantities are added, not listed
    twice — so the first match is the line.
    """
    item = getattr(dispensing, "prescription_item", None)
    product_id = getattr(item, "product_id", None)
    if not product_id:
        return None
    return (db.query(SaleItem)
            .filter(SaleItem.sale_id == sale.id,
                    SaleItem.product_id == product_id)
            .first())


def plan(db: Session, dispensing: Dispensing, quantity: int) -> dict:
    """What reversing this would do. Nothing is written.

    Two steps on purpose: this moves stock and money at once and both are
    awkward to undo, so somebody reads what would happen first.
    """
    from . import returns

    left = outstanding(dispensing)
    want = int(quantity or 0) or left
    said: list[str] = []

    if dispensing.reversed_at and left == 0:
        raise ReversalError(
            "This dispensing has already been returned in full.")
    if want > left:
        raise ReversalError(
            f"{want} asked for and {left} left to return on this dispensing"
            + (f" ({dispensing.returned_quantity} already came back)."
               if dispensing.returned_quantity else "."))

    sale = db.get(Sale, dispensing.sale_id) if dispensing.sale_id else None
    if sale is None:
        # The medicine still goes back on the shelf; there is simply no bill
        # to credit. Said out loud rather than quietly doing half the job.
        return {
            "dispensing_id": dispensing.id,
            "returning": want,
            "outstanding": left,
            "sale_number": "",
            "refund": 0.0,
            "lines": [],
            "whole_sale": False,
            "notes": said + ["This dispensing was never billed, so stock goes "
                             "back and no money moves."],
        }

    if (sale.status or "") in ("void", "credited"):
        raise ReversalError(
            f"{sale.sale_number} has already been reversed, so there is "
            "nothing left on it to take back.")

    line = _line_for(db, dispensing, sale)
    if line is None:
        raise ReversalError(
            f"No line on {sale.sale_number} matches this medicine, so what to "
            "credit cannot be worked out. Return it from the sale's own "
            "screen, which works line by line.", 409)

    preview = returns.plan(db, sale, [{"sale_item_id": line.id,
                                       "quantity": want}])
    if preview["refused"]:
        raise ReversalError(" ".join(preview["refused"]))

    if (sale.status or "") not in NOT_YET_PAID:
        said.append(f"{sale.sale_number} has been paid, so this is a refund of "
                    f"{preview['refund']:.2f} rather than a withdrawal.")
    for row in preview["lines"]:
        if not row["restock"]:
            said.append(row["why_not"])

    return {
        "dispensing_id": dispensing.id,
        "returning": want,
        "outstanding": left,
        "sale_id": sale.id,
        "sale_number": sale.sale_number,
        "sale_status": sale.status,
        "refund": preview["refund"],
        "lines": preview["lines"],
        "whole_sale": preview["is_whole_sale"],
        "notes": said,
    }


def apply(db: Session, dispensing: Dispensing, *, quantity: int, reason: str,
          restock: bool, user_id: int | None) -> dict:
    """Take the supply back: stock, money, ledger, and the record itself.

    Nothing here invents a figure or a movement. The sale and its ledger go
    back through the same services the till uses, and all that is added is the
    fact that this particular dispensing is the reason.
    """
    from .. import helpers
    from . import returns

    why = (reason or "").strip()
    if len(why) < 3:
        raise ReversalError(
            "Say why it is coming back. It goes on the dispensing's record, "
            "and 'why is this back' is the first thing anybody asks of one.")

    preview = plan(db, dispensing, quantity)
    want = preview["returning"]
    sale = db.get(Sale, dispensing.sale_id) if dispensing.sale_id else None
    reference = f"RETURNED {sale.sale_number if sale else dispensing.id}"

    if sale is None:
        # No bill behind it. Put the units back through the single door and
        # record the register entry, exactly as a sale return would.
        product = getattr(getattr(dispensing, "prescription_item", None),
                          "product", None)
        if product is None:
            raise ReversalError(
                "This dispensing's medicine is missing from the catalogue, so "
                "nothing can be put back against it.", 409)
        if restock:
            helpers.move_stock(db, product, want, "return", user_id,
                               reference=reference, notes=why)
        helpers.record_register_entry(db, product, want, "adjustment",
                                      user_id, reference=reference)
        outcome = {"refund": 0.0, "restocked": want if restock else 0,
                   "message": f"{want} back on the shelf. Nothing was billed."}
    elif preview["whole_sale"]:
        # EVERY LINE COMING BACK IS THE WHOLE SALE, which `returns` refuses on
        # purpose — a part return and a reversal leave the claim and the
        # loyalty points in different places. So the whole-sale door is used:
        # the same one `void_sale` and the credit note share, which puts the
        # stock back to its batches, releases the authorisation and posts the
        # reversing journal.
        helpers.return_sale_stock(db, sale, user_id, reference=reference)
        # VOID WHERE NO MONEY WAS TAKEN, CREDITED WHERE IT WAS.
        # Both mean cancelled, and which one it is says whether somebody is
        # owed a refund — the only difference anybody downstream cares about.
        sale.status = ("void" if (sale.status or "") in NOT_YET_PAID
                       else "credited")
        for item in sale.items:
            item.quantity_returned = int(item.quantity or 0)
        outcome = {"refund": round(float(sale.total or 0.0), 2),
                   "restocked": want,
                   "message": f"{sale.sale_number} {sale.status}."}
    else:
        line = _line_for(db, dispensing, sale)
        outcome = returns.apply(db, sale, [{"sale_item_id": line.id,
                                            "quantity": want}],
                                user_id=user_id, reason=why, restock=restock)

    # ---- and the record of it, which is the part that was missing ---------
    dispensing.returned_quantity = int(
        getattr(dispensing, "returned_quantity", 0) or 0) + want
    dispensing.reversed_at = datetime.utcnow()
    dispensing.reversed_by_id = user_id
    dispensing.reversal_reason = why[:200]
    dispensing.reversal_restocked = bool(restock)

    return {
        **preview,
        "applied": True,
        "fully": reversed_fully(dispensing),
        "refund": outcome.get("refund", preview.get("refund", 0.0)),
        "restocked": outcome.get("restocked", 0),
        "written_off": outcome.get("written_off", 0),
        "said": (f"{want} of {dispensing.quantity} returned. "
                 + str(outcome.get("message", ""))).strip(),
    }
