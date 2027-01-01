"""Waybills, quick pricing, and export.

Three counter functions the incumbent has and RX5000 did not.
"""
import csv
import io
from datetime import date, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, desc, func
from sqlalchemy.orm import Session, joinedload

from .. import helpers, schedule_policy
from .. import audit
# At module level because `ReviseLine` names ClaimComponentIn in an
# annotation that pydantic resolves when the class is built, not when a
# request arrives - a function-local import is too late for that.
from .. import schemas
from ..auth import get_current_user
from .periods_router import require_step_up
from ..config import settings
from ..database import get_db
from ..models import (
    Claim, Driver, MedicalAid, Patient, PatientMessage, Pharmacy, Prescription,
    PriceOverride, Product, Sale, SaleItem, Shift, StockMovement, Supplier,
    User, Waybill,
)
from ..services import repeat_supply
from ..services import supply_facts
from ..importers import drug_code_book
from ..services import (code_proposals, pricing, branches, churn,
                        deliveries as delivery_svc,
                        price_history, repeat_habit,
                        repeat_performance,
                        scheme_codes as scheme_codes_svc)
from ..services import export_name

router = APIRouter(prefix="/api", tags=["dispensing-extras"],
                   dependencies=[Depends(get_current_user)])


# ---------------------------------------------------------------------------
# Quick pricing — "what will this cost me on my scheme?"
# ---------------------------------------------------------------------------

