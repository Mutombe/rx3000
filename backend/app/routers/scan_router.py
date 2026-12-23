"""One place a scan is resolved, whatever scanned it and wherever it landed.

The till, the stock screen and goods receipt all ask the same question — *what
is this?*, and before this router they each answered it differently. The POS
looked up `barcode` then gave up. Stock searched product names. Receiving had no
scanning at all. Three answers to one question is three places for the answer to
be wrong, and it guarantees that a pack which scans at the till mysteriously
does not scan at the back door.

So there is one endpoint. It takes the raw string, whether it arrived from a
keyboard-wedge scanner on a desktop or a phone camera, and returns the same
shape either way. `context` only changes what extra information comes back —
branch stock for a till, the matching order line for a receipt — never how the
code itself is interpreted.

Not finding something is a first-class result here, not an error. A 404 gives
the operator a dead end; this returns `found: false` along with the closest
candidates and the batch data we did manage to read, so the next tap is a choice
rather than a retype.
"""
import logging
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, nulls_last, or_
from sqlalchemy.orm import Session, joinedload

from .. import auth as _auth, schedule_policy
from ..auth import get_current_user
from ..database import get_db
from ..models import (Product, ProductBarcode, PrescriptionItem, PurchaseOrderItem,
                      ScanEvent, StockBatch, User)
from ..services import barcodes as bc
from ..services import branches as branch_svc
from ..services import paging
from ..services import script_scan

log = logging.getLogger("rx5000.scan")

router = APIRouter(prefix="/api/scan", tags=["scan"], dependencies=[Depends(get_current_user)])


class ScanIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=200)
    # Where the scan happened. Shapes the extras, not the lookup.
    context: str = "pos"          # pos | stock | receive | dispense
    # HOW THE CODE WAS READ, WHICH DECIDES HOW FAR IT IS TRUSTED.
    #
    # "barcode" is a decoder reading bars: it either decodes or stays silent,
    # so a result is as good as the print. "ocr" is the camera reading the
    # printed digits, for the many packs that carry a number and no bars, and
    # it fails in the opposite way — it misreads CONFIDENTLY, handing back a
    # clean-looking number for the wrong article. "typed" is a person at a
    # keyboard, who can see what they entered.
    #
    # The lookup is identical for all three. What differs is whether the
    # answer may be acted on without somebody agreeing to it first.
    source: str = "barcode"       # barcode | ocr | typed
    branch_id: int | None = None
    order_id: int | None = None   # receiving against a specific purchase order
    # Dispensing against a saved script: the pack is checked against its lines.
    prescription_id: int | None = None


class LinkIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    product_id: int
    pack_size: int = 1
    label: str = ""


def _product_brief(db: Session, p: Product, branch_id: int | None) -> dict:
    """The scanned product, in the shape a basket can take as it stands.

    WHY THIS IS NOT BRIEF ANY MORE.

    It was thirteen fields, and the dispensary could not use them: its basket
    is typed on the full product, so scanning a pack went

        POST /api/scan            -> this, which named the medicine
        GET  /api/products/{id}   -> the whole record, to put a line on screen

    and the second one is "everything the product record page needs" - every
    batch in stock, forty stock movements, and two aggregate sums over every
    dispensing and every sale of that line, ever. To add one row to a basket.

    Two round trips, and on the hosted API a round trip is about 300ms before
    any work happens at all - measured against an endpoint that returns a
    dict and touches nothing. So every pack scanned at the bench cost over
    half a second of waiting, and the second half of it ran a report.

    The scan already has the product in its hand. Serialised through the same
    `ProductOut` the medicine search answers with, it is the shape the basket
    already accepts from the search, so the second call goes away entirely.

    `here` and `here_undated` come with it for the same reason they come with
    a search: what THIS branch can hand over is a different number from what
    the group holds, and a dispenser offered the group's figure is a
    dispenser about to be refused by the FEFO walk.
    """
    from .. import schemas

    shown = schemas.ProductOut.model_validate(p, from_attributes=True)
    said = shown.model_dump()
    # The branch-aware figures, which the model itself cannot know.
    if branch_id:
        # Two questions, asked once each. `on_hand` is everything on the
        # shelf here; `sellable_only` is what the dispensing walk will
        # actually hand over, and the gap between them is stock waiting on
        # somebody to read a date off a pack.
        on_shelf = branch_svc.on_hand(db, p.id, branch_id)
        in_date = branch_svc.on_hand_many(db, [p.id], branch_id,
                                          sellable_only=True).get(p.id, 0)
        said["quantity_on_hand"] = on_shelf
        said["here"] = in_date
        said["here_undated"] = max(0, on_shelf - in_date)
    else:
        said["quantity_on_hand"] = p.quantity_on_hand
    return said


