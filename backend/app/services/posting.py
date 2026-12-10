"""Turning what happened in the shop into what the ledger says.

A ledger nobody posts to is a ledger nobody trusts, and one posted to by hand is
a ledger that reflects whoever last typed into it. So the postings here are
derived from the transaction, not entered against it.

The rules are ordinary double entry, but two of them are worth stating because
they are where pharmacy accounting usually goes wrong:

* **A medical aid sale is two debtors, not one.** The scheme owes the approved
  amount and the patient owes the levy, and they are collected by completely
  different processes weeks apart. Posting the whole sale to one debtor makes
  the ageing report meaningless and hides which of the two is actually late.

* **Cost of goods sold uses the cost frozen on the sale line**, never the
  product's cost price today. Stock is bought again at a different price every
  month; valuing last month's sales at this month's cost produces a margin that
  is confidently wrong and moves every time the buyer negotiates.

Posting is deliberately non-fatal. If the ledger refuses — a closed period, a
missing account: the sale still completes. A till that would not sell medicine
because the bookkeeping was unhappy would be a worse product than one whose
ledger is briefly behind, and the failure is recorded rather than swallowed.
"""
import logging
from datetime import date

from sqlalchemy.orm import Session, joinedload

from .. import branch_scope, tenancy

from ..config import settings
from ..models import JournalEntry, Sale
from . import filing, ledger

log = logging.getLogger("rx5000.posting")

# Where the money landed, by how it was tendered.
TENDER_ACCOUNT = {
    "cash": "1000",
    "card": "1010",
    "mobile_money": "1010",
    "eft": "1010",
    "account": "1100",
    "split": "1000",
}

REVENUE_ACCOUNT = {"medicine": "4000"}      # everything else is front shop
FRONT_SHOP = "4010"
SCHEME_DEBTORS = "1110"
PATIENT_DEBTORS = "1100"
VAT_OUTPUT = "2100"
COGS = "5000"
STOCK = "1200"
#: The cents asked for or let go because the counter has no coins. See
#: services/rounding.py; it is deliberately not revenue and not a discount.
ROUNDING = "4910"


def already_posted(db: Session, source: str, source_id: int) -> JournalEntry | None:
    return (db.query(JournalEntry)
            .filter(JournalEntry.source == source,
                    JournalEntry.source_id == source_id,
                    JournalEntry.status == "posted")
            .first())


def post_in_background(sale_id: int, pharmacy_id: int | None,
                       branch_id: int | None, user_id: int | None) -> None:
    """Post a settled sale on its own session, after the counter has its reply.

    WHY THIS IS NOT DONE WHILE SOMEBODY WAITS.

    Posting a one-line cash sale to the ledger costs about twenty round trips:
    the sale read back, the chart of accounts, the trading period, the next
    reference, the entry, five journal lines, and the balance check. At 95ms
    each on the hosted database that is roughly TWO SECONDS, and every one of
    them happens after the money is already in the drawer and the receipt is
    decided. The customer is standing there for bookkeeping.

    It was already treated as work that must not hold up a sale:
    `pos_router` ran it after the commit, committed it separately, and on
    failure logged it and left the sale standing. This moves it the last step -
    off the request entirely - and nothing about the accounting changes except
    when it happens, which is a moment later rather than a moment sooner.

    IF IT NEVER RUNS, NOTHING IS LOST AND NOTHING IS HIDDEN. `unposted_sales`
    already finds a sale with no journal entry, `GET /api/ledger/unposted`
    already lists them and `POST /api/ledger/backfill` already posts them,
    idempotently, in batches. That is not a safety net invented for this
    change; it is the existing feature for the existing failure, which is a
    posting that raised. A process that dies between the reply and this task
    lands in exactly the same place.

    ITS OWN SESSION, AND THE TENANT AND BRANCH SET BY HAND.

    The request's session goes back to the pool when the handler returns, and
    this runs after that. `job_session` carries the same stamps a request
    session does, but a background task is not run in the context that queued
    it - so the pharmacy is set explicitly, and the branch is narrowed to the
    one the sale was rung up in. Without the branch, `branch_scope.stamp` has
    nothing to write with and the journal entry lands belonging to no shop:
    in every branch's figures and in none of their reconciliations. The same
    fault that filed 1,081 stock findings nobody could see.

    And it COMMITS, because `job_session` does not: a `with job_session()`
    block closes without committing and every step still reports success.
    """
    from ..database import job_session

    db = job_session()
    token = None
    try:
        tenancy.set_current_pharmacy(pharmacy_id)
        if branch_id is not None:
            token = branch_scope.set_visible_branches(frozenset({branch_id}))
        sale = db.get(Sale, sale_id)
        if sale is None:
            log.warning("Sale %s vanished before it could be posted", sale_id)
            return
        #: Read now, for the notes below. A failure part way through a flush
        #: leaves the session refusing to load an expired attribute, so the
        #: one string the record needs has to be in hand before anything can
        #: go wrong.
        number = sale.sale_number
        result = post_sale(db, sale, user_id)
        db.commit()
        if not result.get("posted") and result.get("reason") not in (
                None, "already posted"):
            log.warning("Sale %s was not posted: %s",
                        sale_id, result.get("reason"))
    except Exception:                                      # noqa: BLE001
        # Logged and left. The sale stands - the money is in the drawer - and
        # `/api/ledger/unposted` is where this one now shows up.
        log.exception("Sale %s could not be posted to the ledger", sale_id)
        try:
            db.rollback()
        except Exception:                                  # noqa: BLE001
            pass
        # AND WHERE A PHARMACY CAN READ IT. The server log is not somewhere
        # anybody at a counter, or diagnosing one remotely, can look. See
        # `filing.write_down`.
        filing.write_down("posting to the ledger", number)
    # HOW IT WAS PAID, WRITTEN ONTO THE MEDICINE, in the same task and in its
    # own try: it is the other piece of filing that happens after the money
    # and that nobody at the counter can act on, and it was costing every
    # counter sale a round trip to be told a front-shop sale has no
    # dispensings. Its own `try` and not the one above, because a ledger
    # refusal must not stop the patient's record being told how they paid -
    # and because this one commits for itself.
    try:
        from . import supply_facts
        supply_facts.settle_sale(db, sale_id)
    except Exception:                                      # noqa: BLE001
        log.exception("Could not record how sale %s was paid", sale_id)
        try:
            db.rollback()
        except Exception:                                  # noqa: BLE001
            pass
        filing.write_down("recording how it was paid", number)
    finally:
        if token is not None:
            try:
                branch_scope.reset_visible_branches(token)
            except Exception:                              # noqa: BLE001
                pass
        db.close()


