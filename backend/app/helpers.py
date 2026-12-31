"""Shared domain helpers: numbering, stock movements, batches/FEFO, schedule register."""
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .models import BatchAllocation, Product, RegisterEntry, StockBatch, StockMovement

REGISTER_SCHEDULE_MIN = 5  # S5 and S6 substances go into the electronic register
DEFAULT_SHELF_LIFE_DAYS = 730  # assumed expiry when none is supplied at receipt


def next_number(db: Session, model, prefix: str, field: str,
                *, period: str = "%y%m", width: int = 5) -> str:
    """The next document number for this pharmacy, this month.

    Read from the numbers already issued, not from a count of rows.

    FOUR SERVICES NEVER GOT THIS AND WENT ON COUNTING ROWS.

    Claims, authorisations, to-follows and branch transfers each kept their own
    `count() + 1`, which is the exact fault described below, and all four of
    their fields carry a per-pharmacy unique index. A dispensing to a medical
    aid on the demonstration database fails with "Something went wrong at our
    end" for that reason today: CLM260900374 is already taken, because claims
    have been reversed and the count walked backwards over numbers that were
    already issued.

    They were missed because the note beside `PER_TENANT_NUMBERS` in migrate.py
    said this function counts rows, so four services doing the same looked
    consistent with the shared one rather than left behind by it.

    `period` and `width` exist so those four keep the number format they have
    always had: a branch transfer is TRF-20260926-0001, stamped by the day and
    four digits wide, and a fix that renumbered every document in the product
    would be a worse change than the bug.

    Counting rows is wrong whenever a number is issued without adding a row, or
    a row is added without taking a number, and this system does both:

      finalising a draft takes a number and creates nothing, so the count does
        not move and the next caller is handed the SAME number;
      saving a draft creates a row and takes no number, so the count runs ahead
        of what has been issued and numbers are skipped.

    Every numbered document then carries a per-pharmacy UNIQUE index (see
    `PER_TENANT_NUMBERS` in migrate.py), so the duplicate is not a cosmetic
    oddity: Postgres refuses the insert and the request fails with a 500. In
    production that read as "Something went wrong at our end" on an ordinary
    prescription capture, immediately after a draft had been finished, and it
    would have done the same to a sale, a claim, a waybill or a lay-by, all
    nineteen of which are numbered here.

    So the highest number already issued this period is read back, and the
    candidate is then checked to be genuinely free. The check costs one indexed
    lookup and covers the two cases the arithmetic alone cannot: a width change
    once five digits are exhausted, and a number issued by a request that
    landed between this one's read and its write.

    Scoped to the pharmacy automatically: the model carries `TenantMixin`, so
    the query is filtered before it reaches the database, which is the same
    boundary the unique index is drawn on.

    AND READ ACROSS EVERY BRANCH, WHICH IS THE OTHER HALF OF THAT SENTENCE.

    Most of the models numbered here - `Sale`, `LayBy`, `Shift` among them -
    also carry `BranchScoped`, so an ordinary query against them is filtered
    to the branches the signed-in person can see. The unique index is NOT:
    `uq_sales_tenant_sale_number` is (pharmacy_id, sale_number), pharmacy
    wide. So a dispenser at one shop read the highest number THEIR shop had
    issued, added one, and collided with a number another shop had already
    taken - every time, on every attempt, because the next read gave the same
    answer again.

    Measured at CareXpress on 3 December 2026: Lobengula could not dispense a
    single script, and both faults the counter quoted were the same key,
    (5, INV261200026). It was invisible until that day because Lobengula's
    stock was undated and nothing there reached the point of taking a number.

    `every_branch()` makes the read match the index it is drawn against. It
    does NOT widen the pharmacy: `tenancy` is a separate scope and still
    applies, which is the boundary that matters.
    """
    from . import branch_scope
    stamp = f"{prefix}{datetime.utcnow():{period}}"
    column = getattr(model, field)
    # Two requests reading the same highest number issued the same next one, and
    # the second insert broke the unique index. Held until this transaction ends,
    # so the number is written before anybody else reads.
    from . import concurrency
    concurrency.serialise(db, f"number:{model.__tablename__}:{field}:{prefix}")

    with branch_scope.every_branch():
        highest = (db.query(func.max(column))
                   .filter(column.like(f"{stamp}%")).scalar())
    n = 1
    if highest:
        tail = str(highest)[len(stamp):]
        if tail.isdigit():
            n = int(tail) + 1

    # WHEN THE CANDIDATE DOES NOT HAVE TO BE CHECKED, AND WHEN IT DOES.
    #
    # The check below used to run unconditionally, and on Postgres it is a
    # whole round trip - about 95ms, on a path every sale, dispensing, claim
    # and waybill goes through, nineteen numbered documents in all. It is
    # usually asking a question the lock above has already answered.
    #
    # `serialise` is held until this transaction ends, so no other request in
    # this pharmacy can issue a number between the read above and the write
    # below. `max` is the highest issued, so `max + 1` is free by definition.
    # Two cases that reasoning does NOT cover, and both are decidable here
    # without asking the database again:
    #
    #   the width ran out - five digits exhausted, so the candidate is wider
    #     than every number this comparison was drawn against; and
    #   the width CHANGED - a legacy run four digits wide sorts above a
    #     current one five digits wide, because `max` on a string is not
    #     numeric ordering. `INV26119999` beats `INV261100012`, so `max + 1`
    #     is not the next number and may well be taken.
    #
    # Either of those and it walks, exactly as before. Neither, and the lock
    # is the answer.
    #
    # The lock plus `max` is only an answer because `max` is now read across
    # every branch. While it was not, this short circuit returned a number
    # another shop held and skipped the one check that would have caught it -
    # which is how a visibility rule turned into a 500 at a counter.
    sure = (n < 10 ** width
            and (not highest or len(str(highest)[len(stamp):]) == width))
    if sure:
        return f"{stamp}{n:0{width}d}"

    # Walk forward off any number already taken. Bounded, because an unbounded
    # loop against a database is how a slow page becomes a hung one.
    with branch_scope.every_branch():
        for _ in range(1000):
            candidate = f"{stamp}{n:0{width}d}"
            if not db.query(column).filter(column == candidate).first():
                return candidate
            n += 1
    raise RuntimeError(
        f"Could not find a free {field} for {stamp} after 1000 tries. "
        f"Something is issuing numbers faster than they can be recorded.")