def _confirmation(body: "ScanIn", scan, product: dict | None) -> dict:
    """Whether somebody has to agree to this reading before it acts.

    WHY OCR IS NOT TREATED LIKE A BARCODE

    A decoder reading bars either decodes or stays silent, so what comes back
    is as good as the print. The camera reading printed digits fails the other
    way round: it misreads confidently, and hands back a clean-looking number
    for a different article. In stock that is a miscount. At a dispensing
    bench it is the wrong medicine.

    WHAT CATCHES A MISREAD

    The check digit. EAN-13, UPC-A and ITF-14 all carry a mod-10 digit over
    the rest of the number, so a single misread fails it about nine times in
    ten and the common transpositions fail it always.

    And this is where `valid_gtin` has to be read the other way round from
    everywhere else in this system. Its own docstring says it is for
    classifying and never for rejecting, which is right for bars: a pharmacy's
    repack and compounding labels are routinely not valid GTINs and refusing
    them would break a working counter. For a number the camera guessed at, it
    is the only thing standing between a misread and the wrong pack. So a
    failed checksum is tolerated from the bars and never waved through from
    the camera.

    NOTHING READ BY CAMERA COMMITS ON ITS OWN

    Even a number whose checksum agrees is shown before it acts, because the
    person holding the pack can see in one glance what no checksum can: that
    the name on the screen is the name in their hand.
    """
    if body.source != "ocr":
        return {"needed": False, "level": "none", "why": "", "verified": True}

    verified = bc.valid_gtin(scan.code)
    dispensing = body.context == "dispense"
    return {
        "needed": True,
        # "name" asks the operator to check the product name against the pack
        # as well as the digits. Dispensing gets it because that is where a
        # misread reaches a patient rather than a shelf.
        "level": "name" if dispensing else "tap",
        "verified": verified,
        "code": scan.code,
        "product": (product or {}).get("name", ""),
        "why": (
            "Read from the printed number rather than the bars. "
            + ("The check digit agrees, so the number itself is almost "
               "certainly right."
               if verified else
               "This number carries no check digit that agrees, so nothing "
               "can vouch for it but your eyes.")
            + (" Check the name against the pack in your hand before you "
               "accept it." if dispensing else " Check it before accepting.")
        ),
    }


def _match(db: Session, keys: list[str]) -> tuple[Product | None, int, str]:
    """Find the product, its pack multiplier, and how we recognised it.

    Order matters. The alias table wins over the product's own column because an
    alias can carry a pack size, and an outer carton scanned at goods receipt
    must book in the case rather than a single unit.
    """
    if not keys:
        return None, 1, ""

    # ONE ROUND TRIP, NOT THREE.
    #
    # This asked three questions in turn — the alias table, then the product's
    # own barcode, then its NAPPI code — and returned on the first hit. Three
    # queries is right when a query is free. Against the hosted database a
    # round trip is about a hundred milliseconds, so a scan that matched on
    # NAPPI spent three hundred of them asking.
    #
    # The same three conditions, OR'd, in one statement. The LEFT JOIN is what
    # preserves the precedence: an alias row comes back attached to its
    # product, so the rule below is decided in Python from data already in
    # hand rather than by asking again.
    rows = (
        db.query(Product, ProductBarcode)
        .outerjoin(ProductBarcode,
                   (ProductBarcode.product_id == Product.id)
                   & (ProductBarcode.code.in_(keys)))
        .filter(or_(ProductBarcode.id.isnot(None),
                    and_(Product.barcode.in_(keys), Product.barcode != ""),
                    and_(Product.nappi_code.in_(keys), Product.nappi_code != "")))
        .limit(8)
        .all()
    )
    if not rows:
        return None, 1, ""

    # The alias wins, and it wins for a reason worth keeping: only an alias
    # carries a pack size, so an outer carton scanned at goods receipt has to
    # book in the case rather than a single unit.
    for product, alias in rows:
        if alias is not None:
            return product, max(1, alias.pack_size or 1), (alias.label or "alternate code")
    for product, _alias in rows:
        if product.barcode and product.barcode in keys:
            return product, 1, "barcode"
    return rows[0][0], 1, "NAPPI code"


