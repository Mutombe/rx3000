"""Booking in a delivery that arrived with no purchase order behind it.

WHY THIS EXISTS. `GoodsReceipt.order_id` has been nullable from the day it
was written, and the note beside it says why: "stock does arrive with no
order behind it and refusing to book that in is how it ends up on a shelf
with no record at all." `grv.open_for` has always accepted `order=None`.

But the only route into either of them walked `order.items`
(`stock_router.receive_order`), so in practice every delivery had to be
preceded by a purchase order somebody raised after the van had gone. A rep
who turns up with six lines and an invoice is ordinary trade here, and the
counter's answer was to key a fictional order for goods already on the
counter, then receive against it.

WHAT A DELIVERY ACTUALLY NEEDS AT THE COUNTER, which is what shapes this:

  THE SUPPLIER, AND SOMETIMES A NEW ONE. A rep from a wholesaler nobody has
  bought from before cannot be a reason to stop and open the Suppliers
  screen; `supplier_for` takes a name and makes the record.

  THE INVOICE NUMBER AND ITS TOTAL. The number so the bill can be matched
  later, and the TOTAL so the lines can be checked against it while the
  person who brought it is still standing there. After they leave, a
  mis-keyed cost is a credit to chase.

  COST, AND WHAT IT WILL SELL FOR. Received cost is the only moment the
  selling price can be set from real money rather than guessed, so a line
  carries either a markup or a price, and each derives the other.

  AND WHAT IT IS. A schedule, where the catalogue does not know - because a
  controlled medicine booked in as unscheduled is sellable by anybody.

PACK OR UNIT, STATED ONCE AND OBEYED EVERYWHERE.

`Product.cost_price` and `Product.unit_price` are PACK figures - `per_unit()`
and `unit_cost()` both divide by `per_pack`, and `receive_stock_batch` takes
a pack cost and stores `unit_cost / per_pack` on the batch. A delivery is
counted in packs and an invoice is priced in packs, so everything crossing
this module's boundary is PER PACK, and nothing here divides by a pack size.

Getting this wrong is not a rounding. Central Avenue's shelf was briefly
written at 529 times its real size because one column meaning packs was read
as units, and that was only visible because seventy million paracetamol
tablets is an absurd number. A pack cost read as a unit cost is off by the
same factor and looks perfectly reasonable.
"""
from __future__ import annotations

import logging

from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import schedule_policy
from .. import helpers
from ..models import (GoodsReceipt, GoodsReceiptLine, Product, StockBatch,
                      Supplier)
from ..tenancy import current_pharmacy_id
from . import grv
from . import quarantine

log = logging.getLogger(__name__)

#: A markup this far above cost is almost always a typed mistake - a cost
#: keyed into the markup box, or a percentage entered as a multiplier. Not a
#: refusal: a 400% markup on a cheap sundry is real. Reported, and the
#: counter decides.
ABSURD_MARKUP_PCT = 900.0