def in_units(product: Product, quantity: int, in_packs: bool) -> int:
    """Turn a caller's number into the units stock is counted in.

    Stock is held in dispensable units — a tub of a thousand capsules is 1000.
    Callers do not all speak that language: a purchase order is in packs, a
    dispensing is in units, and both arrive as an integer called `quantity`.

    So the caller says which, every time, and this is the only place the
    multiplication happens. There is no default that is right for both, which is
    why `in_packs` has no sensible default and every door states it.
    """
    if not in_packs:
        return int(quantity)
    return int(quantity) * product.per_pack


def recount_from_batches(db: Session, product_ids) -> int:
    """Set `quantity_on_hand` to what the batches actually hold.

    THE COLUMN IS A CACHE AND THE BATCHES ARE THE RECORD. `quantity_on_hand`
    is the pharmacy's dispensable units across every branch; the batches are
    the same units counted with a branch, a date and a status against each.
    When the two disagree the batches are right, because they are what a
    dispensing walks and what a count is made against.

    WHY THIS EXISTS RATHER THAN MORE ARITHMETIC. Every place that had to
    arrive at this number worked it out for itself, and one of them -
    the opening-stock import - added `elsewhere + dated + keep`: stock at
    other branches, plus DATED batches here, plus the opening batch. A batch
    here with no expiry and a number other than OPENING is in none of those
    three, so it was dropped from the total silently. 1,979 products at
    CareXpress disagreed with their own batches, 1,901 of them reading LOW
    by 886,104 units in all, and 1,181 reading a flat zero over real stock -
    which a screen does not show as a discrepancy, it shows as "none in
    stock" to somebody holding the box.

    One derivation, no formula to get wrong. Returns how many rows changed.
    """
    ids = [int(p) for p in product_ids]
    if not ids:
        return 0
    held = dict(
        db.query(StockBatch.product_id,
                 func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
        .filter(StockBatch.product_id.in_(ids))
        .group_by(StockBatch.product_id).all())
    changed = 0
    for product in db.query(Product).filter(Product.id.in_(ids)).all():
        now = int(held.get(product.id, 0) or 0)
        if int(product.quantity_on_hand or 0) != now:
            product.quantity_on_hand = now
            changed += 1
    return changed


def move_stock(
    db: Session,
    product: Product,
    delta: int,
    movement_type: str,
    user_id: int | None,
    reference: str = "",
    notes: str = "",
    *,
    in_packs: bool = False,
    prescription_id: int | None = None,
    reason_code: str = "",
) -> StockMovement:
    """Apply a stock movement and record it. Negative delta = stock out.

    `in_packs` says whether `delta` counts packs or dispensable units. Stock is
    held in units; see `in_units` above.
    """
    from . import concurrency
    concurrency.lock_product(db, product)
    delta = in_units(product, delta, in_packs) if delta >= 0 else -in_units(
        product, -delta, in_packs)
    product.quantity_on_hand = (product.quantity_on_hand or 0) + delta
    movement = StockMovement(
        product_id=product.id,
        movement_type=movement_type,
        quantity_delta=delta,
        balance_after=product.quantity_on_hand,
        reference=reference,
        notes=notes,
        user_id=user_id,
        # What the person was doing when they moved it, where that was a
        # script. Null everywhere else, which is most of the time.
        prescription_id=prescription_id,
        # Why, from the list. See services/stock_reasons.
        reason_code=reason_code,
    )
    db.add(movement)
    return movement


def receive_stock_batch(
    db: Session,
    product: Product,
    quantity: int,
    user_id: int | None,
    batch_number: str = "",
    expiry_date: date | None = None,
    unit_cost: float | None = None,
    reference: str = "",
    in_packs: bool = False,
    movement_type: str = "receive",
    notes: str = "",
    branch_id: int | None = None,
    prescription_id: int | None = None,
    reason_code: str = "",
) -> StockBatch:
    """Receive stock as a tracked batch (airtime is exempt from batch tracking).

    Goods arrive *somewhere*. A batch with no branch is stock that exists in the
    database and on a shelf but appears at neither, so incoming stock is stamped
    with the receiving branch, defaulting to the default one.
    """
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="Receive quantity must be positive")
    # A delivery is counted in packs and the shelf is counted in units. Ten tubs
    # of a thousand is ten thousand capsules, and the batch has to be written in
    # the same currency the dispensing will draw from it in.
    quantity = in_units(product, quantity, in_packs)
    if branch_id is None:
        from .services import branches as _branches
        branch_id = _branches.branch_of(db, user_id) or _branches.default_branch(db).id
    from . import concurrency
    concurrency.lock_product(db, product)

    # ONE LOT, ONE BATCH ROW.
    #
    # A batch number names a manufacturing lot. The same product and the same
    # lot at the same branch is the SAME goods, so a second delivery from it
    # belongs on the row that is already there rather than beside it. Two rows
    # for one lot means a recall traces one of them, FEFO treats them as
    # separate queues, and a delivery note posted twice silently doubles the
    # shelf — which is the ordinary Monday mistake, not an exotic one.
    #
    # The importer has guarded this since it was written, with a comment
    # saying so. Neither receive path did.
    #
    # An expiry that disagrees is refused rather than merged. One lot cannot
    # have two expiry dates: either the number was mistyped or the date was,
    # and both are worth somebody's attention before the stock is on a shelf
    # and a patient is holding it.
    existing = None
    if batch_number:
        existing = (
            db.query(StockBatch)
            .filter(StockBatch.product_id == product.id,
                    StockBatch.branch_id == branch_id,
                    func.upper(StockBatch.batch_number) == batch_number.strip().upper())
            .first()
        )
    if existing is not None:
        wanted = expiry_date or existing.expiry_date
        if (existing.expiry_date and wanted and existing.expiry_date != wanted):
            raise HTTPException(
                status_code=400,
                detail=(f"{product.name}: batch {batch_number} is already on "
                        f"this shelf expiring {existing.expiry_date.isoformat()}, "
                        f"and this delivery says {wanted.isoformat()}. One lot "
                        "cannot have two expiry dates, so one of them is a "
                        "typing mistake. Check the box."))
        existing.quantity_received = (existing.quantity_received or 0) + quantity
        existing.quantity_remaining = (existing.quantity_remaining or 0) + quantity
        if unit_cost is not None:
            existing.unit_cost = unit_cost / product.per_pack
        product.quantity_on_hand = (product.quantity_on_hand or 0) + quantity
        db.add(StockMovement(
            product_id=product.id,
            movement_type=movement_type,
            quantity_delta=quantity,
            balance_after=product.quantity_on_hand,
            reference=reference,
            notes=(notes + f" | added to existing batch {existing.batch_number}").strip(" |"),
            user_id=user_id,
            branch_id=branch_id,
            prescription_id=prescription_id,
            reason_code=reason_code,
        ))
        return existing

    batch = StockBatch(
        product_id=product.id,
        batch_number=batch_number or f"AUTO-{datetime.utcnow():%y%m%d%H%M%S}",
        expiry_date=expiry_date or (date.today() + timedelta(days=DEFAULT_SHELF_LIFE_DAYS)),
        quantity_received=quantity,
        quantity_remaining=quantity,
        # PER UNIT, the same as the two quantities above it.
        #
        # This stored `product.cost_price`, which is what a PACK cost, against
        # a quantity that was converted to units three lines earlier. Every
        # reader that multiplies `quantity_remaining * unit_cost` was then
        # over by the pack size. A caller that passes a cost passes a per pack
        # one too, because that is what a purchase order line and a supplier
        # invoice carry, so it is converted here rather than at each call.
        unit_cost=(unit_cost / product.per_pack if unit_cost is not None
                   else product.unit_cost()),
        reference=reference,
        branch_id=branch_id,
    )
    db.add(batch)
    product.quantity_on_hand = (product.quantity_on_hand or 0) + quantity
    db.add(StockMovement(
        product_id=product.id,
        movement_type=movement_type,
        quantity_delta=quantity,
        balance_after=product.quantity_on_hand,
        reference=reference,
        notes=(notes + f" | batch {batch.batch_number} exp {batch.expiry_date}").strip(" |"),
        user_id=user_id,
        branch_id=branch_id,
        prescription_id=prescription_id,
        reason_code=reason_code,
    ))
    return batch