def post_sale(db: Session, sale: Sale, user_id: int | None = None) -> dict:
    """Post a settled sale. Idempotent: a sale posts once.

    Returns a result rather than raising, because the sale has already happened
    and the accounting must not be able to undo it.
    """
    # EVERYTHING THIS NEEDS OFF THE SALE, IN ONE STATEMENT.
    #
    # The caller commits before getting here - deliberately, so one step's
    # work is never thrown away by a later step's rollback - and a commit
    # EXPIRES every object in the session. So the
    # lines below walked `sale.items`, then each line's product, then the
    # claim, and each one was its own journey to the database for a row this
    # same request had just written. Three round trips on a one-line cash
    # sale, about 285ms, and more as the basket grows.
    #
    # `populate_existing` because the sale is in the identity map already;
    # without it the loader options are skipped and the lazy loads come back.
    from ..models import SaleItem as _SaleItem

    # FLUSHED FIRST, OR `populate_existing` READS OVER THE CALLER'S WORK.
    #
    # `populate_existing()` exists to overwrite what is in the identity map
    # with what is in the database, which is exactly right for the sale and
    # exactly wrong for anything the caller has changed and not yet written.
    # Autoflush is off in this application, so a pending change is not
    # written on the way past: it is simply overwritten and gone, with no
    # error and nothing in a log.
    #
    # The joinedload reaches `SaleItem.product`, so the objects quietly
    # restored include the PRODUCTS on the sale. A caller that takes stock
    # off a shelf and then posts the sale in the same session, before
    # committing, loses the stock movement - the row for it is written and
    # `quantity_on_hand` goes back to what it was. Found as four units
    # appearing out of nothing in
    # qa/a-returned-supply-is-not-still-on-the-shelf.py, which seeds exactly
    # that order.
    #
    # Today's three callers all commit before they get here, so this is a
    # trap rather than a live fault. It is the kind that is sprung by the
    # next person to call this correctly, and the same mistake has already
    # been made once in this codebase - see
    # `an-unflushed-change-is-invisible-and-then-gone`, where a claim
    # silently covered all four lines of a script.
    #
    # One flush, which costs nothing when there is nothing pending.
    db.flush()

    (db.query(Sale)
       .options(joinedload(Sale.items).joinedload(_SaleItem.product),
                joinedload(Sale.claim))
       .populate_existing()
       .filter(Sale.id == sale.id)
       .one())

    existing = already_posted(db, "sale", sale.id)
    if existing:
        return {"posted": False, "reason": "already posted",
                "reference": existing.reference}

    ledger.ensure_chart(db)

    lines: list[ledger.Line] = []

    # --- revenue, split by what was sold ---
    revenue: dict[str, float] = {}
    cost_total = 0.0
    for item in sale.items:
        category = (item.product.category if item.product else "") or ""
        account = REVENUE_ACCOUNT.get(category, FRONT_SHOP)
        ex_vat = round(item.line_total / (1 + (item.vat_rate or 0.0)), 2)
        revenue[account] = round(revenue.get(account, 0.0) + ex_vat, 2)
        cost_total += round((item.unit_cost or 0.0) * item.quantity, 2)

    for account, amount in revenue.items():
        if amount:
            lines.append(ledger.Line(account_code=account, credit=amount,
                                     description="Sales"))
    if sale.vat_amount:
        lines.append(ledger.Line(account_code=VAT_OUTPUT, credit=round(sale.vat_amount, 2),
                                 description="VAT on sales"))

    # --- the cents the counter could not take ---
    #
    # A claim leaves a shortfall to the cent and there are no coins here, so
    # the dispenser rounds what goes to the till and the patient hands over a
    # figure the drawer can actually make. The INVOICE did not change: revenue
    # and VAT above are the sale's own figures and the funder was asked for
    # what the funder was asked for. What changed is what came in, so the
    # difference is its own line rather than a nudge to any of theirs.
    #
    # Without it this entry does not balance and the sale does not post at
    # all — `ledger.post` refuses an unbalanced entry, which is the whole
    # reason it is trustworthy.
    rounded = round(float(getattr(sale, "rounding", 0.0) or 0.0), 2)
    if rounded:
        lines.append(ledger.Line(
            account_code=ROUNDING,
            debit=round(-rounded, 2) if rounded < 0 else 0.0,
            credit=rounded if rounded > 0 else 0.0,
            description=("Rounded up at the counter" if rounded > 0
                         else "Rounded down at the counter")))

    # --- what was received, and from whom ---
    claim = sale.claim
    if claim and claim.status in ("approved", "partial", "deferred"):
        # Two debtors, not one: the scheme and the patient are chased by
        # different people on different timescales.
        scheme_share = round(claim.amount_approved or 0.0, 2)
        # The rounding is the patient's side of the transaction and nobody
        # else's, so it lands on their share and not on the scheme's.
        patient_share = round((sale.total or 0.0) - scheme_share + rounded, 2)
        if scheme_share:
            lines.append(ledger.Line(
                account_code=SCHEME_DEBTORS, debit=scheme_share,
                description=f"Claim {claim.claim_number}",
                party_type="scheme", party_id=claim.medical_aid_id))
        if patient_share:
            lines.append(ledger.Line(
                account_code=TENDER_ACCOUNT.get(sale.payment_method, "1000"),
                # The ledger says what the counter says. A bookkeeper matching a
                # journal against a till slip should not have to work out that
                # "patient portion" and "shortfall" are the same money.
                debit=patient_share, description="Shortfall",
                party_type="patient", party_id=sale.patient_id))
    else:
        account = TENDER_ACCOUNT.get(sale.payment_method or "cash", "1000")
        party_type = "patient" if account == PATIENT_DEBTORS else ""
        party_id = sale.patient_id if party_type else None
        # WHO THE LEDGER WILL CHASE, which on an account sale is not the
        # person who took the medicine.
        #
        # `TENDER_ACCOUNT["account"]` has always been 1100, so the debit side
        # was right before anything could produce such a sale. The PARTY was
        # not: a hospital's bill would have aged against the patient, and the
        # debtors analysis would have shown forty patients owing small sums
        # where one hospital owes a large one. Nobody would have chased the
        # hospital, because the ledger would never have named it.
        if getattr(sale, "account_id", None):
            party_type, party_id = "account", sale.account_id
        lines.append(ledger.Line(
            account_code=account,
            debit=round(float(sale.total or 0.0) + rounded, 2),
            description=(f"On account: {sale.account_name}"
                         if getattr(sale, "account_id", None)
                         else f"Settled by {sale.payment_method}"),
            party_type=party_type,
            party_id=party_id))

    # --- cost of what left the shelf, at the cost frozen when it left ---
    cost_total = round(cost_total, 2)
    if cost_total:
        lines.append(ledger.Line(account_code=COGS, debit=cost_total,
                                 description="Cost of goods sold"))
        lines.append(ledger.Line(account_code=STOCK, credit=cost_total,
                                 description="Stock issued"))

    try:
        entry = ledger.post(
            db, entry_date=(sale.created_at.date() if sale.created_at else date.today()),
            description=f"Sale {sale.sale_number}", lines=lines,
            source="sale", source_id=sale.id,
            currency_code=sale.currency_code or "USD", user_id=user_id,
            # The till that rang it up, so revenue and cost of sales land at
            # the shop that earned them. Off the sale rather than the session,
            # because this also runs when the bookkeeper clears the unposted
            # queue from head office days later.
            branch_id=getattr(sale, "branch_id", None))
    except ledger.LedgerError as exc:
        # Never fatal. A till that refused to sell medicine because the
        # bookkeeping was unhappy would be a worse product than one whose ledger
        # is briefly behind, but the failure is recorded, not swallowed.
        log.warning("sale %s did not post: %s", sale.sale_number, exc)
        return {"posted": False, "reason": str(exc), "reference": ""}

    return {"posted": True, "reference": entry.reference,
            "total": entry_total(entry), "lines": len(entry.lines)}