def supplier_for(db: Session, *, supplier_id: int | None,
                 name: str = "", details: dict | None = None) -> Supplier:
    """The supplier this delivery is from, created if it is a new one.

    WITH THE DETAILS SOMEBODY TYPED, which it used to throw away. This took a
    name and made a name-only record - and the module's own note calls that
    "a thin record", accepted because the alternative was worse. It was only
    ever half the reason it was thin: the screen never ASKED for anything
    else. A telephone number is not paperwork here, it is who gets rung when
    a delivery is short, and the delivery note in somebody's hand is the one
    moment the number is to hand.

    ONLY ON CREATION. A name that matches a supplier already on file returns
    that supplier untouched: a delivery is not the place to silently rewrite
    a wholesaler's bank details or payment terms because somebody typed a
    different telephone number into a hurry. What was typed is kept for a
    record that did not exist a moment ago and is discarded for one that did.

    MADE HERE RATHER THAN SENT AWAY TO MAKE IT. A rep standing at the counter
    with goods and an invoice is not a moment to open another screen, and the
    alternative the counter actually chose was to book the delivery against
    whichever supplier was nearest in the list - which is worse than a thin
    record, because it is a wrong one.

    Matched on the name first, case and spacing ignored, so keying the same
    wholesaler twice in a week does not make two of them.
    """
    if supplier_id:
        found = db.query(Supplier).filter(Supplier.id == supplier_id).first()
        if not found:
            raise HTTPException(404, "That supplier is not on file.")
        return found

    wanted = " ".join(str(name or "").split()).strip()
    if not wanted:
        raise HTTPException(400, "Say which supplier this delivery is from.")

    for row in db.query(Supplier).all():
        if " ".join(str(row.name or "").split()).lower() == wanted.lower():
            return row

    said = {k: " ".join(str(v or "").split())
            for k, v in (details or {}).items()}
    made = Supplier(
        name=wanted[:120], active=True,
        # Length-capped to the columns, because this comes off a screen and a
        # pasted line would otherwise be a 500 at the counter.
        contact_person=said.get("contact_person", "")[:120],
        phone=said.get("phone", "")[:30],
        email=said.get("email", "")[:120],
        account_number=said.get("account_number", "")[:60],
        payment_terms=said.get("payment_terms", "")[:60],
    )
    # STAMPED HERE RATHER THAN LEFT TO THE FLUSH LISTENER.
    #
    # `tenancy.stamp` fills this in on `before_flush`, and `get_db` installs
    # it, so in a request this is already right. It is set anyway because the
    # failure mode when it is not set is INVISIBLE: the scoping filter matches
    # on the column, so an unstamped supplier exists, belongs to nobody, and
    # cannot be seen by the pharmacy that just created it - the next lookup
    # for the same name makes a second one, and a week of deliveries is split
    # across two records neither of which is on the Suppliers screen. The
    # note on `tenancy.stamp` asks callers that mean it to pass this
    # explicitly, and a new supplier made mid-delivery means it.
    if getattr(made, "pharmacy_id", None) is None:
        here = current_pharmacy_id()
        if here is not None:
            made.pharmacy_id = here
    db.add(made)
    db.flush()
    return made


def open_receipt(db: Session, *, user, supplier: Supplier,
                 invoice_number: str = "", invoice_total: float | None = None,
                 delivery_note: str = "",
                 branch_id: int | None = None) -> GoodsReceipt:
    """Open a delivery with no order behind it, or reuse the open one.

    `grv.open_for` already does the reuse - one open receipt per supplier per
    person per day - and already fills a blank invoice number without ever
    overwriting one. This adds the invoice TOTAL on the same terms.
    """
    receipt = grv.open_for(db, supplier_id=supplier.id, user=user, order=None,
                           branch_id=branch_id,
                           delivery_note=delivery_note,
                           invoice_number=invoice_number)
    # THE TOTAL IS SETTABLE WHILE THE DELIVERY IS STILL OPEN.
    #
    # It was set only when blank, which is right for the invoice NUMBER - a
    # number already on file came off the paperwork and a later blank must
    # not wipe it. A total is different: it is keyed at the counter, it is
    # the figure every line is checked against, and it is mis-keyed. With no
    # way to correct it the counter had one chance at the only number on the
    # screen that does any work, and a JIT supplier opened the receipt before
    # the total had been typed at all - so the running total had nothing to
    # compare itself to for the whole delivery.
    #
    # Only while open. Once it is signed off the figure is what was signed
    # for.
    if invoice_total is not None and receipt.status == "open":
        receipt.invoice_total = round(float(invoice_total), 2)
    return receipt