def may_go_out():
    """Batches a counter may actually hand over, as a filter.

    IN DATE, OR WITH NO DATE RECORDED AT ALL - AND THAT SECOND HALF IS A
    DECISION, TAKEN BY THE PHARMACY.

    It used to be `expiry_date >= today`, which in SQL is NULL for a batch
    with no date and therefore excluded it. The reasoning was sound on paper:
    First-Expiry-First-Out cannot place a batch it has no date for, so ask the
    counter for the date off the pack and the shelf dates itself one sale at a
    time.

    What it did in a real shop was stop one. An opening count says how many of
    each medicine are on the shelf and never what is printed on the boxes, so
    every opening batch arrives undated: Lobengula holds 288,170 units and
    could offer 234, because 287,935 of them have no date. Every search read
    `0`, every line read "not enough stock", and a branch full of medicine
    could not dispense.

    So, in the pharmacy's own words: "JUST PUT THE MEDICINE WITH NO EXPIRY
    DATA... IF THE MEDICINE IS THERE USE THE MEDICINE, IF THEY WANT TO PUT THE
    EXPIRY DATE THEY WILL."

    WHAT THIS DOES NOT CHANGE. A batch with a date in the past is still
    refused, by this filter and by `fefo.check`, and quarantined stock still
    does not go out. Nothing here invents a date, prints one on a label or
    claims one is known. An undated batch is drawn LAST - see `fefo_order` -
    so a pack whose expiry IS known still leaves before one whose expiry is
    not, which is the whole of what FEFO can honestly promise here.
    """
    return or_(StockBatch.expiry_date.is_(None),
               StockBatch.expiry_date >= date.today())