def entry_total(entry: JournalEntry) -> float:
    return round(sum(l.debit for l in entry.lines), 2)


def post_reversal(db: Session, sale: Sale, user_id: int | None = None) -> dict:
    """Reverse a sale's posting when the sale itself is reversed."""
    entry = already_posted(db, "sale", sale.id)
    if not entry:
        return {"posted": False, "reason": "the sale was never posted"}
    try:
        reversal = ledger.reverse(db, entry, reason=f"Sale {sale.sale_number} reversed",
                                  user_id=user_id)
    except ledger.LedgerError as exc:
        log.warning("reversal of %s did not post: %s", sale.sale_number, exc)
        return {"posted": False, "reason": str(exc)}
    return {"posted": True, "reference": reversal.reference}


def unposted_sales(db: Session, limit: int = 200) -> list[dict]:
    """Sales the ledger has not caught up with.

    Posting is non-fatal, so this is the queue that stops "briefly behind" from
    becoming "quietly wrong". It is the first thing to read when the trial
    balance does not match the till.
    """
    posted = {e.source_id for e in db.query(JournalEntry)
              .filter(JournalEntry.source == "sale",
                      JournalEntry.status == "posted").all()}

    # A day posted as one takings journal covers every sale in it.
    #
    # A pharmacy's cash book is a daily takings entry, not eighty-one separate
    # ones, and this queue only knew about the per-sale kind. So a shop keeping
    # its books the ordinary way saw "four thousand sales have not reached the
    # ledger" for ever, on a trial balance that balanced perfectly — the exact
    # false alarm that teaches people to ignore the one screen whose whole job
    # is to be believed.
    summarised = {e.source_id for e in db.query(JournalEntry)
                  .filter(JournalEntry.source == "daily_takings",
                          JournalEntry.status == "posted").all()}

    rows = (db.query(Sale).filter(Sale.status == "paid")
            .order_by(Sale.created_at.desc()).limit(limit * 3).all())
    return [{"sale_id": s.id, "sale_number": s.sale_number,
             "total": s.total, "created_at": s.created_at}
            for s in rows
            if s.id not in posted
            and (not s.created_at
                 or int(s.created_at.strftime("%Y%m%d")) not in summarised)][:limit]


