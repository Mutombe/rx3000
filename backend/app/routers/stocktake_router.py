"""Counting the shelves against what the system believes.

Shrinkage is invisible without this. A pharmacy can reconcile its till to the
cent every day and still be quietly losing stock, because a till only knows
about things that were sold.

Three decisions shape the design:

**A count is a session, not an event.** It opens, lines are counted over hours
or days, and it closes once. Nothing is adjusted before the close, so a
half-finished count, the usual outcome of a busy afternoon, leaves the system
exactly as it was rather than half-corrected.

**Expected is captured per line, when the line is counted.** A count spread over
two days would otherwise compare Monday's physical count against Wednesday's
system figure and call the difference shrinkage. That is not shrinkage, it is
two days of trading.

**Closing is where the stock actually moves**, and it is the one step that needs
a second person. A stock take can write off thousands of dollars in one call,
which is exactly the shape of an action that should not rest on one login.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import branch_scope, helpers
from .. import auth as _auth
from ..auth import get_current_user
from ..database import get_db
from ..models import (Product, StockBatch, StockTake, StockTakeBatch,
                      StockTakeLine, User)
from ..services import branches as branch_svc
from ..services import bins, config, paging, stepup
from ..services import stocktake as st

router = APIRouter(prefix="/api/stock-takes", tags=["stock take"],
                   dependencies=[Depends(get_current_user)])


class OpenIn(BaseModel):
    scope_category: str = ""
    scope_bin: str = ""
    #: A controlled drug is not counted on the same cycle as paracetamol, and
    #: the controlled register has to tie to the shelf. "controlled" takes
    #: the whole cabinet; a number takes one rung.
    scope_schedule: str = ""
    #: Cycle counting: only what has not been counted for this long. The one
    #: scope that always points at the shelf that has been ignored longest
    #: rather than the one that is easiest to walk.
    scope_stale_days: int = 0
    notes: str = ""
    branch_id: int | None = None


class CountedBatch(BaseModel):
    """One box, as it was read off the shelf.

    `batch_id` where the system knows the batch, and nothing where it does
    not - a carton no delivery ever recorded is the most useful thing a
    count can turn up, and a model that could only describe batches it
    already held would quietly throw it away. The number and the date are
    therefore always carried in their own right, never only as a pointer.
    """
    batch_id: int | None = None
    batch_number: str = ""
    expiry_date: date | None = None
    counted: int = Field(0, ge=0)
    note: str = ""


class CountIn(BaseModel):
    product_id: int
    counted: int = Field(..., ge=0)
    #: How many of those units were out of date. INSIDE the counted figure,
    #: never beside it: the boxes are physically on the shelf and the count
    #: has to agree with the shelf. Taking them off it is a separate decision
    #: by a separate person, and nothing in this router takes it.
    expired_units: int = Field(0, ge=0)
    note: str = ""
    #: THE BOXES THAT MAKE UP THE COUNT, where somebody counted them that
    #: way. Optional throughout: a bin of twelve identical packets does not
    #: need breaking down and a count that demanded it would not get done.
    #: Where they are given, `counted` above is still the figure the
    #: variance is posted from - these explain it, they do not replace it,
    #: and `stocktake.batch_standing` says so on the screen when the two
    #: disagree rather than picking one.
    batches: list[CountedBatch] | None = None


def _out(db: Session, take: StockTake) -> dict:
    lines = take.lines
    return {
        "id": take.id,
        "reference": take.reference,
        "status": take.status,
        # WHICH SHOP'S SHELVES. Not here before, so a screen could not say,
        # and seven counts opened on the wrong branch looked like nothing
        # happening rather than like a count over somebody else's stock.
        "branch_id": take.branch_id,
        "branch": (take.branch.name if getattr(take, "branch", None)
                   else ""),
        "scope": {"category": take.scope_category or "",
                  "bin": take.scope_bin or "",
                  "schedule": take.scope_schedule or "",
                  "stale_days": take.scope_stale_days or 0},
        # The scope in words, once, from the service that owns the wording,
        # so the screen and the top of the printed sheet cannot describe the
        # same count differently.
        "says": st.says(st.scope_of(take)),
        "opened_at": take.created_at.isoformat() if take.created_at else None,
        "closed_at": take.closed_at.isoformat() if take.closed_at else None,
        "counted_lines": len(lines),
        "variance_units": sum(l.variance for l in lines),
        "variance_value": round(sum(l.variance * (l.unit_cost or 0) for l in lines), 2),
        # Both directions, separately. A count that is 40 over and 40 short nets
        # to zero and is not a clean count. It is two errors.
        "over_units": sum(l.variance for l in lines if l.variance > 0),
        "short_units": sum(-l.variance for l in lines if l.variance < 0),
        # FOUND OUT OF DATE WHILE COUNTING. Reported separately because it is
        # not a variance: the units are on the shelf and the system knows
        # about them. It is a different job, for a different person, and the
        # only time anybody looks at every box is during a count.
        "expired_units": sum((l.expired_units or 0) for l in lines),
        # How many differences are big enough to be worth walking back to the
        # shelf for, and have not been.
        "awaiting_recount": sum(
            1 for l in lines
            if st.needs_recount(l, config.number(
                db, "stock.recount_threshold", 0.0))),
    }


@router.post("")
def open_take(body: OpenIn, db: Session = Depends(get_db),
              user: User = Depends(get_current_user),
              _may=Depends(_auth.requires("stock.count"))):
    """Open a count. Only one may be open at a time per branch."""
    branch_id = standing_in(db, body.branch_id)
    # ASKED ACROSS EVERY BRANCH, because the row being looked for may be on a
    # shop this request is not scoped to - which is exactly how seven counts
    # came to be open at once. The branch is named in the filter, so lifting
    # the scope cannot widen the answer; it only stops the scope hiding it.
    with branch_scope.every_branch():
        existing = (
            db.query(StockTake)
            .filter(StockTake.status == "open")
            .filter(StockTake.branch_id == branch_id)
            .first()
        )
    if existing:
        # Two open counts over the same shelves would each capture their own
        # "expected" and disagree, and whichever closed second would post
        # variances against stock the first had already corrected.
        raise HTTPException(
            status_code=409,
            detail=(
                f"{existing.reference} is already open for this branch. Close or "
                "abandon it before starting another, two counts over the same "
                "shelves will contradict each other."
            ),
        )

    take = StockTake(
        reference=helpers.next_number(db, StockTake, "ST", "reference"),
        branch_id=branch_id,
        status="open",
        scope_category=body.scope_category.strip(),
        scope_bin=body.scope_bin.strip(),
        scope_schedule=body.scope_schedule.strip(),
        scope_stale_days=max(0, int(body.scope_stale_days or 0)),
        notes=body.notes.strip(),
        created_by_id=user.id,
        created_at=datetime.utcnow(),
    )
    db.add(take)
    db.commit()
    db.refresh(take)
    # HOW BIG THIS IS, SAID AT THE MOMENT SOMEBODY COMMITS TO IT. A count
    # opened over a scope nobody sized is a count abandoned at four o'clock.
    lines = _in_scope(db, take).count()
    return {**_out(db, take),
            "in_scope": lines,
            "message": (
                f"{take.reference} open over {lines} line(s): "
                f"{st.says(st.scope_of(take))}. Nothing is adjusted until it "
                f"is closed.")}


def standing_in(db: Session, asked: int | None) -> int:
    """The shelves this count is about: the shop the person is standing in.

    THIS WAS `default_branch`, AND THE DEFAULT IS SOMEBODY ELSE'S SHOP.

    Both opening a count and asking for the open one did
    `branch_id or branches.default_branch(db).id`, and `default_branch` means
    the row flagged `is_default` - at this group, Central Avenue. The screen
    sends no branch, so a dispenser standing in Chinamano opened a count over
    Central Avenue's shelves and then could not see it, because the page reads
    back under her own branch scope and the count was not in it.

    Pressed again, as anybody would. SEVEN counts are open at CareXpress, all
    seven on Central Avenue, and every one of them was opened by somebody
    placed at Chinamano - two of today's twenty-nine seconds apart.

    And the "only one open per branch" guard could not stop it: that check
    runs through the same scoped session, so the branch-5 rows it is looking
    for are invisible to a branch-6 request, and it finds nothing to refuse.

    The request already knows the answer. `branch_scope` holds the branches
    this person may see, narrowed by the `X-Branch` header where they picked
    one, and where that is exactly one shop it IS where they are standing.
    Where it is several - an area manager, head office - there is no single
    answer and guessing is what produced the seven, so the caller is asked to
    say. `default_branch` stays for the single-shop pharmacy that has never
    placed anybody.

    Guarded by `a-count-is-opened-where-you-are-standing`.
    """
    seen = branch_scope.visible_branch_ids()
    if asked:
        #: AND IT HAS TO BE A SHOP THEY CAN SEE. Named rather than inferred is
        #: fine - an area manager picks one. Naming a shop outside your reach
        #: is not: the count would be invisible to you the moment it existed,
        #: which is the fault this function was written for, and the duplicate
        #: check would be looking for it through a scope that hides it.
        if seen is not None and int(asked) not in seen:
            raise HTTPException(
                status_code=403,
                detail=("That is not one of your shops, and a count belongs "
                        "to the shelves somebody is standing at."))
        return int(asked)
    if seen and len(seen) == 1:
        return int(next(iter(seen)))
    if seen is None or len(seen) > 1:
        # Several shops in reach and none of them named. A count is a physical
        # act on one set of shelves, so this is a real question.
        only = branch_scope.the_only_branch(db)
        if only:
            return int(only)
        raise HTTPException(
            status_code=400,
            detail=("Say which shop this count is over. You can see more than "
                    "one, and a count belongs to the shelves somebody is "
                    "standing at."))
    return branch_svc.default_branch(db).id


def _in_scope(db: Session, take: StockTake):
    """The products this count is supposed to cover.

    Four dimensions now, not two - the department and the shelf it always
    had, plus the schedule and how long since it was last counted. The
    thinking lives in `services/stocktake`, because the sheet, the coverage
    screen and this all have to agree about what "in scope" means; three
    copies of it is three answers to one question.
    """
    return st.in_scope(db, branch_id=take.branch_id, **st.scope_of(take))


@router.get("/sheet")
def scoped_sheet(category: str = "", bin: str = "", schedule: str = "",
                 stale_days: int = 0, branch_id: int | None = None,
                 blind: bool = True, db: Session = Depends(get_db)):
    """A sheet for a scope, WITH NO COUNT OPEN.

    THE THING THIS SCREEN COULD NOT DO. A pharmacy decides to count the
    antibiotics shelf, and to get a piece of paper to count it on it had to
    open a session first - or press a button that handed over the entire
    catalogue in alphabetical order with the system's own figure printed
    beside every line. Both of those end the same way, with somebody
    counting from memory.

    So the sheet comes first and the count comes second, which is also the
    order they happen in: print it, walk the shelf, then type it in.
    """
    return st.sheet(db, category=category, bin_name=bin, schedule=schedule,
                    stale_days=stale_days, branch_id=branch_id, blind=blind)


@router.get("/coverage")
def coverage(by: str = "bin", branch_id: int | None = None,
             db: Session = Depends(get_db)):
    """Which parts of the shop have not been counted, oldest first.

    Everything about stock taking in this product was about the count in
    progress. Nothing said which shelves had been missed - so the easy aisle
    was counted every month, the back of the dispensary was never counted,
    and nobody could have known, because the evidence existed only as a list
    of past takes nobody cross-referenced against the shelves.
    """
    return st.coverage(db, by=by if by in ("bin", "category") else "bin",
                       branch_id=branch_id)


@router.get("/{take_id}/sheet")
def count_sheet(take_id: int, blind: bool = True,
                db: Session = Depends(get_db)):
    """What to walk for an open count, in the order somebody walks it.

    Blind by default. A counter who can see 40 printed beside the box writes
    40 - that is not cynicism about counters, it is what counting is, and the
    eye finds the number it was given. The figure is one parameter away
    because a manager reconciling afterwards needs it; it is a decision
    somebody takes rather than the default.
    """
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404,
                            detail="That stock take no longer exists.")
    return st.sheet(db, take=take, blind=blind)


@router.get("")
def list_takes(status: str = "", page: int = 1,
               per_page: int = paging.DEFAULT_PER_PAGE,
               db: Session = Depends(get_db)):
    """Every count on file, newest first.

    THIS DID NOT EXIST, AND SO NEITHER DID THE HISTORY

    There was an endpoint for the count currently open and an endpoint for one
    named count, and nothing that listed them. The screen therefore loaded the
    open one and showed nothing else, so every count ever completed —  the
    variances found, what they were worth, who closed them — was on the
    database and unreachable from the product.

    A stock take is the one record a pharmacy is most likely to be asked to
    produce months later: a variance is the start of an insurance claim, a
    write-off, or a conversation with somebody about missing stock. It has to
    be findable.
    """
    query = db.query(StockTake)
    if status:
        query = query.filter(StockTake.status == status)
    result = paging.page(query.order_by(StockTake.created_at.desc()),
                         page=page, per_page=per_page)
    return result.envelope(lambda t: _out(db, t))


@router.get("/open")
def current(branch_id: int | None = None, db: Session = Depends(get_db)):
    """The count this branch has open, newest first.

    THIS TOOK WHICHEVER ROW THE DATABASE HAPPENED TO HAND BACK.

    `.first()` with no branch and no ordering. `open_take` is supposed to
    keep one open count per branch and three were open on branch 5 at once -
    two of them raised in the same second, which the guard cannot see - so
    this answered with the OLDEST, a count from 26 November. Somebody opened
    a stock take, the page reloaded, and it drew a three-week-old count over
    a different part of the shelf. From the counter that is "I press start
    stocktake, seems like nothing is happening", which is exactly what was
    reported.

    Branch-scoped, because a count is over one shop's shelves and another
    branch's open count is not this screen's business. Newest first, because
    where the guard has been beaten the one somebody just opened is the one
    they are standing in front of.
    """
    branch_id = standing_in(db, branch_id)
    with branch_scope.every_branch():
        take = (db.query(StockTake)
                .filter(StockTake.status == "open")
                .filter(StockTake.branch_id == branch_id)
                .order_by(StockTake.created_at.desc(), StockTake.id.desc())
                .first())
    return _out(db, take) if take else None


@router.post("/{take_id}/count")
def count_line(take_id: int, body: CountIn, db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               acting: User = Depends(_auth.acting_user),
               _may=Depends(_auth.requires("stock.count"))):
    """Record what was physically on the shelf for one product."""
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404, detail="That stock take no longer exists.")
    if take.status != "open":
        raise HTTPException(status_code=400,
                            detail=f"This count is {take.status} and cannot take entries.")
    product = db.query(Product).get(body.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="That product no longer exists.")

    # What the system believes right now, recorded against this line. Read here
    # rather than at close, so a count that spans days is not compared against a
    # figure that moved while it was being taken.
    expected = branch_svc.on_hand(db, product.id, take.branch_id)

    line = (
        db.query(StockTakeLine)
        .filter(StockTakeLine.stock_take_id == take.id)
        .filter(StockTakeLine.product_id == product.id)
        .first()
    )
    if line:
        # Recounting a line is normal. Somebody found another box. The later
        # count replaces the earlier one rather than adding to it.
        #
        # BUT THE FIRST FIGURE IS KEPT. It was simply overwritten, so a line
        # counted 400 and corrected to 40 left no trace that anybody had been
        # wrong - and a line that needed correcting by 360 units is the most
        # interesting line on the whole count. Recorded once, on the first
        # recount, so a third pass does not quietly become the "first".
        if line.first_counted is None:
            line.first_counted = line.counted
            line.recounted_at = datetime.utcnow()
            line.recounted_by_id = acting.id
        else:
            line.recounted_at = datetime.utcnow()
            line.recounted_by_id = acting.id
        line.counted = body.counted
        line.expected = expected
        line.unit_cost = product.unit_cost()
        line.expired_units = min(int(body.expired_units or 0), body.counted)
        line.counted_at = datetime.utcnow()
        line.counted_by_id = acting.id
        line.note = body.note.strip()
    else:
        line = StockTakeLine(
            stock_take_id=take.id, product_id=product.id,
            counted=body.counted, expected=expected,
            # Per unit: `expected` comes from the branch's on hand figure and
            # `counted` is what somebody counted off the shelf, both in units,
            # so the variance they are priced at has to be a unit cost.
            unit_cost=product.unit_cost(),
            # Capped at what was counted: more boxes out of date than there
            # are boxes is a typing slip, and letting it through would make
            # the expiry figure larger than the stock it describes.
            expired_units=min(int(body.expired_units or 0), body.counted),
            counted_at=datetime.utcnow(), counted_by_id=acting.id,
            note=body.note.strip(),
        )
        db.add(line)
    db.flush()

    if body.batches is not None:
        _record_batches(db, line, take, body.batches, acting)

    db.commit()
    db.refresh(line)

    variance = line.variance
    threshold = config.number(db, "stock.recount_threshold", 0.0)
    recount = st.needs_recount(line, threshold)
    return {
        "product": product.name,
        "counted": line.counted,
        "expected": line.expected,
        "variance": variance,
        "value": round(variance * (line.unit_cost or 0), 2),
        "expired_units": line.expired_units or 0,
        "first_counted": line.first_counted,
        # ASKED FOR AT THE SHELF, not discovered at the close. Whoever is
        # standing there with the box in their hand is the cheapest person in
        # the building to ask, and by the time a manager is reviewing the
        # variance report that person has gone home.
        "recount": recount,
        "says": (
            f"{product.name}: counted {line.counted}, system says "
            f"{line.expected}."
            + ("" if variance == 0 else
               f" {abs(variance)} {'over' if variance > 0 else 'short'}.")
            + (f" That is {abs(variance) * (line.unit_cost or 0):,.2f} at "
               f"cost - count it again before it is posted."
               if recount else "")
            + (f" {line.expired_units} of them out of date."
               if line.expired_units else "")),
        # THE BOXES, AND WHETHER THEY ACCOUNT FOR THE COUNT. Said back at
        # the moment it can still be fixed, by the person holding them: a
        # reconciliation discovered at close is one nobody can do.
        "batches": st.batch_standing(line),
        # Kept under the old name as well: this reply is read by a screen
        # that has shipped, and renaming its only field would silence the
        # toast rather than change it.
        "message": (
            f"{product.name}: counted {line.counted}, system says {line.expected}."
            + ("" if variance == 0 else
               f" {abs(variance)} {'over' if variance > 0 else 'short'}.")
        ),
    }


def _record_batches(db: Session, line: StockTakeLine, take: StockTake,
                    said: list[CountedBatch], acting: User) -> None:
    """Replace this line's batch rows with what was just counted.

    REPLACED, NOT ADDED TO. Counting a shelf again is ordinary - somebody
    finds a box behind another box - and the second walk is the truth about
    the shelf, not an addition to the first. Appending would double every
    box on every recount, and the line total already works this way.

    `expected` is read per batch at the moment of counting, for the same
    reason the line's is: a count that spans two days must not be compared
    against a figure that moved overnight.
    """
    # Deleted one by one rather than in bulk. A bulk delete leaves the rows
    # in the session's identity map, so the new boxes added below collide
    # with ghosts of the old ones - SQLAlchemy warns and the outcome depends
    # on flush order, which is no way to record a count.
    for gone in db.query(StockTakeBatch).filter(
            StockTakeBatch.stock_take_line_id == line.id).all():
        db.delete(gone)
    db.flush()

    known = {}
    if said:
        rows = (db.query(StockBatch)
                .filter(StockBatch.product_id == line.product_id))
        if take.branch_id:
            rows = rows.filter(StockBatch.branch_id == take.branch_id)
        for b in rows:
            known[b.id] = b
            # ALSO BY THE NUMBER PRINTED ON THE CARTON, because that is what
            # a person reads. Somebody typing "A2291" off a box should be
            # matched to the batch the system holds rather than recorded as
            # a batch nobody has ever heard of - which is a real finding and
            # must not be manufactured by a missing lookup.
            if b.batch_number:
                known.setdefault(b.batch_number.strip().upper(), b)

    for one in said:
        number = (one.batch_number or "").strip()
        found = known.get(one.batch_id) if one.batch_id else None
        if found is None and number:
            found = known.get(number.upper())
        db.add(StockTakeBatch(
            stock_take_line_id=line.id,
            stock_batch_id=found.id if found is not None else None,
            batch_number=(number or (found.batch_number if found else ""))[:60],
            # The date printed on the box wins over the one on file: the
            # carton is the primary record and a mismatch is worth keeping.
            expiry_date=one.expiry_date or (found.expiry_date if found
                                            else None),
            counted=int(one.counted or 0),
            expected=int(found.quantity_remaining or 0) if found else 0,
            note=(one.note or "").strip()[:240],
            counted_at=datetime.utcnow(),
            counted_by_id=acting.id,
            branch_id=take.branch_id,
        ))


class PriceIn(BaseModel):
    product_id: int
    #: Null means "leave this one alone". Nought is a real proposal and a
    #: deliberate one - a product that genuinely costs nothing is a
    #: statement somebody has to make on purpose - so the two cannot be the
    #: same value.
    cost_price: float | None = None
    unit_price: float | None = None


@router.post("/{take_id}/price")
def propose_price(take_id: int, body: PriceIn, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  acting: User = Depends(_auth.acting_user),
                  _may=Depends(_auth.requires("stock.count"))):
    """What this product's cost and price ought to be, found while counting.

    A count is the one occasion in the year anybody reads every label on a
    shelf, so it is the cheapest moment to notice that a cost is stale or a
    price was never put up. Making somebody leave the count, find the
    product in Inventory, fix it and find their place again is how a wrong
    price survives a stocktake.

    IT DOES NOT CHANGE WHAT THE TILL CHARGES, YET. The proposal rides the
    count and is applied when the count is committed, beside the stock it
    was found with. A price that moved in the middle of a count nobody had
    signed off would be a till charging one figure while the sheet in
    somebody's hand says another.

    THE LINE HAS TO HAVE BEEN COUNTED. The proposal lives on the count's
    line, and a line exists once somebody has counted it - which is also
    when they are holding the box and reading the label. A product nobody
    has counted on this take can still be corrected from Inventory, where
    it takes effect at once and nothing is pending.
    """
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404,
                            detail="That stock take no longer exists.")
    if take.status != "open":
        raise HTTPException(
            status_code=400,
            detail=f"This count is {take.status}. Its prices were applied "
                   f"when it was closed, and changing one now would change "
                   f"a record of what was decided.")
    line = (db.query(StockTakeLine)
            .filter(StockTakeLine.stock_take_id == take.id)
            .filter(StockTakeLine.product_id == body.product_id)
            .first())
    if line is None:
        raise HTTPException(
            status_code=400,
            detail="Count this one first. A price found during a count is "
                   "recorded against the line it was found on, and there is "
                   "no line until it has been counted. To change a price "
                   "without counting, use Inventory - that takes effect at "
                   "once.")
    product = db.query(Product).get(body.product_id)
    if not product:
        raise HTTPException(status_code=404,
                            detail="That product no longer exists.")

    line.new_cost_price = (None if body.cost_price is None
                           else round(max(float(body.cost_price), 0.0), 4))
    line.new_unit_price = (None if body.unit_price is None
                           else round(max(float(body.unit_price), 0.0), 2))
    said = line.new_cost_price is not None or line.new_unit_price is not None
    line.priced_at = datetime.utcnow() if said else None
    line.priced_by_id = acting.id if said else None
    db.commit()

    bits = []
    if line.new_cost_price is not None:
        bits.append(f"cost {float(product.cost_price or 0):,.2f} "
                    f"to {line.new_cost_price:,.2f}")
    if line.new_unit_price is not None:
        bits.append(f"price {float(product.unit_price or 0):,.2f} "
                    f"to {line.new_unit_price:,.2f}")
    return {
        "product": product.name,
        "new_cost_price": line.new_cost_price,
        "new_unit_price": line.new_unit_price,
        "says": (f"{product.name}: " + ", and ".join(bits)
                 + f". Applied when {take.reference} is committed, not now."
                 if bits else
                 f"{product.name}: no price change is proposed any more."),
    }


@router.get("/{take_id}/worksheet")
def worksheet(take_id: int, q: str = "", show: str = "all",
              page: int = 1, per_page: int = 50,
              db: Session = Depends(get_db),
              _user: User = Depends(get_current_user)):
    """What is left to count, and what has been.

    WHY THIS EXISTS AT ALL

    Four counts were opened at this pharmacy and one line was ever counted.
    The page could open a count and take an entry, and at no point could
    anybody see how far through it they were - so a count over a department
    was a walk with no end in sight, and every one of them was abandoned.
    "i see nothing practical in it" is the exact report.

    A count is a job with a finish line. This is the finish line: every
    product in scope, which have been counted, which have not, what the
    difference is, and what that is worth.

    Searchable and paged, because a department is hundreds of lines and a
    person is standing at one shelf. `show` narrows to the three questions
    actually asked at the shelf: what is left, what disagreed, and what the
    boxes could not account for.
    """
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404,
                            detail="That stock take no longer exists.")

    scope = st.scope_of(take)
    query = st.in_scope(db, branch_id=take.branch_id, **scope)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        # Name, the shop's own code, and the barcode - which is the one a
        # scanner puts in the box, and the reason this takes a scan at all.
        query = query.filter(
            func.lower(Product.name).like(like)
            | func.lower(func.coalesce(Product.stock_code, "")).like(like)
            | func.lower(func.coalesce(Product.barcode, "")).like(like))

    lines = {l.product_id: l for l in
             db.query(StockTakeLine)
             .filter(StockTakeLine.stock_take_id == take.id)}

    # THE WHOLE COUNT'S STANDING, not this page's. A page of fifty saying
    # "12 counted" when the count is 400 lines long is the question somebody
    # is asking answered about the wrong thing.
    everything = query.order_by(None).with_entities(Product.id).all()
    all_ids = [row[0] for row in everything]
    counted_ids = [pid for pid in all_ids if pid in lines]
    at_stake = sum(abs(lines[pid].variance) * (lines[pid].unit_cost or 0)
                   for pid in counted_ids)
    disagreed = [pid for pid in counted_ids if lines[pid].variance != 0]

    if show == "left":
        query = query.filter(~Product.id.in_(counted_ids or [-1]))
    elif show == "counted":
        query = query.filter(Product.id.in_(counted_ids or [-1]))
    elif show == "variance":
        query = query.filter(Product.id.in_(disagreed or [-1]))

    got = paging.page(query.order_by(Product.bin_location.asc().nullslast(),
                                     Product.name.asc()),
                      page=page, per_page=min(max(per_page, 1), 200))
    ids = [p.id for p in got.items]
    here = branch_svc.on_hand_many(db, ids, take.branch_id)

    rows = []
    for product in got.items:
        line = lines.get(product.id)
        standing = st.batch_standing(line) if line else None
        rows.append({
            "product_id": product.id,
            "name": product.name,
            "code": product.stock_code or "",
            "bin": product.bin_location or "",
            # `units_per_pack`, NEVER `pack_size`. `pack_size` is a VARCHAR
            # label off the supplier's catalogue - "21s", "1000s" - and
            # `int()` on it raises. The integer the whole product counts in
            # packs by is `units_per_pack`, which is what `packs.perPackOf`
            # reads on the other side.
            "per_pack": int(product.units_per_pack or 0) or 1,
            "unit_cost": round(float(product.unit_cost() or 0), 4),
            "selling_price": round(float(product.unit_price or 0), 2),
            "here": int(here.get(product.id, 0)),
            "counted": None if not line else int(line.counted),
            "expected": None if not line else int(line.expected),
            "variance": None if not line else line.variance,
            "at_stake": None if not line else round(
                abs(line.variance) * (line.unit_cost or 0), 2),
            "note": (line.note if line else "") or "",
            #: WHAT SOMEBODY SAID THE PRICES OUGHT TO BE, still pending.
            #: Null where nobody proposed a change, which is not the same as
            #: proposing nought.
            "new_cost_price": line.new_cost_price if line else None,
            "new_unit_price": line.new_unit_price if line else None,
            "first_counted": line.first_counted if line else None,
            "counted_at": line.counted_at if line else None,
            "batches": standing,
        })

    done = len(counted_ids)
    total = len(all_ids)
    return {
        "reference": take.reference,
        "status": take.status,
        "scope": st.says(scope),
        "rows": rows,
        "page": got.page, "pages": got.pages, "per_page": got.per_page,
        "matching": got.total,
        "standing": {
            "in_scope": total,
            "counted": done,
            "left": total - done,
            "disagreed": len(disagreed),
            "at_stake": round(at_stake, 2),
            # IN WORDS, because a bare pair of figures is read as a score
            # rather than as how much walking is left.
            "says": (
                "Nothing is in scope for this count." if not total else
                f"{done} of {total} counted"
                + (f", {total - done} to go" if total - done else
                   " - the shelf is done")
                + (f". {len(disagreed)} disagreed with the system, "
                   f"{at_stake:,.2f} at cost." if disagreed else
                   ". Nothing has disagreed so far.")),
        },
    }


@router.get("/{take_id}/recounts")
def recounts(take_id: int, db: Session = Depends(get_db)):
    """The differences big enough to be worth walking back to the shelf for.

    A RECOUNT IS THE CONTROL, AND THERE WAS NOT ONE. A variance went from one
    person's single count straight to a posted stock movement behind a
    password, so a mistyped 400 for 40 moved the shelf by 360 units and the
    only evidence of a decision was a step-up somebody had already given.

    Counting again costs one walk and catches almost every data-entry error
    there is. Measured in money rather than units, because two units of one
    thing and two units of another are not the same event.
    """
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404,
                            detail="That stock take no longer exists.")
    threshold = config.number(db, "stock.recount_threshold", 0.0)
    rows = []
    for line in sorted(take.lines,
                       key=lambda l: -abs(l.variance * (l.unit_cost or 0))):
        at_stake = round(abs(line.variance) * (line.unit_cost or 0.0), 2)
        if not st.needs_recount(line, threshold):
            continue
        product = db.query(Product).get(line.product_id)
        rows.append({
            "product_id": line.product_id,
            "product": product.name if product else "that product has gone",
            "bin": (product.bin_location or "") if product else "",
            "counted": line.counted,
            "expected": line.expected,
            "variance": line.variance,
            "at_stake": at_stake,
            "says": (
                f"Counted {line.counted} against {line.expected} on the "
                f"system: {at_stake:,.2f} at cost. Walk back to "
                f"{(product.bin_location if product else '') or 'the shelf'} "
                f"and count it again - almost every difference this size is "
                f"a box behind another box or a figure typed twice."),
        })
    return {
        "threshold": threshold,
        "rows": rows,
        "nothing": "" if rows else (
            "No difference on this count is big enough to be worth a second "
            "walk."
            if threshold > 0 else
            "Recounts are switched off: `stock.recount_threshold` is nought, "
            "so no difference is held for a second count. Name a figure in "
            "settings and anything worth more than it will be queued here."),
    }


@router.post("/{take_id}/close")
def close_take(take_id: int, partial: bool = False,
               recounts: str = "",
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               acting: User = Depends(_auth.acting_user),
               x_step_up: str = Header(default="")):
    """Post the variances and bring the system into line with the shelves.

    This is where stock actually moves, and it is deliberately the only step
    that does. Every counted line with a difference becomes a movement, so the
    adjustment is traceable to the count that caused it rather than appearing as
    an unexplained correction.

    THE SECOND PERSON, AND WHY THE DEFAULT DID NOT MOVE

    The blueprint asks that variances above a threshold need supervisor
    approval. This asked on EVERY close, unconditionally, which is stricter
    than that, and a threshold introduced carelessly would have quietly
    relaxed a control that was already there.

    So `stock.variance_threshold` ships at zero and zero means every count,
    which is exactly what happened before. A pharmacy that counts one bin a
    day and is tired of fetching a manager for a two dollar difference can
    name a figure; until they do, nothing changes.

    The check moved into the body because the threshold is compared against
    the variance, and nothing outside the body knows what that is.
    """
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404, detail="That stock take no longer exists.")
    if take.status != "open":
        raise HTTPException(status_code=400, detail=f"This count is already {take.status}.")
    if not take.lines:
        raise HTTPException(
            status_code=400,
            detail="Nothing has been counted, so there is nothing to post. Abandon it instead.",
        )

    # EVERYTHING IN SCOPE, OR SAY OUT LOUD THAT IT IS NOT.
    #
    # This checked only that SOMETHING had been counted, so a count of one
    # line out of a thousand closed and posted and the take was recorded as
    # done. Every uncounted line in that aisle kept its old figure while the
    # paperwork said the aisle had been counted, which is worse than not
    # counting it: nobody goes back to a shelf that has been signed off.
    #
    # Not an absolute block. A pharmacy interrupted halfway through a Tuesday
    # aisle should be able to post what it did count rather than throw the
    # afternoon away — but it has to ask for that, and the number left is
    # written into the record so the next person knows what this take covered.
    counted_ids = {l.product_id for l in take.lines}
    outstanding = [p for p in _in_scope(db, take).all() if p.id not in counted_ids]
    if outstanding and not partial:
        raise HTTPException(
            status_code=400,
            detail=(f"{len(outstanding)} line(s) in this count have not been "
                    f"counted yet, including {outstanding[0].name}. Post it as "
                    "a partial count if that is deliberate, otherwise finish "
                    "the sheet: an uncounted line keeps its old figure while "
                    "the count says the shelf was checked."))
    if outstanding:
        take.notes = ((take.notes or "") + (" " if take.notes else "")
                      + f"Posted as a partial count: {len(outstanding)} of "
                        f"{len(outstanding) + len(counted_ids)} line(s) in "
                        "scope were never counted.").strip()

    # THE DIFFERENCES WORTH A SECOND WALK, BEFORE ANY OF THEM POST.
    #
    # Held, not banned. `recounts=ignore` posts anyway and the reason goes
    # into the take's own notes, because a pharmacy that has counted a shelf
    # twice already and knows the difference is real should not be sent round
    # the building for a third opinion - and a wall somebody cannot get past
    # is a wall they go round, which here means abandoning the count and
    # adjusting the stock by hand with no record at all.
    threshold = config.number(db, "stock.recount_threshold", 0.0)
    waiting = [l for l in take.lines if st.needs_recount(l, threshold)]
    if waiting and recounts != "ignore":
        worst = max(waiting, key=lambda l: abs(l.variance * (l.unit_cost or 0)))
        product = db.query(Product).get(worst.product_id)
        raise HTTPException(
            status_code=409,
            detail=(f"{len(waiting)} difference(s) on this count are worth "
                    f"more than {threshold:,.2f} each and have only been "
                    f"counted once - the largest is "
                    f"{(product.name if product else 'one line')} at "
                    f"{abs(worst.variance)} units. Count those again before "
                    f"posting: a figure typed twice looks exactly like "
                    f"shrinkage. Post anyway if the difference is real and "
                    f"you have already checked."))
    if waiting:
        take.notes = ((take.notes or "") + (" " if take.notes else "")
                      + f"Posted without recounting {len(waiting)} "
                        f"difference(s) over {threshold:,.2f}.").strip()

    # Priced off the line's own captured cost, which is what the variance
    # report shows, so the figure that decides the gate is the figure the
    # person is looking at.
    at_stake = sum(abs(l.variance) * (l.unit_cost or 0.0) for l in take.lines)
    gate = config.number(db, "stock.variance_threshold", 0.0)
    if gate <= 0 or at_stake > gate:
        # The person standing here, matching the grant they were just issued.
        stepup.demand(db, action_key="stocktake.close", token=x_step_up,
                      actor=acting)

    posted = 0
    repriced = 0
    for line in take.lines:
        variance = line.variance
        product = db.query(Product).get(line.product_id)
        if not product:
            continue

        # THE PRICES FOUND WHILE COUNTING, APPLIED NOW AND NOT BEFORE.
        #
        # A count is the one occasion anybody reads every label on a shelf,
        # and a cost that is stale makes every variance on that line worth
        # the wrong amount. The proposal has sat on the line since somebody
        # was holding the box; this is where it becomes what the till
        # charges, beside the stock it was found with.
        #
        # Before the stock moves, deliberately: the variance below is
        # valued at `line.unit_cost`, which was captured when the line was
        # counted, so the figures on the count's own report stay the figures
        # it was signed off on. Changing the price does not retrospectively
        # revalue a count.
        if line.new_cost_price is not None or line.new_unit_price is not None:
            changed = []
            if (line.new_cost_price is not None
                    and float(product.cost_price or 0) != line.new_cost_price):
                changed.append(f"cost {float(product.cost_price or 0):,.2f} "
                               f"to {line.new_cost_price:,.2f}")
                product.cost_price = line.new_cost_price
            if (line.new_unit_price is not None
                    and float(product.unit_price or 0) != line.new_unit_price):
                changed.append(f"price {float(product.unit_price or 0):,.2f} "
                               f"to {line.new_unit_price:,.2f}")
                product.unit_price = line.new_unit_price
            if changed:
                repriced += 1
                # A MOVEMENT OF NOUGHT UNITS, which is how a price change
                # gets a trail at all: the stock card is the one place
                # anybody looks for "what happened to this product and
                # when", and a reprice that left no mark there would be a
                # change nobody could find afterwards.
                helpers.move_stock(
                    db, product, 0, "reprice", user.id,
                    reference=take.reference,
                    notes=("Found while counting: " + ", and ".join(changed)))

        # BOX BY BOX, WHERE THE BOXES ACCOUNT FOR THE COUNT.
        #
        # Everything below this posts one movement for the product and
        # nothing else, so a count taken batch by batch threw its batches
        # away at the moment it mattered: the expiry somebody read off a
        # carton never reached the record, and an over-count was booked in
        # as a batch with NO EXPIRY AT ALL - stock that appears never to go
        # out of date.
        #
        # ONLY WHERE THE BOXES ADD UP. `batch_standing` reports the gap
        # between the batches and the line's own total; a counter who broke
        # down some of the shelf and not all of it leaves a gap, and acting
        # on a partial breakdown would zero batches that are simply sitting
        # there uncounted. Where the gap is nought the breakdown IS the
        # shelf, and anything not named on it is not on the shelf.
        boxed = st.batch_standing(line)
        if boxed["rows"] and boxed["gap"] == 0:
            if _post_the_boxes(db, line, take, product, user):
                posted += 1
            continue

        if variance == 0:
            continue
        if variance > 0:
            # Found more than the system knew about. It goes back as a batch,
            # because on-hand is counted from batches.
            helpers.receive_stock_batch(
                db, product, variance, user.id,
                batch_number=f"{take.reference}-FOUND",
                unit_cost=product.cost_price or None,
                reference=take.reference,
            )
        else:
            # Short. Drawn through the FEFO consumer, and expired batches are
            # allowed because a shortage is a write-off, not a dispense.
            helpers.consume_stock_fefo(
                db, product, -variance, "stocktake", user.id,
                reference=take.reference, allow_expired=True,
            )
        posted += 1

    take.status = "closed"
    take.closed_at = datetime.utcnow()
    take.closed_by_id = user.id
    db.commit()
    db.refresh(take)
    summary = _out(db, take)
    return {
        **summary,
        "adjusted_lines": posted,
        "repriced_lines": repriced,
        "message": (
            f"{take.reference} closed. {posted} line(s) adjusted, "
            f"{summary['short_units']} short and {summary['over_units']} over, "
            f"a net {summary['variance_value']:.2f} at cost."
            # SAID OUT LOUD. A count that quietly changed what the till
            # charges on nine products is a count somebody has to be told
            # about, not one they discover at the next sale.
            + (f" {repriced} product(s) repriced." if repriced else "")
        ),
    }


def _post_the_boxes(db: Session, line: StockTakeLine, take: StockTake,
                    product: Product, user: User) -> bool:
    """Bring this product's batches into line with what was counted.

    Called only where the counted batches add up to the line's own total, so
    the breakdown is the whole shelf: a batch the system holds and nobody
    counted is a batch that is not there.

    THE EXPIRY COMES OFF THE CARTON. A batch found on the shelf that no
    delivery recorded is booked in with the date somebody read, not with
    none - a batch with no expiry is stock that appears never to go out of
    date, and the whole reason to count box by box is to find the stock that
    does.
    """
    moved = False
    counted_ids = {b.stock_batch_id for b in (line.batches or [])
                   if b.stock_batch_id}

    for box in (line.batches or []):
        if box.stock_batch_id:
            batch = db.query(StockBatch).get(box.stock_batch_id)
            if batch is None:
                continue
            was = int(batch.quantity_remaining or 0)
            now = int(box.counted or 0)
            if was == now:
                continue
            batch.quantity_remaining = now
            # The product's own running total moves with it, and the
            # movement says which box it was: a correction nobody can trace
            # to a carton is a correction nobody can check.
            helpers.move_stock(
                db, product, now - was, "stocktake", user.id,
                reference=take.reference,
                notes=(f"Counted {now} of batch "
                       f"{batch.batch_number or 'with no number'}, "
                       f"the record said {was}."))
            moved = True
            continue

        # A CARTON NO DELIVERY RECORDED, which is the most useful thing a
        # count turns up and the thing a product-level posting cannot say.
        if int(box.counted or 0) <= 0:
            continue
        helpers.receive_stock_batch(
            db, product, int(box.counted), user.id,
            batch_number=(box.batch_number or f"{take.reference}-FOUND")[:60],
            expiry_date=box.expiry_date,
            unit_cost=product.cost_price or None,
            reference=take.reference,
            movement_type="stocktake",
            notes=("Found on the shelf during the count with no record "
                   "behind it."),
            branch_id=take.branch_id,
        )
        moved = True

    # AND THE BOXES NOBODY FOUND. The breakdown accounts for the whole
    # count, so a batch still holding stock that was not named on it is not
    # on that shelf. Emptied rather than deleted, because the batch is the
    # history of a delivery and that history is still true.
    others = (db.query(StockBatch)
              .filter(StockBatch.product_id == product.id,
                      StockBatch.quantity_remaining > 0))
    if take.branch_id:
        others = others.filter(StockBatch.branch_id == take.branch_id)
    for batch in others:
        if batch.id in counted_ids:
            continue
        was = int(batch.quantity_remaining or 0)
        batch.quantity_remaining = 0
        helpers.move_stock(
            db, product, -was, "stocktake", user.id,
            reference=take.reference,
            notes=(f"Batch {batch.batch_number or 'with no number'} was not "
                   f"on the shelf when it was counted box by box."))
        moved = True
    return moved


@router.post("/{take_id}/abandon")
def abandon(take_id: int, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """Walk away without adjusting anything.

    Kept as a first-class action rather than leaving counts open forever. An
    abandoned count is still a record of what was counted, which is worth
    keeping — somebody spent an afternoon on it.
    """
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404, detail="That stock take no longer exists.")
    if take.status != "open":
        raise HTTPException(status_code=400, detail=f"This count is already {take.status}.")
    take.status = "abandoned"
    take.closed_at = datetime.utcnow()
    take.closed_by_id = user.id
    db.commit()
    return {"ok": True, "message": f"{take.reference} abandoned. No stock was adjusted."}


@router.delete("/{take_id}")
def discard(take_id: int, db: Session = Depends(get_db),
            user: User = Depends(get_current_user),
            _may=Depends(_auth.requires("stock.count"))):
    """Throw away a count nobody has worked on.

    ABANDON AND DELETE ARE NOT THE SAME ACT, and only one of them was here.

    `abandon` keeps the row, and says why: "an abandoned count is still a
    record of what was counted, which is worth keeping - somebody spent an
    afternoon on it." That reasoning is exactly right, and it stops applying
    the moment nobody counted anything. A count opened by a misfire holds no
    afternoon. Keeping it files a record of a button press.

    And they accumulate. Seven were open at this pharmacy, every one of them
    opened over the wrong shop by the branch fault above, none of them
    touched - which is "a list of dumb opened stock takes" to the person who
    has to look past it to find the real one.

    So: nothing counted, nothing to remember, the row goes. One line counted
    and this refuses and names `abandon`, because the afternoon is the thing
    worth keeping and this is the one action that cannot be undone.

    Guarded by `a-count-is-opened-where-you-are-standing`.
    """
    with branch_scope.every_branch():
        take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404,
                            detail="That stock take no longer exists.")
    if take.status != "open":
        raise HTTPException(
            status_code=400,
            detail=(f"{take.reference} is already {take.status}, so it is "
                    f"part of the record now."))
    counted = len(take.lines)
    if counted:
        raise HTTPException(
            status_code=400,
            detail=(f"{take.reference} has {counted} line(s) counted on it. "
                    f"Somebody walked those shelves, so it is abandoned "
                    f"rather than thrown away - the count stays readable and "
                    f"no stock is adjusted."))
    reference = take.reference
    db.delete(take)
    db.commit()
    return {"ok": True,
            "message": (f"{reference} discarded. Nothing had been counted on "
                        f"it and nothing was adjusted.")}


@router.get("/{take_id}")
def detail(take_id: int, db: Session = Depends(get_db)):
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404, detail="That stock take no longer exists.")
    products = {
        p.id: p.name for p in
        db.query(Product).filter(Product.id.in_([l.product_id for l in take.lines])).all()
    } if take.lines else {}
    return {
        **_out(db, take),
        "lines": [
            {
                "product_id": l.product_id,
                "product": products.get(l.product_id, f"#{l.product_id}"),
                "counted": l.counted, "expected": l.expected,
                "variance": l.variance,
                "value": round(l.variance * (l.unit_cost or 0), 2),
                "note": l.note or "",
            }
            for l in sorted(take.lines, key=lambda x: abs(x.variance), reverse=True)
        ],
    }