def fefo_order():
    """First expiry first out, with the undated at the back.

    Three terms, and the first one is the portability. `ORDER BY expiry_date`
    puts NULLs FIRST on SQLite and LAST on Postgres - this product runs on
    both, and a rotation that reverses itself between a developer's machine
    and a pharmacy is the worst kind of difference, because every test passes.
    `(expiry_date IS NULL) ASC` is false-then-true on both, so dated stock
    leads and undated follows, stated rather than inherited.
    """
    return (StockBatch.expiry_date.is_(None).asc(),
            StockBatch.expiry_date.asc(),
            StockBatch.id.asc())


def shelf_query(db: Session, product_ids, branch_id: int,
                allow_expired: bool = False):
    """The lots at one branch a stock-out may draw from, in rotation.

    ONE DEFINITION, TWO CALLERS, WHICH IS THE POINT.

    `consume_stock_fefo` walks this for one medicine; `shelf_for` below reads
    it for a whole basket in one statement. The filters decide what may leave
    a shelf - in date or undated, not quarantined, this branch - so a second
    copy of them is a second answer to "may this go out", and the two would
    drift the first time one of them was corrected.
    """
    query = (db.query(StockBatch)
             .filter(StockBatch.product_id.in_(list(product_ids)),
                     StockBatch.quantity_remaining > 0,
                     StockBatch.branch_id == branch_id))
    if not allow_expired:
        query = query.filter(may_go_out())
        # Quarantined stock does not go out. Held on the same flag as
        # `allow_expired` because the two callers that pass it are a write-off
        # and a stock take, and both of those are exactly the acts that have
        # to be able to reach quarantined goods.
        query = query.filter(StockBatch.status != "quarantined")
    return query.order_by(*fefo_order())


def shelf_for(db: Session, product_ids, branch_id: int,
              allow_expired: bool = False) -> dict[int, list]:
    """Every line's shelf, in ONE statement, keyed by medicine.

    WHAT THIS IS WORTH, AND WHERE.

    `consume_stock_fefo` read the shelf itself, once per line, so a five item
    basket asked the database five times for five answers it could have had in
    one: about 380ms of a cashier's wait on the hosted database at 95ms a
    round trip, and it grew with the basket.

    Passed on as `shelf=`, and the walk still filters `quantity_remaining > 0`
    out of what it is handed - because two lines of one basket can draw on the
    same medicine, and the first one's take is subtracted on these very
    objects before the second one looks. The ordering is `fefo_order`, which
    names no medicine, so grouping the rows by product preserves each one's
    rotation exactly as a single-product query would have given it.
    """
    ids = {int(p) for p in product_ids if p}
    if not ids:
        return {}
    out: dict[int, list] = {}
    for batch in shelf_query(db, ids, branch_id, allow_expired).all():
        out.setdefault(batch.product_id, []).append(batch)
    return out