def _suggestions(db: Session, scan: bc.Scan, branch_id: int | None,
                 limit: int = 5) -> list[dict]:
    """What to offer when the code is unknown.

    A bare 'not found' makes the operator start again somewhere else. If the
    scanned string looks like text, it is very likely someone typing a product
    name into the scan box, and a name search is exactly right. If it is digits,
    a partial match catches the case where a code was stored with a typo or a
    supplier prefix.
    """
    text = (scan.code or scan.raw).strip()
    if len(text) < 3:
        return []
    like = f"%{text}%"
    # A scan is a search, so a line this branch has hidden is not offered as
    # a candidate either. Scanning the pack of a recalled batch should find
    # nothing, which is the honest answer, rather than offering it.
    from ..services import product_visibility
    rows = (
        product_visibility.only_visible(
            db.query(Product).filter(Product.active), db, branch_id)
        .filter(or_(
            Product.name.ilike(like),
            Product.barcode.ilike(like),
            Product.nappi_code.ilike(like),
            Product.active_ingredient.ilike(like),
        ))
        .order_by(Product.name)
        .limit(limit)
        .all()
    )
    return [{"id": p.id, "name": p.name, "barcode": p.barcode} for p in rows]


@router.post("")
def resolve(body: ScanIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Answer the scan, then write down that it happened.

    Two steps rather than one function, and the split is the point. `_answer`
    has four ways out of it — a script, a miss, a product, a product on an
    order — and a history written at each of them is a history missing the
    branch somebody adds next year. Recording it HERE means the answer and the
    record cannot drift apart, whatever shape the answer takes.
    """
    scan = bc.read(body.code)
    # WHERE THE OPERATOR IS, NOT WHERE THE FLAG IS. This read
    # `body.branch_id or default_branch(db).id`, which never consulted
    # the person scanning at all: the screen sends no branch, so every
    # till in the group asked Central Avenue's shelves. A pharmacist at
    # Kwekwe holding 120 capsules was told "This branch has none of that
    # in stock" while the inventory page beside her said 120.
    branch_id = branch_svc.standing_at(db, user, body.branch_id)
    out = _answer(body, scan, branch_id, db, user)
    _remember(db, body, scan, out, user, branch_id)
    return out


def _remember(db: Session, body: "ScanIn", scan: bc.Scan, out: dict,
              user: User, branch_id: int | None) -> None:
    """File the scan, and never let the filing cost somebody the scan.

    A till that refuses a pack because a log row would not write is worse than
    no log at all, so this swallows its own failure and says so in the server's
    log rather than to the operator. Everything it records is already decided
    and in `out`; it asks the database no questions of its own.
    """
    try:
        db.add(ScanEvent(
            code=(scan.code or scan.raw or "")[:200],
            raw=(scan.raw or "")[:400],
            symbology=scan.symbology,
            kind=out.get("kind") or "product",
            context=(body.context or "")[:16],
            source=(body.source or "")[:12],
            found=bool(out.get("found")),
            product_id=(out.get("product") or {}).get("id"),
            matched_on=(out.get("matched_on") or "")[:40],
            batch_number=(scan.batch or "")[:40],
            expiry_date=scan.expiry,
            branch_id=branch_id,
            user_id=user.id,
        ))
        db.commit()
    except Exception:  # noqa: BLE001 - the scan is the job; the note is not
        db.rollback()
        log.exception("Could not file a scan of %r", (scan.code or scan.raw)[:40])


def _answer(body: "ScanIn", scan: bc.Scan, branch_id: int | None,
            db: Session, user: User) -> dict:
    product, pack_multiplier, matched_on = _match(db, scan.keys)

    warnings = list(scan.warnings)
    out: dict = {
        "found": product is not None,
        "code": scan.code,
        "symbology": scan.symbology,
        "matched_on": matched_on,
        "quantity_multiplier": pack_multiplier,
        # Read straight off the pack. Goods receipt uses these to fill its form;
        # the till ignores them.
        "batch_number": scan.batch,
        "expiry_date": scan.expiry.isoformat() if scan.expiry else None,
        "serial": scan.serial,
        "product": None,
        # What was recognised. Declared on every response rather than left for
        # a caller to infer from which key is populated, because "product is
        # null" and "this is a script" are different facts and a screen that
        # confuses them opens the wrong thing.
        "kind": "product",
        "prescription": None,
        "suggestions": [],
        "warnings": warnings,
        # DECLARED ON EVERY PATH, not only where a product was found. A
        # caller that has to test whether the key exists before trusting it
        # will one day forget to, and the path it forgets on is the one where
        # nothing matched and somebody is about to pick from a list.
        "confirm": _confirmation(body, scan, None),
    }

    if not product:
        # A SCRIPT, BEFORE GIVING UP.
        #
        # This product prints a Code 128 of the script number along the bottom
        # of every dispensing label, and on a standalone sticker besides, and
        # could not read one: every path here resolved to a product, and a
        # script number is not a product. Scanning a label the pharmacy itself
        # produced answered "Nothing is stocked under that code." The barcode
        # was decoration — printed because it was asked for, connected to
        # nothing.
        #
        # Tried after the product and not before, so nothing that resolves
        # today can change what it resolves to. A script number and a GTIN do
        # not collide in practice, and if one ever did, the pack on the shelf
        # is the answer somebody scanning at a till meant.
        rx = script_scan.find(db, scan.code)
        if rx is not None:
            script_scan.note_scan(db, rx, user=user, where=body.context or "")
            db.commit()
            out["found"] = True
            out["kind"] = "prescription"
            out["matched_on"] = "script number"
            out["prescription"] = script_scan.shape(db, rx)
            may = out["prescription"]["may_dispense"]
            out["message"] = (out["prescription"]["refuse"] if not may
                              else f"Script {out['prescription']['rx_number']} "
                                   f"for {out['prescription']['patient']}.")
            if not may:
                out["warnings"] = warnings + [out["prescription"]["refuse"]]
            return out

        out["suggestions"] = _suggestions(db, scan, branch_id)
        # The checksum note is noise when we found the item anyway — a pharmacy's
        # own repack labels fail it routinely. It only earns its place here.
        out["message"] = (
            "Nothing is stocked under that code."
            if not out["suggestions"]
            else "Nothing is stocked under that code. Closest matches are below."
        )
        return out

    # A code we recognised but whose checksum disagrees is fine; drop the note
    # so a correct scan never shows a warning.
    out["warnings"] = [w for w in warnings if "check digit" not in w]
    out["product"] = _product_brief(db, product, branch_id)
    out["confirm"] = _confirmation(body, scan, out["product"])

    if body.context == "pos":
        # The till needs to know it can actually sell this, before the operator
        # has added it and started taking money.
        on_hand = out["product"]["quantity_on_hand"]
        if on_hand <= 0:
            out["warnings"].append("This branch has none of that in stock.")
        if product.schedule >= 5:
            out["warnings"].append(
                f"{schedule_policy.code_for(product.schedule)}. This must be "
                "dispensed against a "
                "prescription and entered in the register, not sold at the till."
            )
    elif body.context in ("stock", "receive"):
        # Offer the batch already on the shelf, so a repeat delivery of the same
        # lot tops up rather than creating a second batch with the same number.
        existing = (
            db.query(StockBatch)
            .filter(StockBatch.product_id == product.id)
            .filter(StockBatch.quantity_remaining > 0)
            # Nearest expiry first, and undated batches last — SQLite and
            # Postgres disagree on where NULLs sort, so it is said explicitly.
            .order_by(nulls_last(StockBatch.expiry_date.asc()))
            .limit(3)
            .all()
        )
        out["open_batches"] = [
            {
                "id": b.id,
                "batch_number": b.batch_number,
                "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
                "quantity_remaining": b.quantity_remaining,
            }
            for b in existing
        ]

    if body.context == "dispense":
        # CareXpress To-Be blueprint §5 and §8: the pack picked off the shelf is
        # checked against the prescription line before it goes out. The screen
        # says what matched; the dispensing re-checks the code itself, so a
        # verification cannot be claimed for a pack that was never this medicine.
        if scan.expiry and scan.expiry < date.today():
            out["warnings"].append(
                f"This pack expired on {scan.expiry:%d %b %Y}. Take another from the shelf.")
            out["expired"] = True
        out["script_line"] = None
        if body.prescription_id:
            line = (
                db.query(PrescriptionItem)
                .filter(PrescriptionItem.prescription_id == body.prescription_id)
                .filter(PrescriptionItem.product_id == product.id)
                .first()
            )
            if line:
                out["script_line"] = {"item_id": line.id, "product_id": product.id}
            else:
                out["warnings"].append(
                    f"{product.name} is not on this script. Check the pack against "
                    "what was prescribed.")

    if body.context == "receive" and body.order_id:
        line = (
            db.query(PurchaseOrderItem)
            .filter(PurchaseOrderItem.order_id == body.order_id)
            .filter(PurchaseOrderItem.product_id == product.id)
            .first()
        )
        if line:
            outstanding = max(0, (line.quantity_ordered or 0) - (line.quantity_received or 0))
            out["order_line"] = {
                "id": line.id,
                "quantity_ordered": line.quantity_ordered,
                "quantity_received": line.quantity_received,
                "outstanding": outstanding,
                "unit_cost": line.unit_cost,
            }
            if outstanding == 0:
                out["warnings"].append(
                    "Every unit on this order line has already been booked in. "
                    "Receiving more will over-receive the order."
                )
        else:
            # Not an error. Deliveries routinely include a substitution, and the
            # receiver needs to be told rather than blocked.
            out["warnings"].append(
                "That item is not on this order. It can still be booked in, but "
                "check the delivery note against what was ordered."
            )
    return out


@router.post("/link")
def link(body: LinkIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Teach the system a code it did not know.

    This is the payoff of the miss path. The operator scanned something, we did
    not have it, they picked the product by hand, and that pairing is worth
    keeping, because the next person to scan that pack should not repeat the
    search. A pharmacy that receives from two wholesalers teaches the catalogue
    its second set of codes in about a week of ordinary work, without anyone
    sitting down to do data entry.
    """
    scan = bc.read(body.code)
    if not scan.code:
        raise HTTPException(status_code=400, detail="That code is empty; nothing to save.")

    product = db.query(Product).get(body.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="That product no longer exists.")

    existing = (
        db.query(ProductBarcode)
        .filter(ProductBarcode.code.in_(scan.keys or [scan.code]))
        .first()
    )
    if existing:
        if existing.product_id == product.id:
            return {"ok": True, "already": True,
                    "message": f"{product.name} already answers to that code."}
        other = db.query(Product).get(existing.product_id)
        raise HTTPException(
            status_code=409,
            detail=(
                f"That code is already assigned to {other.name if other else 'another product'}. "
                "Remove it there first, or the same scan would mean two things."
            ),
        )
    if db.query(Product).filter(Product.barcode == scan.code, Product.id != product.id).first():
        raise HTTPException(
            status_code=409,
            detail="That code is another product's main barcode. Change it there first.",
        )
    # ALREADY ITS MAIN BARCODE, SO THERE IS NOTHING TO TEACH.
    #
    # Without this a second row appears carrying the same string as the
    # product's own barcode, and the two become impossible to tell apart: one
    # of them is a code the system lent to the product and one is a code
    # somebody typed, and removing either should do a different thing. Refusing
    # the duplicate keeps `adopted_primary` the whole truth about which it is.
    if (product.barcode or "").strip() == scan.code:
        return {"ok": True, "already": True,
                "message": f"That is already {product.name}'s main barcode."}

    row = ProductBarcode(
        product_id=product.id,
        code=scan.code,
        pack_size=max(1, body.pack_size or 1),
        label=body.label.strip(),
        source="learned",
        created_by=user.id,
        created_at=datetime.utcnow(),
    )
    db.add(row)
    # A product with no barcode at all should adopt the first one it is taught,
    # so shelf labels and the product page stop showing a blank. Recorded as a
    # loan, not a gift: `remove_code` gives it back.
    if not (product.barcode or "").strip() and row.pack_size == 1:
        product.barcode = scan.code
        row.adopted_primary = True
    db.commit()
    return {
        "ok": True,
        "id": row.id,
        "message": f"That code will now find {product.name}.",
    }


@router.get("/codes/{product_id}")
def codes_for(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).get(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="That product no longer exists.")
    rows = (
        db.query(ProductBarcode)
        .filter(ProductBarcode.product_id == product_id)
        .order_by(ProductBarcode.created_at.asc())
        .all()
    )
    # HOW OFTEN EACH CODE IS ACTUALLY SCANNED, WHICH IS WHAT SORTS THE REAL
    # ONES FROM THE MISTAKES. A code taught against the wrong product is
    # usually scanned once, by the person who taught it, and then never again;
    # the pack's true code is scanned every week. Somebody deciding which of
    # four codes to delete cannot tell them apart by looking at the digits.
    known = [r.code for r in rows]
    if product.barcode:
        known.append(product.barcode)
    seen: dict[str, tuple[int, datetime]] = {}
    if known:
        seen = {
            code: (int(times or 0), last)
            for code, times, last in (
                db.query(ScanEvent.code, func.count(ScanEvent.id),
                         func.max(ScanEvent.created_at))
                .filter(ScanEvent.code.in_(known))
                .group_by(ScanEvent.code)
                .all()
            )
        }

    def _history(code: str) -> dict:
        times, last = seen.get(code, (0, None))
        return {"times_seen": times,
                "last_seen": last.isoformat() if last else None}

    return {
        "primary": product.barcode or "",
        "primary_history": _history(product.barcode or ""),
        "codes": [
            {
                "id": r.id, "code": r.code, "pack_size": r.pack_size,
                "label": r.label, "source": r.source,
                # True where this row is the one the product is wearing as its
                # main barcode, so the screen can say that removing it takes
                # the main barcode with it.
                "is_primary": bool(r.adopted_primary
                                   and (product.barcode or "") == r.code),
                **_history(r.code),
            }
            for r in rows
        ],
    }


@router.delete("/codes/{code_id}")
def remove_code(code_id: int, db: Session = Depends(get_db)):
    """Take a code off a product, including the copy the product is wearing.

    Removing the row was half the job. The other half is `Product.barcode`: a
    product that had no barcode adopted the first code it was taught, and
    deleting the taught row left that copy behind, so `_match` went on finding
    the product by its own column. The code was gone from the list, the screen
    said it would no longer find this product, and the next scan found it
    anyway. That is the worst version of this bug, because the stated outcome
    and the real one disagree and nothing looks wrong.

    Only the lent copy is released. A barcode somebody entered by hand is the
    pharmacy's own data and stays, which is what `adopted_primary` is for.
    """
    row = db.query(ProductBarcode).get(code_id)
    if not row:
        raise HTTPException(status_code=404, detail="That code has already been removed.")

    product = db.query(Product).get(row.product_id)
    released = bool(row.adopted_primary and product
                    and (product.barcode or "") == row.code)
    if released:
        product.barcode = ""
    db.delete(row)
    db.commit()
    return {
        "ok": True,
        "released_primary": released,
        "message": ("That code will no longer find this product, and it is off "
                    "the product as its main barcode too, so the next scan of "
                    "that pack will come back unknown."
                    if released else
                    "That code will no longer find this product."),
    }


def _still_unknown(db: Session, codes: list[str]) -> set[str]:
    """Of these codes, the ones nothing in the catalogue answers to NOW.

    The history says what was true when the pack was scanned. Whether a code is
    still a gap is a question about the catalogue today, so it is asked today:
    one query, three columns, and a code taught this morning drops off the list
    this morning without anything having to go back and amend what happened.
    """
    if not codes:
        return set()
    taken: set[str] = set()
    for (code,) in db.query(ProductBarcode.code).filter(
            ProductBarcode.code.in_(codes)).all():
        taken.add(code)
    for code, nappi in db.query(Product.barcode, Product.nappi_code).filter(
            or_(Product.barcode.in_(codes), Product.nappi_code.in_(codes))).all():
        if code:
            taken.add(code)
        if nappi:
            taken.add(nappi)
    return set(codes) - taken


@router.get("/unknown")
def unknown_codes(days: int = 90, limit: int = 100,
                  db: Session = Depends(get_db)):
    """The packs that have been scanned here and that we do not stock.

    This is the scan history turned into work. Every one of these is either a
    line the pharmacy sells and has never catalogued, or a code on a pack it
    does sell that nothing has been taught yet, and until the history existed
    each one disappeared the moment the operator closed the dialog. The ones
    scanned most often are the ones costing the counter the most time.

    Codes somebody has since taught are gone from the list, because being
    unknown is checked against the catalogue rather than remembered.
    """
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 730)))
    want = max(1, min(limit, 200))
    groups = (
        db.query(ScanEvent.code,
                 func.count(ScanEvent.id).label("times"),
                 func.max(ScanEvent.id).label("latest"),
                 func.min(ScanEvent.created_at).label("first_seen"),
                 func.max(ScanEvent.created_at).label("last_seen"))
        .filter(ScanEvent.found.is_(False))
        .filter(ScanEvent.kind == "product")
        .filter(ScanEvent.code != "")
        .filter(ScanEvent.created_at >= since)
        .group_by(ScanEvent.code)
        .order_by(func.max(ScanEvent.created_at).desc())
        # Three times the asked-for number before the taught ones are dropped,
        # so a shop that has been tidying up still fills a page.
        .limit(want * 3)
        .all()
    )
    open_codes = _still_unknown(db, [g.code for g in groups])
    groups = [g for g in groups if g.code in open_codes][:want]

    # The most recent scan of each, by id, which is one query for the lot and
    # carries the batch and expiry so whatever is done next does not ask the
    # operator to read the pack a second time.
    latest = {
        e.code: e for e in (
            db.query(ScanEvent)
            .options(joinedload(ScanEvent.user))
            .filter(ScanEvent.id.in_([g.latest for g in groups]))
            .all()
        )
    } if groups else {}

    out = []
    for g in groups:
        last = latest.get(g.code)
        out.append({
            "code": g.code,
            "times_seen": int(g.times or 0),
            "first_seen": g.first_seen.isoformat() if g.first_seen else None,
            "last_seen": g.last_seen.isoformat() if g.last_seen else None,
            "context": (last.context if last else "") or "",
            "source": (last.source if last else "") or "",
            "symbology": (last.symbology if last else "") or "",
            "batch_number": (last.batch_number if last else "") or "",
            "expiry_date": (last.expiry_date.isoformat()
                            if last and last.expiry_date else None),
            "by": (last.user.full_name if last and last.user else ""),
        })
    return {"items": out, "days": days,
            "truncated": len(open_codes) > len(out)}