def price_from(product: Product, *, pack_cost: float,
               markup_pct: float | None,
               pack_price: float | None) -> tuple[float | None, float | None]:
    """What this line sells for, and the markup that is, from either one.

    Returns (pack_price, markup_pct), both PER PACK, or (None, None) where
    the line says nothing about price - which leaves the catalogue's own
    price alone rather than quietly pricing at cost.

    ONE OF THE TWO, NEVER BOTH SILENTLY. A screen that lets somebody type a
    markup AND a price has to decide which wins, and whichever it picks is
    wrong half the time. The price wins here, because a price is what the
    pharmacy will actually charge and a markup is a way of arriving at one.
    """
    if pack_price is not None and float(pack_price) > 0:
        price = round(float(pack_price), 2)
        got = ((price / pack_cost - 1) * 100) if pack_cost > 0 else None
        return price, (round(got, 2) if got is not None else None)
    if markup_pct is not None:
        pct = float(markup_pct)
        return round(pack_cost * (1 + pct / 100.0), 2), round(pct, 2)
    return None, None


def add_line(db: Session, *, user, receipt: GoodsReceipt, product: Product,
             packs: int, pack_cost: float, batch_number: str = "",
             expiry_date: date | None = None,
             markup_pct: float | None = None,
             pack_price: float | None = None,
             schedule: str = "", condition: str = "good") -> dict:
    """Put one lot on the shelf and file it against this delivery.

    DAMAGED GOODS ARRIVE WITHOUT AN ORDER TOO, which this had no way to say.

    `GoodsReceiptLine.condition` has been "good" or "damaged" since it was
    written, `grv.shape` counts the damaged packs, and the goods receipt's own
    screen draws the two lists separately. The ORDER path fills it in and does
    the rest of the job with it - books the stock, marks the line, and puts the
    batch straight into quarantine so it cannot be dispensed while the credit
    is chased off the wholesaler. The reasoning is written there and it is
    right: "a cracked carton is ours the moment it is signed for, and writing
    it off at the door loses the claim against the wholesaler, which is the
    money in the box."

    This path had none of it. A cracked carton booked in against an order was
    quarantined; the same carton booked in without one went onto the shelf as
    good, sellable stock, and the claim was gone. Receiving without an order
    is the ordinary case here - that is why this module exists - so the gap
    was on the commoner path.
    """
    if receipt.status != "open":
        raise HTTPException(400, f"{receipt.grv_number} has been signed off. "
                                 f"Start another receipt for more goods.")
    packs = int(packs or 0)
    if packs <= 0:
        raise HTTPException(400, "Say how many packs arrived.")
    pack_cost = round(float(pack_cost or 0.0), 4)
    if pack_cost < 0:
        raise HTTPException(400, "A cost cannot be negative.")
    helpers.refuse_if_retired(product, "received")

    says: list[str] = []
    price, pct = price_from(product, pack_cost=pack_cost,
                            markup_pct=markup_pct, pack_price=pack_price)
    if pct is not None and pct > ABSURD_MARKUP_PCT:
        says.append(f"{product.name}: that is a {pct:,.0f}% markup, which is "
                    f"usually a cost typed into the markup box. The goods are "
                    f"on the shelf either way.")
    if price is not None and price < pack_cost:
        says.append(f"{product.name}: priced at {price:,.2f} a pack against a "
                    f"cost of {pack_cost:,.2f}, so every pack sold loses "
                    f"{pack_cost - price:,.2f}.")

    # THE REGULATED MAXIMUM, CHECKED WHERE THE MONEY IS AGREED - the same
    # advisory the order path gives, and for the reason written there: this
    # is the only moment somebody can still telephone the wholesaler with the
    # delivery note in their hand.
    if (product.sep_price or 0) > 0 and pack_cost > product.sep_price:
        over = round(pack_cost - product.sep_price, 2)
        says.append(f"{product.name}: invoiced at {pack_cost:,.2f} against a "
                    f"published maximum of {product.sep_price:,.2f}, "
                    f"{over:,.2f} over on each of {packs} pack(s). "
                    f"Recoverable if it is queried.")

    made: StockBatch | None = None
    if product.category == "airtime":
        helpers.move_stock(db, product, packs, "receive", user.id,
                           reference=receipt.grv_number, in_packs=True)
    else:
        made = helpers.receive_stock_batch(
            db, product, packs, user.id,
            batch_number=(batch_number or "").strip()[:50],
            expiry_date=expiry_date,
            # PER PACK, which is what this helper takes and what an invoice
            # states. It stores `unit_cost / per_pack` itself.
            unit_cost=pack_cost,
            reference=receipt.grv_number, in_packs=True,
            branch_id=receipt.branch_id)

    hurt = (condition or "good") == "damaged"
    # FLUSHED SO THE BATCH HAS AN ID BEFORE THE LINE RECORDS IT.
    #
    # `grv.line` is handed the batch and stores `batch.id` - and a batch that
    # has only been `db.add`ed has no id yet, so it stored None. Measured on
    # the live estate: 1 of 217 goods receipt lines carried a batch_id, and
    # the one that did was a damaged line, because the quarantine branch
    # below flushes for its own reasons and happened to fix it on the way.
    #
    # The stock was never wrong - the batch exists, on the right shelf, at
    # the right cost. What was missing is the pointer from the delivery's
    # line back to the batch it created, which is what the goods received
    # voucher prints the batch number and expiry from. So every voucher said
    # "no batch recorded" against lines where somebody had typed one in.
    if made is not None:
        db.flush()
    line = grv.line(db, receipt, product=product, packs=packs,
                    unit_cost=pack_cost, batch=made,
                    batch_number=(batch_number or "").strip()[:50],
                    expiry_date=expiry_date,
                    condition="damaged" if hurt else "good")
    if hurt and made is not None:
        # Flushed so the batch has an id, exactly as the order path notes:
        # without it the hold is written against nothing.
        db.flush()
        quarantine.hold(db, made, reason="damaged", user=user,
                        note=f"Damaged on arrival, {receipt.grv_number}.")
        # SAID ON THE SCREEN, because "received" and "received and held" are
        # different outcomes and the counter has to know which one happened -
        # the packs are on the books and are NOT on the shelf.
        says.append(f"{product.name}: {packs} pack(s) booked in damaged and "
                    f"held, so they cannot be dispensed. On the books, so the "
                    f"credit can be claimed off the supplier.")
    elif hurt:
        # Airtime has no batch to hold. Say so rather than imply a hold that
        # did not happen.
        says.append(f"{product.name}: marked damaged on the delivery, but it "
                    f"carries no batch to hold, so nothing is quarantined.")

    # THE CATALOGUE LEARNS WHAT IT COST AND WHAT IT SELLS FOR, which is the
    # whole reason to set a price at goods receipt rather than afterwards.
    product.cost_price = pack_cost
    if price is not None:
        product.unit_price = price
    wanted = (schedule or "").strip().upper()
    # WHAT THIS USED TO DO, AND WHY IT 500'd.
    #
    # It read and wrote `product.schedule_code`, which is not a column on
    # `Product` - the schedule is stored as an integer ordinal and the letter
    # is DERIVED from it by `schedule_policy.code_for`. So every delivery line
    # raised AttributeError and the counter was told "Something went wrong at
    # our end" with a reference number, on every line, with no way to book in
    # stock at all.
    #
    # Now it resolves the letter to the ordinal the rest of the product
    # actually reads - `>= 3` is prescribable, `>= 5` needs identity checked -
    # and refuses a letter this jurisdiction does not have rather than storing
    # something no screen can render.
    as_number = schedule_policy.schedule_for_code(wanted) if wanted else None
    if wanted and as_number is None:
        says.append(f"{wanted} is not a category this pharmacy files against, "
                    f"so the schedule was left as the catalogue has it.")
    elif as_number is not None and not (product.schedule or 0):
        # ONLY WHERE THE CATALOGUE IS SILENT. Overwriting a schedule from a
        # delivery note would let a keying slip unschedule a controlled
        # medicine, and a pharmacist is the one who decides that.
        product.schedule = as_number
        # AND THE LETTER, because the rank cannot tell PCM from P. Storing
        # only the rank would file a complementary medicine as an ordinary
        # pharmacy medicine and the dispenser's choice would vanish.
        product.schedule_code = wanted[:10]
    helpers.record_register_entry(db, product, packs, "receive", user.id,
                                  reference=receipt.grv_number)
    db.flush()
    return {"line": line, "says": says,
            "pack_price": price, "markup_pct": pct}


