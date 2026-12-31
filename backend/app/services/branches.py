"""Branches: more than one shop, one set of books.

The single idea this module protects is that **stock is held per branch**. Once
a business has two shops, `Product.quantity_on_hand` stops being a fact and
becomes an average nobody asked for: twenty boxes across the group tells a
dispenser in Bulawayo nothing about whether they can serve the patient in front
of them. So on-hand is computed from the batches at a branch, never read from
the product row.

The product column is not deleted, because a single-shop pharmacy is the common
case and every existing screen relies on it. It is treated as the group total
and labelled as such.

Transfers are two-sided for the same reason. Goods despatched from Avondale are
not on the shelf in Bulawayo yet; showing them as available at the destination
invites someone to sell stock that is in a car on the Harare road. Despatch
removes, receipt adds, and the gap between the two is stock in transit.
"""
import json
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from .. import concurrency
from ..models import Branch, BranchTransfer, Product, StockBatch, StockMovement


class BranchError(ValueError):
    """Raised when a branch operation cannot be completed."""


def default_branch(db: Session) -> Branch:
    """The branch a till belongs to when nobody has said otherwise.

    Every installation has one, created on first use. Without it, rows written
    before branches existed would have nowhere to belong, and "we do not know
    which shop sold this" is not a state worth allowing into a ledger.
    """
    branch = db.query(Branch).filter(Branch.is_default.is_(True)).first()
    if branch:
        return branch
    branch = db.query(Branch).order_by(Branch.id).first()
    if branch:
        branch.is_default = True
        db.commit()
        return branch
    branch = Branch(code="MAIN", name="Main branch", is_default=True, active=True)
    db.add(branch)
    db.commit()
    db.refresh(branch)
    return branch


def branch_of(db: Session, user_id: int | None) -> int | None:
    """Which shelf this person is standing at.

    Every path that consumes stock fell back to the DEFAULT branch when nobody
    said otherwise, and no caller ever said otherwise — so a dispenser at
    CareXpress Chinamano, with 1,936 products on the shelf beside them, was
    drawing against Central's and being told "not enough stock at this branch".
    The message was true; the branch was the wrong one.

    Returns None for a user with no branch on record, so the default still
    applies for the single-shop pharmacy that never thinks about any of this.
    """
    if not user_id:
        return None
    from ..models import User
    user = db.get(User, user_id)
    return int(user.branch_id) if user is not None and user.branch_id else None


def standing_branch(db: Session, user) -> int | None:
    """Which shop this person is writing a row in. One answer, one place.

    `branch_of` answers "where are they placed", which is not the same
    question: an unplaced person is placed nowhere and still standing
    somewhere. Every screen that creates a row belonging to a place needs
    THIS answer, and two screens working it out two different ways is how a
    sale and the shift it was rung under end up in different shops.

    In order:

      where they are placed. A decision somebody made, so it wins;

      the branch the request is scoped to, where that names exactly one. A
      relief pharmacist who has picked a shop on the way in has said which;

      the only branch there is, which is every single-shop pharmacy and every
      new tenant on its first morning;

      nothing, which means somebody covering several shops has not said which
      one. The caller refuses rather than guesses - a row filed to the wrong
      shop is worse than a row the till would not take, because the first is
      found at year end and the second is found immediately.
    """
    placed = branch_of(db, getattr(user, "id", None))
    if placed:
        return int(placed)

    from .. import branch_scope
    ids = branch_scope.visible_branch_ids()
    if ids is not None and len(ids) == 1:
        return int(next(iter(ids)))

    return branch_scope.the_only_branch(db)


def ensure_backfilled(db: Session) -> int:
    """Give every pre-branch row a home.

    Run once on startup. A nullable branch_id on historical stock would make
    every branch query silently wrong rather than loudly wrong: the rows would
    simply not appear anywhere, and a batch that exists but belongs to no branch
    is stock that has vanished from the system while sitting on a shelf.
    """
    branch = default_branch(db)
    filled = 0

    # Every model that has a branch, asked of the models themselves.
    #
    # This used to name three of them — stock batches, movements and sales —
    # and shifts, lay-bys, petty cash and stock takes all have a branch too.
    # They were never filled, so a hundred and two shifts belonged to no shop
    # and the branch scorecard showed every one of them zero staff, zero tills
    # and no cash-up accuracy at all. That is the failure this docstring already
    # warns about, and the list was how it happened: a list is a thing somebody
    # has to remember to add to.
    from ..database import Base

    for mapper in Base.registry.mappers:
        model = mapper.class_
        if not hasattr(model, "branch_id"):
            continue
        # A TABLE WHERE "NO BRANCH" IS AN ANSWER, NOT A GAP.
        #
        # The sweep above deliberately asks the models rather than keeping a
        # list, because a list is a thing somebody forgets to add to. The cost
        # of that is this: a model whose NULL means "the group" gets branded
        # with the default branch the first time the server boots after the
        # column lands, and nothing on any screen looks wrong afterwards.
        #
        # So a model says so itself, next to its own column, where whoever
        # adds the column is already reading. `SupplierInvoice` is the first:
        # a wholesaler's statement, an insurance premium and every invoice
        # recorded before the column existed are the group's, not Central
        # Avenue's.
        if getattr(model, "__branch_optional__", False):
            continue
        rows = db.query(model).filter(model.branch_id.is_(None)).count()
        if rows:
            db.query(model).filter(model.branch_id.is_(None)).update(
                {model.branch_id: branch.id}, synchronize_session=False)
            filled += rows

    if filled:
        db.commit()
    return filled