def stock_without_a_good_date(db: Session, product: Product, branch_id: int) -> tuple[int, int]:
    """Units at this branch that dispensing cannot count: (undated, expired)."""
    undated = (db.query(func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
               .filter(StockBatch.product_id == product.id,
                       StockBatch.quantity_remaining > 0,
                       StockBatch.branch_id == branch_id,
                       StockBatch.expiry_date.is_(None))
               .scalar() or 0)
    expired = (db.query(func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
               .filter(StockBatch.product_id == product.id,
                       StockBatch.quantity_remaining > 0,
                       StockBatch.branch_id == branch_id,
                       StockBatch.expiry_date < date.today())
               .scalar() or 0)
    return int(undated), int(expired)


def dated_stock(db: Session, product: Product, branch_id: int) -> int:
    """Units at this branch that dispensing can draw.

    In date, or with no date recorded - see `may_go_out`, which is where that
    decision is explained. The name is kept because six callers use it and the
    question they are asking is unchanged: how much of this can go out here.
    """
    return int(db.query(func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
               .filter(StockBatch.product_id == product.id,
                       StockBatch.quantity_remaining > 0,
                       StockBatch.branch_id == branch_id,
                       may_go_out())
               .scalar() or 0)


def date_undated_stock(db: Session, product: Product, expiry: date, user_id: int | None,
                       branch_id: int | None = None) -> list[StockBatch]:
    """Record the expiry read off the pack on this branch's undated stock.

    The CareXpress opening stock arrived as one batch per product with no expiry,
    which dispensing cannot draw from: its whole point is refusing stock that
    might be out of date. Rather than let undated stock through, the dispenser
    holding the pack is asked for the date printed on it, and the batch is dated
    with it — so the shelf is dated one dispensing at a time, and the label that
    goes on the box carries a real expiry.

    Each dating is recorded as a zero-quantity stock movement: who read the date,
    when, and onto which batch. A batch has nowhere else to say it.
    """
    if branch_id is None:
        from .services import branches as _branches
        branch_id = _branches.branch_of(db, user_id) or _branches.default_branch(db).id
    undated = (db.query(StockBatch)
               .filter(StockBatch.product_id == product.id,
                       StockBatch.quantity_remaining > 0,
                       StockBatch.branch_id == branch_id,
                       StockBatch.expiry_date.is_(None))
               .all())
    for batch in undated:
        batch.expiry_date = expiry
        db.add(StockMovement(
            product_id=product.id, movement_type="adjustment", quantity_delta=0,
            balance_after=product.quantity_on_hand or 0,
            reference=f"EXPIRY {batch.batch_number}"[:60],
            notes=f"Expiry {expiry:%d %b %Y} recorded from the pack at dispensing.",
            user_id=user_id, branch_id=branch_id,
        ))
    db.flush()
    return undated


def consume_stock_fefo(
    db: Session,
    product: Product,
    quantity: int,
    movement_type: str,
    user_id: int | None,
    reference: str = "",
    notes: str = "",
    sale_item_id: int | None = None,
    allow_expired: bool = False,
    branch_id: int | None = None,
    in_packs: bool = False,
    prescription_id: int | None = None,
    reason_code: str = "",
    prefer_batch_id: int | None = None,
    override_note: str = "",
    already_locked: bool = False,
    shelf: dict[int, list] | None = None,
    sale_item=None,
) -> list[BatchAllocation]:
    """Draw stock First-Expiry-First-Out, from one branch.

    Expired batches are skipped for dispensing and sales (allow_expired=False)
    but remain usable for write-offs.

    `prefer_batch_id` names a lot to take ahead of the rotation. It moves that
    batch to the front of the walk and changes NOTHING else: the lot is still
    checked for branch, expiry, quarantine and stock, and anything the walk
    cannot fill from it carries on FEFO down the rest of the shelf. An
    override is permission to break the rotation rule, never a safety one.
    Authorisation is the caller's business, because only the caller knows
    whether a supervisor stood there; see services/fefo.py.

    `branch_id` is the till's branch. It defaults to the default branch, which
    is what a single-shop pharmacy has and never thinks about. It matters the
    moment there are two shops: without it a dispenser in Bulawayo would draw
    against a batch sitting in Harare, decrementing stock that is four hundred
    kilometres away and handing the patient something the shelf does not hold.
    Every path that consumes stock comes through here, so scoping it here scopes
    all of them.
    """
    if branch_id is None:
        from .services import branches as _branches
        branch_id = _branches.branch_of(db, user_id) or _branches.default_branch(db).id
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be positive")
    # A till sells boxes and a dispensary sells tablets; the batches are in
    # tablets. Converted here so the FEFO walk below draws the right amount
    # whichever door the sale came through.
    # WHAT WAS ASKED FOR, IN THE UNIT IT WAS ASKED IN. Kept because the
    # refusal below is read by whoever typed the number, and a till typed 1.
    # "not enough stock at this branch (969 available)" answers a request for
    # one pack with a number sixty times larger than it, which reads as a
    # fault in the system rather than as an answer, and cannot be acted on.
    asked = int(quantity)
    quantity = in_units(product, quantity, in_packs)
    # The shelf as it is now, not as it was when this request first looked:
    # two counters reading ten units each drew one and both wrote nine.
    #
    # `already_locked` is for a caller that has taken every line's lock in one
    # go - see `concurrency.lock_products`, which exists because this was
    # three round trips per medicine. The lock is TRANSACTION-scoped, so if
    # that caller took it, it is still held here and re-taking it would buy
    # nothing but a journey. A caller that does not say so locks again, which
    # is slower and still right.
    from . import concurrency
    if not already_locked:
        concurrency.lock_product(db, product)

    # THE SHELF, EITHER READ HERE OR HANDED OVER ALREADY READ.
    #
    # `shelf` is a whole basket's lots fetched in one statement by
    # `shelf_for`, which uses the same `shelf_query` this falls back to - so
    # what a caller passes in cannot be a wider set than what we would have
    # asked for ourselves. The `quantity_remaining > 0` is re-applied in
    # Python because an earlier line of the same basket may already have
    # drained a lot to nothing on these very objects.
    if shelf is not None:
        batches = [b for b in shelf.get(product.id, [])
                   if (b.quantity_remaining or 0) > 0]
    else:
        batches = shelf_query(db, [product.id], branch_id, allow_expired).all()

    # A NAMED LOT GOES FIRST, AND ONLY FIRST.
    #
    # Moved to the head of the same list rather than replacing it, so a lot
    # holding three units of a ten unit supply gives its three and the other
    # seven come off the shelf in rotation, which is what happens in the room.
    # It is taken from `batches` rather than fetched separately, so every
    # filter above still applies to it: naming a quarantined or out of branch
    # lot cannot smuggle it past the checks by way of the override.
    if prefer_batch_id:
        chosen = [b for b in batches if b.id == int(prefer_batch_id)]
        if chosen:
            batches = chosen + [b for b in batches if b.id != int(prefer_batch_id)]

    available = sum(b.quantity_remaining for b in batches)
    if available < quantity:
        # THE SENTENCE BELOW COUNTS THE SHELF WITH THREE MORE QUERIES, so
        # what this basket's earlier lines have already taken has to be down
        # there first. A caller that flushes once at the end (see
        # `pos_router._basket_onto`) has those takes in Python only, and
        # without this the refusal would quote stock another line of the same
        # sale has already claimed. The transaction is about to be rolled
        # back by the refusal, so this costs nothing anybody waits for twice.
        db.flush()
        total_any = (
            db.query(StockBatch)
            .filter(StockBatch.product_id == product.id,
                    StockBatch.quantity_remaining > 0,
                    StockBatch.branch_id == branch_id)
            .count()
        )
        # If another branch holds it, say so. "Insufficient stock" sends someone
        # to reorder; "Bulawayo has 40" sends them to raise a transfer, which is
        # the same afternoon rather than the next delivery.
        elsewhere = (
            db.query(func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
            .filter(StockBatch.product_id == product.id,
                    StockBatch.quantity_remaining > 0,
                    StockBatch.branch_id != branch_id)
            .scalar() or 0
        )
        hint = (f" Another branch holds {int(elsewhere)} unit(s), "
                "raise a transfer." if elsewhere else "")

        # SAID IN THE UNIT IT WAS ASKED IN, AND THE REMAINDER NAMED.
        #
        # A till asks for packs; the shelf is counted in dispensable units.
        # Answering one with the other is why a cashier at Chinamano read
        # "not enough stock (969 available)" against a basket of one and
        # tried again, then adjusted the count, then tried again. The shelf
        # held 969 tablets of a pack of 1000, so the true answer was that
        # there is no whole pack to sell and 969 loose ones from dispensing -
        # which is a different job from reordering, and only says so if the
        # sentence says so.
        if in_packs and product.per_pack > 1:
            whole, loose = divmod(int(available), int(product.per_pack))
            have = f"{whole} whole pack(s)" if whole else "no whole pack"
            if loose:
                have += (f" and {loose} loose unit(s) of a pack of "
                         f"{int(product.per_pack)}")
            shelf_says = (f"{product.name}: {asked} pack(s) asked for, "
                          f"{have} at this branch.")
        else:
            shelf_says = (f"{product.name}: {asked} asked for, "
                          f"{int(available)} available at this branch.")
        # Named only when some of the shelf really is undated or expired. A plain
        # shortage used to come through here too and read "only 4 in-date units
        # — . Take the expired stock off the shelf." on a shelf with none.
        parts: list[str] = []
        action = ""
        if not allow_expired and total_any and available < quantity:
            # Say which it is. This said "check batches for expired stock" for
            # every shortfall of dated stock, and on the CareXpress import most
            # of it is not expired at all: the opening stock came in as one
            # batch per product with no expiry recorded, which a dated check
            # cannot count. A dispenser was sent looking for expired packs on a
            # shelf of good ones.
            # Only the expired half now. Undated units are counted in
            # `available` above - see `may_go_out` - so they can no longer be
            # the reason a line is short, and the sentence that offered to
            # date a pack would be offering a cure for the wrong illness.
            _undated, expired = stock_without_a_good_date(db, product, branch_id)
            if expired:
                parts.append(f"{expired} unit(s) are past their expiry")
                action = " Take the expired stock off the shelf."
        if parts:
            raise HTTPException(
                status_code=400,
                detail=(shelf_says + " Of what is here, "
                        + " and ".join(parts) + "." + action + hint),
            )
        raise HTTPException(
            status_code=400,
            detail=shelf_says + hint,
        )

    allocations: list[BatchAllocation] = []
    remaining = quantity
    for batch in batches:
        if remaining <= 0:
            break
        take = min(batch.quantity_remaining, remaining)
        batch.quantity_remaining -= take
        remaining -= take
        product.quantity_on_hand = (product.quantity_on_hand or 0) - take
        # Said on the movement for the lot that was actually jumped to, not on
        # the ones the walk carried on to afterwards. A report counting
        # overrides counts packs taken out of turn, and the remainder that
        # came off the shelf in rotation was not taken out of turn.
        jumped = (override_note and prefer_batch_id
                  and batch.id == int(prefer_batch_id))
        db.add(StockMovement(
            product_id=product.id,
            movement_type=movement_type,
            quantity_delta=-take,
            balance_after=product.quantity_on_hand,
            reference=reference,
            notes=(notes + f" | batch {batch.batch_number} exp {batch.expiry_date}"
                   + (f" | taken ahead of rotation: {override_note}" if jumped else "")
                   ).strip(" |"),
            user_id=user_id,
            branch_id=branch_id,
            prescription_id=prescription_id,
            reason_code=reason_code,
            # The lot itself, beside the sentence that names it. The sentence
            # stays: it carries the expiry and the out of rotation note, and a
            # person reading one movement wants to read it rather than resolve
            # an id. This is the half a QUERY can use, which is the half a
            # recall needs.
            batch_id=batch.id,
        ))
        # THE LINE ITSELF WHERE THE CALLER HAS IT, so no flush is needed to
        # learn its id. `sale_item` is the ORM object; the unit of work
        # inserts it before this row and fills the foreign key in. That is
        # what lets a basket flush once at the end instead of once a line -
        # see `pos_router._basket_onto`. `sale_item_id` stays for the callers
        # that genuinely only hold a number.
        allocation = BatchAllocation(
            batch_id=batch.id, quantity=take, reference=reference,
            **({"sale_item": sale_item} if sale_item is not None
               else {"sale_item_id": sale_item_id}),
        )
        db.add(allocation)
        allocations.append(allocation)
    return allocations


def restore_allocations(
    db: Session,
    product: Product,
    sale_item_id: int,
    user_id: int | None,
    reference: str = "",
) -> int:
    """Return voided stock to the exact batches it was drawn from."""
    from . import concurrency
    concurrency.lock_product(db, product)
    allocations = (
        db.query(BatchAllocation).filter(BatchAllocation.sale_item_id == sale_item_id).all()
    )
    restored = 0
    for allocation in allocations:
        batch = allocation.batch
        batch.quantity_remaining += allocation.quantity
        product.quantity_on_hand = (product.quantity_on_hand or 0) + allocation.quantity
        restored += allocation.quantity
        db.add(StockMovement(
            product_id=product.id,
            movement_type="return",
            quantity_delta=allocation.quantity,
            balance_after=product.quantity_on_hand,
            reference=reference,
            notes=f"void, restored to batch {batch.batch_number}",
            user_id=user_id,
        ))
        db.delete(allocation)
    return restored


def return_sale_stock(db: Session, sale, user_id: int | None, reference: str) -> None:
    """Put a reversed sale's stock back where it came from.

    Shared by the two ways a sale is undone, because they must leave inventory
    in the same state. A void withdraws the sale outright; a credit note leaves
    the original receipt standing and files a reversing one, which is the only
    lawful route once a receipt has been filed with the revenue authority. The
    fiscal treatment differs: the stock does not. The goods came back over the
    counter either way, and they belong in the batches they were drawn from so
    they keep their expiry dates.
    """
    for item in sale.items:
        product = item.product
        if not product or product.category == "airtime":
            continue
        restored = restore_allocations(db, product, item.id, user_id, reference=reference)
        if restored < item.quantity:  # sales that predate batch tracking
            move_stock(db, product, item.quantity - restored, "return", user_id,
                       reference=sale.sale_number, notes="reversal (untracked)")
        record_register_entry(db, product, item.quantity, "adjustment", user_id,
                              reference=reference)

    # Give back any pre-authorisation the sale had drawn. Without this the
    # patient silently loses cover for medicine they handed back.
    from .services import authorisation as _authorisation
    _authorisation.release(db, reference=sale.sale_number,
                           claim_id=sale.claim.id if sale.claim else None)

    # The ledger follows the goods. A sale that came back must not still be
    # sitting in revenue.
    from .services import posting as _posting
    _posting.post_reversal(db, sale, user_id)


def ensure_opening_batches(db: Session) -> int:
    """Create OPENING batches for stock that predates batch tracking."""
    created = 0
    products = db.query(Product).filter(Product.category != "airtime").all()
    for product in products:
        tracked = (
            db.query(StockBatch)
            .filter(StockBatch.product_id == product.id)
            .with_entities(StockBatch.quantity_remaining)
            .all()
        )
        tracked_qty = sum(q for (q,) in tracked)
        untracked = (product.quantity_on_hand or 0) - tracked_qty
        if untracked > 0:
            db.add(StockBatch(
                product_id=product.id,
                batch_number="OPENING",
                expiry_date=date.today() + timedelta(days=540),
                quantity_received=untracked,
                quantity_remaining=untracked,
                # `untracked` comes off quantity_on_hand, so it is units, and
                # the cost beside it has to be per unit too.
                unit_cost=product.unit_cost(),
                reference="opening stock",
            ))
            created += 1
    return created


def record_register_entry(
    db: Session,
    product: Product,
    delta: int,
    entry_type: str,
    user_id: int | None,
    patient_id: int | None = None,
    doctor_id: int | None = None,
    prescription_item_id: int | None = None,
    reference: str = "",
    branch_id: int | None = None,
) -> RegisterEntry | None:
    """Record an S5/S6 register entry. No-op for lower schedules.

    WHICH SHOP'S REGISTER, WHERE THE CALLER KNOWS AND THE SESSION CANNOT.

    Left unset, `branch_scope`'s before_flush stamps the row with the one
    branch in force. That is right for a dispensing, which happens at the
    counter the request is scoped to. It is wrong for a branch transfer:
    that work runs inside `every_branch()`, so no single branch is in force,
    the stamper logs a warning and leaves the column NULL - and a register
    line belonging to no shop appears in no shop's register, which for the
    one record an inspector reads per shop is the same as not writing it.
    """
    if (product.schedule or 0) < REGISTER_SCHEDULE_MIN:
        return None
    entry = RegisterEntry(
        product_id=product.id,
        schedule=product.schedule,
        entry_type=entry_type,
        quantity_delta=delta,
        balance_after=product.quantity_on_hand,
        patient_id=patient_id,
        doctor_id=doctor_id,
        prescription_item_id=prescription_item_id,
        user_id=user_id,
        reference=reference,
        branch_id=branch_id,
    )
    db.add(entry)
    return entry


def refuse_if_retired(product: Product, doing: str) -> None:
    """A line taken out of use cannot be used for anything NEW.

    Deactivating a product hid it from the pickers and stopped there. The
    catalogue search would not offer it, the dispensary would not suggest it,
    and every endpoint that took a `product_id` would still accept one: a
    stale browser tab, a barcode on an old box, a saved basket, an import
    naming the code. So a line retired precisely BECAUSE it should not go out
    any more could still be dispensed, sold, received and transferred, and
    nothing on any screen looked wrong.

    WHAT IS STILL ALLOWED, AND WHY IT HAS TO BE

    Correcting and writing off. A product is usually retired while there is
    still stock on the shelf, and that stock has to be counted, written off
    and reconciled afterwards. Refusing those would leave the units stranded
    on the books with no lawful way to remove them, which is a worse problem
    than the one this fixes.

    So: nothing new goes OUT to a patient or IN from a supplier, and the
    housekeeping that empties the shelf is untouched.
    """
    if product is not None and product.active is False:
        raise HTTPException(
            status_code=400,
            detail=(f"{product.name} has been taken out of use, so it cannot "
                    f"be {doing}. Stock already on the shelf can still be "
                    "counted or written off. If this line is wanted again, "
                    "put it back into use first."))
