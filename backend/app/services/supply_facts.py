"""How the medicine reached the patient, how it was paid for, and what they
thought of it.

WHY THESE FOUR TRAVEL TOGETHER

A dispensing record answered "what was handed over and by whom" and stopped
there. The four questions anybody actually asks afterwards are the ones it
could not answer:

  - **How did it reach them.** Over the counter, off the will-call shelf a
    week later, or driven to the house. A pharmacy deciding whether delivery
    pays for itself cannot work that out from a record that does not say.
  - **How was it paid for.** Cash at the counter and cash at the door are
    different risks; a scheme claim and an account are different money.
  - **Was it signed for.** A delivery with a signature is a delivery that can
    be defended; one without is a claim somebody will lose.
  - **Were they happy.** The pharmacy's own patients are the only people who
    can say, and nobody had ever asked them.

NOTHING HERE IS TYPED IN

That is the whole design. The till already knows whether somebody walked out
with the bag; the shelf already knows whether it waited; raising a waybill
already says it was driven; the sale's own tenders already record how it was
paid. Asking a dispenser to classify a handover they have just done is a
control that gets clicked through, and a second record of a fact the system
already holds is a second record to disagree with the first.

So these are worked out and written down. The only one a person supplies is
the review, and the person who supplies it is the patient, from their own
portal, in their own time.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Dispensing, Sale, SaleTender, Waybill

#: How it reached them.
COUNTER = "counter"
WILL_CALL = "will_call"
DELIVERY = "delivery"

#: What each is called on a screen. The keys are the server's own spelling and
#: are never capitalised here: a lookup keyed on a capitalised value silently
#: misses, which has already cost this codebase three broken badge maps.
SUPPLY_SAID = {
    COUNTER: "Over the counter",
    WILL_CALL: "Collected later",
    DELIVERY: "Delivered",
}

#: How it was paid. `split` where a sale was settled with more than one.
PAYMENT_SAID = {
    "cash": "Cash",
    "card": "Card",
    "mobile_money": "Mobile money",
    "medical_aid": "Medical aid",
    "loyalty": "Loyalty points",
    "account": "On account",
    "split": "Split payment",
    "unpaid": "Not yet paid",
}


def supply_of(db: Session, d: Dispensing, *, driven: bool | None = None) -> str:
    """How this one reached the patient, from what the system already knows.

    A waybill against the same sale means it was driven. Otherwise the gap
    between dispensing and collection decides: handed over in the same visit
    is a counter supply, and anything that waited is the will-call shelf.
    """
    if d.sale_id:
        # THE ANSWER IS ABOUT THE SALE, NOT THE LINE, so a caller settling six
        # medicines off one sale may work it out once and hand it down. It was
        # a round trip per line - six on a six-medicine script, each asking
        # the identical question about the identical sale.
        if driven is None:
            driven = bool(db.query(Waybill.id)
                          .filter(Waybill.sale_id == d.sale_id).first())
        if driven:
            return DELIVERY

    if d.collected_at and d.dispensed_at:
        # Half an hour, because a counter handover is the same visit and a
        # will-call bag is a second one. Anything in between is a queue.
        waited = (d.collected_at - d.dispensed_at).total_seconds()
        return COUNTER if waited < 1800 else WILL_CALL
    # Dispensed and not yet collected is the shelf, by definition: it is
    # sitting behind the counter waiting for somebody.
    return WILL_CALL


def payment_of(db: Session, d: Dispensing) -> str:
    """How the sale behind this was settled, in the sale's own words.

    Read from `sale_tenders` first, because a sale settled with more than one
    payment is only described properly there and a second answer typed
    somewhere else is a second thing to be wrong.

    WHY A TENDER IS NOT ALWAYS THERE, which cost this function its accuracy

    This said that a settled sale with no tender row was an account sale: the
    money went to the patient's ledger rather than into a drawer. That is one
    reason for a sale to have no tender. It is not the common one.

    The till writes tender rows when it has more than one payment to record —
    a split, a part payment, change given, money handed in off a round. The
    ordinary case, one patient paying one way in full, goes through
    `_settle_payment`'s single-tender branch, which stamps `payment_method`
    and `amount_tendered` on the sale and writes no tender at all. That is a
    deliberate shape and not a bug: nothing asks a fully settled single
    payment to be broken down again.

    So every ordinary cash sale at the counter was being reported as "On
    account" — on the patient's own history in the app, on the dispensing
    history a pharmacist answers a query from, and in the reports and the
    exports that group by it. Eighteen sales in the development database said
    `cash` on the sale and `account` on the dispensing behind it, which is how
    this was found: the two records of one payment disagreeing.

    The sale's own `payment_method` is therefore the fallback, and an account
    sale is identified by what actually makes it one — `transferred_at`, set
    by the transfer that moves an unpaid sale onto the customer's ledger.
    """
    if not d.sale_id:
        return ""
    sale = db.get(Sale, d.sale_id)
    if sale is None:
        return ""
    # Moved onto the customer's ledger. Checked before "unpaid", because a
    # transferred sale keeps its pending status: the pharmacy is owed the
    # money on an account rather than still expecting it at the counter.
    if getattr(sale, "transferred_at", None):
        return "account"
    if sale.status in ("pending", "part_paid"):
        return "unpaid"

    methods = {t.method for t in
               db.query(SaleTender)
               .filter(SaleTender.sale_id == sale.id,
                       SaleTender.is_change.is_(False)).all()
               if t.method}
    if len(methods) > 1:
        return "split"
    if methods:
        return methods.pop()
    # One payment, in full, through the single-tender path. The sale is the
    # only record of it, and it is a true one.
    stamped = (sale.payment_method or "").strip().lower()
    return stamped if stamped in PAYMENT_SAID else ""


def settle(db: Session, d: Dispensing, *, driven: bool | None = None) -> bool:
    """Write down what the system worked out, if it has changed.

    Called wherever a dispensing's story moves on — collected, paid,
    dispatched — and cheap enough to call twice: it writes only on a change,
    because the happy path is somebody standing at a till waiting.
    """
    supply = supply_of(db, d, driven=driven)
    payment = payment_of(db, d)
    changed = False
    if supply and d.supply_type != supply:
        d.supply_type = supply
        changed = True
    if payment and d.payment_type != payment:
        d.payment_type = payment
        changed = True
    return changed


def settle_all(db: Session, rows) -> int:
    """Several dispensings at once, asking each sale's question once.

    A dispensing of six medicines writes six rows that all hang off ONE sale,
    and `supply_of` asks whether that sale was driven. Asked per row that is
    six round trips for one answer - about 570ms on the hosted database, on
    the path a pharmacist waits on with a patient in front of them.

    Returns how many rows changed. Writes nothing itself: the caller's
    transaction owns these rows, which is the whole reason this is called
    before the dispensing is committed rather than after.
    """
    rows = [r for r in rows if r is not None]
    if not rows:
        return 0
    driven: dict[int, bool] = {}
    for sale_id in {r.sale_id for r in rows if r.sale_id}:
        driven[sale_id] = bool(db.query(Waybill.id)
                               .filter(Waybill.sale_id == sale_id).first())
    return sum(1 for r in rows
               if settle(db, r, driven=driven.get(r.sale_id, False)))


def settle_sale(db: Session, sale_id: int) -> int:
    """Every dispensing behind one sale. Returns how many changed."""
    if not sale_id:
        return 0
    rows = (db.query(Dispensing)
            .filter(Dispensing.sale_id == sale_id).all())
    touched = sum(1 for d in rows if settle(db, d))
    if touched:
        db.commit()
    return touched


def signature_for(db: Session, d: Dispensing) -> str:
    """The mark taken at the door for this one, or "".

    Reached through the sale the dispensing and the waybill share rather than
    copied onto the dispensing: it is shown and never sorted, so it belongs
    beside the name it is a signature of.
    """
    if not d.sale_id:
        return ""
    w = (db.query(Waybill)
         .filter(Waybill.sale_id == d.sale_id,
                 Waybill.signature != "")
         .order_by(Waybill.delivered_at.desc()).first())
    return (w.signature if w else "") or ""


class ReviewError(RuntimeError):
    """Refused, with the sentence to show the patient."""


def review(db: Session, rows: list[Dispensing], *, rating: int,
           note: str = "") -> int:
    """What the patient thought, written against everything in one handover.

    ONE PROMPT, NOT ONE PER MEDICINE.
    A script with four items is one visit and one opinion. Asking four times
    is how a rating prompt gets dismissed and never answered again, so the
    portal asks once about the collection and the answer is written to every
    line in it. Reports still group by it, because it is a column on each row.
    """
    if not 1 <= int(rating) <= 5:
        raise ReviewError("Choose between one and five.")
    now = datetime.utcnow()
    for d in rows:
        d.rating = int(rating)
        d.review_note = (note or "").strip()[:2000]
        d.reviewed_at = now
    db.commit()
    return len(rows)
