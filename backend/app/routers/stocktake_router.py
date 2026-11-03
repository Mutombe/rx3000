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
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import helpers
from .. import auth as _auth
from ..auth import get_current_user
from ..database import get_db
from ..models import Product, StockTake, StockTakeLine, User
from ..services import branches as branch_svc
from ..services import bins, config, paging, stepup

router = APIRouter(prefix="/api/stock-takes", tags=["stock take"],
                   dependencies=[Depends(get_current_user)])


class OpenIn(BaseModel):
    scope_category: str = ""
    scope_bin: str = ""
    notes: str = ""
    branch_id: int | None = None


class CountIn(BaseModel):
    product_id: int
    counted: int = Field(..., ge=0)
    note: str = ""


def _out(db: Session, take: StockTake) -> dict:
    lines = take.lines
    return {
        "id": take.id,
        "reference": take.reference,
        "status": take.status,
        "scope": {"category": take.scope_category or "", "bin": take.scope_bin or ""},
        "opened_at": take.created_at.isoformat() if take.created_at else None,
        "closed_at": take.closed_at.isoformat() if take.closed_at else None,
        "counted_lines": len(lines),
        "variance_units": sum(l.variance for l in lines),
        "variance_value": round(sum(l.variance * (l.unit_cost or 0) for l in lines), 2),
        # Both directions, separately. A count that is 40 over and 40 short nets
        # to zero and is not a clean count. It is two errors.
        "over_units": sum(l.variance for l in lines if l.variance > 0),
        "short_units": sum(-l.variance for l in lines if l.variance < 0),
    }


@router.post("")
def open_take(body: OpenIn, db: Session = Depends(get_db),
              user: User = Depends(get_current_user),
              _may=Depends(_auth.requires("stock.count"))):
    """Open a count. Only one may be open at a time per branch."""
    branch_id = body.branch_id or branch_svc.default_branch(db).id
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
        notes=body.notes.strip(),
        created_by_id=user.id,
        created_at=datetime.utcnow(),
    )
    db.add(take)
    db.commit()
    db.refresh(take)
    return {**_out(db, take), "message": f"{take.reference} open. Nothing is adjusted until it is closed."}


def _in_scope(db: Session, take: StockTake):
    """The products this count is supposed to cover.

    `scope_category` and `scope_bin` have been on the model since it was
    written, with a comment explaining that they let a pharmacy "count one
    aisle on a Tuesday rather than the whole shop on a Sunday". They were
    stored, shown back on the screen, and used for NOTHING: no sheet was built
    from them and no close was checked against them.

    So a count of one line out of a thousand closed and posted, and the take
    was recorded as done. Every uncounted line in that aisle kept its old
    figure while the paperwork said the aisle had been counted, which is worse
    than not counting it: nobody comes back to a shelf that has been signed
    off.

    An empty scope means the whole active catalogue, which is what a full
    count is and what the screen already implies by leaving both boxes blank.
    """
    query = db.query(Product).filter(Product.active)
    if take.scope_bin:
        query = query.filter(func.lower(func.trim(Product.bin_location))
                             == take.scope_bin.strip().lower())
    if take.scope_category:
        wanted = take.scope_category.strip().lower()
        query = query.filter(func.lower(Product.category) == wanted)
    return query


@router.get("/{take_id}/sheet")
def count_sheet(take_id: int, db: Session = Depends(get_db)):
    """What to walk, in the order somebody walks it.

    Bin order, not product order. A sheet in product order is walked three
    times; it is the same reason the bin report exists. The expected figure is
    included because a counter who cannot see it cannot spot the one line that
    is obviously wrong, and excluded from the printable column on purpose is a
    different argument this pharmacy has not asked for.
    """
    take = db.query(StockTake).get(take_id)
    if not take:
        raise HTTPException(status_code=404, detail="That stock take no longer exists.")

    counted = {l.product_id: l for l in take.lines}
    rows = []
    for product in _in_scope(db, take).all():
        line = counted.get(product.id)
        rows.append({
            "product_id": product.id,
            "product": f"{product.name} {product.strength or ''}".strip(),
            "stock_code": product.stock_code or "",
            "bin": product.bin_location or "",
            "pack_size": product.pack_size or "",
            "expected": branch_svc.on_hand(db, product.id, take.branch_id),
            "counted": line.counted if line else None,
            "variance": line.variance if line else None,
        })
    rows.sort(key=lambda r: (bins.sort_key(r["bin"]), r["product"].upper()))
    done = sum(1 for r in rows if r["counted"] is not None)
    return {
        "reference": take.reference,
        "scope": {"category": take.scope_category or "", "bin": take.scope_bin or ""},
        "lines": rows,
        "expected_lines": len(rows),
        "counted_lines": done,
        "outstanding": len(rows) - done,
    }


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
def current(db: Session = Depends(get_db)):
    take = db.query(StockTake).filter(StockTake.status == "open").first()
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
        line.counted = body.counted
        line.expected = expected
        line.unit_cost = product.cost_price or 0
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
            counted_at=datetime.utcnow(), counted_by_id=acting.id,
            note=body.note.strip(),
        )
        db.add(line)
    db.commit()
    db.refresh(line)

    variance = line.variance
    return {
        "product": product.name,
        "counted": line.counted,
        "expected": line.expected,
        "variance": variance,
        "value": round(variance * (line.unit_cost or 0), 2),
        "message": (
            f"{product.name}: counted {line.counted}, system says {line.expected}."
            + ("" if variance == 0 else
               f" {abs(variance)} {'over' if variance > 0 else 'short'}.")
        ),
    }


@router.post("/{take_id}/close")
def close_take(take_id: int, partial: bool = False,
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

    # Priced off the line's own captured cost, which is what the variance
    # report shows, so the figure that decides the gate is the figure the
    # person is looking at.
    at_stake = sum(abs(l.variance) * (l.unit_cost or 0.0) for l in take.lines)
    threshold = config.number(db, "stock.variance_threshold", 0.0)
    if threshold <= 0 or at_stake > threshold:
        # The person standing here, matching the grant they were just issued.
        stepup.demand(db, action_key="stocktake.close", token=x_step_up,
                      actor=acting)

    posted = 0
    for line in take.lines:
        variance = line.variance
        if variance == 0:
            continue
        product = db.query(Product).get(line.product_id)
        if not product:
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
        "message": (
            f"{take.reference} closed. {posted} line(s) adjusted, "
            f"{summary['short_units']} short and {summary['over_units']} over, "
            f"a net {summary['variance_value']:.2f} at cost."
        ),
    }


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
