"""Breaking a manufacturer's bulk pack down into packs a patient can buy.

WHAT THE COUNTER ACTUALLY DOES, AND WHAT THE SYSTEM USED TO KNOW ABOUT IT

    "most of the medicine that is done for Free Type labels is the medicine
    that comes prepacked from the manufacturer eg. paracetamol comes in packs
    of 1000 tins, now when they create freetype label they are going to create
    another line, which means the stock for the this new line is derived from
    the prepacked stock"

Nothing. A drum of a thousand paracetamol stayed a thousand on the shelf
figure while twenty at a time left the building in bags, each with a sticker
somebody typed out by hand - a label with no medicine behind it, no batch, no
expiry, and no reason for the count to move. The shortfall surfaced at the
next stocktake as shrinkage, which is exactly what it looks like.

So the pharmacy is asked the one question it can answer - how big a pack -
and this works out the rest.

THE ARITHMETIC, AND WHY IT IS THIS ARITHMETIC

`Product.quantity_on_hand` counts DISPENSABLE UNITS and says so: a tin of a
thousand is a thousand, and dispensing thirty subtracts thirty. Both sides of
a repack are therefore in the same currency, and making fifty packs of twenty
moves exactly one thousand units from the drum to the pack line. Nothing is
created and nothing is lost, which is the property that makes this safe to
run at a counter: a repack that was wrong can be read off the movement list
and reversed by eye.

How many packs can be made is `on hand // pack size`, and the remainder is
reported rather than swallowed - seven tablets left in the bottom of a tin is
the number somebody is about to ring up and ask about.

WHAT THIS DELIBERATELY DOES NOT DO

It does not price the new line beyond deriving a starting figure from the
drum, because what a pharmacy charges for a pack of twenty is a decision and
not a calculation. It does not sell anything. And it never touches a product
it did not open the drum of: see `_destination`.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import audit, auth, helpers, schedule_policy, schemas
from ..auth import get_current_user
from ..database import get_db
from ..models import Product, Repack, StockBatch, User
from ..services import branches, pharmacy_identity

router = APIRouter(prefix="/api/repack", tags=["stock"],
                   dependencies=[Depends(get_current_user)])

#: The largest pack anybody can ask for in one go. Not a safety rule - it is
#: the point past which a typo is likelier than an intention, and a pharmacy
#: that genuinely wants more can do it twice and will have been asked twice.
MOST_PACKS = 500


def _branch_of(db: Session, user: User) -> int | None:
    """Which shelf this person is standing at."""
    if getattr(user, "branch_id", None):
        return int(user.branch_id)
    # The shop this was done in, not the one flagged `is_default`.
    # Same fault that printed Central Avenue's address on a label
    # dispensed at Kwekwe; `standing_at` falls back to the default
    # itself, so a single-shop pharmacy is unchanged.
    found = db.get(Branch, branches.standing_at(db, user))
    return found.id if found else None


def _on_hand(db: Session, product: Product, user: User) -> int:
    """What can actually be counted out, HERE.

    NOT `Product.quantity_on_hand`, WHICH IS THE GROUP'S.

    The draw is `consume_stock_fefo`, which walks one branch's batches. Asked
    against the group figure, the plan promised forty-nine packs out of a shelf
    at this counter holding none, and the refusal arrived after the pack line
    had already been named - measured, on the dev database, first time it was
    run. A chain with a warehouse is exactly where somebody would reach for
    this, so the two figures differ in the real case and not the odd one.
    """
    here = _branch_of(db, user)
    if here is None:
        return int(product.quantity_on_hand or 0)
    return int(branches.on_hand_many(db, [product.id], here)
               .get(product.id, 0) or 0)


def _refuse_untracked(product: Product) -> None:
    """Airtime has no batches, so there is nothing to count out of.

    `adjust_stock` special-cases the same category for the same reason: its
    stock is a number and not a shelf. A pack of airtime is not a thing.
    """
    if (product.category or "") == "airtime":
        raise HTTPException(
            400, f"{product.name} is airtime, which is not held as stock on a "
                 f"shelf, so there is nothing to count into packs.")


def _per_pack(product: Product) -> int:
    """Units in one of this product's packs, never zero."""
    try:
        return max(int(product.units_per_pack or 1), 1)
    except (TypeError, ValueError):
        return 1