def standing_at(db: Session, user, asked: int | None = None) -> int:
    """`standing_branch`, with a shop the caller may name and never None.

    NOT A SECOND OPINION. `standing_branch` above already works out where
    somebody is standing and this delegates to it rather than re-deciding -
    a near-copy with its own precedence is how two screens come to disagree
    about which shop a row belongs to, which is the thing that function was
    written to stop. This adds exactly two things to it, and nothing else:

      A SHOP THE REQUEST NAMED, where that is one this person may see. An
      area manager picks a branch and that is an answer; naming one outside
      their reach is not, so it falls through rather than writing a row that
      vanishes from their own screen the moment it exists.

      AN ANSWER EVERY TIME. `standing_branch` returns None for somebody
      covering several shops who has not said which, because the paths it
      was written for should refuse rather than guess. The paths here cannot
      refuse - a till that will not say whether it can sell something is
      worse than one that answers for the shop the operator is placed at -
      so the last resort is `default_branch`, which is the honest meaning of
      a default: what is left when nobody has said anything at all.

    WHY THE PIPES NEEDED IT. `default_branch` is the row flagged
    `is_default`, at this group Central Avenue, and reaching for it directly
    is how a till at Kwekwe came to ask Central Avenue's shelves: a
    pharmacist stood at a counter holding 120 capsules and was told "This
    branch has none of that in stock" while the inventory page beside her
    said 120. The same trap had already been found in stock takes - seven
    counts opened over Central Avenue by people standing in Chinamano - and
    fixed there, in that one router. It was never the stock take's bug.
    """
    from .. import branch_scope

    if asked:
        seen = branch_scope.visible_branch_ids()
        if seen is None or int(asked) in seen:
            return int(asked)
    standing = standing_branch(db, user)
    if standing is not None:
        return int(standing)
    return default_branch(db).id