@router.get("/history")
def history(product_id: int | None = None, outcome: str = "", context: str = "",
            code: str = "", days: int = 30, page: int = 1, per_page: int = 50,
            db: Session = Depends(get_db)):
    """Every scan, newest first, with who made it and what it came back as.

    Paged through `services.paging` rather than a bare limit, because this is
    the table that grows by a row per scan and a list cut silently short is
    exactly how somebody concludes a pack was never scanned.
    """
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 730)))
    q = (db.query(ScanEvent)
         .options(joinedload(ScanEvent.product), joinedload(ScanEvent.user))
         .filter(ScanEvent.created_at >= since))
    if product_id:
        q = q.filter(ScanEvent.product_id == product_id)
    if code:
        q = q.filter(ScanEvent.code == code.strip())
    if context:
        q = q.filter(ScanEvent.context == context)
    if outcome == "found":
        q = q.filter(ScanEvent.found.is_(True))
    elif outcome == "missed":
        q = q.filter(ScanEvent.found.is_(False))
    q = q.order_by(ScanEvent.created_at.desc(), ScanEvent.id.desc())

    def shape(e: ScanEvent) -> dict:
        return {
            "id": e.id,
            "code": e.code,
            "raw": e.raw if e.raw and e.raw != e.code else "",
            "symbology": e.symbology or "",
            "kind": e.kind or "product",
            "context": e.context or "",
            "source": e.source or "",
            "found": bool(e.found),
            "matched_on": e.matched_on or "",
            "product_id": e.product_id,
            "product": e.product.name if e.product else "",
            "batch_number": e.batch_number or "",
            "expiry_date": e.expiry_date.isoformat() if e.expiry_date else None,
            "by": e.user.full_name if e.user else "",
            "at": e.created_at.isoformat() if e.created_at else None,
        }

    return paging.page(q, page=page, per_page=per_page).envelope(shape)