# ---------------------------------------------------------------------------
# The purchase side
#
# Without this the stock control account only ever goes down: sales credit it,
# nothing debits it, and within a month it is meaninglessly negative while the
# stock subledger says something else entirely. A ledger that only records half
# a business is not behind. It is wrong.
# ---------------------------------------------------------------------------

CREDITORS = "2000"
VAT_INPUT = "1300"


def post_stock_receipt(db: Session, order, user_id: int | None = None) -> dict:
    """Post goods received against a purchase order.

        Dr Stock          what the goods cost
        Dr VAT input      the recoverable tax
           Cr Creditors   what the supplier is owed

    Idempotent per order. Receiving is the event that creates the liability, not
    paying it — a pharmacy owes for stock the moment it is on the shelf, and a
    ledger that waits for the payment understates its creditors for a month.
    """
    existing = already_posted(db, "stock_receipt", order.id)
    if existing:
        return {"posted": False, "reason": "already posted",
                "reference": existing.reference}

    ledger.ensure_chart(db)
    goods = 0.0
    for item in order.items:
        received = getattr(item, "quantity_received", 0) or 0
        goods += round((item.unit_cost or 0.0) * received, 2)
    goods = round(goods, 2)
    if goods <= 0:
        return {"posted": False, "reason": "nothing received to post"}

    # VAT on purchases is recoverable, so it is an asset rather than part of the
    # cost of the goods. Folding it into stock would overstate cost of sales for
    # the life of the batch.
    rate = settings.VAT_RATE or 0.0
    net = round(goods / (1 + rate), 2) if rate else goods
    vat = round(goods - net, 2)

    lines = [ledger.Line(account_code=STOCK, debit=net, description="Goods received")]
    if vat:
        lines.append(ledger.Line(account_code=VAT_INPUT, debit=vat,
                                 description="VAT on purchases"))
    lines.append(ledger.Line(
        account_code=CREDITORS, credit=goods,
        description=f"Order {order.order_number}",
        party_type="supplier", party_id=order.supplier_id))

    try:
        entry = ledger.post(
            db, entry_date=date.today(),
            description=f"Goods received on {order.order_number}", lines=lines,
            source="stock_receipt", source_id=order.id, user_id=user_id,
            # The branch the goods were received into. A purchase order names
            # the branch that will take delivery, and the stock went onto that
            # branch's shelf, so the debit to stock belongs there too.
            branch_id=getattr(order, "branch_id", None))
    except ledger.LedgerError as exc:
        # Never fatal: the stock is on the shelf whatever the ledger thinks.
        log.warning("receipt for %s did not post: %s", order.order_number, exc)
        return {"posted": False, "reason": str(exc), "reference": ""}

    return {"posted": True, "reference": entry.reference,
            "goods": goods, "vat": vat, "lines": len(entry.lines)}