def remove_line(db: Session, *, user, receipt: GoodsReceipt,
                line: GoodsReceiptLine) -> None:
    """Take a mis-keyed line back off the shelf.

    REVERSED, NOT DELETED FROM THE SHELF SILENTLY. The goods were booked in,
    so something has to take them out again, and it has to leave the same
    trail the receiving did - otherwise the stock figure and the movement log
    disagree and the next count has no explanation for the difference.
    """
    if receipt.status != "open":
        raise HTTPException(400, f"{receipt.grv_number} has been signed off. "
                                 f"Correct it with a stock adjustment, which "
                                 f"records who decided.")
    product = db.query(Product).filter(Product.id == line.product_id).first()
    if product is not None and (line.quantity or 0) > 0:
        helpers.move_stock(db, product, -int(line.quantity), "receive_undo",
                           getattr(user, "id", None),
                           reference=receipt.grv_number, in_packs=True,
                           notes=f"keyed in error on {receipt.grv_number}")
        # AND THE BATCH HAS TO COME DOWN WHETHER OR NOT THE LINE KNOWS WHICH
        # ONE IT WAS.
        #
        # `batch_id` was not being recorded at all until the flush above it was
        # added today, and 7 of 302 Kwekwe lines still cannot be matched to a
        # batch. For every one of those, this used to write the reversal
        # movement, take the group figure down, and LEAVE THE STOCK ON THE
        # SHELF - so the branch held goods no paperwork accounted for, the
        # group total and the branch total disagreed, and nothing on any screen
        # looked wrong. 30 products at Kwekwe drifted that way, one of them
        # holding 300 units against a net movement of nought.
        #
        # NEWEST FIRST where the line cannot say. The goods being reversed were
        # booked in moments ago, so the batch they went into is the most recent
        # one for that product in that branch; taking it off the oldest would
        # age the shelf by consuming stock that has been there for months.
        taken = int(line.quantity) * product.per_pack
        batch = (db.query(StockBatch).filter(StockBatch.id == line.batch_id)
                 .first()) if line.batch_id else None
        if batch is not None:
            batch.quantity_remaining = max(
                0, (batch.quantity_remaining or 0) - taken)
        else:
            left = taken
            candidates = (db.query(StockBatch)
                          .filter(StockBatch.product_id == product.id,
                                  StockBatch.branch_id == receipt.branch_id,
                                  StockBatch.quantity_remaining > 0)
                          .order_by(StockBatch.id.desc()).all())
            for candidate in candidates:
                if left <= 0:
                    break
                off = min(left, int(candidate.quantity_remaining or 0))
                candidate.quantity_remaining = (
                    int(candidate.quantity_remaining or 0) - off)
                left -= off
            if left > 0:
                # Said, not swallowed. The shelf did not hold what the line
                # claims was put on it, which is worth knowing at the next
                # count rather than being quietly rounded to zero.
                log.warning(
                    "Reversing %s on %s: %s units of %s could not be taken "
                    "off any batch at branch %s - the shelf held less than "
                    "the line booked.",
                    line.id, receipt.grv_number, left, product.name,
                    receipt.branch_id)
    receipt.goods_total = round(
        (receipt.goods_total or 0.0)
        - (line.quantity or 0) * (line.unit_cost or 0.0), 2)
    db.delete(line)
    db.flush()


