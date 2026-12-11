"""Stock that somebody should be told about, rather than have to go and look for.

Expiry, low stock and out of stock were all visible here and none of them was
ever told to anybody. A sidebar badge counts lines below reorder level, the
command centre lists what to do today with the money attached, and there are
reports for every one of them. All of that is PULL. A batch expires whether or
not anybody opened the dashboard that morning, and the branch that most needs
telling is the one whose manager is busiest.

WHAT IT WATCHES, AND WHY THESE FOUR

    expired          stock on the shelf that may not be dispensed. The till
                     already refuses it, so this is not a safety net; it is
                     money sitting in a box that has to be written off, and
                     until it is, the valuation is wrong.
    expiring         short dated stock, while there is still time to move it,
                     return it or use it first. After the date it is a loss;
                     before it, it is a decision.
    out_of_stock     nothing on the shelf of something this branch actually
                     dispenses. Not every zero: a line nobody has dispensed in
                     six months is a line that should be zero.
    below_reorder    the ordinary reorder signal, kept because it is the one
                     that prevents the one above.

WHAT IT DELIBERATELY DOES NOT WATCH

Anything the till already refuses at the point of sale. A warning about a thing
that cannot happen teaches people to close warnings.

HOW IT AVOIDS BECOMING NOISE

A finding is written once and not written again while it stands. A line that
has been below its reorder level since March stops shouting after the first
morning, and `last_seen_at` moves instead. That is the whole difference
between an alert somebody reads and one they filter.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import config, quarantine, valuation
from ..models import (Branch, Dispensing, PrescriptionItem, Product,
                      StockAlert, StockBatch)

log = logging.getLogger("rx5000.stock_watch")

#: How short dated is worth mentioning, where nobody has said otherwise.
#:
#: Ninety days is what the command centre and the expiry report already use,
#: so the three agree out of the box. It is now a floor rather than a rule:
#: `stock.expiry_alert_days` on the settings screen overrides it, because a
#: pharmacy that returns short dated stock to its wholesaler on sixty days
#: needs to hear about it before day sixty, and one that cannot return
#: anything wants longer.
EXPIRING_DAYS = 90

#: How recently a line must have moved before an empty shelf is a problem
#: rather than a tidy catalogue. Six months is one repeat cycle plus room.
STILL_WANTED_DAYS = 180

URGENCY = {"expired": 3, "out_of_stock": 3, "expiring": 2, "below_reorder": 1,
           # Empty here while another shop has plenty. Urgent in the way a
           # shortage is, and easier to fix than any of the others: it wants a
           # transfer this afternoon rather than an order next week.
           "empty_here": 3}


def _open(db: Session, kind: str, product_id: int, branch_id: int | None):
    return (
        db.query(StockAlert)
        .filter(StockAlert.kind == kind,
                StockAlert.product_id == product_id,
                StockAlert.branch_id == branch_id,
                StockAlert.resolved_at.is_(None))
        .first()
    )


def _raise(db: Session, kind: str, product: Product, *, branch_id=None,
           batch_id=None, detail="", worth=0.0, seen: set) -> bool:
    """Record a finding, or note that one already standing is still true.

    Returns True only when it is NEW, so a caller can say how many things
    somebody has not been told yet rather than how many things are wrong.
    """
    seen.add((kind, product.id, branch_id))
    row = _open(db, kind, product.id, branch_id)
    now = datetime.utcnow()
    if row:
        row.last_seen_at = now
        # The figures move even while the finding stands: three more boxes
        # expire, the shortfall deepens. The row should say what is true now.
        row.detail = detail or row.detail
        row.worth = round(worth or 0.0, 2)
        return False

    db.add(StockAlert(
        kind=kind, product_id=product.id, branch_id=branch_id, batch_id=batch_id,
        detail=detail[:300], worth=round(worth or 0.0, 2),
        urgency=URGENCY.get(kind, 1),
        first_seen_at=now, last_seen_at=now,
        # WHOSE FINDING THIS IS, taken from the medicine it is about.
        #
        # The automatic stamp fills this from the pharmacy in force, and the
        # sweep runs unscoped because a scheduled job has no request behind
        # it. So there is no pharmacy in force and the stamp leaves it null,
        # which is the one value that is invisible to every tenant: the first
        # run wrote 1,081 findings nobody could see. An alert belongs to
        # whoever owns the stock it is about, and that is on the product.
        pharmacy_id=product.pharmacy_id,
    ))
    return True


def sweep(db: Session, *, today: date | None = None) -> dict:
    """Look at the shelves and write down what is worth saying.

    Returns counts rather than rows: the caller is a scheduled job with
    nowhere to display a list, and the rows are read back through the API by
    whoever opens the screen.
    """
    today = today or date.today()
    seen: set = set()
    new = {"expired": 0, "expiring": 0, "out_of_stock": 0, "below_reorder": 0,
           "empty_here": 0}

    # What this pharmacy calls short dated, rather than what this module used
    # to assume. Read once per sweep: the job runs over every branch and the
    # answer cannot change while it does.
    warn_within = config.whole(db, "stock.expiry_alert_days", EXPIRING_DAYS)
    # And what each DEPARTMENT calls short dated, where it has said.
    #
    # A wholesaler takes short dated antibiotics back at sixty days and will
    # not look at cosmetics at any notice, so one number for the whole shop is
    # either too late to return the medicines or too noisy about the shampoo.
    # Read once for the sweep: there are tens of departments, not thousands.
    from ..models import StockCategory
    by_department = {c.id: c.expiry_alert_days
                     for c in db.query(StockCategory).all()
                     if c.expiry_alert_days}
    widest = max([warn_within, *by_department.values()]) if by_department else warn_within

    # ---- what is on the shelf past its date, and what is nearly there -----
    batches = (
        db.query(StockBatch, Product)
        .join(Product, StockBatch.product_id == Product.id)
        .filter(StockBatch.quantity_remaining > 0,
                StockBatch.expiry_date.isnot(None),
                # The WIDEST window any department asks for, narrowed per
                # line below. One query rather than one per department, and
                # nothing is missed by a department that wants longer notice.
                StockBatch.expiry_date <= today + timedelta(days=widest))
        .all()
    )
    for batch, product in batches:
        worth = round((batch.quantity_remaining or 0) * (batch.unit_cost or 0.0), 2)
        days = (batch.expiry_date - today).days
        if days < 0:
            made = _raise(db, "expired", product, branch_id=batch.branch_id,
                          batch_id=batch.id, worth=worth,
                          detail=f"{batch.quantity_remaining} unit(s) of batch "
                                 f"{batch.batch_number or 'with no number'} expired "
                                 f"{abs(days)} day(s) ago and are still on the shelf.",
                          seen=seen)
            new["expired"] += made
        else:
            # Narrowed to what THIS department asked for. The query above used
            # the widest window any department wants, so a cosmetics line with
            # a thirty day rule does not appear on day eighty-nine merely
            # because the dispensary wants ninety.
            mine = by_department.get(product.category_id) or warn_within
            if days > mine:
                continue
            made = _raise(db, "expiring", product, branch_id=batch.branch_id,
                          batch_id=batch.id, worth=worth,
                          detail=f"{batch.quantity_remaining} unit(s) of batch "
                                 f"{batch.batch_number or 'with no number'} expire in "
                                 f"{days} day(s).",
                          seen=seen)
            new["expiring"] += made

    # ---- what the shelf is out of, that people still ask for --------------
    #
    # Not every zero. A line nobody has dispensed in six months SHOULD be
    # zero, and telling somebody about it every morning is how an alert list
    # becomes something people close without reading.
    wanted_since = datetime.utcnow() - timedelta(days=STILL_WANTED_DAYS)
    moved = {
        pid for (pid,) in
        db.query(PrescriptionItem.product_id)
        .join(Dispensing, Dispensing.prescription_item_id == PrescriptionItem.id)
        .filter(Dispensing.dispensed_at >= wanted_since)
        .distinct().all()
    }

    low = (
        db.query(Product)
        .filter(Product.active.is_(True),
                Product.quantity_on_hand <= Product.reorder_level)
        .all()
    )
    for product in low:
        on_hand = product.quantity_on_hand or 0
        # reorder_quantity and reorder_level are held in UNITS, the same as
        # quantity_on_hand they are compared against, so the cost of making
        # the shortfall up is a per unit cost.
        cost = valuation.at_cost(
            product, max(0, (product.reorder_quantity or product.reorder_level or 0)))
        if on_hand <= 0:
            if product.id not in moved:
                continue            # empty on purpose, not a problem
            made = _raise(db, "out_of_stock", product, worth=cost,
                          detail="Nothing on the shelf, and it has been dispensed "
                                 "in the last six months.",
                          seen=seen)
            new["out_of_stock"] += made
        else:
            made = _raise(db, "below_reorder", product, worth=cost,
                          detail=f"{on_hand} left, at or below the reorder level "
                                 f"of {product.reorder_level or 0}.",
                          seen=seen)
            new["below_reorder"] += made

    # ---- and what is no longer true ---------------------------------------
    #
    # Closed rather than deleted. "This was short for eleven days in March" is
    # a question somebody asks when a patient complains.
    closed = 0
    for row in db.query(StockAlert).filter(StockAlert.resolved_at.is_(None)).all():
        if (row.kind, row.product_id, row.branch_id) not in seen:
            row.resolved_at = datetime.utcnow()
            closed += 1

    # ---- a branch that has set its own level, judged against its own shelf --
    #
    # The pass above compares the GROUP's shelf against the GROUP's reorder
    # level, which is right for a pharmacy that runs one set of figures and
    # blind for one that does not. The shop beside the clinic gets through
    # four times the amoxicillin: the group looks comfortable while that shelf
    # empties every Friday.
    #
    # Only branches that have SAID they differ are walked. A pharmacy with no
    # overrides sees exactly what it saw before, and one that has set twenty
    # gets twenty more findings rather than three times everything, which is
    # the difference between a list somebody reads and a list somebody mutes.
    from ..models import BranchStockLevel
    from . import branches as branch_svc

    own = (db.query(BranchStockLevel)
           .filter(BranchStockLevel.reorder_level.isnot(None))
           .all())
    for rule in own:
        product = db.get(Product, rule.product_id)
        if product is None or not product.active:
            continue
        here = branch_svc.on_hand(db, product.id, rule.branch_id)
        level = int(rule.reorder_level or 0)
        if here > level:
            continue
        branch = db.get(Branch, rule.branch_id)
        where = branch.name if branch else f"branch {rule.branch_id}"
        made = _raise(
            db, "below_reorder", product, branch_id=rule.branch_id,
            worth=valuation.at_cost(product, max(0, level - here)),
            detail=(f"{here} left at {where}, at or below the {level} that "
                    f"branch asks for. The group holds "
                    f"{product.quantity_on_hand or 0}."),
            seen=seen)
        new["below_reorder"] += made

    # ---- empty at one shop, on the shelf at another ------------------------
    #
    # The gap the two passes above leave between them. The first compares the
    # GROUP's shelf against the group's level, so it says nothing while the
    # group has plenty. The second only walks branches that have SET a level of
    # their own, and most never will. So the ordinary case goes unreported: a
    # shop with none of something, in a pharmacy holding forty of it, and
    # nobody told until a patient asks.
    #
    # Deliberately narrow, because the reason the second pass is narrow is
    # sound: a list nobody reads is worse than no list. Three conditions, all
    # of them required.
    #
    #   nothing here        not "low", none. A shortage is the other alert's
    #                       job and needs a level to judge against; this one
    #                       needs no level, which is the point.
    #   plenty there        another branch holds enough to be worth moving, so
    #                       the finding comes with its own remedy.
    #   dispensed here      this shop actually uses it. Without this every
    #                       branch is told about every line the other branches
    #                       stock and it becomes noise on the first run.
    branch_ids = [b.id for b in db.query(Branch).all()]
    if len(branch_ids) > 1:
        from ..models import Sale, SaleItem

        for bid in branch_ids:
            # What this shop has sold lately, so the alert is about medicine
            # its own patients ask for.
            used = {
                pid for (pid,) in
                db.query(SaleItem.product_id)
                .join(Sale, Sale.id == SaleItem.sale_id)
                .filter(Sale.branch_id == bid,
                        Sale.created_at >= wanted_since)
                .distinct().all()
            }
            if not used:
                continue
            here_all = branch_svc.on_hand_many(db, used, bid)
            empty = [pid for pid, qty in here_all.items() if qty <= 0]
            if not empty:
                continue
            group = branch_svc.on_hand_many(db, empty, None)
            branch = db.get(Branch, bid)
            where = branch.name if branch else f"branch {bid}"
            for pid in empty:
                elsewhere = group.get(pid, 0)
                product = db.get(Product, pid)
                if product is None or not product.active or elsewhere <= 0:
                    continue
                made = _raise(
                    db, "empty_here", product, branch_id=bid,
                    worth=valuation.at_cost(product, elsewhere),
                    detail=(f"None at {where}, and it has been sold there in "
                            f"the last six months. Another branch holds "
                            f"{elsewhere}: raise a transfer rather than an "
                            f"order."),
                    seen=seen)
                new["empty_here"] = new.get("empty_here", 0) + made

    # ---- and hold what has gone past its date ------------------------------
    #
    # The sweep has just walked these rows to raise the alert; enforcing what
    # the alert is ABOUT costs one more pass and turns "somebody should look
    # at this" into stock that cannot leave the building while they do.
    held = quarantine.sweep_expired(db, today=today)

    db.commit()
    _tell_the_branches(db, today=today)
    total_new = sum(new.values())
    log.info("Stock watch: %s new finding(s), %s resolved, %s batch(es) held",
             total_new, closed, held)
    return {"new": new, "new_total": total_new, "resolved": closed,
            "quarantined": held}


#: What a branch is told about, and the words for it. Deliberately short:
#: `out_of_stock` and `empty_here` are left off the bell because they are
#: BUYING decisions read on a screen somebody opens to do the buying, and a
#: notification about one is a notification about a hundred.
WORTH_TELLING = {
    "expired": ("line(s) of expired stock are on the shelf",
                "needs_attention"),
    "expiring": ("line(s) are short dated", "ordinary"),
    "below_reorder": ("line(s) are below their reorder level", "ordinary"),
}


#: How long a shelf may go uncounted before the bell says so.
#:
#: Not a rule anybody has to obey and not enforced anywhere: a pharmacy
#: counts when a pharmacy can count. It is the point at which "when did we
#: last count this shop" stops being answerable from memory, which is the
#: only thing a reminder is for.
COUNT_EVERY_DAYS = 90

#: And how long a count may stay open before being abandoned in all but name.
#: A stock take left open holds a frozen expectation against a moving shelf,
#: so the longer it stands the less its variances mean.
COUNT_OPEN_DAYS = 14


def _tell_the_branches_about_counting(db: Session, *, today: date) -> set[str]:
    """Two facts about stock taking, per branch, and the keys they stand on.

    ASKED FOR as "'have you done stock take yet?', 'its been a while since
    you did stock take'". Both of those are one question - when did this
    shelf last get counted - and it is a question nobody can answer from
    memory past about a month, which is exactly why it goes unanswered.

    TWO FACTS, BECAUSE THEY NEED DIFFERENT THINGS DONE

      never counted / long ago   start one. The shop does not know what it
                                 holds, and every valuation and every
                                 reorder rests on a figure nobody has
                                 checked.
      one left open              finish it. An open count holds a frozen
                                 expectation against a shelf that has kept
                                 moving, so its variances decay into noise
                                 and the count quietly stops being evidence
                                 of anything.

    STANDING FACTS, like everything else here: one row per branch per kind,
    rewritten rather than added to, and cleared by `only_these_stand` the
    night they stop being true. Returns its keys so the caller can hand them
    to that sweep with the rest.
    """
    from . import notifications
    from ..models import Branch, StockTake

    keys: set[str] = set()
    branches = (db.query(Branch)
                .filter(Branch.active.is_(True)).all())
    for branch in branches:
        # A COUNT LEFT OPEN IS THE LOUDER OF THE TWO, and it is reported
        # instead of the staleness rather than as well: a shop with a count
        # open has plainly not forgotten about stock taking, and telling
        # them both would be two notices about one thing.
        open_one = (db.query(StockTake)
                    .filter(StockTake.branch_id == branch.id,
                            StockTake.status == "open")
                    .order_by(StockTake.created_at).first())
        if open_one is not None:
            started = (open_one.created_at.date()
                       if open_one.created_at else today)
            days = (today - started).days
            if days >= COUNT_OPEN_DAYS:
                key = f"stock.count_open:{branch.id}"
                keys.add(key)
                notifications.tell(
                    db, kind="stock.count_open", branch_id=branch.id,
                    title=(f"{branch.name}: a stock take has been open for "
                           f"{days} days"),
                    body=(f"{open_one.reference} was started on "
                          f"{started:%d %b} and has not been closed. What it "
                          f"expected to find is frozen at that date while "
                          f"the shelf has kept moving, so its differences "
                          f"mean less every day it stands."),
                    entity_type="stock_take", entity_id=open_one.id,
                    urgency="needs_attention", dedupe_key=key)
            continue

        last = (db.query(StockTake)
                .filter(StockTake.branch_id == branch.id,
                        StockTake.status == "closed",
                        StockTake.closed_at.isnot(None))
                .order_by(StockTake.closed_at.desc()).first())
        # NEVER COUNTED AND LONG AGO ARE THE SAME PROBLEM AND NOT THE SAME
        # SENTENCE. "It has been 0 days" is what a null reads as if the two
        # are folded together, and a shop that has never counted is the one
        # that most needs telling.
        if last is None:
            key = f"stock.count_due:{branch.id}"
            keys.add(key)
            notifications.tell(
                db, kind="stock.count_due", branch_id=branch.id,
                title=f"{branch.name} has never had a stock take closed",
                body=("Nothing here has been counted against what the "
                      "system thinks it holds, so every valuation and every "
                      "reorder level rests on a figure nobody has checked."),
                entity_type="stock_take", urgency="needs_attention",
                dedupe_key=key)
            continue

        days = (today - last.closed_at.date()).days
        if days >= COUNT_EVERY_DAYS:
            key = f"stock.count_due:{branch.id}"
            keys.add(key)
            notifications.tell(
                db, kind="stock.count_due", branch_id=branch.id,
                title=(f"{branch.name} has not been stock taken for "
                       f"{days} days"),
                body=(f"The last one closed on {last.closed_at:%d %b %Y} "
                      f"({last.reference}). A cycle count of one aisle is "
                      f"worth more than a whole-shop count nobody has time "
                      f"to finish."),
                entity_type="stock_take", entity_id=last.id,
                urgency="ordinary", dedupe_key=key)
    return keys


def _tell_the_branches(db: Session, *, today: date) -> None:
    """Turn what is STANDING into one notification per branch per kind.

    NOT one per finding. The sweep runs nightly over every shelf in the
    group; a branch with ninety short-dated lines would get ninety rows
    tonight and ninety more tomorrow, and the bell would be dead by Friday.

    So each (branch, kind, month) is a single row carrying the count, written
    through `notifications.tell` with a `dedupe_key` - which rewrites the row
    in place rather than adding beside it. One notification that says ninety
    today and twelve next week.

    It reads what is standing rather than what was raised tonight, because
    the number somebody acts on is how many there ARE, not how many appeared
    while they were asleep.
    """
    from . import notifications

    try:
        period = today.strftime("%Y-%m")
        tally: dict[tuple[int, str], int] = {}
        rows = (db.query(StockAlert)
                .filter(StockAlert.status == "open",
                        StockAlert.branch_id.isnot(None)).all())
        for row in rows:
            if row.kind not in WORTH_TELLING:
                continue
            tally[(row.branch_id, row.kind)] =                 tally.get((row.branch_id, row.kind), 0) + 1

        standing_keys: set[str] = set()
        for (branch_id, kind), how_many in tally.items():
            says, urgency = WORTH_TELLING[kind]
            key = f"stock.{kind}:{branch_id}:{period}"
            standing_keys.add(key)
            notifications.tell(
                db, kind=f"stock.{kind}", branch_id=branch_id,
                title=f"{how_many} {says}",
                body=("Counted on the shelves overnight. Opening the stock "
                      "screen shows which, and what each is worth."),
                entity_type="stock_alert", urgency=urgency,
                dedupe_key=key)

        # AND WHETHER ANYBODY HAS COUNTED THE SHELF LATELY, which is the
        # same kind of standing fact and so shares this sweep's clearing.
        # Inside the try with everything else: a reminder that survives a
        # failed sweep is better than one cleared by it.
        standing_keys |= _tell_the_branches_about_counting(db, today=today)

        # AND WHAT IS NO LONGER TRUE STOPS BEING TOLD.
        #
        # The loop above can say fourteen and then nine. It could not say
        # none: a kind that drops to zero is not in `tally`, so nothing
        # rewrites its row and "14 products are below reorder level" stayed
        # on the bell after every one had been reordered.
        #
        # Inside this `try` and AFTER the writes on purpose - see
        # `only_these_stand`. A sweep that raised half way through knows half
        # the truth, and clearing a shortage because the query that would
        # have found it failed is the one mistake here that matters.
        cleared = notifications.only_these_stand(
            db, prefix="stock.", keys=standing_keys,
            said="The shelves no longer show this.")
        # COMMITTED HERE. `tell` commits its own writes; `only_these_stand`
        # deliberately does not, because its sibling `done` is always called
        # in the middle of somebody's act and must settle or roll back with
        # it. A sweep has no surrounding act, so the commit is the caller's -
        # and without it every clearing in this function is discarded while
        # each step still reports success.
        if cleared:
            db.commit()
            log.info("Stock watch: %s notification(s) no longer true", cleared)
    except Exception:                                          # noqa: BLE001
        # A sweep that wrote its findings has done its job. Failing to ring a
        # bell about them must not undo that.
        log.exception("Stock watch could not write its notifications")


def standing(db: Session, *, include_seen: bool = True, limit: int = 200) -> list[dict]:
    """What is currently worth telling somebody, most pressing first."""
    query = db.query(StockAlert).filter(StockAlert.resolved_at.is_(None))
    if not include_seen:
        query = query.filter(StockAlert.seen_at.is_(None))
    rows = (query.order_by(StockAlert.urgency.desc(),
                           StockAlert.worth.desc(),
                           StockAlert.first_seen_at.desc())
            .limit(max(1, min(limit, 500))).all())

    products = {p.id: p for p in db.query(Product).filter(
        Product.id.in_({r.product_id for r in rows} or [0])).all()}
    branches = {b.id: b.name for b in db.query(Branch).filter(
        Branch.id.in_({r.branch_id for r in rows if r.branch_id} or [0])).all()}

    out = []
    for r in rows:
        product = products.get(r.product_id)
        out.append({
            "id": r.id,
            "kind": r.kind,
            "what": WHAT.get(r.kind, r.kind),
            "product_id": r.product_id,
            "product": f"{product.name} {product.strength or ''}".strip() if product else "",
            "branch_id": r.branch_id,
            "branch": branches.get(r.branch_id, ""),
            "detail": r.detail,
            "worth": round(r.worth or 0.0, 2),
            "urgency": r.urgency,
            "since": r.first_seen_at,
            "seen": bool(r.seen_at),
            # Where to go and do something about it. An alert that does not
            # lead anywhere is a complaint.
            "to": TO.get(r.kind, "/stock"),
        })
    return out


#: Our token, and what it says to somebody reading a list.
WHAT = {
    "expired": "Expired stock still on the shelf",
    "expiring": "Short dated",
    "out_of_stock": "Out of stock, and still being asked for",
    "below_reorder": "At the reorder level",
}

TO = {
    "expired": "/stock?tab=batches&expiring=1",
    "expiring": "/stock?tab=batches&expiring=1",
    "out_of_stock": "/orders?tab=reorder",
    "below_reorder": "/orders?tab=reorder",
}