def unposted_receipts(db: Session, limit: int = 200) -> list[dict]:
    """Received orders the ledger has not caught up with."""
    from ..models import PurchaseOrder

    posted = {e.source_id for e in db.query(JournalEntry)
              .filter(JournalEntry.source == "stock_receipt",
                      JournalEntry.status == "posted").all()}
    rows = (db.query(PurchaseOrder).filter(PurchaseOrder.status == "received")
            .order_by(PurchaseOrder.id.desc()).limit(limit * 3).all())
    return [{"order_id": o.id, "order_number": o.order_number,
             "supplier_id": o.supplier_id}
            for o in rows if o.id not in posted][:limit]


def post_supplier_return(db: Session, out, user_id: int | None = None) -> dict:
    """Post goods going back to the wholesaler, the reverse of a receipt.

        Dr Creditors      what the supplier now owes back
           Cr Stock       the goods that left the shelf
           Cr VAT input   the tax that came back off with them

    Exactly the receipt entry turned round, because that is exactly what a
    return is: the goods and the liability both unwind together.

    WHY THIS EXISTS AT ALL

    Approving a return took stock off the shelf and left the creditor sitting
    at the full delivery value. The pharmacy owed money for goods it had sent
    back, on its own books, until somebody noticed and passed a manual
    journal. The blueprint's returns flow ends with "creditor account updated
    (credit posted)" and that was the one step with nothing behind it.

    Posted at APPROVAL rather than when the credit note arrives. The goods
    leave at approval, so the liability has to move with them; waiting for the
    supplier's paperwork would leave the ledger wrong for as long as they take,
    which is the exact gap this is closing.

    Idempotent per return, and never fatal. The stock has left the building
    whatever the ledger thinks, which is the same rule every other posting
    here follows.
    """
    existing = already_posted(db, "supplier_return", out.id)
    if existing:
        return {"posted": False, "reason": "already posted",
                "reference": existing.reference}

    ledger.ensure_chart(db)
    goods = round(sum(line.line_total for line in out.lines), 2)
    if goods <= 0:
        return {"posted": False, "reason": "nothing to post"}

    rate = settings.VAT_RATE or 0.0
    net = round(goods / (1 + rate), 2) if rate else goods
    vat = round(goods - net, 2)

    lines = [ledger.Line(
        account_code=CREDITORS, debit=goods,
        description=f"Return {out.reference}",
        party_type="supplier", party_id=out.supplier_id)]
    lines.append(ledger.Line(account_code=STOCK, credit=net,
                             description="Goods returned"))
    if vat:
        lines.append(ledger.Line(account_code=VAT_INPUT, credit=vat,
                                 description="VAT on goods returned"))

    try:
        entry = ledger.post(
            db, entry_date=date.today(),
            description=f"Goods returned on {out.reference}", lines=lines,
            source="supplier_return", source_id=out.id, user_id=user_id,
            # The branch the goods went back from, so the credit to stock
            # unwinds at the shelf the debit landed on.
            branch_id=getattr(out, "branch_id", None))
    except ledger.LedgerError as exc:
        log.warning("return %s did not post: %s", out.reference, exc)
        return {"posted": False, "reason": str(exc), "reference": ""}

    return {"posted": True, "reference": entry.reference,
            "goods": goods, "vat": vat}
