"""A bag the patient walked away from.

WHY THIS IS A THIRD ROUTE AND NOT ONE OF THE TWO THAT EXIST

There are already two ways to undo a supply, and this is neither of them.

`dispensing_reversal` is *supplied, then returned*: the medicine left the
building, a named person dispensed it, the register has already said so, and
some of it came back. It keeps the dispensing and records a return against it,
because deleting it would make the book claim the supply never happened.

`returns` and the void at the till are *sold, then refunded*: money was taken
and money goes back.

THIS IS THE CASE BOTH OF THOSE GET WRONG. The pharmacist dispenses, the system
adjudicates, and the figure that comes back is $23 the patient was not
expecting. They say no. The bag is still on this side of the counter, nobody
has paid anything, and the medicine never left. There is nothing to return and
nothing to refund — the dispensing simply should not have happened.

What it costs to have no route for it is not abstract. The sale sits in
Awaiting payment for ever, so the money-owed list and the till's own queue
both carry a bag nobody is coming for. The stock stays off the shelf. The
claim stays raised against a patient who took nothing. And the only way out
today is a void at the till, which a dispensary cannot reach and which leaves
the dispensing standing anyway.

SO: THE DISPENSING IS REMOVED, NOT FLAGGED.

That is the opposite of `dispensing_reversal` and it is deliberate, for the
reason `claim_capture` gives for the same decision: medicine that never left
the counter did not go out. A row saying "dispensed, then un-dispensed" would
put a supply into the controlled register, the will-call shelf and the
dispensary's own counts that nothing can honestly answer for.

WHAT STANDS INSTEAD IS THE TRAIL, and it is the whole safety of this.

Every one of these writes a `ScriptChange` row naming the script, the figure
that was refused, who did it and why, and an audit entry beside it. The
dispensing goes; the fact that somebody dispensed and undid it does not. A
script that is repeatedly dispensed and un-dispensed is visible as exactly
that, which is what a pharmacy manager needs to see.

THE BOUNDARIES, STATED

Money taken      refused. One cent collected makes this a refund, and a refund
                 is `returns` or a credit note. Said in words, with the route.
Bag collected    refused. The medicine left, so `dispensing_reversal` is the
                 honest record of it coming back.
Claim at funder  allowed, and cancelled locally only. `claims_engine` decides
                 what may be said to a switch; a claim a funder is holding
                 keeps their word for it and stays reversible from the claim's
                 own screen. This service does not talk to anybody's switch.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from .. import helpers
from ..models import (Dispensing, Prescription, PrescriptionItem, Sale,
                      ScriptChange)
from . import claims_engine, holds, till

#: Sale states where nothing has been collected, so the bag can simply be
#: withdrawn. The same list `dispensing_reversal` uses, for the same reason:
#: this is the question "has any money moved", not "is it finished".
NOT_YET_PAID = ("pending", "held", "parked")


def _money(amount: float) -> str:
    """A figure in a sentence a person reads. Two places, one spelling."""
    return f"${float(amount or 0.0):,.2f}"


class CannotCancel(Exception):
    """Said to the person, so it says what to do instead."""

    def __init__(self, said: str, status: int = 400):
        super().__init__(said)
        self.said = said
        self.status = status


def sale_of(db: Session, dispensing: Dispensing) -> Sale | None:
    """The bag this dispensing was billed on."""
    if not dispensing.sale_id:
        return None
    return db.get(Sale, dispensing.sale_id)


def dispensings_on(db: Session, sale: Sale) -> list[Dispensing]:
    """Every dispensing billed on one sale.

    THE WHOLE BAG, NOT ONE LINE OF IT. A patient refusing a shortfall is
    refusing the bill, and the bill is the sale. Undoing one of four lines
    would leave three lines, a claim for three lines and a figure at the till
    nobody has agreed to — which is the state this service exists to clear.
    """
    return (db.query(Dispensing)
            .filter(Dispensing.sale_id == sale.id)
            .order_by(Dispensing.id)
            .all())


def _refuse_if_money_moved(db: Session, sale: Sale) -> None:
    taken = till.collected_on(db, [sale.id]).get(sale.id, 0.0)
    if sale.status not in NOT_YET_PAID or taken > 0.005:
        raise CannotCancel(
            f"{sale.sale_number} has already been paid for"
            + (f" — {_money(taken)} of it" if taken > 0.005 else "")
            + ". Money that has been taken comes back as a return or a credit "
              "note, from the sale's own screen, so the receipt and the "
              "refund both exist. This route is only for a bag nobody paid "
              "for.")


def _refuse_if_collected(rows: list[Dispensing]) -> None:
    gone = [d for d in rows if d.collected_at]
    if gone:
        raise CannotCancel(
            "This bag has been collected, so the medicine left the pharmacy. "
            "Take it back in through Reverse a supply, which keeps the "
            "dispensing and records the return against it — the register has "
            "to show that it went out.")


def _by_medicine(rows: list[Dispensing]) -> list[dict]:
    """The handovers as one entry per medicine, in the order they were made.

    Keyed on the product where there is one and on the dispensing where there
    is not - a row with no script behind it is its own thing, and folding
    those together under one key would merge unrelated handovers into a
    single line, which is the fault this function exists to end rather than
    to repeat in the other direction.
    """
    out: list[dict] = []
    at: dict = {}
    for d in rows:
        item = d.prescription_item
        product = item.product if item is not None else None
        key = product.id if product is not None else f"one:{d.id}"
        seen = at.get(key)
        if seen is None:
            seen = {
                "dispensing_id": d.id,
                "dispensing_ids": [d.id],
                "product": product.name if product is not None else "this item",
                "quantity": int(d.quantity or 0),
                # The HIGHEST schedule among the rows for this medicine. They
                # are the same product so they agree, and taking the highest
                # is the rule the rest of this product follows where they
                # might not - see `compounding.schedule_of`.
                "schedule": int(d.schedule or 0),
            }
            at[key] = seen
            out.append(seen)
            continue
        seen["dispensing_ids"].append(d.id)
        seen["quantity"] += int(d.quantity or 0)
        seen["schedule"] = max(seen["schedule"], int(d.schedule or 0))
    return out


def plan(db: Session, dispensing: Dispensing) -> dict:
    """What cancelling this dispensing would do. Nothing is written.

    Read before it is done, because it removes rows. Every figure here is the
    sale's own; nothing in this function chooses one.
    """
    sale = sale_of(db, dispensing)
    if sale is None:
        raise CannotCancel(
            "This dispensing was never billed, so there is nothing at the "
            "till to take back.", status=409)

    rows = dispensings_on(db, sale)
    _refuse_if_money_moved(db, sale)
    _refuse_if_collected(rows)

    owed = till.owed_on(sale, 0.0)
    rx_ids = sorted({d.prescription_item.prescription_id for d in rows
                     if d.prescription_item is not None})
    scripts = [db.get(Prescription, i) for i in rx_ids]

    return {
        "sale_id": sale.id,
        "sale_number": sale.sale_number,
        "sale_total": round(float(sale.total or 0.0), 2),
        #: What the patient was being asked for, which is almost always the
        #: reason this is being done at all.
        "patient_owes": owed,
        "scheme_pays": round(float(sale.total or 0.0) - owed
                             + float(getattr(sale, "rounding", 0.0) or 0.0), 2),
        "claim_id": sale.claim.id if sale.claim else None,
        "claim_status": (sale.claim.status or "") if sale.claim else "",
        #: True where the funder is holding this claim, so cancelling it here
        #: does NOT tell them. The screen says so rather than implying a
        #: reversal that has not been sent.
        "funder_holds_it": bool(sale.claim
                                and claims_engine.is_at_the_funder(sale.claim)),
        #: WHAT GOES BACK ON THE SHELF, BY MEDICINE AND NOT BY ROW.
        #:
        #: This listed one entry per `Dispensing`, so a bag holding two
        #: handovers of the same medicine drew the same sentence twice:
        #:
        #:     30 x GALVUS MET 50/1000MG TABS 30S back on the shelf
        #:     30 x GALVUS MET 50/1000MG TABS 30S back on the shelf
        #:
        #: Two identical sentences with nothing to tell them apart read as a
        #: fault in the software, and the one question the list answers -
        #: what am I putting back - is answered wrongly by both of them: it
        #: is sixty, once.
        #:
        #: Rare, and not impossible. Nought of CareXpress's 333,730
        #: dispensings share a (sale, script line) pair, so on that estate a
        #: repeat is two different script lines for the same product; a split
        #: supply makes it two dispensings of one line. Either way the shelf
        #: gets the total back, and the total is what this says.
        #:
        #: THE WHOLE BAG GOES WHATEVER THIS SHOWS. `apply` works from
        #: `dispensings_on`, not from here, so grouping changes what is READ
        #: and never what is done - and `dispensing_ids` keeps every row
        #: named for anything that wants to point at them.
        "lines": _by_medicine(rows),
        "scripts": [{"id": s.id, "rx_number": s.rx_number or f"#{s.id}"}
                    for s in scripts if s is not None],
    }


def apply(db: Session, dispensing: Dispensing, *, reason: str,
          cancel_script: bool, user_id: int | None) -> dict:
    """Undo the dispensing, the bill and the claim, and leave the trail.

    Order matters and is not arbitrary: the stock goes back while the sale
    still has its lines, the claim is cancelled while the sale still has its
    claim, and the dispensings are removed last so that anything which raises
    on the way out leaves the record whole.
    """
    before = plan(db, dispensing)
    sale = db.get(Sale, before["sale_id"])
    rows = dispensings_on(db, sale)
    said = (reason or "").strip()

    # The goods, back to the exact batches they were drawn from so they keep
    # their expiry dates. This is the same door a void uses; a second
    # implementation of "put it back" is a second answer to one question.
    helpers.return_sale_stock(db, sale, user_id,
                              reference=f"NOT DISPENSED {sale.sale_number}")

    # The claim, cancelled here. `claims_engine` decides what that means: a
    # claim no funder was sent is simply cancelled, and one a funder is
    # holding keeps their word for it and stays reversible.
    if sale.claim is not None and claims_engine.may_reverse(sale.claim):
        claims_engine.reverse_claim(db, sale.claim)
    elif sale.claim is not None:
        sale.claim.status = "reversed"

    # The bill. `void` is what every list in the product already reads as
    # "this sale is not owed" — the awaiting-payment queue, the money-owed
    # list and the till's own call all filter on `till.STILL_OWED`, which
    # this leaves.
    sale.status = "void"

    touched: list[PrescriptionItem] = []
    for row in rows:
        item = row.prescription_item
        if item is not None:
            touched.append(item)
            # The repeat this dispensing consumed, given back. Without it a
            # patient who refused a shortfall has silently lost a month.
            if row.is_repeat and (item.repeats_used or 0) > 0:
                item.repeats_used -= 1
        db.delete(row)

    scripts: list[Prescription] = []
    for item in touched:
        rx = db.get(Prescription, item.prescription_id)
        if rx is not None and rx not in scripts:
            scripts.append(rx)

    for rx in scripts:
        if cancel_script:
            # WHY NOT `script_cancel.cancel`.
            #
            # It is the right service for a script that was never dispensed,
            # and it refuses one that was - which is every script that
            # reaches here, by definition. It also asks for `script.manage`,
            # which a dispenser holding `dispense.cancel` may well not have,
            # and the whole point of this route is that it can be finished
            # while the patient is still standing there.
            #
            # What is borrowed is the part that matters: an open hold is
            # released, because there is nothing left to hold.
            rx.status = "cancelled"
            open_hold = holds.open_hold(db, rx.id)
            if open_hold is not None:
                open_hold.cleared_at = datetime.utcnow()
                open_hold.cleared_by_id = user_id
                open_hold.clear_note = (
                    f"Not dispensed: {said or 'the patient did not go '
                                            'through with it'}")[:500]
        db.add(ScriptChange(
            prescription_id=rx.id,
            field="not dispensed",
            old_value=f"{sale.sale_number}, "
                      f"{_money(before['patient_owes'])} at the till",
            new_value=("script cancelled" if cancel_script
                       else "back to not dispensed"),
            reason=said[:240] or "The patient did not go through with it.",
            changed_at=datetime.utcnow(),
            changed_by_id=user_id,
        ))

    return {
        "ok": True,
        "sale_number": sale.sale_number,
        "lines": len(rows),
        "scripts": [rx.rx_number or f"#{rx.id}" for rx in scripts],
        "cancelled_scripts": [rx.rx_number or f"#{rx.id}" for rx in scripts]
                             if cancel_script else [],
        "funder_holds_it": before["funder_holds_it"],
        "said": (f"{sale.sale_number} withdrawn. "
                 f"{_money(before['patient_owes'])} is no longer owed, "
                 f"{len(rows)} line{'s' if len(rows) != 1 else ''} back on the "
                 f"shelf"
                 + (", and the script is cancelled." if cancel_script
                    else ", and the script can be dispensed again.")),
    }