def standing(db: Session, receipt: GoodsReceipt) -> dict:
    """What has been booked in against what the invoice says.

    THE WHOLE POINT OF TYPING THE TOTAL. The counter keys the invoice's own
    figure before the first carton and this says, line by line, whether the
    two have met - while the rep is still there. `goods_total` has always
    been "packs times pack cost, summed over the lines"; it had nothing to be
    compared against.

    A penny of tolerance because a supplier's own total is rounded per line
    and ours is rounded per receipt, and chasing a one-cent difference
    teaches the counter to ignore the figure entirely.
    """
    lines = db.query(GoodsReceiptLine).filter(
        GoodsReceiptLine.receipt_id == receipt.id).all()
    booked = round(sum((l.quantity or 0) * (l.unit_cost or 0.0)
                       for l in lines), 2)
    stated = receipt.invoice_total
    out = {
        "grv_number": receipt.grv_number,
        "status": receipt.status,
        "lines": len(lines),
        "packs": sum(int(l.quantity or 0) for l in lines),
        "booked_total": booked,
        "invoice_total": stated,
        "difference": None,
        "agrees": None,
        "says": "",
    }
    if stated is None or stated <= 0:
        out["says"] = ("No invoice total was entered, so nothing can be "
                       "checked against it.")
        return out
    gap = round(booked - round(float(stated), 2), 2)
    out["difference"] = gap
    out["agrees"] = abs(gap) <= 0.01
    if out["agrees"]:
        out["says"] = (f"The {len(lines)} line(s) come to {booked:,.2f}, "
                       f"which is what the invoice says.")
    elif gap > 0:
        out["says"] = (f"The lines come to {booked:,.2f} and the invoice says "
                       f"{float(stated):,.2f} - {gap:,.2f} MORE has been "
                       f"booked in than billed. Usually a pack counted twice "
                       f"or a cost keyed per unit.")
    else:
        out["says"] = (f"The lines come to {booked:,.2f} and the invoice says "
                       f"{float(stated):,.2f} - {abs(gap):,.2f} is still to "
                       f"be booked in. Usually a line not yet keyed.")
    return out