def on_hand(db: Session, product_id: int, branch_id: int) -> int:
    """What is actually on the shelf at this branch.

    Summed from batches rather than read from `Product.quantity_on_hand`, which
    is the group total and is the wrong number to answer a dispenser's question.
    """
    total = (db.query(func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
             .filter(StockBatch.product_id == product_id,
                     StockBatch.branch_id == branch_id)
             .scalar())
    return int(total or 0)


def on_hand_many(db: Session, product_ids, branch_id: int | None,
                 *, sellable_only: bool = False) -> dict[int, int]:
    """What this branch holds, for a whole page of products in one query.

    The list-shaped twin of `on_hand`, and the reason it exists rather than
    that one in a loop: a screen of fifty products was fifty round trips, so
    every caller that needed branch figures for a list quietly used
    `Product.quantity_on_hand` instead and showed the group's.

    `sellable_only` is the difference between the two questions people ask of
    the same shelf. Off, it answers "what is here", which is what a count, a
    valuation or a transfer wants: expired and quarantined stock is still
    physically on the premises and still has to be accounted for. On, it
    answers "what can I hand to this patient", which is what the FEFO walk will
    actually allow, so a screen promising five cannot be refused by the
    dispensing path a second later for stock it could see and could not use.

    A branch of None means nobody has said which shop, and the answer is the
    group: every branch's batches summed. That is the honest reading for a
    single-shop pharmacy, which is most of them, and it keeps this usable as a
    drop-in wherever a branch may or may not be known.
    """
    ids = [int(p) for p in product_ids]
    if not ids:
        return {}
    query = (db.query(StockBatch.product_id,
                      func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
             .filter(StockBatch.product_id.in_(ids),
                     StockBatch.quantity_remaining > 0))
    if branch_id is not None:
        query = query.filter(StockBatch.branch_id == branch_id)
    if sellable_only:
        query = query.filter(StockBatch.status != "quarantined")
        # WHAT MAY GO OUT, WHICH IS NOT THE SAME AS WHAT HAS A DATE ON IT.
        #
        # THIS COMMENT SAID THE OPPOSITE FOR WEEKS AND IT COST A DIAGNOSIS.
        # It read "UNDATED STOCK IS NOT SELLABLE, WHATEVER THIS USED TO SAY",
        # over a line that calls `may_go_out`, which admits a null expiry.
        # The code was right and its own explanation was wrong, so a false
        # shortfall was blamed on undated stock, fixed, type-checked and
        # nearly shipped - against data that proves the two figures agree.
        #
        # The pharmacy's decision, in their words: "JUST PUT THE MEDICINE
        # WITH NO EXPIRY DATA... IF THE MEDICINE IS THERE USE THE MEDICINE."
        # Two branches were loaded from a stock export with no expiry column,
        # so their whole opening shelf is undated and refusing it closed a
        # shop full of medicine. See `helpers.may_go_out` for the whole of it.
        #
        # So what this drops is quarantined and EXPIRED, and nothing else.
        # Undated is counted here and counted again in `here_undated` as a
        # subset, so a screen can say "105, and 105 of them still need a date
        # off the pack" rather than picking one of the two.
        from .. import helpers as _h
        query = query.filter(_h.may_go_out())
    held = {pid: int(qty or 0) for pid, qty in query.group_by(StockBatch.product_id).all()}
    # Every product asked about gets an answer. A missing key reads as "not
    # known" and a zero reads as "none here", and the caller almost always
    # means the second.
    return {pid: held.get(pid, 0) for pid in ids}


def where_else(db: Session, product_ids, not_branch_id: int | None) -> dict[int, list[dict]]:
    """Which OTHER branches can hand this over, biggest shelf first.

    "its happening even when the stock is there" - and it was there. At
    another shop. The console is branch-scoped and correctly so; what it could
    not do was say where the medicine had gone, so "wants more than the shelf
    holds" read as the software miscounting a shelf the dispenser was looking
    at. One extra query turns that into a transfer somebody can raise.

    Sellable only, because offering a branch's expired stock as the answer to
    a shortage is worse than saying nothing. Returns `[]` for a product no
    other branch holds, so the caller never has to tell absent from unasked.
    """
    ids = [int(x) for x in product_ids]
    if not ids:
        return {}
    from .. import helpers as _h
    rows = (db.query(StockBatch.product_id, StockBatch.branch_id,
                     func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
            .filter(StockBatch.product_id.in_(ids),
                    StockBatch.quantity_remaining > 0,
                    StockBatch.status != "quarantined",
                    _h.may_go_out())
            .group_by(StockBatch.product_id, StockBatch.branch_id).all())
    names = {b.id: b.name for b in db.query(Branch).all()}
    out: dict[int, list[dict]] = {pid: [] for pid in ids}
    for product_id, branch_id, units in rows:
        if not units or branch_id == not_branch_id:
            continue
        out.setdefault(product_id, []).append(
            {"branch_id": branch_id,
             "branch": names.get(branch_id, f"branch {branch_id}"),
             "units": int(units)})
    for pid in out:
        out[pid].sort(key=lambda r: -r["units"])
    return out


def stock_at(db: Session, branch_id: int, *, low_only: bool = False) -> list[dict]:
    """Everything this branch holds, with the group total alongside it.

    Both numbers are shown because both get asked: "can I serve this patient"
    is a branch question, and "should we reorder" is usually a group one.
    """
    rows = (db.query(StockBatch.product_id,
                     func.sum(StockBatch.quantity_remaining).label("qty"))
            .filter(StockBatch.branch_id == branch_id,
                    StockBatch.quantity_remaining > 0)
            .group_by(StockBatch.product_id).all())
    by_product = {r.product_id: int(r.qty or 0) for r in rows}
    if not by_product:
        return []
    found = (db.query(Product)
             .filter(Product.id.in_(list(by_product))).all())
    products = {p.id: p for p in found}

    # WHAT THIS BRANCH WANTS, NOT WHAT THE GROUP WANTS.
    #
    # This compared each branch's shelf against the PRODUCT's reorder level,
    # which is the group's. So the shop beside the clinic, which gets through
    # four times the amoxicillin, was judged against a figure set for three
    # shops, and read as comfortable while it ran out every Friday.
    #
    # Resolved in one query for the whole page. See services/levels: a branch
    # that has never been asked inherits the group's, which is every branch
    # and every line until somebody says otherwise.
    from . import levels
    wanted = levels.for_branch(db, branch_id, found)

    out = []
    for pid, qty in by_product.items():
        product = products.get(pid)
        if not product:
            continue
        mine = wanted.get(pid, {})
        level = int(mine.get("reorder_level") or 0)
        if low_only and qty > level:
            continue
        out.append({
            "product_id": pid,
            "name": product.name,
            "here": qty,
            "group_total": product.quantity_on_hand or 0,
            "reorder_level": level,
            "below_reorder": qty <= level,
            # Whether this shop has an opinion of its own, so a screen can say
            # so rather than leaving somebody to wonder why two branches show
            # different levels for the same medicine.
            "own_level": bool(mine.get("from_branch", {}).get("reorder_level")),
            "group_level": int(product.reorder_level or 0),
        })
    return sorted(out, key=lambda r: r["name"])


def _register_the_move(db: Session, *, product_id: int, delta: int,
                       reference: str, branch_id: int,
                       other_branch_id: int | None,
                       user_id: int | None) -> None:
    """Write the controlled register line for a branch transfer.

    THE REGISTER DID NOT KNOW TRANSFERS HAPPENED. Every other way a
    controlled substance moves writes a line here - dispensing, receiving a
    delivery, an adjustment, a write-off, a return, a compound - and moving
    one to another shop wrote a `StockMovement` and nothing else. Measured
    on the live estate before this was written: 133 movements of schedule
    5/6 products between Care Xpress branches, 100,349 units, from May 2025
    to December 2026, and nought register lines for any of them. A register
    an inspector reads is the one record that is supposed to account for
    every unit, and a hundred thousand of them left by a door it could not
    see.

    `record_register_entry` is a no-op below schedule 5, so this is called
    on every transfer and writes on the few that matter.

    WHICH SHOP IT WENT TO, IN THE REFERENCE. The register row points at a
    document, and for a transfer that document is the note - but "IBT-123"
    alone does not say whether this shelf gained or lost, nor to whom. The
    branch CODE goes in beside it, short enough that 60 characters holds
    both, so the line reads as the paper book's would: out to CX-CHI.
    """
    from .. import helpers as _h

    product = db.get(Product, product_id)
    if product is None:
        return
    where = ""
    if other_branch_id:
        other = db.get(Branch, other_branch_id)
        if other is not None:
            where = other.code or other.name or ""
    arrow = "to" if delta < 0 else "from"
    said = f"{reference} {arrow} {where}".strip() if where else reference
    _h.record_register_entry(
        db, product, delta,
        "transfer_out" if delta < 0 else "transfer_in",
        user_id, reference=said[:60], branch_id=branch_id)


def _next_reference(db: Session) -> str:
    """The next transfer reference. See `helpers.next_number`.

    The format is kept exactly: TRF, the full date, four digits. It counted
    every transfer ever made rather than the ones made today, so the number
    after the date bore no relation to it — TRF-20260926-0412 on the first
    transfer of the morning — and two pharmacies at the same total collided on
    a field that is unique per pharmacy.
    """
    from ..helpers import next_number
    return next_number(db, BranchTransfer, "TRF-", "reference",
                       period="%Y%m%d-", width=4)


def _line_reference(db: Session, note) -> str:
    """A unique reference for one line of a note.

    `branch_transfers` carries UNIQUE (pharmacy_id, reference), from when a
    transfer WAS a line and its reference was its identity. A note shares one
    reference across all its lines, so the second line of every multi-line
    note violated that constraint - which is to say every note that was worth
    raising as a note.

    Keeping the constraint and suffixing the line is the smaller change: the
    note holds the reference people quote, `note_id` is the grouping every
    query uses, and a line reference still reads as what it is. Dropping the
    constraint instead would mean nothing stops two unrelated transfers
    sharing an identity, which is what it was put there to prevent.
    """
    if note is None:
        return _next_reference(db)
    taken = db.query(BranchTransfer).filter(
        BranchTransfer.note_id == note.id).count()
    return f"{note.reference}/{taken + 1}"


def despatch(db: Session, *, from_branch_id: int, to_branch_id: int,
             product_id: int, quantity: int, user_id: int | None,
             notes: str = "", note=None,
             as_request: bool = False,
             as_draft: bool = False) -> BranchTransfer:
    """Send stock from one branch to another.

    Removes it from the sending branch immediately, because it has physically
    left. It does not arrive anywhere until somebody receives it.

    `note` is the document this line belongs to, where there is one. Passing
    it makes the line take the note's reference instead of minting a fresh
    one, which is the whole point: fourteen products in one van share one
    document number rather than carrying fourteen. Without it this behaves
    exactly as it did, which is what keeps every existing caller working -
    the single-product form, the low-stock shortcut on the branches screen,
    and the approval path below.
    """
    if from_branch_id == to_branch_id:
        raise BranchError("A transfer needs two different branches.")
    if quantity <= 0:
        raise BranchError("The quantity must be at least 1.")
    source = db.get(Branch, from_branch_id)
    target = db.get(Branch, to_branch_id)
    if not source or not target:
        raise BranchError("One of those branches does not exist.")
    if not target.active:
        raise BranchError(f"{target.name} is closed, so stock cannot be sent there.")

    # Sending a retired line to another shop is not housekeeping: it puts
    # stock nobody may sell onto a second shelf, where the next person has
    # no way of knowing why it will not go out.
    from .. import helpers as _helpers
    _helpers.refuse_if_retired(db.get(Product, product_id), "transferred")

    available = on_hand(db, product_id, from_branch_id)
    if available < quantity:
        raise BranchError(
            f"{source.name} holds {available}, so {quantity} cannot be sent. "
            "Transfer what is there or receive stock first.")

    # ASK FIRST, IF THIS ONE IS BIG ENOUGH TO NEED ASKING.
    #
    # Moving stock between shops had no gate at all: anybody holding
    # `stock.transfer` could send any branch's stock anywhere, instantly.
    # The blueprint asks for a supervisor to agree one before the stock
    # leaves, and then lists the model as a decision still to be confirmed
    # with the pharmacy: every transfer, or only those above a threshold.
    #
    # So `stock.transfer_threshold` is the value above which a transfer is
    # only REQUESTED, and it ships at zero, which asks for nobody. Until a
    # pharmacy names a figure this behaves exactly as it did.
    #
    # Nothing is drawn off the shelf for a request. The sending branch may
    # still need those boxes while the paperwork waits, and holding them for
    # a transfer that might be refused is the wrong trade. Approval re-checks
    # availability, which is the honest place to find out.
    from . import config, valuation
    from ..models import Product as _Product
    threshold = config.number(db, "stock.transfer_threshold", 0.0)
    product = db.get(_Product, product_id)
    worth = valuation.at_cost(product, quantity) if product else 0.0
    # `as_request` IS THE SAME WAIT, ASKED FOR DELIBERATELY.
    #
    # A till operator asking another shop for stock wants exactly what an
    # over-threshold transfer gets: a line that moves nothing until the shop
    # holding the stock agrees. Reusing this branch rather than inventing a
    # fourth status means `awaiting_approval`, `approve_transfer` and
    # `refuse_transfer` already handle it, and approval re-checks availability
    # - which matters more for a request than for a threshold, because days
    # may pass.
    # A DRAFT HAS NOT LEFT THE SHELF AND IS NOT A REQUEST OF ANYBODY.
    #
    # Receiving stock has had this since it was written - a goods receipt is
    # born `open` and only becomes `received` when somebody signs it off, so
    # a counter can key half a delivery, walk away, and come back to it.
    # Transfers were born `despatched`: the first line typed took the stock
    # off the shelf, and a van that never left still emptied the shop on
    # screen. There was no way to compose one.
    #
    # Deliberately NOT `requested`. That status means one branch is asking
    # another to send something and is waiting on them; it already appears on
    # the approvals screen and in somebody's queue. A draft is waiting on
    # nobody and must not appear there - it is a piece of paper on the desk
    # of the person writing it.
    #
    # Checked FIRST, before the approval threshold, because a draft above the
    # threshold is still a draft: it goes for approval when it is sent, not
    # while it is being typed.
    if as_draft:
        held = BranchTransfer(
            reference=_line_reference(db, note),
            note_id=note.id if note is not None else None,
            from_branch_id=from_branch_id, to_branch_id=to_branch_id,
            product_id=product_id, quantity=quantity, drawn_json="[]",
            status="draft", notes=notes, requested_by_id=user_id)
        db.add(held)
        db.commit()
        db.refresh(held)
        return held

    if as_request or (threshold > 0 and worth > threshold):
        asked = BranchTransfer(
            reference=_line_reference(db, note),
            note_id=note.id if note is not None else None,
            from_branch_id=from_branch_id, to_branch_id=to_branch_id,
            product_id=product_id, quantity=quantity, drawn_json="[]",
            status="requested", notes=notes, requested_by_id=user_id)
        db.add(asked)
        db.commit()
        db.refresh(asked)
        return asked

    # Oldest expiry first: a transfer should not leave the short-dated stock
    # behind for the sending branch to write off.
    remaining = quantity
    batches = (db.query(StockBatch)
               .filter(StockBatch.product_id == product_id,
                       StockBatch.branch_id == from_branch_id,
                       StockBatch.quantity_remaining > 0,
                       # Quarantined goods do not move between shops either.
                       # Sending a damaged or recalled batch to another branch
                       # is the failure this state exists to stop, and it is
                       # the one that would look like ordinary housekeeping.
                       StockBatch.status != "quarantined")
               .order_by(StockBatch.expiry_date.asc()).all())
    # What physically left, batch by batch, so the receiving branch can put the
    # same boxes on its shelf rather than one anonymous undated heap. A transfer
    # used to erase the expiry off everything it moved.
    drawn: list[dict] = []
    for batch in batches:
        if remaining <= 0:
            break
        take = min(batch.quantity_remaining, remaining)
        batch.quantity_remaining -= take
        remaining -= take
        drawn.append({
            "batch_number": batch.batch_number or "",
            "expiry_date": batch.expiry_date.isoformat() if batch.expiry_date else None,
            "quantity": int(take),
            "unit_cost": float(batch.unit_cost or 0.0),
        })

    transfer = BranchTransfer(
        reference=_line_reference(db, note),
        note_id=note.id if note is not None else None,
        from_branch_id=from_branch_id, to_branch_id=to_branch_id,
        product_id=product_id, quantity=quantity, drawn_json=json.dumps(drawn),
        status="despatched", notes=notes, despatched_by_id=user_id,
        requested_by_id=user_id)
    db.add(transfer)
    db.add(StockMovement(
        product_id=product_id, movement_type="transfer_out",
        quantity_delta=-quantity, balance_after=available - quantity,
        reference=transfer.reference, branch_id=from_branch_id, user_id=user_id))
    _register_the_move(db, product_id=product_id, delta=-quantity,
                       reference=transfer.reference,
                       branch_id=from_branch_id,
                       other_branch_id=to_branch_id, user_id=user_id)
    db.commit()
    db.refresh(transfer)
    return transfer


def units_that_arrived(drawn: list[dict], *, skip: int,
                       take: int) -> list[dict]:
    """The slice of a despatch manifest that a given receipt booked in.

    `drawn` is what left the sending branch, batch by batch and in order.
    Which of it has arrived is NOT stored: the arithmetic is the record, so a
    receipt is "skip the first `skip` units of the manifest, then take
    `take`". The manifest is ordered and never changes, so one number -
    `quantity_received` - answers where the next receipt starts.

    Lifted out of `receive` because the GOODS RECEIVED VOUCHER needs the same
    walk and must not do its own. A voucher that valued the whole manifest
    when half the pallet arrived would overstate the stock it put on the
    shelf, and two walks over one list is how the document and the ledger
    come to disagree. The voucher asks for `skip=0, take=quantity_received`,
    which is everything that has arrived so far.

    Quantities on the way out are the TAKEN amount, not the batch's own: a
    batch of forty, half received, is returned as a batch of twenty.
    """
    out: list[dict] = []
    want = int(take)
    for line in drawn:
        have = int(line.get("quantity") or 0)
        if skip >= have:
            skip -= have
            continue
        usable = have - skip
        skip = 0
        taking = min(usable, want)
        if taking <= 0:
            break
        out.append({**line, "quantity": taking})
        want -= taking
        if want <= 0:
            break
    return out


def receive(db: Session, *, transfer_id: int, user_id: int | None,
            quantity: int | None = None,
            expiry: date | None = None) -> BranchTransfer:
    """Book in stock that has arrived at the destination branch.

    PART OF IT, IF THAT IS WHAT ARRIVED

    A lorry that brings eight of ten is the ordinary case, not an exotic one,
    and a transfer that could only be received whole forced somebody to lie
    about one or the other: book in ten that are not there, or leave the
    eight in transit and dispense from stock the system says is elsewhere.

    `quantity` defaults to whatever is still outstanding, so the common case
    of everything arriving needs nothing new from the caller. The transfer
    stays in transit until the last unit is booked in, which is what keeps
    the shortfall visible instead of quietly closing it.

    WHERE THE BOXES COME FROM ON A SECOND RECEIPT

    `drawn` is the manifest of what left, batch by batch. Rather than storing
    which of it has arrived, the walk skips the first `quantity_received`
    units of that manifest, because those have been booked in already. The
    manifest is ordered and does not change, so the arithmetic is the record:
    one number, and no second list to keep in step with the first.

    Serialised on the transfer itself. The status check below and the commit at
    the end were not, so two people clicking "Confirm arrival" at the same
    moment both passed the check and both booked the stock in: the shop ended
    up with twice what arrived, and the only trace was two transfer_in rows.
    """
    # Held for the rest of this transaction, so the status check below and the
    # commit at the end cannot be interleaved with another receive of the same
    # transfer.
    concurrency.serialise(db, f"branch-transfer-{transfer_id}")
    transfer = db.get(BranchTransfer, transfer_id)
    if not transfer:
        raise BranchError("That transfer does not exist.")
    if transfer.status != "despatched":
        raise BranchError(
            f"This transfer is already '{transfer.status}'. Only stock in "
            "transit can be received.")

    already = int(transfer.quantity_received or 0)
    outstanding = int(transfer.quantity or 0) - already
    if outstanding <= 0:
        raise BranchError("Every unit on this transfer has already arrived.")
    taking = outstanding if quantity is None else int(quantity)
    if taking <= 0:
        raise BranchError("Say how many arrived.")
    if taking > outstanding:
        raise BranchError(
            f"This transfer has {outstanding} unit(s) still in transit and "
            f"{taking} were entered. Book in what arrived; if more turned up "
            "than was sent, that is a separate receipt.")

    # New batches at the destination rather than moved ones: the receiving
    # branch needs its own batch records to dispense and to recall against.
    #
    # One per batch that actually left, carrying the expiry and the batch number
    # it left with. The alternative — a single batch for the whole transfer —
    # threw the dates away, so stock that had been checked at one shop arrived at
    # the next as undated, and a pack with three weeks on it arrived looking like
    # every other box on the shelf.
    #
    # `drawn` is empty on transfers raised before this was recorded, and those
    # fall back to the old single undated batch: there is nothing else to know
    # about them, and refusing to receive stock that is physically standing in
    # the shop would be worse than booking it in for somebody to date.
    # Read before the new batches are added. Taken afterwards, the `on_hand`
    # query autoflushes them into the sum and the movement's balance_after
    # double-counts the whole transfer: the stock figure was right and the
    # ledger beside it said something that never happened.
    before = on_hand(db, transfer.product_id, transfer.to_branch_id)

    moved = transfer.drawn_lines() or [{"batch_number": transfer.reference,
                                        "expiry_date": None,
                                        "quantity": transfer.quantity,
                                        "unit_cost": 0.0}]

    # Walk the manifest, skipping what has already been booked in and stopping
    # once this receipt is satisfied. On a transfer received in one go this is
    # the whole list, which is what it always was.
    arriving = units_that_arrived(moved, skip=already, take=taking)

    for line in arriving:
        # THE DATE THE RECEIVER READ OFF THE PACK, where the manifest has none.
        #
        # A batch booked in with no expiry is stock that cannot be dispensed.
        # `on_hand` leaves undated stock out of what is sellable and the FEFO
        # walk refuses it by name - so an undated receipt puts boxes on the
        # shelf, counts them in the valuation, and then tells the counter
        # there are none. The transfer is the one moment somebody is holding
        # the pack with the date printed on it, so that is where it is asked.
        #
        # It is asked and not demanded. `drawn` is empty on transfers raised
        # before the manifest existed, and refusing to book in stock that is
        # physically standing in the shop would be the worse fault of the two.
        # The sheet makes it a required field where it applies; this keeps the
        # door open for the rest.
        said = line.get("expiry_date")
        wanted = date.fromisoformat(said) if said else expiry
        number = (f"{line.get('batch_number')}" if line.get("batch_number")
                  else f"{transfer.reference}")[:50]

        # ONE LOT, ONE ROW, HERE TOO.
        #
        # A transfer received in two parts is one lot arriving twice, and
        # creating a second row for the second half is exactly what the
        # receiving path was taught not to do: a recall traces one of them,
        # and FEFO treats them as separate queues. The rule is the same
        # wherever stock lands, so it applies here as well.
        same = (db.query(StockBatch)
                .filter(StockBatch.product_id == transfer.product_id,
                        StockBatch.branch_id == transfer.to_branch_id,
                        StockBatch.batch_number == number,
                        StockBatch.expiry_date == wanted)
                .first())
        if same is not None:
            same.quantity_received = (same.quantity_received or 0) + int(line.get("quantity") or 0)
            same.quantity_remaining = (same.quantity_remaining or 0) + int(line.get("quantity") or 0)
            continue

        db.add(StockBatch(
            product_id=transfer.product_id,
            # The batch as the manufacturer numbered it, with the transfer that
            # carried it, so a recall finds it at whichever shop it ended up in.
            batch_number=number,
            quantity_received=int(line.get("quantity") or 0),
            quantity_remaining=int(line.get("quantity") or 0),
            expiry_date=wanted,
            unit_cost=float(line.get("unit_cost") or 0.0),
            reference=transfer.reference,
            branch_id=transfer.to_branch_id))
    db.add(StockMovement(
        product_id=transfer.product_id, movement_type="transfer_in",
        quantity_delta=taking,
        balance_after=before + taking,
        reference=transfer.reference,
        notes=("" if taking == outstanding else
               f"Part receipt: {taking} of {outstanding} still in transit."),
        branch_id=transfer.to_branch_id, user_id=user_id))
    # THE ARRIVING END, AND ONLY FOR WHAT ACTUALLY ARRIVED. A part receipt
    # books what is on the counter now; the rest writes its own line when it
    # turns up, exactly as the stock movement beside it does.
    _register_the_move(db, product_id=transfer.product_id, delta=taking,
                       reference=transfer.reference,
                       branch_id=transfer.to_branch_id,
                       other_branch_id=transfer.from_branch_id,
                       user_id=user_id)
    transfer.quantity_received = already + taking
    # In transit until the last unit is here. Closing it early is what makes a
    # shortfall disappear rather than be chased.
    if transfer.quantity_received >= (transfer.quantity or 0):
        transfer.status = "received"
        transfer.received_by_id = user_id
        transfer.received_at = datetime.utcnow()
    db.commit()
    db.refresh(transfer)
    return transfer


def awaiting_approval(db: Session) -> list[dict]:
    """Transfers asked for and not yet agreed.

    A TRAP A PHARMACY SETS FOR ITSELF WITHOUT KNOWING.

    `stock.transfer_threshold` turns a transfer above a certain value into a
    request rather than a despatch, which is the right control: moving four
    hundred dollars of stock between shops should be somebody's decision. The
    endpoints to approve or refuse one have existed since that was written and
    NOTHING in the product listed the requests, so on any pharmacy that set the
    threshold, a valuable transfer went into "requested" and stayed there for
    ever. Nobody was told, the stock never moved, and the screen that sends
    stock reported nothing wrong.

    Same shape as `in_transit` above, and unscoped for the same reason: a
    request belongs to two branches and is decided by somebody standing at
    neither.
    """
    from . import valuation
    rows = (db.query(BranchTransfer)
            .options(joinedload(BranchTransfer.from_branch),
                     joinedload(BranchTransfer.to_branch),
                     joinedload(BranchTransfer.product))
            .filter(BranchTransfer.status == "requested")
            .order_by(BranchTransfer.id.desc()).all())
    out = []
    for t in rows:
        out.append({
            "id": t.id, "reference": t.reference,
            # WHICH DOCUMENT THIS LINE IS ON.
            #
            # Without it the screen can only offer "agree" a line at a time,
            # and a fourteen-line note agreed in fourteen presses is a van
            # loaded with some of a document - the far end then counting
            # against a manifest that does not describe what was sent. With
            # it, the screen groups the lines and agrees the note, which is
            # all or nothing. Null for every transfer raised before notes
            # existed, and those keep the per-line buttons.
            "note_id": t.note_id,
            "from_branch": t.from_branch.name if t.from_branch else "",
            "to_branch": t.to_branch.name if t.to_branch else "",
            "from_branch_id": t.from_branch_id,
            "product_id": t.product_id,
            "product": t.product.name if t.product else "",
            "quantity": t.quantity,
            # No timestamp is written when a request is raised, so the
            # reference is what orders them: it carries the date it was made.
            "reference_date": t.reference,
            "notes": t.notes or "",
            # What it is worth, which is the only reason it is being asked
            # about rather than simply sent.
            "value": round(valuation.at_cost(t.product, t.quantity), 2)
                     if t.product else 0.0,
        })
    return out


def in_transit(db: Session) -> list[dict]:
    """Stock that has left one branch and not arrived at another.

    A group that cannot see this number loses stock in the gap and blames the
    count.
    """
    # Three many-to-ones read per row — the sending branch, the receiving branch
    # and the product, so a list of transfers cost 1 + 3n queries. Joined in one.
    rows = (db.query(BranchTransfer)
            .options(joinedload(BranchTransfer.from_branch),
                     joinedload(BranchTransfer.to_branch),
                     joinedload(BranchTransfer.product))
            .filter(BranchTransfer.status == "despatched")
            .order_by(BranchTransfer.despatched_at.desc()).all())
    return [{
        "id": t.id, "reference": t.reference,
        # Which note this line belongs to, where it belongs to one. The
        # screen sends a line with a note to the count sheet and a line
        # without one - every transfer raised before notes existed - to the
        # old single-line confirm. Without this the page cannot tell them
        # apart and would have to send everything to one or the other.
        "note_id": t.note_id,
        "from_branch": t.from_branch.name if t.from_branch else "",
        "to_branch": t.to_branch.name if t.to_branch else "",
        "product_id": t.product_id,
        "product": t.product.name if t.product else "",
        "quantity": t.quantity,
        "despatched_at": t.despatched_at,
        "days_in_transit": (datetime.utcnow() - t.despatched_at).days
        if t.despatched_at else 0,
    } for t in rows]


def drafts_of(db: Session, user_id: int) -> list[dict]:
    """The transfers this person started and has not sent.

    Same row shape as `in_transit`, so one component can draw either list,
    with `despatched_at` standing in as "when it was started" - a draft has
    no despatch to report and the column is the one the screen already
    sorts on.

    THEIRS ALONE. A draft is a piece of paper on one person's desk, and
    putting the group's half-written transfers on a shared list is how
    somebody sends a colleague's by mistake.
    """
    rows = (db.query(BranchTransfer)
            .options(joinedload(BranchTransfer.from_branch),
                     joinedload(BranchTransfer.to_branch),
                     joinedload(BranchTransfer.product))
            .filter(BranchTransfer.status == "draft",
                    BranchTransfer.requested_by_id == user_id)
            .order_by(BranchTransfer.id.desc()).limit(60).all())
    return [{
        "id": t.id, "reference": t.reference, "note_id": t.note_id,
        "from_branch": t.from_branch.name if t.from_branch else "",
        "to_branch": t.to_branch.name if t.to_branch else "",
        "from_branch_id": t.from_branch_id, "to_branch_id": t.to_branch_id,
        "product_id": t.product_id,
        "product": t.product.name if t.product else "",
        "quantity": t.quantity,
        "notes": t.notes or "",
        "started_at": t.despatched_at,
    } for t in rows]


def approve_transfer(db: Session, *, transfer_id: int,
                     user_id: int | None) -> BranchTransfer:
    """Agree a requested transfer, and only now take the stock off the shelf.

    Availability is re-checked rather than trusted. A request sits for as long
    as it takes somebody to look at it, and the sending branch has been
    dispensing from those shelves the whole time: the figure that mattered
    when it was asked for may not be the figure now, and finding that out at
    approval is better than finding it out when a lorry is loaded.
    """
    concurrency.serialise(db, f"branch-transfer-{transfer_id}")
    transfer = db.get(BranchTransfer, transfer_id)
    if not transfer:
        raise BranchError("That transfer does not exist.")
    if transfer.status != "requested":
        raise BranchError(
            f"That transfer is already '{transfer.status}', so there is "
            "nothing to approve.")

    available = on_hand(db, transfer.product_id, transfer.from_branch_id)
    if available < transfer.quantity:
        source = db.get(Branch, transfer.from_branch_id)
        raise BranchError(
            f"{source.name if source else 'That branch'} now holds "
            f"{available}, fewer than the {transfer.quantity} this transfer "
            "asks for. Stock has moved since it was requested: reduce it or "
            "cancel it.")

    remaining = transfer.quantity
    batches = (db.query(StockBatch)
               .filter(StockBatch.product_id == transfer.product_id,
                       StockBatch.branch_id == transfer.from_branch_id,
                       StockBatch.quantity_remaining > 0,
                       StockBatch.status != "quarantined")
               .order_by(StockBatch.expiry_date.asc()).all())
    drawn: list[dict] = []
    for batch in batches:
        if remaining <= 0:
            break
        take = min(batch.quantity_remaining, remaining)
        batch.quantity_remaining -= take
        remaining -= take
        drawn.append({
            "batch_number": batch.batch_number or "",
            "expiry_date": batch.expiry_date.isoformat() if batch.expiry_date else None,
            "quantity": int(take),
            "unit_cost": float(batch.unit_cost or 0.0),
        })

    transfer.drawn_json = json.dumps(drawn)
    transfer.status = "despatched"
    transfer.approved_by_id = user_id
    transfer.approved_at = datetime.utcnow()
    transfer.despatched_by_id = user_id
    db.add(StockMovement(
        product_id=transfer.product_id, movement_type="transfer_out",
        quantity_delta=-transfer.quantity,
        balance_after=available - transfer.quantity,
        reference=transfer.reference, branch_id=transfer.from_branch_id,
        user_id=user_id))
    _register_the_move(db, product_id=transfer.product_id,
                       delta=-transfer.quantity,
                       reference=transfer.reference,
                       branch_id=transfer.from_branch_id,
                       other_branch_id=transfer.to_branch_id, user_id=user_id)
    db.commit()
    db.refresh(transfer)
    return transfer


def refuse_transfer(db: Session, *, transfer_id: int, user_id: int | None,
                    why: str = "") -> BranchTransfer:
    """Turn down a request. Nothing has moved, so nothing has to move back."""
    transfer = db.get(BranchTransfer, transfer_id)
    if not transfer:
        raise BranchError("That transfer does not exist.")
    if transfer.status != "requested":
        raise BranchError(
            f"That transfer is '{transfer.status}'. Stock that has already "
            "left cannot be refused: cancel it at the far end instead.")
    transfer.status = "cancelled"
    transfer.notes = ((transfer.notes or "") + (" " if transfer.notes else "")
                      + f"Refused. {why}".strip())
    db.commit()
    db.refresh(transfer)
    return transfer