@router.post("/quick-price")
def quick_price(product_id: int = Body(...), quantity: int = Body(default=1),
                medical_aid_id: int | None = Body(default=None),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Price something without starting a script.

    A patient at the counter asks what a repeat will cost them. Answering that
    in seconds — without capturing a script that then has to be abandoned — is a
    counter-speed function staff use dozens of times a day, and the alternative
    is a pharmacist doing arithmetic on a till roll.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be positive.")

    aid = db.get(MedicalAid, medical_aid_id) if medical_aid_id else None
    priced = pricing.price_line(db, product, quantity, aid)
    policy = schedule_policy.policy_for(product.schedule)

    # The private price for a dispensed quantity, matching what price_line
    # returns for a scheme — the two sit next to each other on the coverage
    # panel and disagreeing by a factor of the pack size was visible.
    cash_total = round(product.per_unit() * quantity, 2)
    # On a scheme the price is the regulated one, not the shelf price — the
    # dispensing fee and any levy are part of what the patient is quoted.
    scheme_total = round(priced.gross, 2) if aid else cash_total
    from ..services import branches as _branches
    _branch = _branches.branch_of(db, user.id)
    _here = (_branches.on_hand_many(
        db, [product.id], _branch, sellable_only=True).get(product.id, 0)
        if _branch is not None else (product.quantity_on_hand or 0))
    return {
        "product_id": product.id,
        "product": f"{product.name} {product.strength}".strip(),
        "quantity": quantity,
        "classification": policy.code,
        "route": policy.route,
        "requires_prescription": policy.requires_prescription,
        "cash_price": cash_total,
        "scheme": aid.name if aid else "",
        "scheme_price": scheme_total,
        "dispensing_fee": round(priced.dispensing_fee, 2) if aid else 0.0,
        # What the scheme pays and what the patient pays are different answers
        # to different questions, and the patient is asking the second one.
        "scheme_pays": round(priced.claimable, 2) if aid else 0.0,
        "patient_pays": round(priced.patient_portion, 2) if aid else cash_total,
        "levy": round(priced.levy, 2) if aid else 0.0,
        # THE SHELF IN THE ROOM.
        #
        # The patient is standing at this counter asking whether they can have
        # it now. Answered from the group total, the assistant said yes and the
        # dispensing path then refused for stock at the other shop, in front of
        # the person who had just been told otherwise.
        "in_stock": _here,
        "can_supply": _here >= quantity,
        "note": ("" if not aid else
                 "An estimate from the scheme's terms on file. The funder's own "
                 "adjudication is the final answer."),
    }


# ---------------------------------------------------------------------------
# What the funder calls this medicine
# ---------------------------------------------------------------------------

@router.post("/scheme-codes")
def scheme_codes(medical_aid_id: int | None = Body(default=None),
                 product_ids: list[int] = Body(default=[]),
                 db: Session = Depends(get_db)):
    """The NAPPI code each of these medicines claims under, for this funder.

    A POST because it takes a basket. Asked once per basket rather than once per
    line: this is read while a script is being built, and a query a line is a
    round trip a line on the screen a pharmacy lives in.
    """
    return {"codes": list(scheme_codes_svc.for_products(
        db, medical_aid_id, product_ids).values())}


@router.get("/scheme-codes/suggest/{product_id}")
def what_the_book_says(product_id: int, db: Session = Depends(get_db)):
    """What the national code book offers for this medicine.

    THE DISPENSER STILL READS THE CODE OFF THE BOX. That is the authority and
    this does not replace it - what it replaces is typing six digits from
    memory when the box is not in front of you, which is most of the time on a
    repeat.

    Offered rather than applied. The book cannot tell a 10ml syringe from a box
    of needles - both labels say "syringe" or "needle" and nothing else - so a
    proposal is shown with what it rests on, and somebody who can see the
    medicine decides. See `services/code_proposals` for what was measured
    before that was settled.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    out = code_proposals.for_products(db, [product])[0]
    told = code_proposals.describe(db, out["codes"])
    return {
        **out,
        # What each offered code IS, in the funders' own words, and who
        # publishes it. A bare six digits tells a dispenser nothing about
        # whether it is the right six digits.
        "says": [told[c] for c in out["codes"] if c in told],
        "said": _how_sure(out),
    }


def _how_sure(out: dict) -> str:
    """What the proposal rests on, in the words to put on the screen."""
    if out["confidence"] == code_proposals.CONFIRMED:
        return ("The book names this medicine and lands on the code already "
                "against it, which is the same number once the leading zeros "
                "are put back. Two answers agreeing.")
    if out["confidence"] == code_proposals.NAME_AND_STRENGTH:
        return ("The book has one code for this medicine at this strength. "
                "Check it against the box before you take it.")
    if out["confidence"] == code_proposals.NAME_ONLY:
        return ("The book names this medicine but not this strength. Check the "
                "strength on the box before you take it.")
    if out["confidence"] == code_proposals.SEVERAL:
        return ("The book has several codes for this medicine - usually the "
                "pack sizes. Which one this is cannot be read off the name, "
                "so it has to come off the box.")
    return "This medicine is not in the national code book. The code is on the box."


# ---------------------------------------------------------------------------
# Coding the shelf in one pass
# ---------------------------------------------------------------------------
#
# WHY A LIST AND NOT THE EXISTING ONE-AT-A-TIME PROPOSAL. The proposal above
# answers "what is this one?" while a script is being built, which is the right
# shape for a dispenser with a box in their hand. It is the wrong shape for the
# backlog: at Care Xpress 1,605 medicines carry a code no funder can use or
# none at all, and visiting them one at a time through the dispensary is a
# fortnight of work nobody will do.
#
# WHY THE BUSIEST FIRST, AND THE CLAIMED ONES BEFORE THOSE. A code is only
# worth anything on a medicine that leaves the shelf, and it is worth most on
# one that has already been on a claim - those are the lines a funder has
# already refused or will. Ten products have ever been on a claim here and
# seven of them cannot be identified by a funder, so seven decisions fix every
# claim failure the pharmacy currently has. A list in catalogue order would
# bury them behind fourteen thousand items that never move.


def _decidable(db: Session, *, offset: int, limit: int,
               include_unknown: bool) -> tuple[list[dict], dict]:
    """The shelf lines still to decide, the ones that matter most first."""
    # Read whole and sorted here rather than in SQL. The shape test is
    # `scheme_codes.nappi_shaped`, which is a rule about digits and length and
    # not an expression both Postgres and SQLite agree on - and this project's
    # migrations guard exists precisely because the two disagree. Sixteen
    # thousand rows of three columns is a few hundred kilobytes.
    rows = (db.query(Product.id, Product.name, Product.nappi_code,
                     Product.category)
            .filter(Product.active.is_(True)).all())

    sold = dict(db.query(SaleItem.product_id, func.count(SaleItem.id))
                .group_by(SaleItem.product_id).all())
    claimed = dict(db.query(SaleItem.product_id, func.count(Claim.id.distinct()))
                   .join(Claim, Claim.sale_id == SaleItem.sale_id)
                   .group_by(SaleItem.product_id).all())

    waiting = []
    usable = 0
    for row in rows:
        had = (row.nappi_code or "").strip()
        if scheme_codes_svc.nappi_shaped(had):
            usable += 1
            continue
        waiting.append(row)

    by_both, by_name = code_proposals._book(db)
    # THE SAME RULES THE SWEEP USES, because this screen is where a person
    # settles what the sweep would not, and the two disagreeing is worse than
    # either being wrong on its own. Without these the screen offered a
    # suppository's code for a box of tablets, a tablet's code for a vial,
    # and five codes where the funder publishes one medicine five times -
    # all of which the sweep refuses or settles. The subset index is left
    # out on purpose: it is the one tier that needs a named funder, and this
    # screen proposes the medicine's OWN fallback code rather than any
    # scheme's.
    forms = code_proposals.forms_by_code(db)
    shapes, packs = code_proposals.shapes_by_code(db)
    ranked = []
    for row in waiting:
        label = drug_code_book.label_of(row.name or "",
                                        getattr(row, "strength", "") or "")
        guess = code_proposals.for_one(
            label, by_both, by_name, (row.nappi_code or "").strip(),
            None, forms,
            drug_code_book.form_from(getattr(row, "dosage_form", "") or "",
                                     row.name or ""),
            shapes, packs,
            code_proposals.our_pack(row.name or "",
                                    getattr(row, "units_per_pack", None)))
        if not guess["codes"] and not include_unknown:
            continue
        ranked.append((claimed.get(row.id, 0), sold.get(row.id, 0), row, guess))
    ranked.sort(key=lambda item: (-item[0], -item[1]))

    page = ranked[offset:offset + limit]
    told = code_proposals.describe(
        db, [c for _, _, _, g in page for c in g["codes"]])
    out = []
    for claims, sales, row, guess in page:
        had = (row.nappi_code or "").strip()
        out.append({
            "product_id": row.id,
            "name": row.name,
            # Said in words rather than left blank: a column of nothing reads
            # as a loading failure, and the two cases are not the same thing.
            "has": had,
            "has_said": (f"carries {had}, which no funder can identify" if had
                         else "carries no code at all"),
            "category": (row.category or "").strip(),
            "sales": sales,
            "claims": claims,
            "confidence": guess["confidence"],
            "codes": guess["codes"],
            "says": [told[c] for c in guess["codes"] if c in told],
            "said": _how_sure(guess),
            "matched_on": guess["on"],
        })
    return out, {
        "products": len(rows),
        "usable": usable,
        "waiting": len(waiting),
        "decidable": len(ranked),
        "offset": offset,
    }


@router.get("/code-review/queue")
def codes_to_decide(limit: int = Query(default=40, ge=1, le=200),
                    offset: int = Query(default=0, ge=0),
                    include_unknown: bool = Query(default=False),
                    db: Session = Depends(get_db)):
    """Everything on this pharmacy's shelf still waiting for a funder's code.

    `include_unknown` adds the medicines the book has nothing for. They cannot
    be decided from the screen alone - the code has to come off the box - so
    they are left out until asked for, to keep the pass through the list short
    enough to finish.
    """
    rows, progress = _decidable(db, offset=offset, limit=limit,
                                include_unknown=include_unknown)
    return {"rows": rows, "progress": progress}


@router.put("/code-review/{product_id}")
def take_this_code(product_id: int, code: str = Body(default="", embed=True),
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Put a code on the medicine itself, for every funder and every script.

    The product's own code and not a scheme override, because this is the
    national book's answer: one number the whole register uses. A funder that
    genuinely differs is `set_scheme_code` above, which sits on top of this.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    code = (code or "").strip()
    if not scheme_codes_svc.nappi_shaped(code):
        # REFUSED HERE RATHER THAN STORED AND REGRETTED. A four-digit catalogue
        # number in this field looks answered on every screen and comes back
        # from the funder weeks later as "Drug/Tariff code/ICD not found".
        raise HTTPException(
            status_code=400,
            detail=(f"{code} cannot be a drug code, so a funder would not "
                    f"identify the medicine from it. Theirs are six digits, "
                    f"leading zeros and all." if code else
                    "No code was given, so there is nothing to put on the "
                    "medicine."))
    was = (product.nappi_code or "").strip()
    product.nappi_code = code
    audit.note(db, user, f"coded {product.name} as {code}"
                         + (f", was {was}" if was else ""))
    db.commit()
    return {"product_id": product.id, "name": product.name, "code": code,
             "was": was}


@router.put("/scheme-codes/{medical_aid_id}/{product_id}")
def set_scheme_code(medical_aid_id: int, product_id: int,
                    code: str = Body(default="", embed=True),
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Teach the catalogue what this funder calls this medicine.

    Written against the product, not the script line, because the answer is the
    same on every script it will ever appear on. A dispenser who corrects one
    code at the counter has corrected it for the whole pharmacy — the way an
    unrecognised barcode is taught rather than patched onto one sale.
    """
    aid = db.get(MedicalAid, medical_aid_id)
    product = db.get(Product, product_id)
    if aid is None:
        raise HTTPException(status_code=404, detail="Scheme not found")
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    typed = (code or "").strip()
    # A NAPPI is digits. Letters here mean somebody has typed the medicine's
    # name or a stock code into the wrong box, and a claim carrying it is
    # rejected for a reason nobody will connect to this moment.
    if typed and not typed.isdigit():
        raise HTTPException(
            status_code=400,
            detail=f"A NAPPI code is digits only. '{typed}' is not one. Check "
                   "you have not read across from the stock code column.")
    scheme_codes_svc.remember(db, medical_aid_id=aid.id, product_id=product.id,
                              code=typed, user=user,
                              pharmacy_id=getattr(product, "pharmacy_id", None))
    known = scheme_codes_svc.for_products(db, aid.id, [product.id])[product.id]
    return {
        **known,
        "message": (f"{aid.name} will be billed {typed} for {product.name}."
                    if typed else
                    f"Cleared. {product.name} falls back to the pharmacy's own NAPPI."),
    }


# ---------------------------------------------------------------------------
# Setting a price by hand
# ---------------------------------------------------------------------------

@router.get("/script-lines/{item_id}/components")
def read_components(item_id: int, db: Session = Depends(get_db),
                    _: User = Depends(get_current_user)):
    """The ingredients this script line is billed to the funder as.

    Empty for almost every line, and that is the normal answer rather than a
    missing one: a line is billed as itself unless somebody has said otherwise.
    """
    from ..models import ClaimComponent

    rows = (db.query(ClaimComponent)
            .filter(ClaimComponent.prescription_item_id == item_id)
            .order_by(ClaimComponent.position, ClaimComponent.id).all())
    return {"item_id": item_id,
            "components": [{
                "id": r.id,
                "product_id": r.product_id,
                "name": r.product.name if r.product else "",
                "quantity": float(r.quantity or 0),
                "amount": round(float(r.amount or 0), 2),
            } for r in rows]}


@router.put("/script-lines/{item_id}/components")
def set_components(item_id: int, components: list[dict] = Body(default=[]),
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Say what this line is billed as, or stop billing it as anything else.

    REPLACES THE SET RATHER THAN PATCHING IT. The dispenser is answering one
    question - "what does this go to the funder as" - and a per-row API for it
    would let a half-applied edit leave a line billed as one ingredient of
    two, which asks the funder for the whole price of the box under the name
    of half of it. An empty list is how a line goes back to being billed as
    itself, so there is no second endpoint to delete one.

    THE MONEY IS NOT CHECKED HERE, AND THAT IS DELIBERATE. What is stored is a
    proportion; `claim_switch._split_evenly` scales it onto the line's own
    claimable amount when the claim is built, so no combination of figures
    typed here can change what the funder is asked for. Refusing a total here
    would be a rule that LOOKS like the safety and is not - the safety is that
    the sum cannot matter - and it would stop a dispenser typing the two
    prices they can actually see on the shelf.
    """
    from ..models import ClaimComponent, PrescriptionItem

    line = db.get(PrescriptionItem, item_id)
    if line is None:
        raise HTTPException(404, "No such script line.")

    wanted = []
    for position, row in enumerate(components, start=1):
        product_id = int(row.get("product_id") or 0)
        if not product_id:
            raise HTTPException(400, "Every ingredient needs a medicine.")
        if db.get(Product, product_id) is None:
            raise HTTPException(400, "No such medicine.")
        if product_id == line.product_id:
            # A line billed as itself plus something else would send the
            # parent's code - the code the funder does not have, which is the
            # reason the line is being split - and double the description.
            raise HTTPException(
                400, "A medicine cannot be one of its own ingredients.")
        wanted.append((product_id, float(row.get("quantity") or 0),
                       round(float(row.get("amount") or 0), 2), position))

    if len({p for p, _, _, _ in wanted}) != len(wanted):
        raise HTTPException(400, "The same medicine is listed twice.")

    (db.query(ClaimComponent)
       .filter(ClaimComponent.prescription_item_id == item_id)
       .delete(synchronize_session=False))
    for product_id, quantity, amount, position in wanted:
        db.add(ClaimComponent(
            prescription_item_id=item_id, product_id=product_id,
            quantity=quantity, amount=amount, position=position,
            created_by_id=user.id))
    db.commit()

    audit.note(db, user,
               (f"billed script line {item_id} as {len(wanted)} ingredient(s)"
                if wanted else
                f"billed script line {item_id} as itself again"),
               path=f"/api/script-lines/{item_id}/components")
    return read_components(item_id, db, user)


@router.post("/claim-override")
def set_a_claim(product_id: int = Body(...),
                now: float = Body(...),
                was: float | None = Body(default=None),
                quantity: int = Body(default=1),
                reason: str = Body(default=""),
                # The script being repriced, so the record can name it.
                prescription_id: int | None = Body(default=None),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                grant=Depends(require_step_up("script.claim_set"))):
    """Authorise what a scheme is asked to pay for one line, and keep the record.

    The cover rule works off the medicine's category and a percentage. A
    dispenser often knows better — this funder pays a fixed amount for this
    medicine, an authorisation came back for less, half of it is being claimed
    and half is cash — and where the rule is wrong the line was going to the
    funder wrong.

    It does not change what the line costs. The patient covers the difference,
    so the script totals the same and the shortfall moves, which is what a
    shortfall is. A field that quietly reduced the price would be a discount
    nobody approved wearing a claim's name.

    Same shape as the price beside it: written when the code is accepted, and
    what comes back is an id the line carries. The figure is never taken from
    the browser again — a screen free to name what a funder is billed has gone
    round the code rather than through it.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    amount = round(float(now or 0.0), 2)
    if amount < 0:
        raise HTTPException(status_code=400,
                            detail="A scheme cannot be asked for less than nothing.")
    # What the line is worth, so a claim cannot exceed it. Asking a funder for
    # more than the medicine cost is overclaiming, which is fraud however
    # accidental, and it is a decimal point away at every keystroke.
    worth = round(product.per_unit() * max(1, int(quantity or 1)), 2)
    if worth > 0 and amount > worth + 0.005:
        raise HTTPException(
            status_code=400,
            detail=f"This line is worth {worth:.2f}. A scheme cannot be asked "
                   f"for {amount:.2f} of it.")

    row = PriceOverride(
        kind="claim",
        product_id=product.id,
        was=round(float(was), 2) if was is not None else 0.0,
        now=amount,
        quantity=max(1, int(quantity or 1)),
        reason=(reason or "").strip()[:160],
        requested_by_id=user.id,
        approved_by_id=getattr(grant, "approved_by_id", None),
        grant_id=getattr(grant, "id", None),
        prescription_id=prescription_id or None,
        # The shop it was done in, taken from the person rather than left to
        # the session's stamp: a relief pharmacist covering two branches has a
        # scope of two and the stamp declines to guess, which would leave the
        # override belonging to no shop on exactly the sites that need it most.
        branch_id=branches.standing_branch(db, user),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "now": row.now, "was": row.was,
            "approved_by": row.approved_by.full_name if row.approved_by else "",
            "message": f"{product.name}: the scheme will be asked for "
                       f"{amount:.2f} on this line."}


@router.post("/price-override")
def set_a_price(product_id: int = Body(...),
                now: float = Body(...),
                was: float | None = Body(default=None),
                quantity: int = Body(default=1),
                reason: str = Body(default=""),
                keep: bool = Body(default=False),
                # The script being repriced, so the record can name it.
                prescription_id: int | None = Body(default=None),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                grant=Depends(require_step_up("script.price_set"))):
    """Authorise a price set by hand, and keep the record of it.

    Called the moment the code is accepted — not when the script is finished —
    so an override somebody authorised and then walked away from still leaves a
    row. That is the one an auditor wants and the one a "record it with the
    sale" design loses.

    What comes back is an id the script carries. The price itself is never
    taken from the browser again: the line quotes this row, and the row was
    written behind somebody's code. A screen free to name its own price has gone
    round the code rather than through it.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    price = round(float(now or 0.0), 4)
    if price < 0:
        raise HTTPException(status_code=400, detail="A price cannot be negative.")
    shelf = round(product.per_unit(), 4)
    # A hundred times the shelf price is a typo — a decimal point in the wrong
    # place — not a decision, and it is the shape of mistake that reaches a
    # patient as a bill for two thousand dollars.
    if shelf > 0 and price > shelf * 100:
        raise HTTPException(
            status_code=400,
            detail=f"{price:.2f} each is a hundred times the shelf price of "
                   f"{shelf:.2f}. Check the decimal point.")

    row = PriceOverride(
        product_id=product.id,
        was=round(float(was), 4) if was is not None else shelf,
        now=price,
        quantity=max(1, int(quantity or 1)),
        reason=(reason or "").strip()[:160],
        requested_by_id=user.id,
        approved_by_id=getattr(grant, "approved_by_id", None),
        grant_id=getattr(grant, "id", None),
        prescription_id=prescription_id or None,
        # The shop it was done in, taken from the person rather than left to
        # the session's stamp: a relief pharmacist covering two branches has a
        # scope of two and the stamp declines to guess, which would leave the
        # override belonging to no shop on exactly the sites that need it most.
        branch_id=branches.standing_branch(db, user),
    )
    db.add(row)

    # "This one script" or "from now on" are two different decisions and the
    # dispenser is the only one who knows which they are making. A margin loaded
    # wrong on import is wrong on every script until somebody fixes the shelf;
    # a price rounded off for the person at the counter is nobody else's
    # business. Guessing either way is how a catalogue drifts.
    kept = False
    if keep:
        pack = max(1, product.units_per_pack or 1)
        price_history.record(
            db, product, field="selling",
            was=product.unit_price, now=round(price * pack, 4),
            user=user, source="counter", reason=reason or "")
        product.unit_price = round(price * pack, 4)
        db.add(StockMovement(
            product_id=product.id, movement_type="reprice", quantity_delta=0,
            balance_after=product.quantity_on_hand or 0, user_id=user.id,
            reference="price change",
            notes=f"Shelf price set to {product.unit_price:.2f} a pack "
                  f"(was {round(shelf * pack, 2):.2f})"
                  + (f": {reason}" if reason else "")))
        kept = True
    db.commit()
    db.refresh(row)

    cost = round(product.unit_cost(), 4)
    return {
        "id": row.id,
        "product_id": product.id,
        "product": f"{product.name} {product.strength}".strip(),
        "was": row.was,
        "now": row.now,
        "difference": row.difference,
        "kept": kept,
        "shelf_price": round(product.unit_price or 0, 2),
        "approved_by": (row.approved_by.full_name or row.approved_by.username)
                       if row.approved_by else "",
        # Said here rather than left for a report: below cost is a decision the
        # pharmacy is entitled to make and entitled to be told about.
        "below_cost": bool(cost and price < cost),
        "margin_percent": (round(100 * (price - cost) / price, 1) if price else 0.0),
        "note": (f"Below the {cost:.2f} this costs to buy."
                 if cost and price < cost else ""),
    }


class PricedLine(BaseModel):
    """One line being priced by hand, inside a basket of them."""
    product_id: int
    now: float
    was: float | None = None
    quantity: int = 1


@router.post("/price-overrides")
def set_several_prices(lines: list[PricedLine] = Body(...),
                       reason: str = Body(default=""),
                       prescription_id: int | None = Body(default=None),
                       db: Session = Depends(get_db),
                       user: User = Depends(get_current_user),
                       grant=Depends(require_step_up("script.price_set"))):
    """One basket of hand-set prices, authorised once.

    WHY THIS EXISTS, AND WHY THE SINGULAR ROUTE WAS NOT ENOUGH.

    A step-up grant is single-use on purpose — `stepup.redeem` refuses a token
    that has been spent, and that rule is right: a grant minted to approve one
    act must not approve a second one nobody saw. But the console asks for a
    whole BASKET of prices at once. Pasting a copied script put six overrides
    up for authorisation, the browser sent six requests carrying the same
    token, and whichever one reached the database first spent the grant. The
    other five came back 403 "that authorisation has already been used", were
    swallowed as nulls, and the script quietly stood at the shelf price on
    five of six lines. Reported from the counter:

        "when i copy lines them paste them, they now donte have the overidden
        prices i gave them"

    One decision, one code, one grant, one request. Every line still gets its
    own `PriceOverride` row naming the same approver and the same grant, so the
    till, the claim and the audit trail read them exactly as they read a price
    typed on a single row — nothing downstream knows the difference.

    A line this refuses does not stop the others: the figures come back per
    product with a sentence against any that could not be set, because five
    good prices and one bad one is five prices the dispenser should keep.
    """
    if not lines:
        raise HTTPException(status_code=400,
                            detail="No lines were sent to be priced.")
    # `keep` is deliberately absent. Writing a price to the shelf is a second
    # decision about the catalogue and it belongs to the row it was typed on,
    # one product at a time, where the dispenser can see what it was before.
    out: list[dict] = []
    refused: list[dict] = []
    for line in lines:
        product = db.get(Product, line.product_id)
        if not product:
            refused.append({"product_id": line.product_id,
                            "why": "That medicine is not in the catalogue."})
            continue
        price = round(float(line.now or 0.0), 4)
        shelf = round(product.per_unit(), 4)
        if price < 0:
            refused.append({"product_id": product.id,
                            "why": "A price cannot be negative."})
            continue
        # The same decimal-point guard the single route applies, per line, so
        # a basket cannot smuggle through what one row would be refused.
        if shelf > 0 and price > shelf * 100:
            refused.append({
                "product_id": product.id,
                "why": f"{price:.2f} each is a hundred times the shelf price "
                       f"of {shelf:.2f}. Check the decimal point.",
            })
            continue
        row = PriceOverride(
            product_id=product.id,
            was=round(float(line.was), 4) if line.was is not None else shelf,
            now=price,
            quantity=max(1, int(line.quantity or 1)),
            reason=(reason or "").strip()[:160],
            requested_by_id=user.id,
            approved_by_id=getattr(grant, "approved_by_id", None),
            grant_id=getattr(grant, "id", None),
            prescription_id=prescription_id or None,
            branch_id=branches.standing_branch(db, user),
        )
        db.add(row)
        db.flush()
        out.append({"product_id": product.id, "id": row.id,
                    "now": row.now, "was": row.was,
                    "product": f"{product.name} {product.strength}".strip()})
    db.commit()
    return {
        "lines": out,
        "refused": refused,
        "approved_by": (getattr(grant, "approved_by", None)
                        and (grant.approved_by.full_name
                             or grant.approved_by.username)) or "",
    }


# ---------------------------------------------------------------------------
# Waybills
# ---------------------------------------------------------------------------

def _row(w: Waybill) -> dict:
    return delivery_svc.waybill_row(w)


@router.post("/waybills")
def create_waybill(sale_id: int | None = Body(default=None),
                   patient_id: int | None = Body(default=None),
                   recipient: str = Body(default=""), address: str = Body(default=""),
                   phone: str = Body(default=""), instructions: str = Body(default=""),
                   delivery_fee: float = Body(default=0.0),
                   cod_amount: float | None = Body(default=None),
                   driver_profile_id: int | None = Body(default=None),
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Raise a delivery note for a dispensed sale."""
    sale = db.get(Sale, sale_id) if sale_id else None
    if sale_id and not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    patient = db.get(Patient, patient_id) if patient_id else (sale.patient if sale else None)

    if not (recipient or patient):
        raise HTTPException(status_code=400,
                            detail="A delivery needs a recipient or a patient.")
    if not (address or (patient and patient.address)):
        raise HTTPException(status_code=400,
                            detail="A delivery needs an address to go to.")

    # A controlled item leaving the premises has to be identified at the door,
    # because it never reaches the counter where that would normally happen.
    controlled = False
    if sale:
        for item in sale.items:
            if item.product and schedule_policy.policy_for(item.product.schedule).register_entry:
                controlled = True
                break

    waybill = Waybill(
        waybill_number=helpers.next_number(db, Waybill, "WB", "waybill_number"),
        sale_id=sale.id if sale else None,
        patient_id=patient.id if patient else None,
        recipient=recipient or (f"{patient.first_name} {patient.last_name}".strip()
                                if patient else ""),
        address=address or (patient.address if patient else ""),
        phone=phone or (patient.phone if patient else ""),
        instructions=instructions,
        requires_id_check=controlled,
        created_by_id=user.id,
        delivery_fee=round(float(delivery_fee or 0), 2),
        driver_profile_id=driver_profile_id,
        # What the driver is to collect at the door. Given outright where the
        # caller knows; otherwise taken from the sale, because a delivery
        # against an unpaid sale IS a cash-on-delivery whether or not anybody
        # typed the figure -- and a driver sent out without knowing what to ask
        # for comes back with nothing.
        cod_amount=round(float(
            cod_amount if cod_amount is not None
            else (sale.total or 0.0) + float(delivery_fee or 0)
            if sale is not None and sale.status in ("pending", "part_paid")
            else 0.0), 2),
    )
    db.add(waybill)
    db.commit()
    db.refresh(waybill)
    # Everything on this sale was driven, not handed over a counter. Written
    # down here because this is the moment it becomes true, and a report
    # asking "what does delivery cost us" has to be able to group by it.
    supply_facts.settle_sale(db, waybill.sale_id)
    return _row(waybill)


@router.get("/waybills")
def list_waybills(status: str = "", driver_id: int | None = None,
                  limit: int = 200, db: Session = Depends(get_db)):
    query = db.query(Waybill).options(
        joinedload(Waybill.patient), joinedload(Waybill.driver_profile),
        joinedload(Waybill.driver), joinedload(Waybill.created_by))
    if status:
        query = query.filter(Waybill.status == status)
    if driver_id:
        query = query.filter(Waybill.driver_profile_id == driver_id)
    return [_row(w) for w in query.order_by(desc(Waybill.created_at)).limit(limit).all()]


@router.get("/deliveries/on-the-road")
def deliveries_on_the_road(db: Session = Depends(get_db)):
    """Who is out, for how long, and holding how much.

    Deliberately above the parameterised waybill route: a path that starts with
    a word gets shadowed by one that takes an id, and the endpoint answers 422
    "not a valid integer" for the rest of its life.
    """
    return delivery_svc.on_the_road(db)


@router.get("/deliveries/label")
def delivery_label(sale_id: int = 0, prescription_id: int = 0,
                   db: Session = Depends(get_db),
                   _: User = Depends(get_current_user)):
    """What goes on the sticker for a bag that has already been driven out.

    WHY A LABEL IS REPRINTED AT ALL. The first one is printed when the bag is
    made up, and it is the one thing in a delivery that routinely does not
    survive: it comes off in the rain, it is stuck to the bag somebody already
    sent back, or the roll was out of paper and nobody noticed until the
    driver was at the door. A dispenser looking at the script in the history
    is holding the only record of where it was going.

    THE WAYBILL'S ADDRESS, NOT THE PATIENT'S. A delivery goes where the
    patient ASKED it to go that day - a workplace, a relative's house, a gate
    on the main road - and the address on the patient record is where they
    live. Reprinting a label from the patient record would send the second bag
    somewhere the first one never went, which is worse than no label.
    The patient's details are the fallback, and only for a waybill that never
    recorded its own.

    Answers `found: false` rather than 404 for a script that was not driven
    out. A 404 is a thing that went wrong; a script collected at the counter
    is not one, and the screen asks this question about rows it already knows
    are deliveries.
    """
    query = db.query(Waybill).options(joinedload(Waybill.patient))
    if sale_id:
        query = query.filter(Waybill.sale_id == sale_id)
    elif prescription_id:
        query = query.filter(Waybill.prescription_id == prescription_id)
    else:
        raise HTTPException(400, "Name the sale or the script.")
    # The LATEST, where a bag went out twice: a redelivery after a failed
    # attempt is a second waybill, and the label wanted is the live one.
    waybill = query.order_by(desc(Waybill.created_at)).first()
    if waybill is None:
        return {"found": False}

    patient = waybill.patient
    name = (waybill.recipient or "").strip()
    if not patient and waybill.patient_id:
        patient = db.get(Patient, waybill.patient_id)
    if not name and patient:
        name = f"{patient.first_name or ''} {patient.last_name or ''}".strip()

    rx_number = ""
    if waybill.prescription_id:
        rx = db.get(Prescription, waybill.prescription_id)
        rx_number = (rx.rx_number or "") if rx else ""
    if not rx_number and waybill.sale_id:
        sale = db.get(Sale, waybill.sale_id)
        rx_number = (sale.sale_number or "") if sale else ""

    items = 0
    if waybill.sale_id:
        items = (db.query(func.count(SaleItem.id))
                 .filter(SaleItem.sale_id == waybill.sale_id).scalar()) or 0

    made_up_by = ""
    if waybill.created_by_id:
        who = db.get(User, waybill.created_by_id)
        made_up_by = (who.full_name or who.username) if who else ""

    return {
        "found": True,
        "waybill_id": waybill.id,
        "waybill_number": waybill.waybill_number or "",
        "status": waybill.status or "",
        "patient_name": name,
        # Both fall back to the patient only where the waybill recorded none -
        # see the note above about the second bag going somewhere else.
        "address": (waybill.address or "").strip()
                   or ((patient.address or "") if patient else ""),
        "phone": (waybill.phone or "").strip()
                 or ((patient.phone or "") if patient else ""),
        "rx_number": rx_number,
        "items": int(items),
        "dispensed_by": made_up_by,
        "when": waybill.created_at.isoformat() if waybill.created_at else "",
    }


# ---------------------------------------------------------------------------
# Drivers
# ---------------------------------------------------------------------------

@router.get("/drivers")
def list_drivers(include_retired: bool = False, db: Session = Depends(get_db)):
    return delivery_svc.drivers(db, include_retired=include_retired)


@router.post("/drivers")
def create_driver(body: dict = Body(...), db: Session = Depends(get_db)):
    driver = Driver()
    try:
        delivery_svc.save_driver(db, driver, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.add(driver)
    db.commit()
    db.refresh(driver)
    return delivery_svc.driver_row(db, driver)


@router.get("/drivers/{driver_id}")
def get_driver(driver_id: int, db: Session = Depends(get_db)):
    driver = db.get(Driver, driver_id)
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    return delivery_svc.driver_row(db, driver, deep=True)


@router.put("/drivers/{driver_id}")
def update_driver(driver_id: int, body: dict = Body(...),
                  db: Session = Depends(get_db)):
    driver = db.get(Driver, driver_id)
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    try:
        delivery_svc.save_driver(db, driver, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return delivery_svc.driver_row(db, driver, deep=True)


@router.delete("/drivers/{driver_id}")
def retire_driver(driver_id: int, db: Session = Depends(get_db)):
    """Retired, never deleted.

    A driver's name is on every waybill they ever carried, and those are the
    record of who had a controlled substance and when. Deleting the row does
    not remove the deliveries -- it removes the ability to say who made them.
    """
    driver = db.get(Driver, driver_id)
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    holding = delivery_svc.driver_row(db, driver)
    if holding["cash_holding"] or holding["out"]:
        raise HTTPException(
            status_code=400,
            detail=f"{driver.full_name} is out with {holding['out']} "
                   f"delivery(ies) and holding {holding['cash_holding']:.2f}. "
                   f"Settle the round before retiring the driver.")
    driver.active = False
    db.commit()
    return {"ok": True, "message": f"{driver.full_name} retired."}


@router.get("/waybills/{waybill_id}")
def get_waybill(waybill_id: int, db: Session = Depends(get_db)):
    w = db.get(Waybill, waybill_id)
    if not w:
        raise HTTPException(status_code=404, detail="Waybill not found")
    return _row(w)


@router.post("/waybills/{waybill_id}/dispatch")
def dispatch(waybill_id: int, driver_id: int | None = Body(default=None),
             driver_profile_id: int | None = Body(default=None),
             db: Session = Depends(get_db)):
    w = db.get(Waybill, waybill_id)
    if not w:
        raise HTTPException(status_code=404, detail="Waybill not found")
    if w.status != "pending":
        raise HTTPException(status_code=400, detail=f"Waybill is {w.status}, not pending.")

    driver = db.get(Driver, driver_profile_id) if driver_profile_id else None
    if driver_profile_id and not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    if driver:
        # An expired licence is a driver who should not be on the road, and
        # nobody finds that out from a filing cabinet at half past four.
        if driver.licence_expiry and driver.licence_expiry < date.today():
            raise HTTPException(
                status_code=400,
                detail=f"{driver.full_name}: licence expired on "
                       f"{driver.licence_expiry:%d %b %Y}. Renew it or send "
                       f"somebody else.")
        if not driver.active:
            raise HTTPException(
                status_code=400,
                detail=f"{driver.full_name} is retired and cannot be sent out.")
        row = delivery_svc.driver_row(db, driver)
        going_out = round(row["cash_holding"] + (w.cod_amount or 0.0), 2)
        if driver.cod_limit and going_out > driver.cod_limit:
            raise HTTPException(
                status_code=400,
                detail=f"{driver.full_name} would be carrying {going_out:.2f} "
                       f"against a limit of {driver.cod_limit:.2f}. Have them "
                       f"hand in what they are holding first.")
        w.driver_profile_id = driver.id
        if driver.user_id:
            w.driver_id = driver.user_id
    if driver_id:
        w.driver_id = driver_id
    w.status = "out"
    w.dispatched_at = datetime.utcnow()
    db.commit()

    # Tell the patient, if they have the app. What they are told never names
    # the medicine: see services/push.py on what may appear on a locked
    # screen. Never raises, so a handset that is off cannot stop a van.
    if w.patient_id and w.pharmacy_id:
        from ..services import patient_app

        patient_app.tell_the_patient(
            db, patient_id=w.patient_id, pharmacy_id=w.pharmacy_id,
            notice="on_the_way", data={"waybill": w.waybill_number})
    return _row(w)


@router.post("/waybills/{waybill_id}/deliver")
def deliver(waybill_id: int, received_by: str = Body(...),
            id_number_seen: str = Body(default=""),
            collected: float | None = Body(default=None),
            cod_instrument: str = Body(default="cod"),
            cod_reference: str = Body(default=""),
            db: Session = Depends(get_db)):
    """Close a delivery. Somebody has to have signed for it."""
    w = db.get(Waybill, waybill_id)
    if not w:
        raise HTTPException(status_code=404, detail="Waybill not found")
    if w.status not in ("pending", "out"):
        raise HTTPException(status_code=400, detail=f"Waybill is already {w.status}.")
    if not received_by.strip():
        raise HTTPException(
            status_code=400,
            detail="Record who took delivery. A parcel signed for by nobody is "
                   "not a delivery, it is a missing parcel with a tick against it.")
    if w.requires_id_check and not id_number_seen.strip():
        raise HTTPException(
            status_code=400,
            detail="This delivery contains a controlled substance. The recipient's "
                   "identity must be verified at the door and recorded.")
    # What came back with the driver. Recorded against the delivery, not into
    # a till: the money is on a motorbike until somebody hands it in, and a
    # cashier counted against it is short by the size of the round.
    if w.cod_amount or collected is not None:
        try:
            delivery_svc.collect(
                db, w, amount=(w.cod_amount if collected is None else collected),
                instrument=cod_instrument, reference=cod_reference)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    w.status = "delivered"
    w.received_by = received_by.strip()
    w.id_number_seen = id_number_seen.strip()
    w.delivered_at = datetime.utcnow()
    db.commit()
    # And off the will-call shelf, where it had been sitting in the system
    # while the patient had it at home. See deliveries.off_the_shelf.
    delivery_svc.off_the_shelf(db, w)
    return _row(w)


@router.get("/deliveries/out-sales")
def sales_out_with_a_driver(db: Session = Depends(get_db)):
    """Which unpaid sales are on a driver's account right now.

    The till lists everything awaiting payment, and until now a sale a driver
    was at that moment collecting for looked exactly like one where the patient
    was standing at the counter. A cashier taking payment for it collects money
    somebody else is also collecting — the patient pays twice, or the driver
    comes back with cash for a sale the books already show as settled.

    One request for the whole list rather than a lookup per row: the pending
    tab renders fifty rows, and fifty extra queries against a hosted database
    is how a till stops being usable.
    """
    rows = (db.query(Waybill)
            .options(joinedload(Waybill.driver_profile))
            .filter(Waybill.sale_id.isnot(None),
                    Waybill.status.in_(("pending", "out")))
            .all())
    return {
        str(w.sale_id): {
            "waybill_id": w.id,
            "waybill_number": w.waybill_number,
            "status": w.status,
            "driver_id": w.driver_profile_id,
            "driver": (w.driver_profile.full_name if w.driver_profile
                       else "not assigned"),
            "cod_amount": round(w.cod_amount or 0.0, 2),
            "dispatched_at": w.dispatched_at,
        }
        for w in rows
    }


@router.get("/drivers/{driver_id}/account")
def driver_account_view(driver_id: int, db: Session = Depends(get_db)):
    """What this driver is carrying, what is still out, and what they handed in.

    Two figures kept apart on purpose: cash collected and not handed in is a
    debt the driver owes the shop, and money still on the road is owed by
    nobody yet because the medicine has not changed hands. Added together they
    make a number that is neither, and that is the number somebody would put
    in a cash-up.
    """
    from ..services import driver_account

    try:
        return driver_account.account(db, driver_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# Not /drivers/accounts: that path is registered after /drivers/{driver_id},
# which would match "accounts" as an id and answer 422 to a perfectly good
# request. A name that cannot collide beats a comment about ordering.
@router.get("/driver-accounts")
def driver_accounts(db: Session = Depends(get_db)):
    """Every driver holding money for the shop, worst first."""
    from ..services import driver_account

    return driver_account.ledger(db)


@router.post("/deliveries/hand-in")
def hand_in(driver_profile_id: int = Body(...),
            shift_id: int | None = Body(default=None),
            counted: float | None = Body(default=None),
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """A driver hands the round in and the money becomes the till's.

    Counted, not assumed. The whole reason to count at a hand-over is that the
    two figures sometimes differ; a system that quietly writes the expected
    figure over the counted one has thrown away the only fact worth keeping.
    """
    driver = db.get(Driver, driver_profile_id)
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")

    shift = db.get(Shift, shift_id) if shift_id else (
        db.query(Shift).filter(Shift.user_id == user.id,
                               Shift.status == "open")
        .order_by(desc(Shift.opened_at)).first())
    if not shift:
        raise HTTPException(
            status_code=400,
            detail="Money handed in has to land in an open till. Open a shift "
                   "first, or say which one is receiving it.")
    if shift.status != "open":
        raise HTTPException(
            status_code=400,
            detail=f"Till {shift.till_no or shift.id} is already cashed up. "
                   f"Handing money into a closed run puts it in a "
                   f"reconciliation somebody has already signed.")

    outstanding = (
        db.query(Waybill)
        .filter(Waybill.driver_profile_id == driver.id,
                Waybill.cod_settled_at.is_(None),
                Waybill.cod_collected > 0).all())
    if not outstanding:
        raise HTTPException(
            status_code=400,
            detail=f"{driver.full_name} is not holding anything to hand in.")

    result = delivery_svc.settle(db, outstanding, shift, counted=counted)
    db.commit()
    result["driver"] = driver.full_name
    short = result["variance"]
    result["message"] = (
        f"{driver.full_name} handed in {result['handed_in']:.2f} from "
        f"{result['deliveries']} delivery(ies) into till "
        f"{shift.till_no or shift.id}."
        + (f" Short by {abs(short):.2f} - recorded." if short < -0.005 else
           f" Over by {short:.2f} - recorded." if short > 0.005 else ""))
    return result


@router.post("/waybills/{waybill_id}/fail")
def fail(waybill_id: int, reason: str = Body(..., embed=True),
         db: Session = Depends(get_db)):
    """A delivery that did not happen. The medicine is still the pharmacy's."""
    w = db.get(Waybill, waybill_id)
    if not w:
        raise HTTPException(status_code=404, detail="Waybill not found")
    if not reason.strip():
        raise HTTPException(status_code=400, detail="A failed delivery needs a reason.")
    w.status = "failed"
    w.failure_reason = reason.strip()
    db.commit()
    return _row(w)


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------


def _whose_pharmacy(db) -> str:
    """The pharmacy's own name, for a provenance header.

    A header must never break an export - the branch lookup beside it
    already follows that rule - so this swallows everything and falls back
    to the environment, which is what the line used unconditionally
    before. That fallback is the single-tenant desktop install, the one
    case those variables were ever right for.

    NOT `_who`: that name is taken further down this file by an unrelated
    scope resolver, and being defined later it would have been the one
    bound here - so every export would have called it with a Session.
    """
    from ..services import pharmacy_identity

    if db is None:
        return settings.PHARMACY_NAME
    try:
        return pharmacy_identity.name_of(db)
    except Exception:
        return settings.PHARMACY_NAME


def _csv(rows: list[dict], filename: str, db: Session | None = None,
         *, dataset: str = "") -> Response:
    """Write a dataset out, with a header saying what it is and where it is from.

    An exported spreadsheet outlives the screen it came from. It gets emailed,
    printed, and argued about a month later, by which time "which branch is this
    and when was it run" is the first question and nobody can answer it. Three
    lines at the top cost nothing and settle it.
    """
    buffer = io.StringIO()
    branch_name = ""
    if db is not None:
        try:
            branch_name = branches.default_branch(db).name
        except Exception:      # a provenance header must never break an export
            branch_name = ""
    buffer.write(f"# {_whose_pharmacy(db)}\r\n")
    if branch_name:
        buffer.write(f"# Branch: {branch_name}\r\n")
    buffer.write(f"# Exported: {datetime.now().strftime('%Y-%m-%d %H:%M')}\r\n")
    # SAID IN WORDS, NOT AS A SLUG. This wrote "# Dataset: rx5000-money-owed-
    # 2026-11-13", which tells a reader opening the file in a month nothing
    # they could not see in the name of it. The title and the sentence are the
    # same two the document and the catalogue carry.
    from ..services import dataset_doc
    title, purpose = dataset_doc.CATALOGUE.get(dataset, ("", ""))
    buffer.write(f"# {title or filename.rsplit(chr(46), 1)[0]}\r\n")
    if purpose:
        buffer.write(f"# {purpose}\r\n")
    if not rows:
        buffer.write("# No rows\r\n")
        return Response(content=buffer.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()), extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# The dataset PDF used to be built here, by a second renderer that put the
# file name across the top as a heading, gave every column the same width
# whatever was in it, and drew no figures and no chart. It is
# `services/dataset_doc` now, which goes through the same
# `services/report_doc` as the report catalogue, so every grid in the
# product exports the one document rather than the better of two.


def _xlsx(rows: list[dict], filename: str, db: Session | None = None,
          *, dataset: str = "") -> Response:
    """The same dataset as a real spreadsheet rather than a CSV renamed.

    A pharmacy's taskbar has Excel permanently open, and a CSV arrives as text
    that has to be cleaned up before it can be used: money left-aligned as a
    string, dates read as American, a header that scrolls away on row four
    hundred. Reports have exported proper xlsx for a while; this gives every
    other grid the same, because "export" meaning two different qualities of
    file depending which screen you were on is its own small betrayal.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    from ..services import dataset_doc
    title, purpose = dataset_doc.CATALOGUE.get(dataset, ("", ""))
    branch_name = ""
    if db is not None:
        try:
            branch_name = branches.default_branch(db).name
        except Exception:      # a provenance sheet must never break an export
            branch_name = ""

    book = Workbook()
    sheet = book.active
    # THE TAB AT THE BOTTOM SAID "EXPORT" ON ALL TWENTY-EIGHT OF THEM. A
    # workbook of three of these pasted together was three tabs called Export.
    # Excel allows a sheet 31 characters and no more.
    sheet.title = (title or "Export")[:31]
    columns = list(rows[0].keys()) if rows else []
    headers = {c.key: c.header for c in dataset_doc.columns_for(rows)}

    for i, name in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=i,
                          value=headers.get(name,
                                            name.replace("_", " ").title()))
        cell.font = Font(bold=True)
        cell.alignment = Alignment(vertical="center")
    for r, row in enumerate(rows, start=2):
        for c, name in enumerate(columns, start=1):
            sheet.cell(row=r, column=c, value=_plain(row.get(name)))

    # The header stays put on row four hundred, and a column is as wide as what
    # is in it rather than eight characters of ####.
    sheet.freeze_panes = "A2"
    for i, name in enumerate(columns, start=1):
        widest = max([len(str(name))] +
                     [len(str(_plain(row.get(name)))) for row in rows[:400]] or [0])
        sheet.column_dimensions[get_column_letter(i)].width = min(48, widest + 3)

    # WHAT THIS IS, ON ITS OWN SHEET.
    #
    # A block of explanation above the grid would be read by a person and
    # fought by Excel: it breaks sort, filter and every formula written
    # against row 1. So the statement goes on a second sheet, where it is
    # there for whoever opens the file in a month and in the way of nobody.
    if title or purpose:
        about = book.create_sheet("What this is")
        lines = [(title, True), (purpose, False), ("", False),
                 (f"{_whose_pharmacy(db)}", False)]
        if branch_name:
            lines.append((f"Branch: {branch_name}", False))
        lines += [(f"Taken: {datetime.now():%d %b %Y at %H:%M}", False),
                  (f"Rows: {len(rows):,}", False)]
        for r, (text, bold) in enumerate(lines, start=1):
            cell = about.cell(row=r, column=1, value=text)
            if bold:
                cell.font = Font(bold=True, size=13)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        about.column_dimensions["A"].width = 96

    buffer = io.BytesIO()
    book.save(buffer)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _plain(value):
    """What openpyxl can write. A date stays a date so Excel sorts it."""
    from decimal import Decimal
    if isinstance(value, Decimal):
        return float(value)
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool, date, datetime)):
        return value
    return str(value)


#: What a sale was paid with, in the words the register's own How column
#: uses. Read off the tenders where there are any and off the stored word
#: where there are not - the same two places `HOW_PAID` reads, because a file
#: that says "Cash" about a sale the screen called a card is worse than a file
#: with no column at all.
_PAID_WORDS = {"cash": "Cash", "card": "Card", "swipe": "Card",
               "mobile_money": "Mobile money", "ecocash": "Mobile money",
               "omari": "Mobile money", "innbucks": "Mobile money",
               "medical_aid": "Medical aid", "loyalty": "Points",
               "account": "On account", "split": "Split"}


def _how_paid_words(sale) -> str:
    real = [t for t in (sale.tenders or []) if not t.is_change]
    if real:
        seen: list[str] = []
        for t in real:
            word = _PAID_WORDS.get((t.method or "").lower(), t.method or "")
            if word and word not in seen:
                seen.append(word)
        return " and ".join(seen)
    stored = (sale.payment_method or "").lower()
    return _PAID_WORDS.get(stored, stored.replace("_", " ").capitalize())


def _month_name(period: str) -> str:
    """A period code as a person reads it: "December 2026"."""
    bits = (period or "").split("-")
    if len(bits) < 2 or not bits[1].isdigit():
        return period or ""
    names = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
    at = int(bits[1]) - 1
    return "%s %s" % (names[at], bits[0]) if 0 <= at < 12 else period


@router.get("/export/{dataset}")
def export(
    dataset: str,
    # WHICH FILE, ASKED RATHER THAN ASSUMED.
    #
    # The button used to say "Spreadsheet" and hand over a CSV, which is two
    # untruths at once: it is not a spreadsheet, and nobody was asked. Excel
    # is the default because that is what is open on the counter machine.
    format: str = Query("xlsx", pattern="^(xlsx|csv|pdf)$"),
    # WHAT THE SCREEN WAS SHOWING WHEN THE BUTTON WAS PRESSED.
    #
    # A grid that can be narrowed and then exported must export what was
    # narrowed to, or the file quietly answers a different question. Only the
    # datasets that have filters on screen read these; the rest ignore them,
    # which is why they are plain optional strings rather than a model.
    since: str = "", until: str = "", method: str = "", q: str = "",
    # The ledger's own dimensions. Named rather than folded into `method`
    # because the journal is narrowed by three independent things and a file
    # that honours one of them is a file that lies about the other two.
    source: str = "", period_code: str = "", status: str = "",
    # Which account, for the one-account ledger. A code rather than an id
    # because that is what the screen's own URL carries.
    code: str = "",
    # The hours of the day, and whose work. On screen on the day's band and
    # on the dispensers panel; a file taken with "08:00 to 11:00" showing on
    # the screen has to be the morning, not the day.
    from_time: str = "", to_time: str = "", user_id: int = 0,
    # The performance trackers are narrowed by a month or by a window of days
    # rather than by a pair of dates, because that is how they are read: a
    # month against the months before it, or the last thirty days.
    month: str = "", days: int = 30, branch_id: int | None = None,
    # THE COUNT SHEET'S OWN SCOPE.
    #
    # This was the whole defect: the sheet somebody prints to go and count a
    # shelf with ignored every one of these and handed over the entire active
    # catalogue, in alphabetical order, with the system's figure printed
    # against every line. Four dimensions, matching the ones a count is
    # opened over, plus the take itself so the sheet for an open count is the
    # count's own sheet rather than a second answer to the same question.
    category: str = "", bin: str = "", schedule: str = "",
    stale_days: int = 0, take_id: int = 0,
    #: One drug's page of the controlled register, rather than the book.
    product_id: int = 0,
    #: Several pages at once, comma separated. A controlled cupboard is
    #: counted a shelf at a time, not a substance at a time.
    product_ids: str = "",
    # Blind by default, and that is the right default. A counter who can see
    # 40 printed beside the box writes 40.
    blind: bool = True,
    db: Session = Depends(get_db),
):
    """Every grid leaves as a spreadsheet.

    A pharmacy manager reconciles in Excel whatever the software offers, so a
    report that cannot leave the system is a report they will not trust. CSV
    rather than a real workbook: it opens in everything, needs no dependency,
    and nobody has ever failed to import one.
    """
    from ..models import (Account, Claim, JournalEntry, OwedItem, Patient,
                          Sale, StockBatch, Waybill)

    if dataset == "products":
        rows = [{"code": p.nappi_code, "name": p.name, "strength": p.strength,
                 "schedule": p.schedule, "on_hand": p.quantity_on_hand,
                 "cost_price": p.cost_price, "unit_price": p.unit_price}
                for p in db.query(Product).filter(Product.active).all()]
    elif dataset == "patients":
        # WHAT A PHARMACY ACTUALLY DOES WITH THIS.
        #
        # A recall list, a mail merge for a scheme's annual renewal, and the
        # migration off this system if they ever leave. The last one is the
        # reason it carries everything that identifies a person rather than a
        # pretty subset: an export somebody has to ask for twice is one that
        # makes them feel held.
        #
        # Allergies and chronic conditions are included because a recall or a
        # renewal letter is precisely where they matter, and the file is
        # generated for the pharmacy's own staff, on their own patients.
        rows = [{"last_name": p.last_name, "first_name": p.first_name,
                 "id_number": p.id_number, "date_of_birth": p.date_of_birth,
                 "phone": p.phone, "email": p.email, "address": p.address,
                 "medical_aid": p.medical_aid.name if p.medical_aid else "",
                 "member_number": p.medical_aid_number,
                 "dependent_code": p.dependent_code,
                 "allergies": p.allergies,
                 "chronic_conditions": p.chronic_conditions,
                 "caregiver": p.caregiver_name, "caregiver_phone": p.caregiver_phone,
                 "registered": p.created_at}
                for p in db.query(Patient).order_by(Patient.last_name).limit(20000).all()]
    elif dataset == "money-owed":
        # The debtors' list, which is reconciled in a spreadsheet whatever the
        # software offers, and is what a follow-up call is worked from.
        rows = [{"sale": s.sale_number, "when": s.created_at,
                 "patient": (f"{s.patient.first_name} {s.patient.last_name}"
                             if s.patient else ""),
                 "phone": s.patient.phone if s.patient else "",
                 "total": s.total,
                 "scheme_pays": round(s.claim.amount_approved or 0, 2) if s.claim else 0,
                 "owed": round((s.total or 0)
                               - ((s.claim.amount_approved or 0) if s.claim else 0), 2)}
                for s in db.query(Sale)
                           .filter(Sale.status == "pending")
                           .order_by(Sale.created_at).limit(5000).all()]
    elif dataset == "deliveries":
        # A round, as a sheet a driver or a supervisor can carry. The address
        # and the telephone number are the whole point of it off screen.
        rows = [{"waybill": w.waybill_number, "status": w.status,
                 "recipient": w.recipient, "phone": w.phone,
                 "address": w.address, "instructions": w.instructions,
                 "driver": w.driver.full_name if w.driver else "",
                 "to_collect": w.cod_amount, "collected": w.cod_collected,
                 "raised": w.created_at}
                for w in db.query(Waybill)
                           .order_by(Waybill.created_at.desc()).limit(5000).all()]
    elif dataset == "batches":
        rows = [{"product": b.product.name if b.product else "", "batch": b.batch_number,
                 "expiry": b.expiry_date, "remaining": b.quantity_remaining,
                 "unit_cost": b.unit_cost}
                for b in db.query(StockBatch).filter(StockBatch.quantity_remaining > 0).all()]
    elif dataset == "claims":
        rows = [{"claim": c.claim_number, "status": c.status,
                 "claimed": c.amount_claimed, "approved": c.amount_approved,
                 "patient_liable": c.patient_liable, "settled": c.settled_amount,
                 "created": c.created_at} for c in db.query(Claim).limit(5000).all()]
    elif dataset == "to-follows":
        rows = [{"reference": o.reference, "status": o.status,
                 "product": o.product.name if o.product else "",
                 "owed": o.quantity_owed, "settled": o.quantity_settled,
                 "promised_for": o.promised_for}
                for o in db.query(OwedItem).limit(5000).all()]
    elif dataset == "journal":
        # NARROWED BY THE SAME CODE THE SCREEN USES, AND IN AN ORDER.
        #
        # This was `db.query(JournalEntry).limit(5000)`: no filters, so a
        # journal narrowed to one period exported every period, and no
        # ordering, so on a ledger with more than five thousand entries the
        # file was an arbitrary five thousand in insertion order rather than
        # the most recent. Both faults are invisible in a spreadsheet — the
        # rows look like rows — and that is exactly what makes them expensive.
        from ..services import ledger as _ledger
        journal_q = _ledger.narrow_journal(
            db.query(JournalEntry), period_code=period_code, source=source,
            status=status, date_from=since, date_to=until, q=q)
        rows = [{"reference": e.reference, "date": e.entry_date, "period": e.period_code,
                 "description": e.description, "source": e.source, "status": e.status,
                 "total": round(sum(l.debit for l in e.lines), 2)}
                for e in journal_q.order_by(JournalEntry.entry_date.desc(),
                                            JournalEntry.id.desc())
                                  .limit(5000).all()]
    elif dataset == "trial-balance":
        from ..services import ledger
        rows = ledger.trial_balance(db)["lines"]
        # The screen's own search and account-type filter, applied to the file.
        # `method` carries the type here: the export endpoint is shared by
        # forty datasets and each one reads the generic parameters as its own
        # screen means them.
        if method:
            rows = [r for r in rows if (r.get("type") or "") == method]
        if q and q.strip():
            needle = q.strip().lower()
            rows = [r for r in rows
                    if needle in f"{r.get('code','')} {r.get('name','')}".lower()]
    elif dataset == "accounts":
        rows = [{"code": a.code, "name": a.name, "type": a.type,
                 "subledger": a.subledger} for a in db.query(Account).all()]
    elif dataset == "account-ledger":
        # ONE ACCOUNT, AS AN ACCOUNTANT ASKS FOR IT: every movement with the
        # running balance beside it. The screen showed this and there was no
        # way to take it away, which on the one page somebody opens because a
        # figure looks wrong is the page they most need in a spreadsheet.
        #
        # THE SAME FUNCTION THE SCREEN CALLS, so the balance column in the file
        # is the balance column on the screen. 20,000 lines rather than the
        # screen's 200: the screen is a window on purpose, a file is not.
        from ..services import ledger as _ledger
        if not code:
            raise HTTPException(status_code=400,
                                detail="Which account? Pass a code.")
        try:
            view = _ledger.account_movements(
                db, code, limit=20000, date_from=since, date_to=until,
                source=source, period_code=period_code)
        except _ledger.LedgerError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        rows = [{"reference": l["reference"], "date": l["entry_date"],
                 "period": l["period_code"], "description": l["description"],
                 "source": l["source"], "status": l["status"],
                 "party": (f"{l['party_type']} #{l['party_id']}"
                           if l["party_type"] else ""),
                 "debit": l["debit"], "credit": l["credit"],
                 "balance": l["balance"]}
                for l in view["lines"]]

    # -- THE REST OF THE GRIDS ------------------------------------------------
    #
    # Ten datasets were reachable and forty screens were not, which made the
    # docstring above a promise kept on a tenth of the product. What follows is
    # the same work, per screen, and the shape of each one is decided by what
    # the sheet is FOR rather than by what the table happens to show: a call
    # sheet carries telephone numbers, a count sheet carries a blank column to
    # write in, and a register carries the running balance an inspector checks.
    elif dataset == "scripts":
        from ..models import Prescription as Rx
        rows = [{"script": r.rx_number, "status": r.status,
                 "patient": (f"{r.patient.first_name} {r.patient.last_name}"
                             if r.patient else ""),
                 "prescriber": r.doctor.name if r.doctor else "",
                 "prescribed": r.date_prescribed, "captured": r.created_at,
                 "items": len(r.items), "notes": r.notes}
                for r in db.query(Rx).order_by(Rx.created_at.desc())
                           .limit(5000).all()]
    elif dataset == "dispensings":
        # What went out. This is the file a scheme audit is answered from and
        # the one a pharmacist reaches for when somebody asks what a patient
        # was given in March, so it carries who checked it as well as what it
        # was.
        #
        # AND THE FOUR FACTS, BECAUSE THIS IS WHERE A CLAIM IS ARGUED FROM.
        #
        # How it reached them, how it was paid, whether it was signed for and
        # what they thought of it were added to the dispensing record, to the
        # history screen, to the patient's portal and to two reports, and then
        # stopped at the one place the argument actually happens. A funder
        # disputing a delivery is not shown a screen; they are sent a file, and
        # a file that cannot say "signed for at the door" loses the dispute.
        #
        # Said in words rather than in the stored code: `will_call` and
        # `mobile_money` are how this system spells them, not how a person
        # reads them, and nobody receiving this sheet has our code book.
        #
        # Whether there IS a signature rather than the signature itself. It is
        # a data URI several kilobytes long, it is shown and never sorted, and
        # a column of them would make the sheet unreadable and enormous. The
        # waybill's own screen is where the mark is looked at.
        from ..models import Dispensing, PrescriptionItem
        listed = (db.query(Dispensing)
                  .options(joinedload(Dispensing.prescription_item)
                           .joinedload(PrescriptionItem.product),
                           joinedload(Dispensing.prescription_item)
                           .joinedload(PrescriptionItem.prescription)
                           .joinedload(Prescription.patient),
                           joinedload(Dispensing.dispensed_by))
                  .order_by(Dispensing.dispensed_at.desc()).limit(10000).all())
        # Which sales were signed for, in one query rather than one a row. Ten
        # thousand rows against a hosted database is ten thousand round trips
        # otherwise, which is a download that times out rather than arrives.
        signed = {sale_id for (sale_id,) in
                  db.query(Waybill.sale_id)
                    .filter(Waybill.sale_id.isnot(None),
                            Waybill.signature != "").all()}
        rows = []
        for d in listed:
            item = d.prescription_item
            rx = item.prescription if item else None
            rows.append({
                "when": d.dispensed_at,
                "script": rx.rx_number if rx else "",
                "patient": (f"{rx.patient.first_name} {rx.patient.last_name}"
                            if rx and rx.patient else "Walk-in"),
                "medicine": item.product.name if item and item.product else "",
                "quantity": d.quantity, "schedule": d.schedule,
                "dispensed_by": d.dispensed_by.full_name if d.dispensed_by else "",
                "how_it_reached_them": supply_facts.SUPPLY_SAID.get(
                    d.supply_type or "", "Not recorded"),
                "how_it_was_paid": supply_facts.PAYMENT_SAID.get(
                    d.payment_type or "", "Not recorded"),
                "signed_for": "Yes" if d.sale_id in signed else "",
                "rating": f"{d.rating} of 5" if d.rating else "",
                "what_they_said": d.review_note or "",
                "collected": d.collected_at, "collected_by": d.collected_name,
            })
    elif dataset == "will-call":
        # The shelf, as the sheet a morning of telephone calls is worked from.
        # Days waiting and the telephone number are the whole point of it off
        # screen; the directions are there because the call often ends with
        # "and how do I take it".
        from ..services import willcall
        rows = [{"patient": r["patient"], "phone": r["phone"],
                 "medicine": r["product"], "quantity": r["quantity"],
                 "script": r["rx_number"], "dispensed": r["dispensed_at"],
                 "days_waiting": r["days_waiting"], "what_to_do": r["action"],
                 "still_to_pay": r["outstanding"],
                 "directions": r["directions"]}
                for r in willcall.waiting(db, limit=500)["items"]]
    elif dataset == "repeats-due":
        # The call sheet, in the order somebody would telephone it: overdue
        # first, and whether the shelf can actually serve them, because a call
        # that ends in "we do not have it" is worse than no call.
        rows = [{"patient": r["patient_name"], "phone": r["patient_phone"],
                 "medicine": r["product"], "quantity": r["quantity"],
                 "due_on": r["due_on"], "days_overdue": r["days_overdue"],
                 "repeats_left": r["repeats_left"], "value": r["value"],
                 "on_shelf": r["in_stock"], "can_supply": r["can_supply"],
                 "script": r["rx_number"]}
                for r in repeats_call_sheet(within_days=60, db=db)["items"]]
    elif dataset == "suppliers":
        rows = [{"name": s.name, "contact": s.contact_person, "phone": s.phone,
                 "email": s.email, "account_number": s.account_number,
                 "terms": s.payment_terms, "buying_from_them": s.active,
                 "notes": s.notes}
                for s in db.query(Supplier).order_by(Supplier.name).all()]
    elif dataset == "orders":
        from ..models import PurchaseOrder
        rows = [{"order": o.order_number, "supplier": o.supplier.name if o.supplier else "",
                 "status": o.status, "raised": o.created_at, "sent": o.sent_at,
                 "promised": o.promised_date, "received": o.received_at,
                 "lines": len(o.items),
                 "value": round(sum((i.quantity_ordered or 0) * (i.unit_cost or 0)
                                    for i in o.items), 2),
                 "notes": o.notes}
                for o in db.query(PurchaseOrder)
                           .order_by(PurchaseOrder.created_at.desc()).limit(5000).all()]
    elif dataset == "drivers":
        from ..models import Driver
        rows = [{"code": d.code, "name": d.full_name, "phone": d.phone,
                 "national_id": d.national_id, "vehicle": d.vehicle_type,
                 "registration": d.vehicle_registration,
                 "licence": d.licence_number, "licence_expires": d.licence_expiry,
                 "cash_limit": d.cod_limit, "still_delivering": d.active}
                for d in db.query(Driver).order_by(Driver.full_name).all()]
    elif dataset == "shifts":
        from ..models import Shift
        rows = [{"opened": s.opened_at, "closed": s.closed_at,
                 "who": s.user.full_name if s.user else "", "till": s.till_no,
                 # Left as None rather than coerced, so a drawer nobody
                 # could check reads as unanswered instead of as a zero float
                 # and a zero variance, which is what it would be sorted and
                 # totalled as.
                 "float": s.opening_float, "expected": s.expected_cash,
                 "counted": s.counted_cash, "over_or_short": s.variance,
                 "checkable": s.opening_float is not None,
                 "card": s.card_total, "scheme": s.medical_aid_total,
                 "sales": s.sales_count, "status": s.status}
                for s in db.query(Shift)
                           .order_by(Shift.opened_at.desc()).limit(2000).all()]
    elif dataset == "payables":
        from ..models import SupplierInvoice
        rows = [{"invoice": i.invoice_number,
                 "supplier": i.supplier.name if i.supplier else "",
                 "invoice_date": i.invoice_date, "due": i.due_date,
                 "total": i.total, "vat": i.vat_total, "currency": i.currency_code,
                 "status": i.status, "against_order": i.order.order_number if i.order else "",
                 "query": i.query_note}
                for i in db.query(SupplierInvoice)
                           .order_by(SupplierInvoice.invoice_date.desc())
                           .limit(5000).all()]
    elif dataset == "compliance":
        from ..models import ComplianceDocument
        rows = [{"branch": c.branch.name if c.branch else "", "kind": c.kind,
                 "title": c.title, "reference": c.reference, "issuer": c.issuer,
                 "issued": c.issued_on, "expires": c.expires_on,
                 "renewal_cost": c.renewal_cost,
                 "scan_on_file": bool(c.file_name), "notes": c.notes}
                for c in db.query(ComplianceDocument)
                           .filter(ComplianceDocument.active)
                           .order_by(ComplianceDocument.expires_on).all()]
    elif dataset == "register":
        # The controlled register. An inspector reads the running balance, so
        # the sheet carries it rather than leaving it to be added up.
        #
        # AND IT CARRIES WHAT THE SCREEN WAS NARROWED TO. This exported all
        # 20,000 rows of both registers however the page was filtered, so
        # pressing Export on one drug's page in the Dangerous Drugs book
        # produced every scheduled movement the pharmacy has ever made -
        # which is not that drug's register, and is not the document that
        # was asked for.
        #
        # The schedule comes from the PRODUCT, not from the copy stored on
        # the line, for the same reason the screen does: a drug
        # reclassified into the DD book brings its history with it.
        from ..models import RegisterEntry
        # JOINED ONCE, AT THE TOP. The schedule filter and the ordering both
        # need the product, and each used to join it for itself - so asking
        # for a schedule produced "table name products specified more than
        # once" and the export died with a 500 the moment anybody pressed
        # it on the Dangerous Drugs page. The join belongs to the query, not
        # to whichever clause happened to want it first.
        entries = db.query(RegisterEntry).join(
            Product, Product.id == RegisterEntry.product_id)
        if schedule:
            entries = entries.filter(Product.schedule == int(schedule))
        if product_id:
            entries = entries.filter(RegisterEntry.product_id == product_id)
        wanted = [int(x) for x in product_ids.split(",") if x.strip().isdigit()]
        if wanted:
            entries = entries.filter(RegisterEntry.product_id.in_(wanted))
        rows = [{"when": e.created_at, "schedule": e.schedule,
                 "medicine": e.product.name if e.product else "",
                 "movement": e.entry_type, "quantity": e.quantity_delta,
                 "balance": e.balance_after,
                 "patient": (f"{e.patient.first_name} {e.patient.last_name}"
                             if e.patient else ""),
                 "prescriber": e.doctor.name if e.doctor else "",
                 "pharmacist": e.user.full_name if e.user else "",
                 "reference": e.reference}
                # A BOOK IS READ FORWARDS, AND ONE DRUG AT A TIME.
                #
                # Newest-first is right for a screen somebody is scanning
                # and wrong for this: the register's own balance column
                # only makes sense read downwards, each line following the
                # one that produced its running total. Several drugs in
                # one file are grouped by medicine first, so the export is
                # their pages in sequence rather than every substance
                # interleaved by date - which is the paper book, and the
                # only arrangement anybody can check an opening balance
                # against.
                for e in entries.order_by(Product.name.asc(),
                                          RegisterEntry.created_at.asc())
                                .limit(20000).all()]
    elif dataset == "samples":
        from ..models import SampleReceipt
        rows = [{"reference": s.reference,
                 "medicine": s.product.name if s.product else "",
                 "supplier": s.supplier_name, "representative": s.representative,
                 "batch": s.batch_number, "expires": s.expiry_date,
                 "received": s.quantity_received, "left": s.quantity_remaining,
                 "when": s.received_at,
                 "booked_in_by": s.received_by.full_name if s.received_by else ""}
                for s in db.query(SampleReceipt)
                           .order_by(SampleReceipt.received_at.desc()).all()]
    elif dataset == "count-variance":
        # WHAT A MANAGER SIGNS.
        #
        # The count sheet is what somebody walks the shelf with; this is what
        # is left afterwards, and it is the document that justifies moving
        # stock. One row per counted line that disagreed, priced at cost,
        # with the first figure where there was a recount - because a line
        # counted 400 and corrected to 40 is the most interesting line on the
        # whole count and a report that showed only the 40 hides it.
        from ..models import StockTake, StockTakeLine
        from ..services import stocktake as st_svc
        take = db.query(StockTake).get(take_id) if take_id else None
        if take is None:
            rows = []
        else:
            rows = []
            lines = (db.query(StockTakeLine)
                     .filter(StockTakeLine.stock_take_id == take.id)
                     .all())
            products = {p.id: p for p in db.query(Product).filter(
                Product.id.in_([l.product_id for l in lines] or [-1]))}
            for line in sorted(
                    lines,
                    key=lambda l: -abs(l.variance * (l.unit_cost or 0))):
                if line.variance == 0:
                    continue
                product = products.get(line.product_id)
                standing = st_svc.batch_standing(line)
                rows.append({
                    "count": take.reference,
                    "shelf": (product.bin_location if product else "") or "",
                    "medicine": product.name if product else "",
                    "code": (product.stock_code if product else "") or "",
                    "system_said": line.expected,
                    "counted": line.counted,
                    "difference": line.variance,
                    "unit_cost": round(float(line.unit_cost or 0), 4),
                    "at_cost": round(line.variance * (line.unit_cost or 0), 2),
                    # Blank, not nought, where there was no recount: nought
                    # would read as "somebody counted none the first time".
                    "first_counted": (line.first_counted
                                      if line.first_counted is not None
                                      else ""),
                    "out_of_date": line.expired_units or 0,
                    "short_dated": standing["short_dated_units"],
                    "not_on_file": standing["unrecorded_units"],
                    "note": line.note or "",
                    "counted_at": line.counted_at,
                })
    elif dataset == "count-batches":
        # THE TRAIL, BOX BY BOX. Every batch anybody read off a shelf on this
        # count, whether or not the system had heard of it. This is the sheet
        # that answers "where did that expiry come from" six weeks later, and
        # the one an auditor asks for.
        from ..models import StockTake, StockTakeBatch, StockTakeLine
        take = db.query(StockTake).get(take_id) if take_id else None
        if take is None:
            rows = []
        else:
            lines = {l.id: l for l in db.query(StockTakeLine).filter(
                StockTakeLine.stock_take_id == take.id)}
            batches = (db.query(StockTakeBatch)
                       .filter(StockTakeBatch.stock_take_line_id.in_(
                           list(lines) or [-1]))
                       .all())
            products = {p.id: p for p in db.query(Product).filter(
                Product.id.in_([l.product_id for l in lines.values()] or [-1]))}
            rows = []
            for b in batches:
                line = lines.get(b.stock_take_line_id)
                product = products.get(line.product_id) if line else None
                rows.append({
                    "count": take.reference,
                    "shelf": (product.bin_location if product else "") or "",
                    "medicine": product.name if product else "",
                    "batch": b.batch_number or "",
                    "expires": b.expiry_date,
                    "counted": b.counted,
                    "system_said": b.expected,
                    "difference": b.variance,
                    # THE FINDING, SAID IN WORDS. A batch the records do not
                    # hold is not a nought in a column, it is a box nobody
                    # booked in, and a reader should not have to infer that
                    # from an empty cell.
                    "standing": ("not on file" if b.stock_batch_id is None
                                 else ""),
                    "note": b.note or "",
                    "counted_at": b.counted_at,
                })
    elif dataset == "count-sheet":
        # THE SHEET IS THE PRODUCT, and this was the one thing it got wrong.
        #
        # Somebody is up a ladder with a pen. Whatever is on the screen, the
        # count happens on paper and is typed in afterwards - so the sheet is
        # not a convenience, it is the feature. This one covered the whole
        # catalogue however narrow the count, listed it in alphabetical order
        # when the shelf is not in alphabetical order, read the global
        # quantity rather than the shop's, and printed that quantity beside
        # the blank box.
        #
        # All four are the same mistake: the sheet was built from the product
        # table instead of from the count. It is now built by the same
        # service that builds the screen's sheet, so the paper and the screen
        # cannot disagree about what is in scope or what order to walk it in.
        from ..models import StockTake
        from ..services import stocktake as st_svc
        take = db.query(StockTake).get(take_id) if take_id else None
        built = st_svc.sheet(
            db, take=take, category=category, bin_name=bin,
            schedule=schedule, stale_days=stale_days,
            branch_id=branch_id, blind=blind)
        rows = []
        for line in built["lines"]:
            row = {
                "where": line["bin"] or "no shelf recorded",
                "medicine": line["product"],
                "pack": line["pack_size"],
                "code": line["nappi_code"] or line["stock_code"],
                # THE COLUMN SOMEBODY WRITES IN, next to what they are
                # counting rather than at the far right of the page past six
                # columns they do not need.
                "counted": "",
                # The batches and their dates, because a count is the only
                # occasion anybody looks at every box on a shelf - so it is
                # when out-of-date stock is found, and a sheet asking for one
                # number per product throws that away.
                "batches": " | ".join(
                    f"{b['batch'] or 'no batch number'}"
                    f"{' exp ' + b['expires'] if b['expires'] else ''}"
                    f"{' (' + b['standing'] + ')' if b['standing'] else ''}"
                    for b in line["batches"]) or "no batch on record",
                "check_dates": line["expiry_warning"] or "",
            }
            # LAST, AND ONLY IF ASKED FOR. Last so a manager who wants it for
            # reconciling can fold the column out of sight before handing the
            # sheet over; absent entirely by default, because a prefilled
            # count is a count nobody did.
            if not blind:
                row["system_says"] = line["expected"]
            rows.append(row)
    elif dataset == "branches":
        # The estate, with the responsible pharmacist against each shop. That
        # column is the reason this leaves as a sheet: it is what a group
        # submits when it is asked who is accountable for which premises.
        from ..models import Branch
        rows = [{"code": b.code, "name": b.name, "city": b.city,
                 "address": b.address, "phone": b.phone, "email": b.email,
                 "registration": b.registration_no,
                 "responsible_pharmacist": b.responsible_pharmacist,
                 "trading": b.active and not b.frozen,
                 "frozen_because": b.frozen_reason if b.frozen else "",
                 "opened": b.created_at}
                for b in db.query(Branch).order_by(Branch.name).all()]
    elif dataset == "leads":
        from ..models import Lead
        rows = [{"name": f"{l.first_name} {l.last_name}".strip(),
                 "company": l.company_name, "job": l.job_title,
                 "email": l.email, "phone": l.phone, "source": l.source,
                 "status": l.status, "score": l.score, "value": l.estimated_value,
                 "owner": l.owner.full_name if l.owner else "",
                 "captured": l.created_at, "converted": l.converted_at}
                for l in db.query(Lead).order_by(Lead.created_at.desc()).all()]
    elif dataset == "deals":
        from ..models import Deal
        rows = [{"deal": d.title, "account": d.company.name if d.company else "",
                 "value": d.value, "stage": d.stage, "likelihood": d.probability,
                 "expected_close": d.expected_close_date,
                 "owner": d.owner.full_name if d.owner else "",
                 "opened": d.created_at, "closed": d.closed_at,
                 "lost_because": d.lost_reason}
                for d in db.query(Deal).order_by(Deal.created_at.desc()).all()]
    elif dataset == "tickets":
        from ..models import Ticket
        rows = [{"case": t.ticket_number, "subject": t.subject,
                 "category": t.category, "priority": t.priority,
                 "status": t.status, "channel": t.channel,
                 "patient": (f"{t.patient.first_name} {t.patient.last_name}"
                             if t.patient else ""),
                 "assigned_to": t.assigned_to.full_name if t.assigned_to else "",
                 "raised": t.created_at, "due": t.due_at,
                 "first_reply": t.first_response_at, "resolved": t.resolved_at,
                 "satisfaction": t.satisfaction}
                for t in db.query(Ticket).order_by(Ticket.created_at.desc()).all()]
    elif dataset == "till-register":
        # THE SAME QUERY THE REGISTER RAN, asked once more for a file.
        #
        # A cashier closing up, a manager reconciling a week, an accountant
        # who wants last month: all three were served by a screen that could
        # be narrowed and a Export that could only take the rows they had
        # ticked on the page in front of them - twenty-five of three hundred.
        # This takes the whole narrowed set, however many pages it is.
        from ..models import Branch
        from .pos_router import register_query
        sales = (register_query(db, status="paid", q=q, method=method,
                                since=since, until=until)
                 .order_by(Sale.created_at.desc()).limit(20000).all())
        # A sale carries a branch id and no relationship to read the name
        # through, so the names are fetched once rather than per row - and a
        # group exporting a month at head office is the case that makes the
        # difference between one query and three hundred.
        shops = dict(db.query(Branch.id, Branch.name).all())
        rows = [{"invoice": s.sale_number, "when": s.created_at,
                 "customer": (f"{s.patient.first_name} {s.patient.last_name}"
                              if s.patient else "Walk-in"),
                 "how_paid": _how_paid_words(s),
                 "lines": len(s.items or []),
                 "subtotal": s.subtotal, "vat": s.vat_amount, "total": s.total,
                 "tendered": s.amount_tendered, "change": s.change_due,
                 "cashier": (s.settled_by.full_name if s.settled_by
                             else (s.cashier.full_name if s.cashier else "")),
                 "branch": shops.get(s.branch_id, ""),
                 "status": s.status}
                for s in sales]
    elif dataset == "cashbook":
        # THE CASH BOOK, AS A FILE. The page could be narrowed by branch and
        # by date and the only way to get the figures off it was to read
        # them off the screen, which for a month end is how a cash book
        # ends up being typed into a spreadsheet by hand.
        #
        # Built from the same `cashbook.schedule` the page draws, so the
        # file and the screen cannot disagree about what counts as cash.
        from datetime import date as _date

        from ..services import cashbook as cashbook_svc

        # DATES, NOT THE STRINGS THE QUERY CARRIES. `schedule` takes a
        # `dt.date`; handed a string it compares str to date deep inside
        # the query and fails there rather than here.
        try:
            _end = _date.fromisoformat(until) if until else _date.today()
            _start = (_date.fromisoformat(since) if since
                      else _end.replace(day=1))
        except ValueError:
            raise HTTPException(400, "Those dates could not be read.")
        if _start > _end:
            _start, _end = _end, _start
        book = cashbook_svc.schedule(db, since=_start, until=_end,
                                     branch_id=int(branch_id or 0))
        rows = [{"date": r.get("on"), "what": r.get("what"),
                 "source": r.get("kind"), "reference": r.get("reference"),
                 "branch": r.get("branch"),
                 "received": r.get("received"),
                 "disbursed": r.get("disbursed"),
                 "balance": r.get("balance")}
                for r in (book.get("rows") or [])]
    elif dataset == "dispensary-today":
        # THE DAY ITSELF, as a sheet of plain statements.
        #
        # Not a table of days: one day, or one short range, written out as the
        # questions the people doing the work actually ask. A spreadsheet of
        # one row and twenty columns is a thing nobody can read aloud, and
        # this is read aloud - at a handover, at a counter, to a manager who
        # wants to know how the day went.
        from ..services import dispensary_performance as perf

        today = date.today()

        def _d(value: str, fallback):
            if not value:
                return fallback
            try:
                return datetime.strptime(value, "%Y-%m-%d").date()
            except ValueError:
                return fallback

        start = _d(since, today)
        through = _d(until, start)
        if through < start:
            start, through = through, start
        said = perf.the_day(db, start, through, branch_id=branch_id,
                            from_time=from_time, to_time=to_time,
                            user_id=user_id or None)
        base = said["base"]
        narrowed = said.get("narrowed") or {}

        def _aid() -> str:
            if not said["aid_allowed"]:
                return "nothing allowed yet"
            # NEVER SUMMED. A fund answers in its own currency, so each one is
            # written out as itself. See `the-fund-code-decides-the-currency`.
            return ", ".join(f"{code} {value:,.2f}"
                             for code, value in sorted(said["aid_allowed"].items()))

        # WHAT THE FILE IS NARROWED TO, ON THE FACE OF IT.
        #
        # A sheet of one day's figures, taken with 08:00 to 11:00 showing on
        # the screen, is indistinguishable from the whole day's once it is
        # printed and carried to a handover - and it is the sheet somebody
        # argues from. So the window is a row, and so is the fact that the
        # profit line below could not honour it.
        narrowing_rows = []
        if narrowed.get("from_time") or narrowed.get("to_time"):
            narrowing_rows.append({
                "measure": "Hours covered",
                "figure": (f"{narrowed.get('from_time') or 'from opening'} to "
                           f"{narrowed.get('to_time') or 'close'}"),
                "what_it_means": "Every figure below is what happened between "
                                 "these times - except the running costs, "
                                 "which are the whole window's: a journal "
                                 "entry carries a date and no time of day.",
            })
        if narrowed.get("user_id"):
            narrowing_rows.append({
                "measure": "Narrowed to",
                "figure": narrowed.get("who")
                          or f"staff member {narrowed['user_id']}",
                # TWO ATTRIBUTIONS, SAID ON THE FACE OF THE SHEET. A printed
                # file is what somebody argues from at a handover, and it
                # cannot rely on them remembering which column meant what.
                "what_it_means": "The money, the customers, the claims and "
                                 "the split are the sales this person served "
                                 "- one sale has one owner. The scripts and "
                                 "items are what they dispensed, which is a "
                                 "different record and is not added to the "
                                 "first. The running costs are everybody's.",
            })
        # ONLY WHERE SOMEBODY WAS ACTUALLY PICKED. `who_worked` is False when
        # nobody was chosen at all, so keying this on the narrowing in general
        # printed "neither served nor dispensed" on an hours-only sheet about
        # the whole shop - a sentence about a person nobody had named.
        if narrowed.get("user_id"):
            # A SHEET OF NOUGHTS FOR SOMEBODY WHO WAS NOT ON, and one for
            # somebody who was on and sold nothing, are different answers.
            if narrowed.get("who_worked") is False:
                narrowing_rows.append({
                    "measure": "Nothing in this window",
                    "figure": "neither served nor dispensed",
                    "what_it_means": "This person has no sales and no "
                                     "dispensings in the window asked for, "
                                     "so every figure below is nought "
                                     "because there was nothing, not "
                                     "because nothing was found.",
                })

        rows = [
            {"measure": "Days covered",
             "figure": f"{said['from']} to {said['to']}"
                       if said["from"] != said["to"] else said["from"],
             "what_it_means": "Both ends included."},
            *narrowing_rows,
            {"measure": "Taken at the till", "figure": f"{base} {said['collected']:,.2f}",
             "what_it_means": "Money actually handed over, net of change. "
                              "Voids and credit notes are not in it."},
            {"measure": "Invoiced", "figure": f"{base} {said['invoiced']:,.2f}",
             "what_it_means": "What was rung up, whether or not it has been "
                              "paid for yet."},
            {"measure": "Still to collect",
             "figure": f"{base} {said['still_to_collect']:,.2f}",
             "what_it_means": f"{said['still_to_collect_count']} sale(s) "
                              f"raised and not settled in full."},
            {"measure": "Medical aids allowed", "figure": _aid(),
             "what_it_means": f"{said['aid_answered']} claim(s) answered in "
                              f"our favour. A refused claim is not in this "
                              f"figure."},
            {"measure": "Claims refused", "figure": str(said["aid_refused"]),
             "what_it_means": "The scheme said no. The patient owes that "
                              "bill, and it is in the shortfall below."},
            {"measure": "Claims still waiting", "figure": str(said["aid_waiting"]),
             "what_it_means": "Sent and not yet answered, so not counted as "
                              "money either way."},
            {"measure": "Shortfalls", "figure": f"{base} {said['shortfall']:,.2f}",
             "what_it_means": "What patients owed on top of their scheme, "
                              "including every penny of a refused claim."},
            {"measure": "Customers served", "figure": str(said["customers"]),
             "what_it_means": f"Sales that were not cancelled. "
                              f"{said['named_sales']} were for a named patient "
                              f"- {said['patients_named']} different people - "
                              f"and {said['walk_ins']} were walk-ins."},
            {"measure": "Scripts dispensed", "figure": str(said["scripts"]),
             "what_it_means": "Counted once each, however many items they "
                              "carry. A script not handed over is not here."},
            {"measure": "Items dispensed", "figure": str(said["items"]),
             "what_it_means": "Individual medicines that went out."},
            {"measure": "Dispensary", "figure": f"{base} {said['dispensary']:,.2f}",
             "what_it_means": "The part of the takings that came off a "
                              "script."},
            {"measure": "Front shop", "figure": f"{base} {said['front_shop']:,.2f}",
             "what_it_means": "Everything else sold over the counter."},
        ]
    elif dataset in ("dispensary-day", "script-by-dispenser"):
        # THE SAME FIGURES THE SCREEN DREW, asked again for a file.
        #
        # Not a second implementation of the arithmetic: both of these call
        # the service the page calls, so a spreadsheet taken to a board
        # meeting and the screen it was taken from cannot disagree. The month
        # defaults to the one the screen defaults to.
        from ..services import dispensary_performance as perf

        start, through = perf._month_bounds(month or "")
        today = date.today()
        if through > today:
            through = today
        if dataset == "dispensary-day":
            rows = [{"day": r["day"], "weekday": r["weekday"],
                     "dispensary": r["dispensary"], "pos": r["pos"],
                     "turnover": r["turnover"],
                     "gross_profit": r["gross_profit"],
                     "margin": r.get("margin"),
                     "scripts": r["scripts"],
                     "pos_transactions": r["pos_transactions"],
                     "purchases": r["purchases"],
                     "ibt_value": r.get("ibt_value", 0.0),
                     "levies": r.get("levies", 0.0)}
                    for r in perf.days_between(db, start, through,
                                               branch_id=branch_id)]
        else:
            rows = [{"dispenser": r["name"], "days_worked": r["days"],
                     "scripts": r["scripts"], "items": r["items"],
                     "scripts_per_day": r["scripts_per_day"],
                     "items_per_script": r["items_per_script"],
                     "gross": r["gross"], "profit": r["profit"],
                     "gross_per_script": r["gross_per_script"],
                     "margin": r["margin"], "share": r["share"]}
                    for r in perf._dispensers(db, start, through,
                                              branch_id=branch_id)]
    elif dataset == "branch-scorecard":
        # FLATTENED, BECAUSE A CELL HOLDS A FIGURE.
        #
        # The service returns each branch as nested bands - sales, money,
        # stock, cashup, claims - which is how the screen draws it and not
        # how a spreadsheet can hold it. Written out as it comes, every one
        # of those bands lands in a single cell as a Python dictionary:
        # `{'count': 1310, 'value': 17790.75, ...}`, which cannot be read,
        # summed or charted, and which made the PDF of it fail outright at
        # nineteen columns.
        #
        # These are the columns somebody reads ACROSS when they are deciding
        # which shop to ask about this week. Everything else stays on the
        # screen, where there is room to lay it out.
        from ..services import branch_scorecard

        said = branch_scorecard.scorecard(db, days=max(1, min(365, days)))
        rows = []
        for b in said.get("branches", []):
            sales = b.get("sales") or {}
            paid = b.get("money") or {}
            stock = b.get("stock") or {}
            drawer = b.get("cashup") or {}
            script = b.get("dispensing") or {}
            claims = b.get("claims") or {}
            rows.append({
                "branch": b.get("branch"), "code": b.get("code"),
                "city": b.get("city"), "open": b.get("active"),
                "sales": sales.get("count"), "taken": sales.get("value"),
                "average_sale": sales.get("average"),
                "unsettled": sales.get("pending"),
                "cash": (paid.get("cash") or {}).get("amount"),
                "card": (paid.get("card") or {}).get("amount"),
                "mobile_money": (paid.get("mobile_money") or {}).get("amount"),
                "medical_aid": (paid.get("medical_aid") or {}).get("amount"),
                "items_dispensed": script.get("items"),
                "uncollected": script.get("uncollected"),
                "controlled": script.get("controlled"),
                "drawers_counted": drawer.get("shifts_counted"),
                "drawer_variance": drawer.get("total_variance"),
                "claims_raised": claims.get("raised"),
                "claims_settled": claims.get("settled"),
                "stock_at_cost": stock.get("at_cost"),
                "short_dated": stock.get("short_dated"),
            })
    elif dataset == "branch-movement":
        # Flattened for the same reason as the scorecard above: whatever the
        # service nests for the chart, the file gets one figure per cell.
        from ..services import movement

        rows = []
        for b in movement.by_branch(db, days=max(1, min(365, days)))["branches"]:
            flat = {}
            for key, value in b.items():
                if isinstance(value, dict):
                    for inner, figure in value.items():
                        if not isinstance(figure, (dict, list)):
                            flat[f"{key}_{inner}"] = figure
                elif not isinstance(value, list):
                    flat[key] = value
            rows.append(flat)
    elif dataset == "branch-targets":
        from ..services import branch_targets

        want = month or branch_targets.this_month()
        rows = [{
            "branch": r["branch"], "code": r["code"],
            # "2026-12" IS A KEY, NOT A MONTH. The column is headed Month
            # and nobody says a period code out loud.
            "period_code": _month_name(r["period"] if "period" in r else want),
            "measure": r["label"],
            # NOT SET IS NOT NOUGHT, and a spreadsheet cell is exactly where
            # that distinction gets lost. The words go in the cell.
            "target": (r["value"] if r["value"] is not None
                       else "Not set for this shop"),
            "group_figure": r["group"],
            "basis": {"shared": "Share of the group's figure",
                      "typed": "Typed for this shop",
                      "carried": "Carried from last month"}.get(r["basis"] or "",
                                                                "Not set"),
            "set_by": r["set_by"] or "",
        } for r in branch_targets.current(db, period=want)]
    elif dataset == "patient-requests":
        from ..services import patient_requests

        rows = patient_requests.export_rows(db, days=max(1, min(365, days)))
    elif dataset == "request-turnaround":
        from ..services import patient_requests

        rows = patient_requests.turnaround_rows(db, days=max(1, min(365, days)))
    elif dataset == "expenses-vs-sales":
        from ..services import expenses as expenses_service

        rows = expenses_service.export_rows(db, days=max(1, min(365, days)),
                                            branch_id=branch_id)
    elif dataset == "cashup-variance":
        from ..services import branch_scorecard

        said = branch_scorecard.scorecard(db, days=max(1, min(365, days)))
        rows = []
        for b in said.get("branches", []):
            drawer = b.get("cashup") or {}
            counted = drawer.get("shifts_counted") or 0
            rows.append({
                "branch": b.get("branch"), "code": b.get("code"),
                "drawers_counted": counted,
                "drawers_balanced": drawer.get("exact") or 0,
                # A rate over nothing counted is not nought per cent; it is
                # nobody having looked, and the cell says which.
                "accuracy": (drawer.get("accuracy")
                             if counted else "No drawer counted"),
                "over": drawer.get("over") or 0.0,
                "short": drawer.get("short") or 0.0,
                "out_by": drawer.get("total_variance") or 0.0,
                "net": drawer.get("net") or 0.0,
            })
    elif dataset == "historic-months":
        from ..services import history_load

        rows = [{
            "period_code": r["period"], "branch": r["branch"],
            "turnover": r["turnover"], "dispensary": r["dispensary"],
            "pos": r["pos"], "cost": r["cost"],
            "gross_profit_value": r["gross_profit"], "margin": r["margin"],
            "scripts": r["scripts"], "purchases": r["purchases"],
            "source": r["source"],
        } for r in history_load.months(db, branch_id=branch_id)]
    else:
        raise HTTPException(
            status_code=404,
            detail=f"Nothing exports under the name {dataset!r}.")
    # WHAT THE FILE IS CALLED, AND WHAT IT SAYS ON ITSELF.
    #
    # This was "rx5000-money-owed-2026-11-13.pdf": the dataset's internal slug
    # and the day somebody pressed the button, which is how a folder of forty
    # of these ends up indistinguishable without opening every one. And the
    # PDF went through a renderer of its own that put the file name across the
    # top as a heading and set every column to the same width, while the
    # report catalogue beside it produced a proper document. Both are
    # `dataset_doc`'s job now, so every grid in the product exports the same
    # quality of document as a declared report does.
    from ..services import dataset_doc

    where = ""
    try:
        where = branches.default_branch(db).name or ""
    except Exception:          # provenance must never fail an export
        where = ""
    # The days in the file, where the file is about days at all.
    # The days in the file, where the file is about days at all.
    if dataset in ("till-register", "cashbook"):
        period = dataset_doc.period_words(since, until)
    elif dataset == "dispensary-today":
        period = dataset_doc.period_words(since, until)
    elif dataset in ("dispensary-day", "script-by-dispenser"):
        from ..services import dispensary_performance as _perf

        period = _perf._month_bounds(month or "")[0].strftime("%B %Y")
    elif dataset in ("branch-scorecard", "branch-movement"):
        period = f"the last {max(1, min(365, days))} days"
    else:
        period = ""
    if format == "csv":
        return _csv(rows, dataset_doc.filename(dataset, "csv", branch=where,
                                               period=period),
                    db, dataset=dataset)
    if format == "pdf":
        return Response(
            content=dataset_doc.document(dataset, rows,
                                         symbol=settings.CURRENCY,
                                         branch=where),
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=" + chr(34)
                     + dataset_doc.filename(dataset, "pdf", branch=where,
                                            period=period)
                     + chr(34)})
    return _xlsx(rows, dataset_doc.filename(dataset, "xlsx", branch=where,
                                            period=period),
                 db, dataset=dataset)


# ---------------------------------------------------------------------------
# The totals bar
# ---------------------------------------------------------------------------

def _below_cost(lines: list[dict], profit: float) -> str:
    """What to say when a script does not cover what it cost to buy.

    Named, short, and only when it is true. The strip this lands in is one row
    under the table and this is the one thing in it that may be clipped, so the
    medicine comes first - clipped at the end it still says which line.
    """
    if profit >= -0.005:
        return ""
    short = sorted(((round(row["cost"] - row["gross"], 2), row["description"])
                    for row in lines
                    if row["cost"] - row["gross"] > 0.005), reverse=True)
    if not short:
        # Each line covers its own cost and the script still does not. A
        # scheme discount does this, and naming a medicine would be wrong.
        return f"This script sells at {abs(profit):.2f} below cost."
    worst, name = short[0]
    if len(short) == 1:
        return f"{name} is {worst:.2f} below cost."
    others = len(short) - 1
    return (f"{name} is {worst:.2f} below cost, and "
            f"{others} other medicine{'' if others == 1 else 's'} "
            f"{'is' if others == 1 else 'are'} too - "
            f"{abs(profit):.2f} across the script.")


@router.post("/script-totals")
def script_totals(items: list[dict] = Body(...),
                  medical_aid_id: int | None = Body(default=None),
                  db: Session = Depends(get_db)):
    """The twelve figures the incumbent puts along the bottom of the script.

    A pharmacist reads these at a glance to know a script is right *before*
    finishing it. Margin belongs here rather than in a report next month: it is
    how a good dispenser notices they are about to sell below cost, and by the
    time it reaches a report the medicine has gone.
    """
    aid = db.get(MedicalAid, medical_aid_id) if medical_aid_id else None
    lines, totals = [], {
        "rx_gross": 0.0, "gross": 0.0, "nett": 0.0, "no_claim": 0.0,
        "surcharge": 0.0, "vat": 0.0, "levy": 0.0, "tot_levy": 0.0,
        "claim": 0.0, "cost": 0.0,
        # THE FEE, BECAUSE WITHOUT IT THE FOOTER CANNOT BE MADE TO ADD UP.
        #
        # The console's Amount cell renders the shelf price times the quantity
        # and knows nothing about a scheme. The footer's Gross is this, which
        # on a scheme line is medicine + professional fee. So on a cash script
        # the two agreed and the moment a medical aid was attached the footer
        # read higher than the rows it is supposed to total - measured at
        # 3,468.00 of rows against 5,202.00 of Gross on First Mutual Health,
        # with Margin moving 1,194.00 -> 2,928.00.
        #
        # Both figures were right. Neither was wrong arithmetic. What was
        # missing was the 1,734.00 that explains the difference, so a dispenser
        # reading the strip had no way to tell a fee from an error - and the
        # only safe conclusion from a total that does not match its own rows is
        # that the total is broken.
        "fee": 0.0,
    }

    # Every product in one query. This is recomputed on every basket change
    # while a script is being written, so a query a line is a round trip a line
    # on the screen a pharmacy spends its day on.
    wanted = [int(r.get("product_id", 0)) for r in items]
    found = {p.id: p for p in
             db.query(Product).filter(Product.id.in_(wanted)).all()}

    for row in items:
        product = found.get(int(row.get("product_id", 0)))
        if not product:
            raise HTTPException(status_code=404,
                                detail=f"Product {row.get('product_id')} not found")
        quantity = max(1, int(row.get("quantity") or 1))
        no_claim = bool(row.get("no_claim"))
        # WAS THIS LINE PRICED ON A SCHEME? There are TWO ways it was not, and
        # reading only the first of them is what broke this strip.
        #
        # `no_claim` is a line a dispenser marked as not going to the scheme.
        # The other way - and the commoner one by far - is that the patient has
        # no medical aid at all, so `aid` is None and `price_line` was handed no
        # scheme whatever this flag says. A cash script is most scripts.
        #
        # Everything below that asks "is this claimed" must ask THIS, because
        # the figures a scheme line is built from - `claimable`, the patient's
        # portion - are both zero on a line priced with no scheme, and treating
        # that zero as the price made every cash script read as a gross of
        # nought selling below cost by its own cost.
        on_a_scheme = aid is not None and not no_claim
        # A price set by hand on the screen above. Priced through the same
        # function as everything else, so the footer under the table adds up
        # the figures the rows are showing rather than the catalogue's.
        hand_set = row.get("unit_price")
        priced = pricing.price_line(db, product, quantity, None if no_claim else aid,
                                    unit_price=(None if hand_set in (None, "")
                                                else float(hand_set)))
        # What the scheme is asked for, where a dispenser has set it by hand and
        # signed for it. The line still costs what it costs: the patient covers
        # the difference, so the levy moves and the gross does not. Shown here
        # from the same figure the adjudication will use, because a footer that
        # disagrees with the claim is how somebody gets asked for the wrong
        # amount at the till.
        set_claim = row.get("claim")
        # `on_a_scheme`, not `not no_claim`: with no medical aid there is no
        # claimable to move the difference out of, and this would have driven
        # the levy and the patient's portion NEGATIVE by the amount asked.
        if on_a_scheme and set_claim not in (None, ""):
            asked = max(0.0, min(float(set_claim), priced.gross))
            priced.levy = round(priced.levy + (priced.claimable - asked), 2)
            priced.patient_portion = round(priced.patient_portion
                                           + (priced.claimable - asked), 2)
            priced.claimable = round(asked, 2)
        # Per unit, matching `price_line` above. A per-unit price against a
        # per-pack cost reports a margin of minus several thousand percent.
        cost = round(product.unit_cost() * quantity, 2)
        # WHAT THE PHARMACY IS ACTUALLY OWED FOR THIS LINE: what the two payers
        # between them hand over.
        #
        # `priced.gross` is not that figure. It is capped medicine + fee +
        # markup, so it LEAVES OUT the MMAP excess - which the patient really
        # pays, and which `patient_portion` includes - and it KEEPS IN the
        # scheme discount, which nobody hands over at all.
        #
        # On today's data the two are identical to the cent: no product carries
        # a reference price and every scheme's discount is zero, so this is a
        # change of 0.00 on all 79 schemes. It is written this way because the
        # day somebody loads an MMAP price the old line would have understated
        # the script by the shortfall and nothing on screen would have said so.
        #
        # A line priced with no scheme has no claimable and no portion, and
        # its gross IS the figure - see `on_a_scheme` above for the two ways
        # that happens.
        # GROSS IS WHAT THE SALE WILL CHARGE. NOTHING ELSE IS AN HONEST GROSS.
        #
        # This read `claimable + patient_portion`, and before that
        # `priced.gross`. Both of them carry a PROFESSIONAL FEE, and the sale
        # does not. `prescriptions_router` builds every line as
        # `billed_per_unit() * quantity` and sets `sale.total` to the sum of
        # those and the VAT on them. No fee is added anywhere, to any sale,
        # ever.
        #
        # Measured on two ordinary lines on Discovery Health: the sale charges
        # 28.00 and this strip said Gross 42.00, Fee 14.00, Margin 25.10
        # against a real margin of 11.10. Reported from the counter as exactly
        # what it was - "its doing bad calculations... there is no such thing
        # as 'fee', where did you get it".
        #
        # WHERE IT CAME FROM, because the answer matters for not doing it
        # again: a dispensing fee is real, but it is the FUNDER'S, not ours.
        # It arrives in their adjudication response - `nexus_claim` maps
        # `dispensingFeeAmount` onto `claim.dispensing_fee` - and it is their
        # arithmetic about what they will pay. `pricing.price_line` estimates
        # one from the scheme's fee model so a claim can be anticipated, and
        # that estimate leaked out of the claim and into the price of the
        # medicine. The footer then disagreed with the rows above it, and the
        # fix applied at the time was to PRINT the fee so the two could be
        # reconciled. That was the wrong half: the rows were right.
        #
        # `base_price` is `billed_per_unit() * quantity` - the hand-set price
        # if somebody authorised one, the shelf price per unit otherwise -
        # which is the sale's own line formula. So Gross now equals the sale,
        # equals the sum of the rows, and the strip cannot disagree with
        # either.
        billed = round(priced.base_price, 2)
        vat = round(billed - billed / (1 + (product.vat_rate or 0.0)), 2)

        # AND THE TWO SHARES ADD UP TO IT. The patient's share is what the
        # scheme's terms leave them - the levy, plus any MMAP excess, which
        # is their money too - capped at the line, because nobody can be left
        # owing more than the medicine costs. The scheme is asked for the
        # rest. Estimated from the terms, as it always was; what changed is
        # that the two now sum to what is actually charged instead of to a
        # figure with a fee in it.
        patient_share = (min(round(priced.patient_portion, 2), billed)
                         if on_a_scheme else billed)
        claim_share = round(billed - patient_share, 2) if on_a_scheme else 0.0

        totals["rx_gross"] += priced.base_price
        totals["gross"] += billed
        totals["cost"] += cost
        totals["vat"] += vat
        if no_claim:
            totals["no_claim"] += billed
        else:
            totals["claim"] += claim_share
            totals["levy"] += patient_share
        totals["surcharge"] += priced.mmap_excess

        lines.append({
            "product_id": product.id,
            "description": priced.description,
            "quantity": quantity,
            "gross": billed,
            # The medicine IS the line now. There is no fee in the price, so
            # there is nothing for a second figure to explain: these were two
            # keys only so the strip could account for a difference that
            # should never have existed. Both kept, equal, because the shape
            # of this reply is read in several places and a key that vanishes
            # is a crash somewhere that a wrong figure is not.
            "medicine": billed,
            "fee": 0.0,
            "cost": cost,
            "claim": claim_share,
            # What the patient is left with on this line. On screen beside the
            # claim, because the two move together the moment somebody sets one
            # by hand, and a claim shown without its shortfall invites the
            # question "so what do they pay" on every single line.
            # The whole of it where nobody else is paying - a cash patient is
            # not short of anything, they are buying the medicine - and the
            # portion where a scheme carries the rest.
            "levy": patient_share,
            "claim_set": (None if no_claim or set_claim in (None, "")
                          else round(float(set_claim), 2)),
            "no_claim": no_claim,
            # Per-line margin, because one bad line inside a profitable script
            # is invisible in the total and is exactly what a buyer needs told.
            "margin_percent": (round(100 * (billed - cost) / billed, 1)
                               if billed else 0.0),
        })

    for key in totals:
        totals[key] = round(totals[key], 2)
    totals["tot_levy"] = totals["levy"]
    totals["nett"] = round(totals["gross"] - totals["no_claim"], 2)
    profit = round(totals["gross"] - totals["cost"], 2)
    totals["profit"] = profit
    totals["profit_percent"] = (round(100 * profit / totals["gross"], 1)
                                if totals["gross"] else 0.0)
    # THE PATIENT'S OWN MONEY, not "everything the scheme did not take".
    #
    # `gross - claim` is the levy plus the scheme's discount plus the MMAP
    # excess, and only the first and third of those are the patient's. A
    # discount is revenue the pharmacy granted the scheme; billing a member for
    # it would be wrong. Zero on every scheme on file today, which is why this
    # has never shown; it is still the wrong sum.
    # Each line's own `levy` field is already the patient's share of that line
    # - the portion on a scheme line, the whole thing on a no-claim one - so
    # this is the sum of a figure the screen is already showing per row.
    totals["patient_pays"] = round(sum(row["levy"] for row in lines), 2)

    return {
        "lines": lines,
        "totals": totals,
        "scheme": aid.name if aid else "",
        # Selling below cost is not a rounding question and should not be left
        # for the pharmacist to spot in a column of ten numbers.
        #
        # AND IT NAMES THE MEDICINE, because "this script sells at 471.37 below
        # cost" is a fact nobody can act on. A dispenser reading it has four
        # lines in front of them and no way to tell which one is the problem,
        # or whether the arithmetic is wrong - and the question it actually
        # raises is almost always about the CATALOGUE: a cost entered per pack
        # against a price entered per unit, or a cost that has moved since the
        # price was set. Named, it is answerable at a glance and fixable in
        # Products.
        #
        # The unnamed sentence is kept for the case it is true of: a script
        # whose lines are each above cost but which comes out below it in
        # total, which a scheme's discount can do.
        "warning": _below_cost(lines, profit),
    }


# ---------------------------------------------------------------------------
# Future repeats, who is due, and when
# ---------------------------------------------------------------------------

# /repeats/due already exists and returns the raw script lines. This is a
# different thing with a different name: the call sheet, who to telephone,
# in what order, and whether the shelf can actually serve them.
@router.get("/patients/{patient_id}/repeats")
def patient_repeats(patient_id: int, db: Session = Depends(get_db)):
    """What this patient has due, for the moment they are standing in front of you.

    The call sheet answers "who should we telephone". This answers the question
    that actually captures the money, and it is only ever asked at a counter:
    *this* person is here now — what else of theirs is due?

    A repeat is lost silently. Nobody cancels; the line simply stops appearing
    next month. Every report in this system tells a pharmacy about that
    afterwards, when the patient has already gone elsewhere. This is the one
    place it can still be prevented, and it costs nothing: they are already
    here, the script already exists, and the medicine is on the shelf or it is
    not.
    """
    from ..services import sig

    from ..models import PrescriptionItem

    today = date.today()
    rows = (db.query(PrescriptionItem)
            .options(joinedload(PrescriptionItem.prescription),
                     joinedload(PrescriptionItem.product))
            .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
            .filter(Prescription.patient_id == patient_id,
                    PrescriptionItem.next_repeat_date.isnot(None),
                    PrescriptionItem.repeats_used < PrescriptionItem.repeats_allowed,
                    Prescription.status.notin_(("draft", "cancelled")))
            .order_by(PrescriptionItem.next_repeat_date)
            .all())

    # What could actually be handed over today, from the batches, which is
    # what dispensing draws against, first-expiry-first-out, skipping anything
    # expired. The product's own `quantity_on_hand` is a different number kept
    # in a different place, and on this database the two disagree on half the
    # catalogue: telling a dispenser "none on hand" about a medicine with three
    # hundred usable units on the shelf is worse than saying nothing, because
    # they will order more of it.
    from ..models import StockBatch
    wanted = [i.product_id for i in rows if i.product_id]
    usable = dict(
        db.query(StockBatch.product_id,
                 func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
        .filter(StockBatch.product_id.in_(wanted),
                StockBatch.quantity_remaining > 0,
                helpers.may_go_out())
        .group_by(StockBatch.product_id).all()) if wanted else {}

    out, value, overdue_value = [], 0.0, 0.0
    for item in rows:
        product = item.product
        if product is None:
            continue
        due = item.next_repeat_date
        days = (today - due).days
        worth = round(product.per_unit() * (item.quantity or 0), 2)
        # Only what is due or overdue. A repeat due in three weeks is not
        # something to offer somebody at the counter today — dispensing it early
        # is how a patient ends up with two months of medicine and a scheme
        # rejects the second claim.
        if days < 0:
            continue
        on_shelf = int(usable.get(product.id, 0) or 0)
        # `on_shelf >= (item.quantity or 0)` was the same fault wearing a
        # different face: nothing is always enough, so every repeat with no
        # quantity on file reported as ready to supply. A crash is loud; this
        # was silent, and it is the number the counter acts on.
        can_supply, supply_says = repeat_supply.judge(on_shelf, item.quantity)
        value += worth
        if days > 0:
            overdue_value += worth
        out.append({
            "item_id": item.id,
            "prescription_id": item.prescription_id,
            "rx_number": item.prescription.rx_number if item.prescription else "",
            "product_id": product.id,
            "product": f"{product.name} {product.strength or ''}".strip(),
            "quantity": item.quantity,
            "dosage_instructions": sig.shown(item.dosage_instructions),
            "icd10_code": item.icd10_code or "",
            "repeats_allowed": item.repeats_allowed,
            "repeats_used": item.repeats_used,
            "repeats_left": max(0, (item.repeats_allowed or 0) - (item.repeats_used or 0)),
            "repeat_interval_days": item.repeat_interval_days or 30,
            "due": due,
            "days_overdue": max(0, days),
            "value": worth,
            # Whether it can go out today. "Could not be supplied" is the one
            # loss the pharmacy causes itself, and the counter is where it is
            # noticed in time to order rather than a month later in a report.
            "can_supply": can_supply,
            "supply_says": supply_says,
            #: Unexpired units in the batches at hand, not the product's own
            #: count — the two disagree, and this is the one dispensing obeys.
            "on_hand": on_shelf,
        })

    return {
        "patient_id": patient_id,
        "due": len(out),
        "value": round(value, 2),
        "overdue": sum(1 for r in out if r["days_overdue"] > 0),
        "overdue_value": round(overdue_value, 2),
        "cannot_supply": sum(1 for r in out if r["can_supply"] is False),
        "quantity_unknown": sum(1 for r in out if r["can_supply"] is None),
        "items": out,
    }


@router.get("/repeats/call-sheet")
def repeats_call_sheet(within_days: int = 14, overdue_only: bool = False,
                limit: int = 200, db: Session = Depends(get_db)):
    """Chronic patients whose repeat is due or overdue.

    Chronic scripts are the reliable revenue and the reliable adherence risk at
    the same time: a patient who has not collected is a patient not taking their
    medicine. Knowing who is due is worth more than any marketing campaign,
    because these are people who have already chosen the pharmacy.

    TWO QUERIES, AND WHY NOT ONE.

    This fetched `limit * 2` rows, summed THOSE, and said in a comment that the
    totals were "over everything due, not over the page". They were not: at
    CareXpress 3,789 repeats are due and it read four hundred, so the repeat
    book reported as worth a tenth of itself and the overdue value as nought.

    Reading all 3,789 with their patients and products fixes the figures and
    costs six seconds, which is not a page. So the page is one query for the
    rows somebody can actually see, and the totals are one aggregate over
    everything due - which the database answers without sending any of it.
    """
    from ..models import PrescriptionItem

    today = date.today()
    horizon = today + __import__("datetime").timedelta(days=max(0, within_days))

    def due_lines(q):
        """The repeats this page is about, however they are being counted.

        The draft filter is in SQL and not in the loop, because the totals are
        now counted by the database and the two must select the same rows or
        the figures above the list stop describing the list."""
        q = q.filter(PrescriptionItem.next_repeat_date.isnot(None),
                     PrescriptionItem.next_repeat_date <= horizon,
                     PrescriptionItem.repeats_used
                     < PrescriptionItem.repeats_allowed,
                     Prescription.status != "draft")
        if overdue_only:
            q = q.filter(PrescriptionItem.next_repeat_date < today)
        return q

    # ---- the figures, over everything due -------------------------------
    #
    # A unit's price is the pack price over the pack size, exactly as
    # `Product.per_unit` computes it. `case` rather than `greatest`, which is
    # Postgres only and this also runs on SQLite.
    pack = case((Product.units_per_pack > 1, Product.units_per_pack), else_=1)
    worth = (func.coalesce(PrescriptionItem.quantity, 0)
             * func.coalesce(Product.unit_price, 0.0) / pack)
    shelf = func.coalesce(Product.quantity_on_hand, 0)
    #: Short on the shelf. A line that never said how much is NOT short - see
    #: services/repeat_supply - so it is counted on its own below.
    short = and_(PrescriptionItem.quantity.isnot(None), shelf < PrescriptionItem.quantity)
    overdue_now = PrescriptionItem.next_repeat_date < today

    totals = due_lines(
        db.query(
            func.count(PrescriptionItem.id),
            func.sum(case((overdue_now, 1), else_=0)),
            func.coalesce(func.sum(worth), 0.0),
            func.coalesce(func.sum(case((overdue_now, worth), else_=0.0)), 0.0),
            func.sum(case((short, 1), else_=0)),
            func.sum(case((PrescriptionItem.quantity.is_(None), 1), else_=0)),
            func.coalesce(func.sum(case((short, worth), else_=0.0)), 0.0),
        )
        .join(Prescription, Prescription.id == PrescriptionItem.prescription_id)
        .outerjoin(Product, Product.id == PrescriptionItem.product_id)
    ).one()
    (total_due, overdue_count, due_value, overdue_value,
     cannot_supply, quantity_unknown, blocked_value) = totals

    # ---- and the page, which is the part anybody reads ------------------
    #
    # Every relation this loop reads, fetched with the rows rather than one at
    # a time. It was 486 queries for 200 people - the prescription per line,
    # the patient per prescription, the product per line, which is half a
    # second on SQLite and the better part of a minute against a hosted
    # database, and was the whole reason this page felt broken.
    #
    # Ordered by the date alone, which IS "overdue first, then soonest": every
    # date before today sorts before every date after it.
    rows = due_lines(
        db.query(PrescriptionItem)
        .join(Prescription, Prescription.id == PrescriptionItem.prescription_id)
        .options(
            joinedload(PrescriptionItem.prescription)
            .joinedload(Prescription.patient),
            joinedload(PrescriptionItem.product),
        )
    ).order_by(PrescriptionItem.next_repeat_date).limit(limit).all()

    shown = []
    for item in rows:
        rx = item.prescription
        due = item.next_repeat_date
        overdue = due < today
        patient = rx.patient if rx else None
        # A LINE THAT NEVER SAID HOW MUCH IS NOT A LINE WE CANNOT FILL.
        # This was `product.quantity_on_hand >= item.quantity` with no guard,
        # and 3,642 of the 3,789 lines this page picks up at CareXpress carry
        # no quantity - they were loaded from the old system, whose export had
        # no such column. So the page threw on its first row and never drew at
        # all. See services/repeat_supply.
        supply, supply_says = repeat_supply.judge(
            item.product.quantity_on_hand if item.product else 0,
            item.quantity)
        shown.append({
            "prescription_id": rx.id if rx else None,
            "rx_number": rx.rx_number if rx else "",
            "item_id": item.id,
            "patient_id": rx.patient_id if rx else None,
            "patient_name": (f"{patient.first_name} {patient.last_name}".strip()
                             if patient else ""),
            "patient_phone": patient.phone if patient else "",
            "product_id": item.product_id,
            "product": item.product.name if item.product else "",
            "quantity": item.quantity,
            "supply_days": item.supply_days,
            "repeats_used": item.repeats_used,
            "repeats_allowed": item.repeats_allowed,
            "repeats_left": max(0, item.repeats_allowed - item.repeats_used),
            "due_on": due,
            "days_overdue": (today - due).days if overdue else 0,
            "overdue": overdue,
            "in_stock": item.product.quantity_on_hand if item.product else 0,
            "can_supply": supply,
            "supply_says": supply_says,
            # What this one repeat is worth if the patient comes in for it.
            # A call sheet without it is a list of names; with it, it is a list
            # of names in the order worth telephoning.
            "value": round(item.product.per_unit() * (item.quantity or 0), 2)
                     if item.product else 0.0,
            "cost": round(item.product.unit_cost() * (item.quantity or 0), 2)
                    if item.product else 0.0,
        })

    return {
        "as_at": today,
        "within_days": within_days,
        "count": len(shown),
        "overdue": int(overdue_count or 0),
        # Totals are over everything due, not over the page - and now they
        # really are: they are counted by the database over the same rows the
        # page is drawn from, rather than summed out of the first four hundred.
        "total_due": int(total_due or 0),
        "due_value": round(float(due_value or 0.0), 2),
        "overdue_value": round(float(overdue_value or 0.0), 2),
        # Repeats we could not fill today even if the patient walked in. This
        # is the one on the list the pharmacy loses by its own doing.
        "cannot_supply": int(cannot_supply or 0),
        # SAID, NOT HIDDEN. These are repeats the page cannot judge at all,
        # and a screen that quietly leaves them out of both sides is a screen
        # whose two numbers do not add up to its own list.
        "quantity_unknown": int(quantity_unknown or 0),
        "blocked_value": round(float(blocked_value or 0.0), 2),
        "items": shown,
    }


@router.get("/repeats/performance")
def repeats_performance(days: int = 30, db: Session = Depends(get_db)):
    """How much of its own repeat book the pharmacy is actually keeping.

    The number nobody can read off a takings report, because a repeat that was
    not filled leaves no record anywhere — the patient simply goes elsewhere
    next month and the line stops appearing.
    """
    return repeat_performance.performance(db, days=days)


@router.get("/repeats/overdue")
def repeats_overdue(limit: int = 200, late_by: int = 3,
                    db: Session = Depends(get_db)):
    """Who is late on a medicine they collect regularly, repeat recorded or not.

    THE SCREEN THAT HAD NOTHING TO SHOW. Everything else on this page is fed
    by `repeats_allowed`, a number typed at the counter on four script lines
    in every thousand - so the repeat book was truthfully, permanently empty
    while a quarter of a million dispensings sat in the same database saying
    exactly who collects what and how often.

    Read rather than recorded, and said so on the row: this is worth a phone
    call, not a fact. Nothing here writes a repeat or texts a patient.
    """
    return {"rows": repeat_habit.overdue(db, limit=limit, late_by=late_by),
            **repeat_habit.summary(db)}


@router.get("/repeats/churn")
def prescription_churn(days: int = 90, db: Session = Depends(get_db)):
    """Who was a regular and stopped coming, and what that costs a month.

    The one number a takings report cannot contain: everybody it counts is
    somebody who came. The people who stopped leave no record at all, which is
    exactly why a pharmacy loses a patient a week for a year and concludes the
    economy is bad.
    """
    return churn.churn(db, days=days)


@router.get("/repeats/churn/therapies")
def therapy_churn(days: int = 90, db: Session = Depends(get_db)):
    """Which medicines patients stopped taking, rather than which patients left."""
    return churn.chronic_churn(db, days=days)


@router.get("/repeats/weekly")
def repeats_weekly(weeks: int = 8, db: Session = Depends(get_db)):
    """How many repeats were filled each week, and what they were worth.

    A week is the unit a pharmacy orders in and staffs to. A day is too short —
    a repeat due on a Saturday is collected on the Monday, and the daily chart
    shows a hole and a spike where nothing went wrong.
    """
    return {"weeks": repeat_performance.weekly(db, weeks=weeks)}


@router.get("/repeats/daily")
def repeats_daily(days: int = 14, db: Session = Depends(get_db)):
    """What the repeat book is worth day by day, either side of today."""
    return {"days": repeat_performance.daily(db, days=days)}


# ---------------------------------------------------------------------------
# Alter script
# ---------------------------------------------------------------------------

def _remove_line(db: Session, rx, item, reason: str, user, commit: bool = True):
    """Take a line off a captured script, and undo what it did.

    A LINE THAT HAS GONE OUT CAN STILL COME OFF, and that is the change.
    The old rule was "only a line that has done nothing yet", which sounds
    careful and in practice refused the commonest correction there is: the
    wrong medicine keyed onto a script that has since been dispensed. A
    counter told to reverse a real dispensing to delete a line it should
    never have had does neither, and keeps a script that says something
    untrue.

    So the line goes AND WHAT IT DID IS UNDONE, in the order the records
    were written: the stock goes back on the shelf as its own movement, the
    unpaid bill is written again from the lines left on it, a promise of
    stock the patient was waiting for is cancelled with the reason, and the
    dispensing rows go with the line they name. All of it under one reason
    and one name, as a `ScriptChange` apiece.

    TWO THINGS STILL REFUSE, and both name the way out rather than the rule:
    the controlled register, which is corrected by a signed entry and not by
    deleting its subject; and a sale somebody has already PAID, because
    money that has changed hands is not rewritten behind the counter.

    `script_changes` is kept and DETACHED rather than deleted. The record of
    what somebody did to a line has to outlive the line, or removal becomes
    the one alteration that erases its own history.
    """
    from ..models import (Dispensing, OwedItem, PrescriptionItem,
                          PriceOverride, RegisterEntry, RepeatRequest,
                          SaleItem, ScriptChange)

    # A SCRIPT WITH NO MEDICINES ON IT IS NOT A SCRIPT. Signposted rather than
    # simply refused: there is a right way to get rid of the whole thing.
    left = (db.query(PrescriptionItem)
            .filter(PrescriptionItem.prescription_id == rx.id).count())
    if left <= 1:
        raise HTTPException(
            status_code=400,
            detail="This is the only medicine on the script. Void the whole "
                   "script rather than emptying it.")

    name = item.product.name if item.product else f"#{item.product_id}"

    # THE CONTROLLED REGISTER IS NOT OURS TO EDIT.
    #
    # Everything else below is a record this pharmacy keeps and can put
    # right. A register entry is a page an inspector reads, and the way to
    # correct one is a correcting entry signed by a pharmacist, not a row
    # that stops existing. The one refusal here that is a law rather than a
    # habit, and it says which.
    if db.query(RegisterEntry).filter(
            RegisterEntry.prescription_item_id == item.id).first():
        raise HTTPException(
            status_code=400,
            detail=f"{name} is written into the controlled register, so the "
                   "line cannot be taken off - the register is corrected by "
                   "a signed entry, not by deleting the one it refers to.")

    # HOW MUCH OF IT ACTUALLY WENT OUT. Summed, not counted: a line
    # dispensed in two parts has two rows and the patient has the sum.
    gone = sum((d.quantity or 0) for d in (item.dispensings or []))

    # WHAT THE TILL WAS TOLD, AND WHETHER ANYBODY HAS PAID IT YET.
    #
    # THIS USED TO REFUSE THE MOMENT A SALE LINE EXISTED, which is to say
    # the moment anything had been dispensed at all - so the one correction
    # a counter reaches for after a mis-keyed script, taking the wrong
    # medicine off it, was refused on every script that had done its job.
    # Reported at the counter on 31 December 2026 as "when i delete a line
    # of medicine it says Already dispensed, this line cannot be removed".
    #
    # A sale nobody has paid is a bill still being written, and a line comes
    # off it the way a line comes off any bill: it goes, and the total is
    # worked out again from what is left. A sale that HAS been paid is money
    # that changed hands, and rewriting its total behind the counter is the
    # one thing this correction must never do - so that case is refused, and
    # it names the invoice and the way out instead of the rule.
    billed = (db.query(SaleItem)
              .filter(SaleItem.prescription_item_id == item.id).all())
    settled = [db.get(Sale, b.sale_id) for b in billed if b.sale_id]
    settled = [sale for sale in settled
               if sale is not None and (sale.status or "") == "paid"]
    if settled:
        where = ", ".join(sorted({s.sale_number or f"#{s.id}"
                                  for s in settled}))
        raise HTTPException(
            status_code=400,
            detail=f"{name} was paid for on {where}, so it cannot be taken "
                   "off the script - the money has changed hands. Credit "
                   "that line at the till first and it will come off.")

    quantity = item.quantity

    # The history survives the line it is about.
    (db.query(ScriptChange)
       .filter(ScriptChange.prescription_item_id == item.id)
       .update({"prescription_item_id": None}, synchronize_session=False))
    db.add(ScriptChange(
        prescription_id=rx.id, prescription_item_id=None,
        field="removed", old_value=f"{name} x{quantity}", new_value="",
        reason=reason, changed_at=datetime.utcnow(), changed_by_id=user.id))

    # WHAT PHYSICALLY LEFT THE SHELF GOES BACK ON IT.
    #
    # The same correction the swap below makes, for the same reason: the
    # register of movements has to end up agreeing with the shelf, and the
    # way to make it agree is to move the stock, not to refuse. Written as
    # its own movement naming this script, so the count is explained.
    if gone and item.product is not None:
        helpers.move_stock(
            db, item.product, gone, "adjustment", user.id,
            reference=rx.rx_number, prescription_id=rx.id,
            reason_code="script_altered",
            notes=(f"Back on the shelf: {name} x{gone} was taken off "
                   f"{rx.rx_number or 'this script'}. {reason}"))
        db.add(ScriptChange(
            prescription_id=rx.id, prescription_item_id=None,
            field="dispensing_removed", old_value=f"{name} x{gone}",
            new_value="", reason=reason, changed_at=datetime.utcnow(),
            changed_by_id=user.id))

    # THE BILL IS WRITTEN AGAIN FROM WHAT IS LEFT ON IT, never patched by a
    # subtraction: a total arrived at by taking figures away drifts from the
    # lines under it the first time one of them is rounded.
    for row in billed:
        db.delete(row)
    db.flush()
    for sale in {b.sale_id for b in billed if b.sale_id}:
        bill = db.get(Sale, sale)
        if bill is None:
            continue
        rest = db.query(SaleItem).filter(SaleItem.sale_id == bill.id).all()
        bill.total = round(sum(float(r.line_total or 0) for r in rest), 2)
        bill.subtotal = round(sum(float(r.line_total or 0)
                                  / (1 + float(r.vat_rate or 0)) for r in rest), 2)
        bill.vat_amount = round(bill.total - bill.subtotal, 2)

    # THE PATIENT IS NO LONGER OWED SOMETHING THAT IS NOT ON THE SCRIPT.
    # Cancelled with the reason rather than deleted: somebody was promised
    # this medicine, and that promise being withdrawn is itself a fact.
    for owed in db.query(OwedItem).filter(
            OwedItem.prescription_item_id == item.id).all():
        owed.status = "cancelled"
        owed.cancelled_reason = reason[:200]
        owed.prescription_item_id = None

    # THE DISPENSING ROWS GO WITH THE LINE THEY NAME. `prescription_item_id`
    # is NOT NULL on a dispensing, so there is no detaching it: the supply
    # has been undone above - the stock is back and the bill is rewritten -
    # and what is left would be a row pointing at a line that is gone.
    #
    # One at a time through the session rather than a bulk `delete()`: a
    # bulk delete leaves the rows in the identity map, and `item` holds them
    # in `item.dispensings`, so the flush that follows would try to write
    # them back. See the SAWarning that cost an afternoon in payables.
    for supplied in list(db.query(Dispensing)
                         .filter(Dispensing.prescription_item_id == item.id)
                         .all()):
        db.delete(supplied)

    # A repeat of a line that is going away means nothing, and the column
    # cannot be nulled.
    (db.query(RepeatRequest)
       .filter(RepeatRequest.prescription_item_id == item.id)
       .delete(synchronize_session=False))
    (db.query(PriceOverride)
       .filter(PriceOverride.prescription_item_id == item.id)
       .update({"prescription_item_id": None}, synchronize_session=False))

    db.delete(item)
    stamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    said = (f"removed {name} x{quantity}"
            + (f", {gone} back on the shelf" if gone else ""))
    rx.notes = (f"{rx.notes}\n[{stamp}] {user.full_name} removed "
                f"{name} x{quantity}"
                f"{f' and put {gone} back on the shelf' if gone else ''}. "
                f"Reason: {reason}").strip()
    if commit:
        db.commit()
    return {"altered": True, "removed": True, "rx_number": rx.rx_number,
            "changes": [said],
            "by": user.full_name, "note": rx.notes.splitlines()[-1]}


#: WHAT A FUNDER WAS TOLD, as opposed to what is ours alone.
#:
#: A claim carries the medicine, how much of it, and what it cost. It does not
#: carry the directions, the days of supply, or - on these funders - a
#: diagnosis corrected after the fact. Changing one of these three means the
#: record the funder is holding no longer describes the dispensing; changing
#: anything else means it still does.
_TOLD_THE_FUNDER = {"product_id", "quantity", "unit_price_override"}


def _claim_to_amend(db: Session, item) -> dict | None:
    """The claim a funder is still holding for this line, if there is one.

    Reached through the DISPENSING, because a claim belongs to a sale and a
    sale belongs to a dispensing - the script itself has no claim. Returns
    what the counter needs to decide, never sends anything: a funder call can
    take a minute, and an alteration must not sit behind one.
    """
    sale_ids = {d.sale_id for d in (item.dispensings or []) if d.sale_id}
    if not sale_ids:
        return None
    claim = (db.query(Claim)
               .filter(Claim.sale_id.in_(sale_ids),
                       # HELD BY THE FUNDER, AND ONLY THAT. A rejected claim
                       # is held by nobody and a reversed one has been given
                       # back, so neither has anything to correct - offering
                       # to amend either would file an amendment against a
                       # claim number the funder no longer recognises.
                       Claim.status.in_(("APPROVED", "PARTIAL", "DEFERRED",
                                         "SUBMITTED")),
                       Claim.reversed_at.is_(None),
                       Claim.claim_number.isnot(None))
               .order_by(Claim.id.desc()).first())
    if claim is None or not (claim.claim_number or "").strip():
        return None
    aid = db.get(MedicalAid, claim.medical_aid_id) if claim.medical_aid_id else None
    return {"claim_id": claim.id, "claim_number": claim.claim_number,
            "status": claim.status, "sale_id": claim.sale_id,
            "funder": getattr(aid, "name", "") or "the medical aid",
            "amount_claimed": float(claim.amount_claimed or 0)}


@router.post("/prescriptions/{rx_id}/amend-claim")
def amend_claim(rx_id: int, claim_id: int = Body(...),
                reason: str = Body(default=""),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                _grant=Depends(require_step_up("script.alter"))):
    """Tell the funder what the script says NOW, under the same claim.

    Their section 6.5: the same endpoint, transaction type AM, and the
    original claim number carried in `transactionLink`. What goes is the claim
    as it SHOULD have been - every line that is staying, with the corrected
    details - because their record format has no way to express a difference.

    WHY AN AMENDMENT RATHER THAN A REVERSAL AND A NEW CLAIM. Reversing leaves
    two documents at the funder for one dispensing and a window in between
    where a pharmacy that has handed over medicine is owed nothing for it.
    One message, linked to the original, leaves one record that is true.

    The script keeps its number throughout. A correction is the same
    dispensing described properly, and renumbering it would tell the funder a
    second thing happened.
    """
    from ..services import claim_switch

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=404, detail="That claim is not on file.")
    # THE ORIGINAL NUMBER, READ BEFORE THE SEND. `claim_switch.send` updates
    # the row in place with whatever comes back, so reading it afterwards can
    # name the amendment rather than the thing being amended.
    original = (claim.claim_number or "").strip()
    if not original:
        raise HTTPException(
            status_code=400,
            detail="That claim has no number from the funder, so there is "
                   "nothing for an amendment to point at. It was never "
                   "accepted - send it as a new claim instead.")
    if claim.reversed_at is not None:
        raise HTTPException(
            status_code=400,
            detail="That claim was reversed, so the funder is not holding it "
                   "any more and there is nothing to correct.")
    sale = db.get(Sale, claim.sale_id)
    patient = db.get(Patient, claim.patient_id)
    if sale is None or patient is None:
        raise HTTPException(status_code=400,
                            detail="The sale behind that claim is not on file.")

    out = claim_switch.send(db, sale, patient, claim, user=user,
                            correcting=original)
    if out is None:
        raise HTTPException(
            status_code=400,
            detail="There is no switch configured for that medical aid, so "
                   "the amendment cannot be sent. The correction is on the "
                   "script either way.")
    stamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    rx.notes = (f"{rx.notes}\n[{stamp}] {user.full_name} sent an amendment "
                f"for claim {original}: {out.get('status') or 'sent'}."
                + (f" {reason.strip()}" if reason.strip() else "")).strip()
    db.commit()
    return {"amended": True, "amending": original, "rx_number": rx.rx_number,
            **out}


class ReviseLine(BaseModel):
    """One row of the console's table, as the dispenser has it now."""
    #: The script line this row came from, where it came from one. Absent on
    #: a medicine the dispenser has just added.
    item_id: int | None = None
    product_id: int
    quantity: int
    dosage_instructions: str | None = None
    icd10_code: str | None = None
    supply_days: int | None = None
    no_claim: bool = False
    #: What the funder is billed instead of this medicine, where it is billed
    #: as its ingredients. See `models.ClaimComponent`.
    #:
    #: THE SAME SHAPE THE CREATE PATH TAKES, deliberately. `_bill_as_components`
    #: reads `.product_id`, `.quantity` and `.amount` off whatever it is given,
    #: so a second declaration here would be a second thing to keep in step
    #: with it - and the half that drifted would be the half nobody runs.
    components: list[schemas.ClaimComponentIn] = Field(default_factory=list)


@router.post("/prescriptions/{rx_id}/revise")
def revise_script(rx_id: int, lines: list[ReviseLine] = Body(...),
                  reason: str = Body(default="Corrected at the counter"),
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  _grant=Depends(require_step_up("script.alter"))):
    """The whole script, as the counter has just corrected it, in one call.

    WHY THIS EXISTS AND `/alter` WAS NOT ENOUGH

    Reversing a claim brings the script straight back to the console so the
    person who got it wrong can fix it while the patient is still standing
    there. That is the whole reason reversal is offered from the console at
    all. But the console was only ever able to write ONE kind of correction
    back: a swapped medicine. A changed quantity, changed directions, a
    corrected diagnosis and - worst - an ADDED medicine were held on the
    screen, shown to the dispenser, and never sent. `Dispense.tsx` then
    joined the screen to the script by product and dispensed the script's own
    figures, so the second claim went out carrying the first claim's lines.

    Measured on production, 16 December 2026: **250 claims reversed since 14
    November, 175 scripts behind them, and `script_changes` holds 40 rows in
    total - of which nought are a quantity, a direction, a diagnosis or a
    supply day.** A month of people correcting things at a counter, and one
    medicine swap reached a script.

    AND WHY IT IS ONE CALL RATHER THAN A LOOP OVER `/alter`

    `require_step_up` issues a FRESH, SINGLE-USE grant. Correcting three
    lines through `/alter` is three codes typed with a patient waiting, which
    is the opposite of the thing being asked for - "the system is not helping
    them do their shortcuts when they want to rectify mistakes fast". One
    revision of one script is one decision and takes one authorisation.

    WHAT IT DELIBERATELY WILL NOT DO

    It refuses outright if anything on the script has already gone out. With
    nothing dispensed there is no register to contradict, no stock to put
    back and no claim the funder is holding - which is exactly the state a
    reversal leaves, and exactly why this can be a single simple call. A
    script that HAS supplied something is a different and much more careful
    job, and `/alter` is that job: it corrects one line at a time, moves the
    stock when the medicine changes, refuses a quantity below what has gone,
    and raises an amendment where the funder was told something untrue. This
    endpoint sends people there rather than growing a second, shallower copy
    of those rules.
    """
    from ..models import PrescriptionItem, ScriptChange
    from ..services import sig
    from .prescriptions_router import _bill_as_components

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if rx.status == "draft":
        raise HTTPException(
            status_code=400,
            detail="This is still a draft - edit it rather than revising it.")
    if not reason.strip():
        raise HTTPException(status_code=400, detail="A revision needs a reason.")
    if not lines:
        raise HTTPException(status_code=400,
                            detail="A revision needs at least one line.")

    held = {i.id: i for i in (rx.items or [])}
    # A SCRIPT THAT HAS ALREADY SUPPLIED SOMETHING USED TO BE REFUSED HERE,
    # AND THAT REFUSAL IS GONE.
    #
    # It said: medicine left the shelf, the register says so, and rewriting
    # the script as a whole would contradict a record that is already
    # written. The first half was true and the conclusion did not follow.
    # What contradicts the register is a NAIVE rewrite - the loop below
    # reassigning `line.product_id` and moving no stock - and the answer to
    # that is to correct the line carefully, which `_correct_one_line` has
    # known how to do all along: put the medicine that was recorded as
    # leaving back on the shelf, take the one that actually left off it,
    # correct the sale line, and raise the funder's copy.
    #
    # With the refusal in place there was no route at all. The console fell
    # back to copying the table onto a NEW script - which it could not do
    # either when the medicines were among the ones already dispensed, so it
    # ended at "AMOXICILLIN, SALBUTAMOL, DICLOFENAC have already been
    # dispensed on RX261100005, so nothing was dispensed now", photographed
    # at the counter on 31 December 2026 with the verdict "script altering
    # is not working at all". The dispenser was correcting one line of a
    # script the pharmacy had already handed over, which is the ordinary
    # reason to correct a script.
    #
    # So the question is now asked PER LINE, in the loop below, and only of
    # the thing that genuinely cannot change: a quantity below what has gone.
    wanted = [l.product_id for l in lines]
    catalogue = {p.id: p for p in db.query(Product)
                 .filter(Product.id.in_(wanted)).all()}
    for want in wanted:
        if want not in catalogue:
            raise HTTPException(status_code=404,
                                detail=f"Product {want} not found")

    changes: list[str] = []
    stamp = datetime.utcnow()
    #: Lines whose correction changed something the FUNDER was told, so the
    #: claim question is asked once at the end. See `_TOLD_THE_FUNDER`.
    told: list = []

    def record(item_id, field, old_value, new_value):
        db.add(ScriptChange(
            prescription_id=rx.id, prescription_item_id=item_id, field=field,
            old_value=str(old_value if old_value not in (None, "") else ""),
            new_value=str(new_value if new_value not in (None, "") else ""),
            reason=reason.strip(), changed_at=stamp, changed_by_id=user.id))

    for row in lines:
        product = catalogue[row.product_id]
        policy = schedule_policy.policy_for(product.schedule)
        if policy.route == "prohibited":
            raise HTTPException(
                status_code=400,
                detail=f"{product.name} is "
                       f"{schedule_policy.code_for(product.schedule)} and "
                       f"cannot be prescribed here.")
        if row.quantity is not None and row.quantity <= 0:
            raise HTTPException(status_code=400,
                                detail=f"{product.name}: quantity must be "
                                       f"positive.")
        diagnosis = (row.icd10_code or "").strip().upper()

        line = held.get(row.item_id) if row.item_id else None
        # A ROW THAT NAMES NO LINE IS STILL NOT A NEW MEDICINE IF THE SCRIPT
        # ALREADY HOLDS THAT PRODUCT.
        #
        # This trusted `item_id` alone, and a client that had lost its ids -
        # which `Dispense.tsx` does on a script it has only just created,
        # because `adoptIds` is a React state update and the walk reads the
        # snapshot - sent every row as an addition. The script got a second
        # copy of every line, and a USD 1.00 script was claimed as USD 2.00.
        # Found at the counter on 16 December 2026, hours after 1.8.218.
        #
        # Matching by product is what the rest of this console does
        # everywhere and is safe here for the same reason: `addItem` refuses
        # a second row for one medicine, so a product names at most one line.
        # The client was fixed too; this is the half that means no client can
        # do it again.
        if line is None:
            line = next((l for l in held.values()
                         if l.product_id == product.id), None)
        # THE DIRECTIONS ARE EXPANDED ONCE, NOT ON EVERY SAVE.
        #
        # `sig.expand` is NOT idempotent, and the book is why: this
        # pharmacy's own `10ml` expands to "take 10ml (two medicine
        # spoons)", so the expansion CONTAINS ITS OWN TRIGGER. Run over
        # text that has already been expanded it finds `10ml` again and
        # prepends another "TAKE" and appends another "(TWO MEDICINE
        # SPOONS)". A label came off a roll at Chinamano reading
        #
        #     TAKE TAKE TAKE 10ML (TWO MEDICINE SPOONS) (TWO MEDICINE
        #     SPOONS) BY MOUTH THREE TIMES A DAY
        #
        # on a bottle a patient took home. Twelve of this pharmacy's codes
        # re-trigger themselves - 5, 10, 5ml, 15ml and the rest - so this
        # is the ordinary case for a liquid, not a corner.
        #
        # The console sends back the text it was given, which is already
        # expanded. So an unchanged string is LEFT ALONE, and only text a
        # dispenser actually altered is put through the book. That is also
        # the only reading that can tell them apart: expanded text is
        # indistinguishable from shorthand to anything but a comparison
        # with what is stored.
        said = row.dosage_instructions
        if said is None:
            directions = None
        elif line is not None and str(said) == (line.dosage_instructions or ""):
            directions = line.dosage_instructions
        else:
            directions = sig.expand(db, said or "", user_id=user.id,
                                    branch_id=getattr(user, "branch_id", None))
        if line is None:
            # A MEDICINE THE SCRIPT HAS NEVER HELD. Until now the console
            # refused this with "a medicine cannot be added to a script that
            # is already finished", which was true of the endpoints that
            # existed and false about what the counter needed. Nothing has
            # gone out, so adding a line here is no different from having
            # captured it in the first place.
            line = PrescriptionItem(
                prescription_id=rx.id, product_id=product.id,
                dosage_instructions=directions or "", quantity=row.quantity,
                repeats_allowed=0, repeats_used=0,
                icd10_code=diagnosis, supply_days=row.supply_days,
                no_claim=bool(row.no_claim))
            db.add(line)
            db.flush()
            held[line.id] = line
            changes.append(f"{product.name} added")
            record(line.id, "line added", "", product.name)
            _bill_as_components(db, line, row.components, user)
            continue

        # A LINE THAT HAS GONE OUT IS CORRECTED, NOT ASSIGNED.
        #
        # Everything below this is a plain field assignment, which is right
        # for a script sitting on the worklist and wrong the moment medicine
        # has left the shelf: swapping `line.product_id` on a dispensed line
        # would leave the stock count naming a medicine the patient never
        # received. `_correct_one_line` is the careful version - it moves the
        # stock both ways, corrects the sale line, and refuses a quantity
        # below what has already gone - and it is the same code `/alter` and
        # `/correct` run, so the three cannot drift apart.
        if sum((d.quantity or 0) for d in (line.dispensings or [])):
            said, written, moved = _correct_one_line(
                db, rx, line,
                quantity=row.quantity,
                dosage_instructions=directions,
                icd10_code=diagnosis if row.icd10_code is not None else None,
                supply_days=row.supply_days,
                product_id=product.id if product.id != line.product_id else None,
                reason=reason.strip(), user=user)
            for written_row in written:
                db.add(written_row)
            changes.extend(f"{product.name}: {one}" for one in said)
            if _TOLD_THE_FUNDER & set(moved):
                told.append(line)
            if bool(row.no_claim) != bool(line.no_claim):
                changes.append(f"{product.name} "
                               + ("taken off the aid" if row.no_claim
                                  else "put back on the aid"))
                record(line.id, "no_claim", line.no_claim, row.no_claim)
                line.no_claim = bool(row.no_claim)
            _bill_as_components(db, line, row.components, user)
            continue

        if line.product_id != product.id:
            was = line.product.name if line.product else f"#{line.product_id}"
            changes.append(f"medicine {was} to {product.name}")
            record(line.id, "product_id", was, product.name)
            line.product_id = product.id
            # A PRICE AGREED FOR THE OTHER MEDICINE IS NOT A PRICE FOR THIS
            # ONE - the same rule `/alter` states at greater length.
            if line.unit_price_override is not None:
                record(line.id, "unit_price_override",
                       line.unit_price_override, "")
                line.unit_price_override = None
                changes.append("agreed price cleared with the swap")
        if row.quantity is not None and row.quantity != line.quantity:
            changes.append(f"{product.name} quantity {line.quantity} to "
                           f"{row.quantity}")
            record(line.id, "quantity", line.quantity, row.quantity)
            line.quantity = row.quantity
        if directions is not None and directions != (
                line.dosage_instructions or ""):
            changes.append(f"{product.name} directions changed")
            record(line.id, "dosage_instructions", line.dosage_instructions,
                   directions)
            line.dosage_instructions = directions
        if row.icd10_code is not None and diagnosis != (line.icd10_code or ""):
            changes.append(f"{product.name} diagnosis "
                           f"{line.icd10_code or 'none'} to {diagnosis}")
            record(line.id, "icd10_code", line.icd10_code, diagnosis)
            line.icd10_code = diagnosis
        if row.supply_days is not None and row.supply_days != line.supply_days:
            changes.append(f"{product.name} supply days {line.supply_days} to "
                           f"{row.supply_days}")
            record(line.id, "supply_days", line.supply_days, row.supply_days)
            line.supply_days = row.supply_days
        if bool(row.no_claim) != bool(line.no_claim):
            changes.append(f"{product.name} "
                           + ("taken off the aid" if row.no_claim
                              else "put back on the aid"))
            record(line.id, "no_claim", line.no_claim, row.no_claim)
            line.no_claim = bool(row.no_claim)
        # HOW IT IS BILLED, EVERY TIME. An empty list means "bill this as
        # itself", which is how a dispenser takes the ingredients off again,
        # so this is not guarded by a difference test.
        _bill_as_components(db, line, row.components, user)

    if not changes:
        return {"revised": False, "rx_number": rx.rx_number,
                "reason": "Nothing on the script was different."}

    rx.notes = (f"{rx.notes}\n[{stamp:%Y-%m-%d %H:%M}] {user.full_name} "
                f"revised {rx.rx_number or 'this script'}: "
                f"{'; '.join(changes)}. Reason: {reason.strip()}").strip()
    # A FUNDER MAY NOW BE HOLDING SOMETHING THAT IS NO LONGER TRUE, and the
    # console offers to put it right rather than sending it on the way past -
    # an amendment is a message to a medical aid about money, and it is the
    # counter's to send. Null on every ordinary revision, which is most.
    owing = None
    for line in told:
        owing = _claim_to_amend(db, line)
        if owing:
            break
    db.commit()
    return {"revised": True, "rx_number": rx.rx_number, "changes": changes,
            "by": user.full_name, "note": rx.notes.splitlines()[-1],
            "claim_to_amend": owing}


def _correct_one_line(db: Session, rx, item, *, quantity=None,
                      dosage_instructions=None, icd10_code=None,
                      supply_days=None, product_id=None, reason: str,
                      user) -> tuple[list, list, list]:
    """One line of a script, corrected. Nothing is committed and nothing is
    written to the script's notes - both belong to the correction as a
    whole, and a correction can be more than one line.

    WHY THIS IS A FUNCTION AND NOT THE ENDPOINT IT USED TO BE.

    There were two ways to correct a script and neither did the job. `/alter`
    knew every rule about a line that has already supplied something - move
    the stock when the medicine changes, refuse a quantity below what has
    gone, raise the funder's copy - and could only ever do ONE line, behind
    one single-use code. `/revise` took the whole table in one call and
    refused outright the moment anything on the script had gone out.

    So a dispenser correcting three lines of a dispensed script had no route
    at all: one code per line through the first, or a flat refusal from the
    second. Reported from the counter on 31 December 2026, in those words -
    "script altering is not working at all".

    The rules live here, once. `/alter` is one line through them and
    `/correct` is a list, and both spend exactly one authorisation.

    WHAT A LINE THAT HAS ALREADY GONE OUT STILL ALLOWS.

    One thing genuinely cannot change: the QUANTITY, below what has already
    gone. Seven cannot have been dispensed against a line for five, and that
    is refused here naming the figure.

    Everything else is corrected on a dispensed line as freely as on any
    other. The MEDICINE is answered rather than refused - the stock moves
    back and forth below, the sale line is corrected to name what actually
    left, and `_claim_to_amend` raises the funder's copy. The directions, the
    diagnosis, the days of supply and a quantity RAISED are ours alone and
    touch nothing the shelf or a funder is holding. Taking the line off
    altogether is `_remove_line`, which undoes what it did.

    Returns `(changes, recorded, touched)`: what to say, the `ScriptChange`
    rows to add, and which fields moved - the last so the caller can ask the
    funder question of what was actually touched.
    """
    gone = sum((d.quantity or 0) for d in (item.dispensings or []))
    if gone and quantity is not None and quantity < gone:
        raise HTTPException(
            status_code=400,
            detail=f"{item.product.name}: {gone} already dispensed, so this "
                   f"line cannot be cut to {quantity}. "
                   f"It can be raised, which leaves "
                   f"{'' if quantity > gone else 'no '}"
                   "more to follow, or the dispensing can be reversed.")

    from ..models import ScriptChange

    changes = []
    # Each change is also written as a row, not only as prose in the notes.
    # A sentence appended to a free-text field cannot be queried, filtered by
    # field, counted, or aged, so "how often are directions changed after
    # capture, and by whom" had no answer despite the information being there.
    recorded: list[ScriptChange] = []

    #: The fields that were changed, so the claim question can be asked of
    #: what was actually touched rather than inferred from the prose.
    touched: list[str] = []

    def record(field: str, old_value, new_value):
        touched.append(field)
        recorded.append(ScriptChange(
            prescription_id=rx.id,
            prescription_item_id=item.id,
            field=field,
            old_value=str(old_value if old_value not in (None, "") else ""),
            new_value=str(new_value if new_value not in (None, "") else ""),
            reason=reason,
            changed_at=datetime.utcnow(),
            changed_by_id=user.id,
        ))

    if product_id is not None and product_id != item.product_id:
        swap_to = db.get(Product, product_id)
        if not swap_to:
            raise HTTPException(status_code=404,
                                detail="That medicine is not in the catalogue.")
        was = item.product.name if item.product else f"#{item.product_id}"
        changes.append(f"medicine {was} to {swap_to.name}")
        record("product_id", was, swap_to.name)
        # THE SHELF IS PUT RIGHT BEFORE THE LINE IS, while `item.product`
        # still names the medicine that was recorded as going out.
        #
        # Only for what has actually gone: `gone` is summed over the
        # dispensings, so a line dispensed in two parts corrects both, and a
        # line that has not gone out moves nothing at all.
        #
        # A dispensing names its LINE, not a product, so changing the line's
        # medicine re-attributes every dispensing on it without touching a
        # dispensing row. That is why only the stock needs saying.
        if gone and item.product is not None:
            helpers.move_stock(
                db, item.product, gone, "adjustment", user.id,
                reference=rx.rx_number, prescription_id=rx.id,
                reason_code="script_altered",
                notes=(f"Back on the shelf: {rx.rx_number} was altered from "
                       f"{was} to {swap_to.name}. {reason.strip()}"))
            helpers.move_stock(
                db, swap_to, -gone, "adjustment", user.id,
                reference=rx.rx_number, prescription_id=rx.id,
                reason_code="script_altered",
                notes=(f"Off the shelf: {rx.rx_number} was altered from "
                       f"{was} to {swap_to.name}, and this is what left. "
                       f"{reason.strip()}"))
            changes.append(f"{gone} returned to {was} and taken from "
                           f"{swap_to.name}")

            # THE TILL AND THE FUNDER WERE BOTH TOLD THE OLD MEDICINE.
            #
            # A sale line names its own product - `SaleItem.product_id` - and
            # a claim is built from the sale, not from the script. Correcting
            # only the script leaves a receipt and a funder's record naming a
            # medicine the patient never received, which is the misstatement
            # this whole correction exists to end.
            #
            # THE MONEY FOLLOWS THE MEDICINE, ON A BILL NOBODY HAS PAID.
            #
            # This corrected the product and the description and left the
            # price alone, on the reasoning that an unpaid sale "is re-priced
            # at the till where somebody can see it happen". Nothing at the
            # till does that, and nothing ever did: the line was simply
            # renamed, so a bag swapped from an 18.00 medicine to a 2.00 one
            # went on asking for 18.00 under the new name. Reported from the
            # counter as the altered script "inheriting the prices from the
            # previous script version", which is exactly what it was doing.
            #
            # A PAID SALE IS STILL NOT REWRITTEN. Money that has changed
            # hands is corrected at the till by a credit, in daylight, and
            # `_claim_to_amend` raises the funder's half. Only a bill still
            # being written is re-priced here, which is the same rule
            # `_remove_line` applies when it takes a line off one.
            touched_sales = set()
            for sold in db.query(SaleItem).filter(
                    SaleItem.prescription_item_id == item.id).all():
                if sold.product_id != item.product_id:
                    continue
                sold.product_id = swap_to.id
                sold.description = swap_to.name
                bill = db.get(Sale, sold.sale_id) if sold.sale_id else None
                if bill is None or (bill.status or "") not in ("pending",
                                                               "part_paid"):
                    continue
                was_each = float(sold.unit_price or 0.0)
                now_each = round(swap_to.per_unit(), 2)
                if abs(now_each - was_each) < 0.005:
                    continue
                sold.unit_price = now_each
                sold.line_total = round(now_each * (sold.quantity or 0), 2)
                touched_sales.add(bill.id)
                changes.append(
                    f"{bill.sale_number or f'#{bill.id}'} re-priced "
                    f"{was_each:,.2f} to {now_each:,.2f} each")
            # Written again from the lines, never patched by a difference:
            # a total arrived at by adding a delta drifts from the rows under
            # it the first time one of them is rounded.
            for bill_id in touched_sales:
                bill = db.get(Sale, bill_id)
                rest = db.query(SaleItem).filter(
                    SaleItem.sale_id == bill.id).all()
                bill.total = round(
                    sum(float(r.line_total or 0) for r in rest), 2)
                bill.subtotal = round(
                    sum(float(r.line_total or 0) / (1 + float(r.vat_rate or 0))
                        for r in rest), 2)
                bill.vat_amount = round(bill.total - bill.subtotal, 2)
        item.product_id = product_id
        # A PRICE AGREED FOR THE OTHER MEDICINE IS NOT A PRICE FOR THIS ONE.
        # Left in place, a swap would carry the old item's agreed price onto a
        # different product and bill it - quietly, and correctly as far as
        # every total on the screen could tell.
        if item.unit_price_override is not None:
            record("unit_price_override", item.unit_price_override, "")
            item.unit_price_override = None
            changes.append("agreed price cleared with the swap")
    if quantity is not None and quantity != item.quantity:
        if quantity <= 0:
            raise HTTPException(status_code=400, detail="Quantity must be positive.")
        changes.append(f"quantity {item.quantity} to {quantity}")
        record("quantity", item.quantity, quantity)
        item.quantity = quantity
    if dosage_instructions is not None and dosage_instructions != item.dosage_instructions:
        changes.append("directions changed")
        # The old directions are kept in full. "Directions changed" is exactly
        # the note that is useless when somebody asks what they used to say.
        record("dosage_instructions", item.dosage_instructions, dosage_instructions)
        item.dosage_instructions = dosage_instructions
    if icd10_code is not None and icd10_code.upper() != (item.icd10_code or ""):
        changes.append(f"diagnosis {item.icd10_code or 'none'} to {icd10_code.upper()}")
        record("icd10_code", item.icd10_code, icd10_code.upper())
        item.icd10_code = icd10_code.upper()
    if supply_days is not None and supply_days != item.supply_days:
        changes.append(f"supply days {item.supply_days} to {supply_days}")
        record("supply_days", item.supply_days, supply_days)
        item.supply_days = supply_days

    return changes, recorded, touched


def _write_the_correction(rx, user, said: str, changes: list, reason: str):
    """The script's own notes, in the words somebody will read later.

    On the script rather than only in `script_changes`, because the notes are
    what the next dispenser sees when they open it and the rows are what a
    report counts. Both, and they say the same thing.
    """
    stamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    rx.notes = (f"{rx.notes}\n[{stamp}] {user.full_name} {said}: "
                f"{'; '.join(changes)}. Reason: {reason}").strip()


def _the_script_and_the_line(db, rx_id: int, item_id: int, reason: str,
                             doing: str):
    """The script, the line, and the three things that are always asked."""
    from ..models import PrescriptionItem

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if rx.status == "draft":
        raise HTTPException(
            status_code=400,
            detail=f"This is still a draft - edit it rather than {doing} it.")
    if not reason.strip():
        raise HTTPException(status_code=400,
                            detail=f"A correction needs a reason.")
    if item_id is None:
        return rx, None
    item = db.get(PrescriptionItem, item_id)
    if not item or item.prescription_id != rx.id:
        raise HTTPException(status_code=404,
                            detail="That line is not on this script.")
    return rx, item


@router.post("/prescriptions/{rx_id}/alter")
def alter_script(rx_id: int, item_id: int = Body(...),
                 quantity: int | None = Body(default=None),
                 dosage_instructions: str | None = Body(default=None),
                 icd10_code: str | None = Body(default=None),
                 supply_days: int | None = Body(default=None),
                 product_id: int | None = Body(default=None),
                 remove: bool = Body(default=False),
                 reason: str = Body(...),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 _grant=Depends(require_step_up("script.alter"))):
    """ONE line of a captured script, corrected. See `/correct` for several.

    The rules are `_correct_one_line`'s and are written there. This is the
    single-line door onto them, kept because a correction made from a
    dispensing on the history, or from a script's own page, is about exactly
    one line and sending a list of one would be ceremony.
    """
    rx, item = _the_script_and_the_line(db, rx_id, item_id, reason, "altering")

    # `is True`, NOT truthiness. `remove: bool = Body(default=False)` is a
    # `Body` OBJECT until FastAPI resolves it, and an object is truthy - so
    # any direct Python call to this function that did not mention `remove`
    # went straight into the removal branch and deleted the line. Found by a
    # harness calling it to prove the SWAP worked, which deleted the line
    # instead. Over HTTP it was always False; the destructive default was
    # reachable only from inside, which is the worst place to leave one.
    if remove is True:
        return _remove_line(db, rx, item, reason.strip(), user)

    changes, recorded, touched = _correct_one_line(
        db, rx, item, quantity=quantity,
        dosage_instructions=dosage_instructions, icd10_code=icd10_code,
        supply_days=supply_days, product_id=product_id,
        reason=reason.strip(), user=user)

    if not changes:
        return {"altered": False, "reason": "Nothing on that line was different."}

    for row in recorded:
        db.add(row)
    _write_the_correction(rx, user, f"altered {item.product.name}", changes,
                          reason.strip())

    # DOES A FUNDER NOW HOLD A CLAIM THAT SAYS SOMETHING UNTRUE?
    #
    # The test is WHAT THE FUNDER WAS TOLD, not whether the price moved. A
    # medicine swapped for another at exactly the same money still leaves
    # their record naming a drug the patient never received - same amount,
    # wrong claim, and the one an audit would find. Directions and a
    # diagnosis typo are ours alone and go nowhere.
    owing = _claim_to_amend(db, item) if _TOLD_THE_FUNDER & set(touched) else None
    db.commit()
    return {"altered": True, "rx_number": rx.rx_number, "changes": changes,
            "by": user.full_name, "note": rx.notes.splitlines()[-1],
            "claim_to_amend": owing}


class CorrectLine(BaseModel):
    """One line of a script, as the correction leaves it.

    Every field is optional and `None` means LEAVE IT ALONE - the same
    contract `/alter` has always had, so a screen that only changed the
    directions sends the directions and nothing else. A field sent equal to
    what is already there is not a change and is not recorded as one.
    """
    item_id: int
    quantity: int | None = None
    dosage_instructions: str | None = None
    icd10_code: str | None = None
    supply_days: int | None = None
    #: The medicine this line is to become. The stock moves both ways and the
    #: funder's copy is raised - see `_correct_one_line`.
    product_id: int | None = None
    #: Take the line off the script altogether, undoing what it did. The one
    #: correction that cannot be corrected back, so it is its own flag rather
    #: than an absence.
    remove: bool = False


@router.post("/prescriptions/{rx_id}/correct")
def correct_script(rx_id: int, lines: list[CorrectLine] = Body(...),
                   reason: str = Body(...),
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user),
                   _grant=Depends(require_step_up("script.alter"))):
    """EVERY correction on one script, in one call and behind one code.

    WHY A LIST AND NOT A LOOP OVER `/alter`.

    `require_step_up` issues a fresh, single-use grant, so three corrected
    lines through `/alter` is three codes typed with a patient waiting. One
    revision of one script is one decision and takes one authorisation -
    which `/revise` already said, and then refused to do on any script that
    had dispensed something. This is that call without the refusal: the
    per-line rules are the careful ones `/alter` has always applied, so a
    line that has gone out moves its stock, keeps its register straight and
    raises the funder's copy rather than being turned away.

    THE REMOVALS GO LAST, and that is not tidiness. `_remove_line` refuses to
    empty a script, and it counts what is left: taking two lines off a
    four-line script must see four, then three, and a removal interleaved
    with the field corrections would have it counting a table half rewritten.

    ONE COMMIT. A correction that applied two lines of three and then failed
    would leave a script nobody could describe, so either all of it is
    written or none of it is.
    """
    reason = reason.strip()
    rx, _ = _the_script_and_the_line(db, rx_id, None, reason, "correcting")
    if not lines:
        raise HTTPException(status_code=400,
                            detail="A correction needs at least one line.")

    changes: list[str] = []
    owing = None
    #: Every line the correction touched that the FUNDER was told about, so
    #: the claim question is asked once at the end rather than per line - one
    #: claim covers the whole dispensing and offering to amend it three times
    #: is three ways to send the same message twice.
    told: list = []

    for ask in [l for l in lines if not l.remove]:
        _, item = _the_script_and_the_line(db, rx_id, ask.item_id, reason,
                                           "correcting")
        said, recorded, touched = _correct_one_line(
            db, rx, item, quantity=ask.quantity,
            dosage_instructions=ask.dosage_instructions,
            icd10_code=ask.icd10_code, supply_days=ask.supply_days,
            product_id=ask.product_id, reason=reason, user=user)
        if not said:
            continue
        for row in recorded:
            db.add(row)
        changes.extend(f"{item.product.name}: {one}" for one in said)
        if _TOLD_THE_FUNDER & set(touched):
            told.append(item)

    for ask in [l for l in lines if l.remove]:
        _, item = _the_script_and_the_line(db, rx_id, ask.item_id, reason,
                                           "correcting")
        if _TOLD_THE_FUNDER & {"product_id"} and (item.dispensings or []):
            told.append(item)
        out = _remove_line(db, rx, item, reason, user, commit=False)
        changes.extend(out.get("changes") or [])
        # So the next removal counts a table that has actually lost a line.
        db.flush()

    if not changes:
        return {"altered": False,
                "reason": "Nothing on that script was different."}

    _write_the_correction(rx, user, f"corrected {rx.rx_number or 'this script'}",
                          changes, reason)
    for item in told:
        owing = _claim_to_amend(db, item)
        if owing:
            break
    db.commit()
    return {"altered": True, "rx_number": rx.rx_number, "changes": changes,
            "by": user.full_name, "note": rx.notes.splitlines()[-1],
            "claim_to_amend": owing}


# ---------------------------------------------------------------------------
# Realtime reversals and logs
# ---------------------------------------------------------------------------

@router.get("/realtime/log")
def realtime_log(kind: str = "", funder_id: str = "", errors_only: bool = False,
                 limit: int = 100, db: Session = Depends(get_db)):
    """What was said to the switch and what came back.

    The screen a pharmacist opens when a funder disputes a claim six months
    later. The gateway has always recorded this; until now there was no way to
    read it without a database client.
    """
    from ..models import GatewayTransaction

    query = db.query(GatewayTransaction)
    if kind:
        query = query.filter(GatewayTransaction.kind == kind)
    if funder_id:
        query = query.filter(GatewayTransaction.funder_id == funder_id.upper())
    if errors_only:
        query = query.filter(GatewayTransaction.http_status >= 400)
    rows = query.order_by(desc(GatewayTransaction.created_at)).limit(limit).all()
    return [{
        "transaction_id": r.transaction_id, "kind": r.kind, "funder_id": r.funder_id,
        "switch_id": r.switch_id, "status": r.status, "error_code": r.error_code,
        "http_status": r.http_status, "amount_claimed": r.amount_claimed,
        "amount_approved": r.amount_approved,
        "switch_reference": r.switch_reference, "funder_reference": r.funder_reference,
        "duration_ms": r.duration_ms, "created_at": r.created_at,
    } for r in rows]


@router.post("/realtime/reverse/{transaction_id}")
def realtime_reverse(transaction_id: str, reason: str = Body(..., embed=True),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Reverse a claim at the switch.

    Recorded as its own transaction rather than by amending the original: what
    was sent is a fact, and a reversal is a second fact about it. Amending the
    first would leave the funder's copy and ours disagreeing with no way to say
    which one moved.
    """
    import time as _time

    from ..models import GatewayTransaction
    from ..services import gateway

    original = (db.query(GatewayTransaction)
                .filter(GatewayTransaction.transaction_id == transaction_id).first())
    if not original:
        raise HTTPException(status_code=404, detail="No such gateway transaction")
    if original.kind != "claim":
        raise HTTPException(status_code=400,
                            detail=f"A {original.kind} is not something to reverse.")
    if not reason.strip():
        raise HTTPException(status_code=400, detail="A reversal needs a reason.")

    already = (db.query(GatewayTransaction)
               .filter(GatewayTransaction.kind == "reversal",
                       GatewayTransaction.switch_reference == original.switch_reference)
               .first())
    if already and original.switch_reference:
        raise HTTPException(status_code=400,
                            detail=f"Already reversed by {already.transaction_id}.")

    try:
        funder = gateway.resolve_funder(db, original.funder_id)
        adapter = gateway.adapter_for(funder)
    except gateway.GatewayError as exc:
        raise HTTPException(status_code=exc.http_status, detail={
            "error_code": exc.code, "message": exc.detail}) from exc

    if adapter.switch_id != "SIMULATOR":
        # Only the simulator can be reversed today. A real switch reversal is
        # part of that switch's own specification and is not guessed at.
        raise HTTPException(status_code=502, detail={
            "error_code": "SWITCH_UNAVAILABLE",
            "message": f"Reversal against {adapter.switch_id} is not implemented - "
                       "it is part of that switch's specification."})

    txn = gateway.new_transaction_id()
    gateway.record(
        db, transaction_id=txn, kind="reversal", funder_id=original.funder_id,
        switch_id=original.switch_id, status="REVERSED", http_status=200,
        claimed=original.amount_claimed, approved=-(original.amount_approved or 0.0),
        switch_ref=original.switch_reference, funder_ref=original.funder_reference,
        request={"reverses": original.transaction_id, "reason": reason.strip(),
                 "by": user.full_name},
        response={"accepted": True}, started=_time.monotonic())
    return {"reversed": original.transaction_id, "reversal_id": txn,
            "amount": original.amount_approved, "by": user.full_name}


# --------------------------------------------------- dosage shorthand and labels
@router.get("/dosage-abbreviations")
def dosage_abbreviations(db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """Every code a dispenser can type, with what it prints.

    Returned in full rather than searched, because the list is short and a
    dispenser learning the shorthand wants to see it, not query it.
    """
    from ..services import proppharm, sig

    sig.seed_if_empty(db)
    # Corrections reach a database that was seeded before them. `instil` became
    # `instill` after inspection, and a pharmacy already running would otherwise
    # have kept printing the old spelling for ever: seeding only ever ran on an
    # empty table. This replaces wording that is still exactly what an earlier
    # version shipped and leaves anything the pharmacy edited alone.
    sig.refresh(db)
    # And the vocabulary every dispenser in the country already has in their
    # fingers, from the system they are coming off. Additive: it adds codes that
    # are not in the book and changes nothing that is.
    proppharm.seed(db)
    # AS THIS DISPENSER SEES IT, not as it was installed. Two dispensers at one
    # counter disagree about what `bd` should print and both are right about
    # their own habit, so the book is answered per person.
    return sig.book(db, user_id=user.id,
                    branch_id=getattr(user, "branch_id", None))


@router.get("/dosage-abbreviations/sheet.pdf")
def dosage_sheet(db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """The code book as a sheet for the inspector, or for a new dispenser.

    Generated from the same `sig.book()` the picker on screen reads, so the
    printed copy and the software cannot disagree — a code sheet an inspector
    holds that does not match the dispensary is worse than no sheet.
    """
    from fastapi.responses import Response

    from ..services import proppharm, sig, sig_sheet

    sig.seed_if_empty(db)
    sig.refresh(db)
    proppharm.seed(db)
    pharmacy = db.get(Pharmacy, user.pharmacy_id)
    # THE BRANCH THE DISPENSARY IS WORKING IN, which is what the comment
    # here always claimed and `default_branch` never was - that is the row
    # flagged `is_default`, Central Avenue at this group, whoever is
    # printing and wherever they stand. `standing_at` is the answer the
    # comment describes.
    branch = db.get(Branch, branches.standing_at(db, user))
    pdf = sig_sheet.build(
        sig.book(db),
        pharmacy=pharmacy.name if pharmacy else "Pharmacy",
        branch=branch.name if branch else "",
        printed_by=user.full_name or "",
    )
    return Response(
        pdf, media_type="application/pdf",
        headers=export_name.disposition(
            export_name.export_filename(
                "Dispensing shorthand", extension="pdf",
                branch=export_name.where(db)),
            inline=True))


@router.post("/dosage-abbreviations/expand")
def expand_dosage(shorthand: str = Body(..., embed=True),
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Turn typed shorthand into the sentence that prints on the label."""
    from ..services import proppharm, sig

    sig.seed_if_empty(db)
    proppharm.seed(db)
    # IN THIS DISPENSER'S OWN WORDING. Expanding against the installed book
    # would make the personalisation screen decoration: changed on a list, and
    # still the old sentence on the label.
    return {"shorthand": shorthand,
            "directions": sig.expand(db, shorthand, user_id=user.id,
                                     branch_id=getattr(user, "branch_id", None))}


# A /prescriptions/{rx_id}/labels endpoint already exists in
# prescriptions_router, and it is the better one — it carries the patient's ID
# number, repeats remaining, the dispensed batch and expiry, and the prescriber.
# A second registration of the same path is not an override: FastAPI matches the
# first one it was given, so the duplicate written here was dead code that read
# as live. The abbreviation expansion was moved into the real endpoint instead.


# ------------------------------------------------------ the dispensary worklist
@router.get("/dispensary/operations")
def dispensary_operations(db: Session = Depends(get_db)):
    """The dispensary's day, as it is happening.

    CareXpress To-Be blueprint §10 (Dispensing Operations Dashboard): scripts
    processed, queue depth, average processing time, holds, and reversals
    today, in real time.

    What "today" is — and which hour a dispensing fell in — is left to the
    browser. Everything here is stored in UTC, the server's clock is not the
    pharmacy's, and a day cut at UTC midnight splits a Harare morning at two
    o'clock. So the events of the last thirty-six hours are sent as they
    happened, and the page counts them in the time zone it is being read in.
    What has no day boundary — how long the queue is, what is on hold right
    now — is answered here.

    Reversals: RX5000 reverses a whole sale, not a single dispensing, and a sale
    keeps no time it was voided. The stock returned by a void is timestamped
    and referenced "VOID <sale number>", so that is what is counted — sales that
    carried a dispensing, voided — and it is called that on the page rather than
    "reversals", which would claim a control that does not exist yet.
    """
    from datetime import timedelta

    from ..models import Dispensing, PrescriptionHold, PrescriptionItem, StockMovement
    from ..services import holds as holds_svc
    from ..services import worklist

    now = datetime.utcnow()
    since = now - timedelta(hours=36)

    def utc(value):
        return value.isoformat() + "Z" if value else None

    rows = (
        db.query(Dispensing, Prescription)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .filter(Dispensing.dispensed_at >= since)
        .all()
    )
    users = {u.id: (u.full_name or u.username) for u in
             db.query(User).filter(User.id.in_({d.dispensed_by_id for d, _rx in rows})).all()} if rows else {}
    dispensings = [{
        "at": utc(d.dispensed_at),
        "prescription_id": rx.id,
        "patient_id": rx.patient_id,
        "dispenser": users.get(d.dispensed_by_id, ""),
        # From the script being captured to its line going out.
        "waited_minutes": (round((d.dispensed_at - rx.created_at).total_seconds() / 60, 1)
                           if d.dispensed_at and rx.created_at else None),
    } for d, rx in rows]

    voided_refs = (
        db.query(StockMovement.reference, func.min(StockMovement.created_at))
        .filter(StockMovement.reference.like("VOID %"))
        .filter(StockMovement.created_at >= since)
        .group_by(StockMovement.reference)
        .all()
    )
    voids = []
    for reference, at in voided_refs:
        number = reference[len("VOID "):].strip()
        sale = db.query(Sale).filter(Sale.sale_number == number).first()
        if sale and db.query(Dispensing.id).filter(Dispensing.sale_id == sale.id).first():
            voids.append({"at": utc(at), "sale_number": number})

    open_holds = (db.query(PrescriptionHold, Prescription)
                  .join(Prescription, PrescriptionHold.prescription_id == Prescription.id)
                  .filter(PrescriptionHold.cleared_at.is_(None))
                  .order_by(PrescriptionHold.placed_at.asc())
                  .all())
    patients = {p.id: f"{p.first_name} {p.last_name}".strip() for p in
                db.query(Patient).filter(
                    Patient.id.in_({rx.patient_id for _h, rx in open_holds if rx.patient_id})).all()} \
        if open_holds else {}
    holders = {u.id: (u.full_name or u.username) for u in
               db.query(User).filter(User.id.in_({h.placed_by_id for h, _rx in open_holds})).all()} \
        if open_holds else {}
    placed = (db.query(PrescriptionHold.placed_at)
              .filter(PrescriptionHold.placed_at >= since).all())

    return {
        "as_of": utc(now),
        "queue_lines": worklist.pending_count(db),
        "dispensings": dispensings,
        "voids": voids,
        "holds_placed": [utc(p[0]) for p in placed],
        "open_holds": [{
            "id": h.id,
            "prescription_id": rx.id,
            "rx_number": rx.rx_number or f"#{rx.id}",
            "patient": patients.get(rx.patient_id, "—"),
            "reason": holds_svc.REASONS.get(h.reason_code, h.reason_code),
            "placed_by": holders.get(h.placed_by_id, ""),
            "placed_at": utc(h.placed_at),
            "hours_held": holds_svc.hours_held(h, now),
        } for h, rx in open_holds],
    }


@router.get("/dispensary/worklist")
def dispensary_worklist(db: Session = Depends(get_db)):
    """What to dispense today, who is chronic, and who is due a repeat.

    One call rather than three, because these are read together on one screen
    and three round trips make a panel that fills in stages.
    """
    from ..services import worklist

    queue, waiting_total, everything = worklist.pending(db)
    # Bands across the whole backlog, not the visible page. Taken from the page
    # they would shrink as the queue grew, so a worsening backlog would report
    # fewer time-critical items.
    bands = worklist.band_counts(everything)
    reminders, due_total = worklist.due_reminders(db)
    # WHAT PATIENTS HAVE ASKED FOR THEMSELVES, on the same screen as everything
    # else waiting. A request that arrives somewhere nobody opens is a feature
    # that exists in the app and nowhere else, and the patient is the one who
    # finds that out.
    from ..services import repeat_requests

    asked = repeat_requests.waiting(db)
    from ..services import patient_messages

    said = patient_messages.waiting(db)
    return {
        "requests": asked,
        "messages": said,
        "queue": queue,
        "bands": bands,
        "chronics": worklist.chronic_patients(db),
        "reminders": reminders,
        "counts": {
            "asked": len(asked) + len(said),
            "waiting": waiting_total,
            "showing": len(queue),
            "time_critical": bands.get("Time-critical", 0),
            # The whole repeat book, not the page of it sent above — the tab
            # reports the size of the problem, and a number that shrank to
            # the page size would report a backlog getting better as it got
            # worse. Same rule the queue's `waiting` already follows.
            "due": due_total,
            "overdue_repeats": sum(1 for r in reminders if r["overdue"]),
        },
    }


class AnswerRepeat(BaseModel):
    """What the pharmacy says back."""
    reason: str = Field(default="", max_length=200)


@router.post("/dispensary/repeat-requests/{request_id}/ready")
def repeat_is_ready(request_id: int, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Say it is done. The patient is told; see services/repeat_requests."""
    from ..services import repeat_requests

    row = repeat_requests.answer(db, request_id=request_id, status="ready",
                                 user_id=user.id)
    if row is None:
        raise HTTPException(404, "That request has already been answered.")
    return {"ok": True}


@router.post("/dispensary/repeat-requests/{request_id}/decline")
def repeat_declined(request_id: int, body: AnswerRepeat,
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Say no, and why.

    A reason is required. "No" with nothing after it is a patient ringing the
    shop to find out, which is the phone call this feature exists to save.
    """
    from ..services import repeat_requests

    try:
        row = repeat_requests.answer(db, request_id=request_id,
                                     status="declined", user_id=user.id,
                                     reason=body.reason)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if row is None:
        raise HTTPException(404, "That request has already been answered.")
    return {"ok": True}


class ReplyToPatient(BaseModel):
    """What the pharmacy writes back."""
    reply: str = Field(default="", max_length=600)
    accept: bool = True


@router.post("/dispensary/patient-messages/{message_id}/reply")
def reply_to_patient(message_id: int, body: ReplyToPatient,
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Answer a question, or decide a proposed correction.

    A correction with `accept` is THE ONLY PLACE in this system where the app
    can cause a patient's address or number to change, and it is reached from
    a staff session with a person behind it. See services/patient_messages.
    """
    from ..services import patient_messages

    row = db.get(PatientMessage, message_id)
    if row is None:
        raise HTTPException(404, "No such message.")
    try:
        if row.kind == "detail":
            done = patient_messages.apply(db, message_id=message_id,
                                          user_id=user.id, accept=body.accept,
                                          note=body.reply)
        else:
            done = patient_messages.reply(db, message_id=message_id,
                                          user_id=user.id, text=body.reply)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if done is None:
        raise HTTPException(404, "That has already been answered.")
    return {"ok": True}


@router.get("/deliveries/live")
def deliveries_live(db: Session = Depends(get_db)):
    """Where every driver is, how far they have gone, and what they still have.

    The question this answers is the one a counter is actually asked: a
    patient rings to say where is my parcel. Until now the driver could see
    their own round on their own handset and the shop could see none of it.
    """
    from ..services import driver_track

    return driver_track.everyone(db)


@router.get("/drivers/{driver_id}/history")
def driver_history(driver_id: int, days: int = Query(default=30, ge=1, le=120),
                   db: Session = Depends(get_db)):
    """A driver's rounds, a day at a time, newest first."""
    from ..services import driver_track

    driver = db.get(Driver, driver_id)
    if driver is None:
        raise HTTPException(404, "No such driver.")
    return driver_track.history(db, driver, days=days)


@router.get("/drivers/{driver_id}/round")
def driver_round(driver_id: int, day: str = Query(default=""),
                 db: Session = Depends(get_db)):
    """One driver's line and drops for one day, for the map."""
    from ..services import driver_track

    driver = db.get(Driver, driver_id)
    if driver is None:
        raise HTTPException(404, "No such driver.")
    try:
        when = date.fromisoformat(day) if day else date.today()
    except ValueError:
        raise HTTPException(400, "That is not a date.") from None
    return driver_track.round_map(db, driver, when)


# ---------------------------------------------------------------------------
# PERSONALISING THE CODE BOOK
# ---------------------------------------------------------------------------
#
# A dispensary's shorthand is inherited from wherever somebody trained. Two
# dispensers at one counter will disagree about what `bd` should print and both
# are right about their own habit, so a book with one global edit button is a
# book where the last person to touch it wins and everybody else is quietly
# slowed down for a week.


@router.get("/dosage-abbreviations/mine")
def my_codes(db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    """The book as this dispenser sees it, and what they have changed.

    Two lists rather than one, because the configuration screen answers two
    different questions: what will my codes print, and what have I actually
    touched. The second is what somebody reaches for when they want to put
    something back.
    """
    from ..models import DosageAbbreviationOverride
    from ..services import sig

    branch_id = getattr(user, "branch_id", None)
    is_admin = (user.role or "").lower() in ("admin", "owner", "superuser")

    changed = []
    for row in (db.query(DosageAbbreviationOverride)
                .order_by(DosageAbbreviationOverride.code).all()):
        # Only what applies to the person asking. A colleague's own wording is
        # none of their business and would not take effect for them anyway.
        if row.user_id and row.user_id != user.id:
            continue
        if row.branch_id and row.branch_id != branch_id:
            continue
        changed.append({
            "code": row.code,
            "expansion": row.expansion or "",
            "caution": row.caution or "",
            "hidden": bool(row.hidden),
            "scope": sig._scope_of(row),
            "mine": row.user_id == user.id,
            "set_by": row.set_by or "",
            "when": row.updated_at.isoformat() if row.updated_at else None,
        })

    return {
        "book": sig.book(db, user_id=user.id, branch_id=branch_id),
        "changed": changed,
        # WHAT THIS PERSON MAY DO, decided here rather than in the screen, so
        # a button that could not work is never drawn.
        "may_globalise": is_admin,
        "branch_id": branch_id,
        "says": _codes_says(changed, is_admin),
    }


def _codes_says(changed: list[dict], is_admin: bool) -> str:
    """The state of somebody's book in one sentence."""
    mine = [c for c in changed if c["mine"]]
    wider = [c for c in changed if not c["mine"]]
    if not changed:
        return ("Every code prints what it was installed with. Change one and "
                "it changes for you alone, at this counter, until you put it "
                "back.")
    bits = []
    if mine:
        bits.append(f"You have changed {len(mine)} "
                    f"code{'' if len(mine) == 1 else 's'}")
    if wider:
        bits.append(f"{len(wider)} {'is' if len(wider) == 1 else 'are'} set "
                    f"for everyone here")
    tail = (" You can push any of your own up to everyone." if is_admin
            else " Only an administrator can set one for everyone.")
    return ". ".join(bits) + "." + tail


#: Who an override is written against, by the name the screen uses.
def _who(scope: str, user_id: int, branch_id):
    return {
        "mine here": (user_id, branch_id),
        "mine": (user_id, None),
        "this branch": (None, branch_id),
        "this pharmacy": (None, None),
    }.get(scope)


@router.put("/dosage-abbreviations/mine/{code}")
def set_my_code(code: str, body: dict, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Change what one code prints, for whoever the caller is allowed to.

    The default is the narrowest thing: this person, at this counter. Widening
    it is a deliberate second act and an administrator's to make, which is why
    the scope arrives in the body rather than being inferred from the caller.
    """
    from ..services import sig

    scope = (body.get("scope") or "mine here").strip().lower()
    branch_id = getattr(user, "branch_id", None)
    is_admin = (user.role or "").lower() in ("admin", "owner", "superuser")

    if scope not in sig.SCOPES:
        raise HTTPException(
            400, "A code is set for one of: " + ", ".join(sig.SCOPES) + ".")
    if scope in ("this branch", "this pharmacy") and not is_admin:
        raise HTTPException(
            403, "Setting a code for everyone is an administrator's to do. "
                 "Your own change is saved against you and takes effect at "
                 "this counter.")
    if scope in ("mine here", "this branch") and not branch_id:
        raise HTTPException(
            400, "You are not signed in at a branch, so a code cannot be set "
                 "for one. It can be set for you anywhere instead.")

    expansion = (body.get("expansion") or "").strip()
    hidden = bool(body.get("hidden"))
    if not expansion and not hidden:
        raise HTTPException(
            400, "A code needs the words it should print. To stop it being "
                 "offered at all, hide it instead.")

    # A CODE IS ONE TOKEN, BECAUSE THAT IS HOW IT IS FOUND.
    #
    # `sig.expand` splits the typed direction on whitespace and looks up each
    # piece, so a code with a space in it can never match anything: it would
    # save, it would be listed, and it would sit in the book doing nothing for
    # ever. Refused here, where somebody can still change it, rather than
    # discovered on a label. Same reason for the trailing punctuation: the
    # expander strips `.,;` off a token before looking it up, so a code
    # ending in one can never be found either.
    tidy = (code or "").strip()
    if not tidy:
        raise HTTPException(400, "A code needs something to type.")
    if any(c.isspace() for c in tidy):
        raise HTTPException(
            400, f"\u201c{tidy}\u201d has a space in it, and a code is one "
                 "word: directions are read a word at a time, so this would "
                 "never be found. Join it up, or use a hyphen.")
    if tidy.rstrip(".,;") != tidy:
        raise HTTPException(
            400, f"\u201c{tidy}\u201d ends in punctuation, which is taken "
                 "off a word before the book is consulted, so it would never "
                 "be found. Drop the last character.")

    whom = _who(scope, user.id, branch_id)
    sig.set_override(db, code, user_id=whom[0], branch_id=whom[1],
                     expansion=expansion, caution=body.get("caution") or "",
                     hidden=hidden, set_by=user.username or "",
                     meaning=body.get("meaning") or "",
                     category=body.get("category") or "")
    audit.note(db, user, "set the code " + code + " for " + scope)
    db.commit()

    where = "you at this counter" if scope == "mine here" else scope
    if hidden:
        said = code + " will not be offered for " + where + "."
    else:
        said = code + " now prints " + expansion + " for " + where + "."
    return {"ok": True, "code": code, "scope": scope, "says": said}


@router.delete("/dosage-abbreviations/mine/{code}")
def revert_my_code(code: str, scope: str = "mine here",
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Put one code back, which is deleting the override rather than restoring.

    There is no stored default to come back to: the shipped book is what is
    left when the override is gone. That is why reverting cannot half-work.
    """
    from ..services import sig

    branch_id = getattr(user, "branch_id", None)
    is_admin = (user.role or "").lower() in ("admin", "owner", "superuser")
    scope = (scope or "mine here").strip().lower()
    if scope not in sig.SCOPES:
        raise HTTPException(
            400, "A code is put back at one of: " + ", ".join(sig.SCOPES) + ".")
    if scope in ("this branch", "this pharmacy") and not is_admin:
        raise HTTPException(
            403, "Putting back a code that was set for everyone is an "
                 "administrator's to do.")

    whom = _who(scope, user.id, branch_id)
    gone = sig.revert(db, code, user_id=whom[0], branch_id=whom[1])
    if not gone:
        # NOT AN ERROR, and worth saying rather than silently succeeding: the
        # code was never changed at that level, so it already prints what it
        # was installed with.
        return {"ok": True, "code": code, "reverted": 0,
                "says": (code + " was not changed for " + scope + ", so it "
                         "already prints what it was installed with.")}
    audit.note(db, user, "put the code " + code + " back for " + scope)
    db.commit()
    return {"ok": True, "code": code, "reverted": gone,
            "says": code + " is back to what it was installed with."}


@router.delete("/dosage-abbreviations/mine")
def revert_all_my_codes(db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """Put the whole of one person's own book back, in one act.

    Only ever their own. A dispenser who has been experimenting wants one way
    out, and that way out must not reach anybody else's wording or the
    pharmacy's.
    """
    from ..models import DosageAbbreviationOverride

    q = (db.query(DosageAbbreviationOverride)
         .filter(DosageAbbreviationOverride.user_id == user.id))
    gone = q.count()
    q.delete(synchronize_session=False)
    if gone:
        audit.note(db, user, "put all " + str(gone) + " of their own codes back")
    db.commit()
    if not gone:
        return {"ok": True, "reverted": 0,
                "says": ("You had not changed any codes, so there was nothing "
                         "to put back.")}
    return {"ok": True, "reverted": gone,
            "says": ("All " + str(gone) + " of your own code"
                     + ("" if gone == 1 else "s")
                     + " are back to what they were installed with.")}