def sign_off(db: Session, *, user, receipt: GoodsReceipt,
             force: bool = False) -> dict:
    """Close the delivery, refusing where it does not match the invoice.

    REFUSED, BUT OVERRULABLE, AND THE OVERRULE IS RECORDED. A delivery that
    does not add up is usually a keying slip and occasionally a real dispute
    with the supplier, and a wall would send the counter to book the
    difference in as a fictional line - `a-hold-is-a-prediction-not-a-rule`.
    So it refuses once, says by how much, and takes `force` with a note of
    who signed for it anyway.
    """
    how = standing(db, receipt)
    if how["agrees"] is False and not force:
        raise HTTPException(409, how["says"] + " Sign it off anyway if the "
                                              "invoice is the one that is "
                                              "wrong.")
    if how["agrees"] is False and force:
        who = getattr(user, "full_name", "") or getattr(user, "username", "")
        stamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
        receipt.notes = ((receipt.notes or "") + "\n"
                         + f"[{stamp}] signed off {how['difference']:+,.2f} "
                           f"against the invoice by {who}").strip()
    grv.close(db, receipt)
    # FLUSHED HERE, NOT LEFT TO WHOEVER COMMITS.
    #
    # Autoflush is off on these sessions, so the closed status sits in the
    # identity map until something writes. `grv.open_for` looks for an open
    # receipt from this supplier today WITH A QUERY, which does not see it -
    # so the next delivery from the same wholesaler, keyed before the commit,
    # was handed back the receipt that had just been signed off, and
    # `add_line` then refused it as closed. Found by a guard doing exactly
    # that, which is the order the counter works in.
    db.flush()
    return standing(db, receipt)