def _unit_word(product: Product) -> str:
    """What one unit is called, for the sentence. "tablet", not "unit"."""
    form = (product.dosage_form or "").strip().lower()
    return form or "unit"


def _possible(on_hand: int, pack_size: int) -> tuple[int, int]:
    """How many whole packs the shelf holds, and what is left over."""
    if pack_size < 1:
        return 0, max(0, on_hand)
    return max(0, on_hand) // pack_size, max(0, on_hand) % pack_size


def _batches(db: Session, product: Product) -> list[StockBatch]:
    """The batches this would be drawn from, soonest to expire first.

    THE SAME ORDER THE DRAW ITSELF TAKES. `consume_stock_fefo` walks
    first-expiry-first-out, so a plan that listed them any other way would
    name one batch on the screen and print another on the sticker.
    """
    return (db.query(StockBatch)
            .filter(StockBatch.product_id == product.id,
                    StockBatch.quantity_remaining > 0,
                    StockBatch.status != "quarantined")
            .order_by(StockBatch.expiry_date.is_(None),
                      StockBatch.expiry_date, StockBatch.id)
            .all())


def _pack_out(product: Product) -> dict:
    return {
        "id": product.id,
        "name": product.name,
        "strength": product.strength or "",
        "pack_size": product.pack_size or "",
        "units_per_pack": _per_pack(product),
        "quantity_on_hand": product.quantity_on_hand or 0,
        "unit_price": round(product.unit_price or 0.0, 2),
    }