class ReceiveLineIn(BaseModel):
    """One scanned pack, booked in against an order."""
    product_id: int
    quantity: int = Field(..., gt=0)
    batch_number: str = ""
    expiry_date: str = ""      # ISO date; blank where the pack carries none
    unit_cost: float | None = None
    #: What is on the driver's paperwork. Sent on any scan of the delivery and
    #: filed on the first one, because a scanner works down a pallet and the
    #: note is read once.
    delivery_note: str = ""
    invoice_number: str = ""


@router.post("/receive/{order_id}")
def receive_line(
    order_id: int, body: ReceiveLineIn,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
    _may=Depends(_auth.requires("stock.receive")),
):
    """Book in what actually arrived, one line at a time.

    The existing path marks a whole order received and books every line in at
    its full ordered quantity. That is a reasonable shortcut and it stays, but
    it is not what happens at a back door: deliveries arrive short, arrive
    split across two days, and arrive with a substitution. Scanning only helps
    if the count that reaches stock is the count that came off the van.

    Batch and expiry are taken from the request rather than invented, because
    by the time this is called they have usually been read off the pack's
    DataMatrix rather than typed.
    """
    from datetime import date as _date

    from .. import helpers
    from ..models import PurchaseOrder
    from ..services import grv

    order = db.query(PurchaseOrder).get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="That order no longer exists.")
    if order.status == "cancelled":
        raise HTTPException(
            status_code=400,
            detail="This order was cancelled. Reinstate it before booking stock in against it.",
        )

    product = db.query(Product).get(body.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="That product no longer exists.")

    expiry = None
    if body.expiry_date:
        try:
            expiry = _date.fromisoformat(body.expiry_date)
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail=f"'{body.expiry_date}' is not a date we can read. Use YYYY-MM-DD.",
            )
        if expiry <= _date.today():
            raise HTTPException(
                status_code=400,
                detail=(
                    f"That pack expired on {expiry.isoformat()}. Do not book it in. "
                    "Quarantine it and raise it with the supplier."
                ),
            )

    line = (
        db.query(PurchaseOrderItem)
        .filter(PurchaseOrderItem.order_id == order_id)
        .filter(PurchaseOrderItem.product_id == product.id)
        .first()
    )
    if line:
        line.quantity_received = (line.quantity_received or 0) + body.quantity
        if body.unit_cost:
            line.unit_cost = body.unit_cost
    else:
        # A substitution or an extra. Recorded on the order so the delivery note
        # and the order can still be reconciled afterwards.
        line = PurchaseOrderItem(
            order_id=order_id, product_id=product.id,
            quantity_ordered=0, quantity_received=body.quantity,
            unit_cost=body.unit_cost or product.cost_price or 0.0,
        )
        db.add(line)

    batch = (body.batch_number or "").strip() or f"{order.order_number}-{product.id}"
    # THE DELIVERY THIS SCAN BELONGS TO.
    #
    # A scanned delivery is thirty of these calls over twenty minutes as
    # somebody works down a pallet, so they all join one document rather than
    # leaving thirty one-line receipts. It stays open until the order closes
    # or the working day does.
    receipt = grv.open_for(db, supplier_id=order.supplier_id, user=user,
                           order=order, branch_id=order.branch_id,
                           delivery_note=body.delivery_note,
                           invoice_number=body.invoice_number)
    made = None
    if product.category == "airtime":
        helpers.move_stock(db, product, body.quantity, "receive", user.id,
                           reference=order.order_number, in_packs=True)
    else:
        # A scanned delivery is counted in boxes, because that is what carries
        # the barcode.
        made = helpers.receive_stock_batch(
            db, product, body.quantity, user.id, in_packs=True,
            batch_number=batch, expiry_date=expiry,
            unit_cost=body.unit_cost or line.unit_cost or None,
            reference=order.order_number,
        )
    db.flush()
    grv.line(db, receipt, product=product, packs=body.quantity,
             unit_cost=body.unit_cost or line.unit_cost,
             batch=made, batch_number=batch, expiry_date=expiry,
             order_item_id=line.id)
    helpers.record_register_entry(db, product, body.quantity, "receive", user.id,
                                  reference=order.order_number)
    if body.unit_cost:
        product.cost_price = body.unit_cost

    if order.status == "draft":
        order.status = "sent"

    outstanding = sum(
        max(0, (l.quantity_ordered or 0) - (l.quantity_received or 0)) for l in order.items
    )
    # Nothing left to unload, so the document is finished. Until then it stays
    # open and the next scan joins it.
    if outstanding == 0:
        grv.close(db, receipt)
    db.commit()

    return {
        "ok": True,
        "outstanding": outstanding,
        "grv_number": receipt.grv_number,
        "quantity_received": line.quantity_received,
        "message": (
            f"{body.quantity} × {product.name} booked in on batch {batch}."
            + (" Nothing further is outstanding on this order." if outstanding == 0 else "")
        ),
    }