@router.get("/plan")
def plan(product_id: int, pack_size: int = 0, db: Session = Depends(get_db),
         user: User = Depends(get_current_user)):
    """How many packs of this size the shelf will make, and out of what.

    READ-ONLY, AND ASKED ON EVERY KEYSTROKE OF THE PACK SIZE. Nothing here
    writes, so a dispenser can try twenty, then thirty, then twenty-eight,
    and see what each would leave in the bottom of the tin before committing
    to any of them.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(404, "That medicine is not on file.")

    on_hand = _on_hand(db, product, user)
    size = max(0, int(pack_size or 0))
    packs, over = _possible(on_hand, size)
    word = _unit_word(product)
    batches = _batches(db, product)

    # WHAT THIS PHARMACY ALREADY MAKES THIS SIZE IN. Offered rather than
    # assumed: two pharmacies will have two different names for a pack of
    # twenty paracetamol, and picking one for them is how a second duplicate
    # line gets created on top of the one they already use.
    suggestions: list[dict] = []
    if size > 0:
        rows = (db.query(Product)
                .filter(Product.active, Product.id != product.id,
                        Product.units_per_pack == size)
                .all())
        needle = (product.active_ingredient or product.name or "").lower()
        head = needle.split()[0] if needle else ""
        suggestions = [_pack_out(r) for r in rows
                       if head and (head in (r.active_ingredient or "").lower()
                                    or head in (r.name or "").lower())][:8]

    if (product.category or "") == "airtime":
        # SAID RATHER THAN REFUSED, because the plan runs on every keystroke
        # and a 400 per character is not an answer. The act itself refuses.
        packs, over = 0, 0
        says = (f"{product.name} is airtime, which is not held on a shelf, "
                f"so there is nothing to count into packs.")
    elif size < 1:
        says = (f"{on_hand:,} {word}(s) on the shelf. Say how many go in a "
                f"pack and this will work out how many packs that makes.")
    elif packs < 1:
        says = (f"{on_hand:,} {word}(s) on the shelf, which is not enough for "
                f"one pack of {size}.")
    else:
        says = (f"{on_hand:,} {word}(s) on the shelf makes {packs:,} pack"
                f"{'' if packs == 1 else 's'} of {size}"
                + (f", with {over} {word}(s) left in the tin." if over
                   else ", with nothing left over."))

    return {
        "product": _pack_out(product),
        "pack_size": size,
        "on_hand": on_hand,
        "packs": packs,
        "left_over": over,
        # Per pack, derived from the drum. A STARTING FIGURE AND NOT A PRICE:
        # what a pack of twenty sells for is a decision somebody makes.
        "cost_per_pack": round(product.unit_cost() * size, 4) if size else 0.0,
        "price_per_pack": round(product.per_unit() * size, 2) if size else 0.0,
        "batches": [{
            "id": b.id,
            "batch_number": b.batch_number or "",
            "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
            "quantity_remaining": b.quantity_remaining or 0,
        } for b in batches],
        "suggestions": suggestions,
        "says": says,
    }


def _destination(db: Session, source: Product, pack_size: int,
                 to_product_id: int | None, new_name: str,
                 user: User) -> tuple[Product, bool]:
    """The line the packs go on to, found or made.

    REFUSED RATHER THAN CORRECTED where an existing line is the wrong size.
    A product whose pack holds thirty cannot receive packs of twenty without
    one of the two numbers becoming a lie, and the one that would quietly be
    changed is the one every past sale was priced against.
    """
    if to_product_id:
        target = db.get(Product, to_product_id)
        if not target:
            raise HTTPException(404, "That pack line is not on file.")
        if target.id == source.id:
            raise HTTPException(
                400, "A pack cannot be made out of itself. Choose the line "
                     "the packs go on to, or let this make a new one.")
        if _per_pack(target) != pack_size:
            raise HTTPException(
                400, f"{target.name} is a pack of {_per_pack(target)}, not "
                     f"{pack_size}. Choose a line that holds {pack_size}, or "
                     f"make a new one.")
        return target, False

    name = " ".join((new_name or "").split())[:160]
    if not name:
        # NAMED FROM THE DRUM. "PARACETAMOL TABS 1000S" makes packs of twenty
        # called "PARACETAMOL TABS 20S", which is what the shelf label will
        # say and what somebody will search for.
        base = (source.name or "").strip()
        name = f"{base} {pack_size}S"[:160]
    clash = (db.query(Product)
             .filter(func.upper(Product.name) == name.upper()).first())
    if clash:
        if _per_pack(clash) != pack_size:
            raise HTTPException(
                409, f"{clash.name} is already on file as a pack of "
                     f"{_per_pack(clash)}. Give the new line a different "
                     f"name, or choose that one if it is the same thing.")
        return clash, False

    made = Product(
        name=name,
        # EVERYTHING CLINICAL COMES ACROSS. The pack is the same medicine: a
        # repack that lost its schedule would be a controlled drug on an
        # ordinary shelf, and one that lost its ingredient could not be
        # substituted or claimed.
        active_ingredient=source.active_ingredient or "",
        strength=source.strength or "",
        dosage_form=source.dosage_form or "",
        manufacturer=source.manufacturer or "",
        schedule=source.schedule or 0,
        category=source.category or "",
        category_id=source.category_id,
        vat_rate=source.vat_rate if source.vat_rate is not None else 0.15,
        supplier_id=source.supplier_id,
        pack_size=f"{pack_size}S",
        units_per_pack=pack_size,
        unit_price=round(source.per_unit() * pack_size, 2),
        cost_price=round(source.unit_cost() * pack_size, 4),
        quantity_on_hand=0,
        # A repack is made to order, so a reorder level on it would put a line
        # on the buying list that no supplier sells. The drum is what gets
        # ordered, and it has its own.
        reorder_level=0,
        reorder_quantity=0,
        active=True,
    )
    db.add(made)
    db.flush()
    audit.note(db, user, f"opened the pack line {made.name} "
                         f"({pack_size} per pack) to repack {source.name}")
    return made, True


@router.post("")
def make_packs(body: dict = Body(...), db: Session = Depends(get_db),
               user: User = Depends(auth.acting_user),
               _may=Depends(auth.requires("stock.adjust"))):
    """Count the units out of the drum and on to the pack line.

    ONE ACT AND ONE ROW, not two adjustments a dispenser has to remember to
    pair up. See `models.Repack` for why that matters.
    """
    source = db.get(Product, int(body.get("from_product_id") or 0))
    if not source:
        raise HTTPException(404, "That medicine is not on file.")

    pack_size = int(body.get("pack_size") or 0)
    if pack_size < 1:
        raise HTTPException(400, "Say how many go in a pack.")
    _refuse_untracked(source)
    on_hand = _on_hand(db, source, user)
    possible, _over = _possible(on_hand, pack_size)
    if possible < 1:
        raise HTTPException(
            400, f"{on_hand:,} {_unit_word(source)}(s) on the shelf is not "
                 f"enough for one pack of {pack_size}.")

    packs = int(body.get("packs") or 0)
    if packs < 1:
        raise HTTPException(400, "Say how many packs to make.")
    if packs > MOST_PACKS:
        raise HTTPException(
            400, f"{packs:,} packs in one go is more than this will do at "
                 f"once. {MOST_PACKS} is the most; run it again for the rest.")
    if packs > possible:
        # THE FIGURE IT WAS CHECKED AGAINST, because the shelf may have moved
        # between the plan being drawn and the button being pressed.
        raise HTTPException(
            400, f"There is only enough on the shelf for {possible:,} pack"
                 f"{'' if possible == 1 else 's'} of {pack_size}, not "
                 f"{packs:,}.")

    units = packs * pack_size
    target, is_new = _destination(
        db, source, pack_size,
        int(body.get("to_product_id") or 0) or None,
        str(body.get("new_name") or ""), user)

    reference = f"REPACK-{datetime.utcnow().strftime('%y%m%d%H%M%S')}"
    directions = " ".join(str(body.get("directions") or "").split())[:200]

    # OUT OF THE DRUM FIRST. If the draw cannot be made the pack line must not
    # already be holding stock that was never taken off anything.
    here = _branch_of(db, user)
    allocations = helpers.consume_stock_fefo(
        db, source, units, "repack", user.id,
        branch_id=here,
        reference=reference,
        notes=f"{packs} pack(s) of {pack_size} made as {target.name}",
    )
    # THE BATCH FOLLOWS THE MEDICINE. A recall reaching the drum has to reach
    # the packs made out of it, and the only thing carrying that across is
    # this number on the sticker.
    batch_number = expiry = None
    for allocation in allocations:
        # FETCHED BY ID, NOT THROUGH THE RELATIONSHIP. These allocations were
        # made moments ago in this same session and have not been refreshed,
        # so `allocation.batch` reads back as None on a row whose `batch_id`
        # is perfectly good - and the sticker came off the roll saying "Batch
        # not recorded" over a drum that had one.
        batch = (db.get(StockBatch, allocation.batch_id)
                 if allocation.batch_id else None)
        if batch is not None:
            batch_number = batch.batch_number
            expiry = batch.expiry_date
            break

    helpers.receive_stock_batch(
        db, target, units, user.id,
        batch_number=batch_number or "",
        expiry_date=expiry,
        unit_cost=source.unit_cost() or None,
        reference=reference,
        branch_id=here,
        movement_type="repack",
        notes=f"{packs} pack(s) of {pack_size} out of {source.name}",
    )

    row = Repack(
        from_product_id=source.id, to_product_id=target.id,
        pack_size=pack_size, packs_made=packs, units_taken=units,
        batch_number=batch_number or "", expiry_date=expiry,
        directions=directions, reference=reference,
        made_by_id=user.id, made_at=datetime.utcnow(),
    )
    db.add(row)
    db.flush()
    audit.note(db, user,
               f"repacked {units} {_unit_word(source)}(s) of {source.name} "
               f"into {packs} pack(s) of {pack_size} as {target.name}")
    db.commit()
    db.refresh(row)
    db.refresh(target)
    db.refresh(source)

    left = _on_hand(db, source, user)
    return {
        "repack": _repack_out(row, source, target),
        "label": _label(db, row, target, user).model_dump(mode="json"),
        "made_line": is_new,
        "from_on_hand": left,
        "to_on_hand": _on_hand(db, target, user),
        "says": (f"{packs:,} pack{'' if packs == 1 else 's'} of {pack_size} "
                 f"made as {target.name}"
                 + (", a new line" if is_new else "")
                 + f". {left:,} {_unit_word(source)}(s) left on "
                   f"{source.name}."),
    }


def _repack_out(row: Repack, source: Product, target: Product) -> dict:
    return {
        "id": row.id,
        "from_product_id": row.from_product_id,
        "from_name": source.name,
        "to_product_id": row.to_product_id,
        "to_name": target.name,
        "pack_size": row.pack_size,
        "packs_made": row.packs_made,
        "units_taken": row.units_taken,
        "batch_number": row.batch_number or "",
        "expiry_date": (row.expiry_date.isoformat()
                        if row.expiry_date else None),
        "directions": row.directions or "",
        "reference": row.reference or "",
        "made_at": row.made_at.isoformat() if row.made_at else None,
    }


def _label(db: Session, row: Repack, target: Product,
           user: User) -> schemas.LabelOut:
    """The sticker for one pack, in the same shape as a dispensing label.

    "the lable should come out with all the relevant details like the other
    labels you see in the scripts/dispensing, apart from patient details
    because these free type lable medicine is usually OTC"

    SO IT IS THE SAME PAYLOAD AND THE SAME PRINTER, with the patient's name
    and the script number empty. Not a second kind of label with its own
    layout: the moment there are two, a warning added to one is missing from
    the other, and the one it is missing from is the over-the-counter pack
    handed to somebody with no script and no counselling.
    """
    from .prescriptions_router import _warnings

    identity = pharmacy_identity.of(db)
    # The shop this was done in, not the one flagged `is_default`.
    # Same fault that printed Central Avenue's address on a label
    # dispensed at Kwekwe; `standing_at` falls back to the default
    # itself, so a single-shop pharmacy is unchanged.
    branch = db.get(Branch, branches.standing_at(db, user))
    street = (branch.address or "").strip().rstrip(",") if branch else ""
    city = (branch.city or "").strip() if branch else ""
    if city and street and not street.lower().endswith(city.lower()):
        street = f"{street}, {city}"
    elif not street:
        street = city

    return schemas.LabelOut(
        # EMPTY, NOT ABSENT. The field is on every label and the printer
        # leaves the line out when it is empty - see `labelLines`.
        patient_name="",
        patient_id_number="",
        rx_number="",
        product_name=target.name,
        strength=target.strength or "",
        dosage_form=target.dosage_form or "",
        quantity=row.pack_size,
        dosage_instructions=row.directions or "As directed",
        warnings=_warnings(target),
        schedule=target.schedule or 0,
        schedule_code=schedule_policy.policy_for(target.schedule).code,
        batch_number=row.batch_number or "",
        batch_note="" if row.batch_number else "Batch not recorded",
        expiry_note="" if row.expiry_date else "Expiry not recorded",
        manufacturer=target.manufacturer or "",
        expiry_date=row.expiry_date,
        repeats_remaining=0,
        next_repeat_date=None,
        doctor_name="",
        # WHO MADE THE PACK, which the row records, falling back to
        # whoever is standing here now. The same rule as a dispensing label:
        # the stored person is the answer once there is one, and the
        # fallback is the person who last entered a code rather than the
        # morning's sign-in on a shared machine.
        dispensed_by=((row.made_by.full_name if row.made_by else "")
                      or user.full_name or user.username or ""),
        dispensed_at=row.made_at or datetime.utcnow(),
        pharmacy_name=identity["name"],
        pharmacy_reg_no=identity["reg_no"],
        pharmacy_address=identity["address"],
        pharmacy_phone=identity["phone"],
        item_number=1,
        item_count=1,
        doctor_practice_no="",
        unit_price=round(target.per_unit(), 2),
        line_total=round(target.per_unit() * row.pack_size, 2),
        branch_code=(branch.code or "") if branch else "",
        branch_name=((branch.name or "") if branch else "") or identity["name"],
        branch_address=street or identity["address"],
        branch_phone=((branch.phone or "") if branch else "")
                     or identity["phone"],
        branch_reg_no=((branch.registration_no or "") if branch else "")
                      or identity["reg_no"],
        dispensing_id=None,
    )


@router.get("/recent")
def recent(limit: int = 20, db: Session = Depends(get_db),
           _: User = Depends(get_current_user)):
    """What has been made lately, so a sticker can be printed again.

    The commonest reason to come back to a repack is that the roll jammed or
    somebody wants another sticker for the second shelf, and recounting a
    pack to get one would be absurd.
    """
    rows = (db.query(Repack).order_by(Repack.id.desc())
            .limit(max(1, min(int(limit or 20), 100))).all())
    out = []
    for row in rows:
        source = db.get(Product, row.from_product_id)
        target = db.get(Product, row.to_product_id)
        if source is None or target is None:
            continue
        out.append(_repack_out(row, source, target))
    return {"items": out}


@router.get("/{repack_id}/label")
def label_again(repack_id: int, db: Session = Depends(get_db),
                user: User = Depends(auth.acting_user)):
    """The same sticker as the day it was made."""
    row = db.get(Repack, repack_id)
    if row is None:
        raise HTTPException(404, "That repack is not on file.")
    target = db.get(Product, row.to_product_id)
    if target is None:
        raise HTTPException(404, "The pack line this was made on has gone.")
    return _label(db, row, target, user).model_dump(mode="json")
