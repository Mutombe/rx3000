from datetime import date, datetime, time, timedelta

from fastapi import (APIRouter, Body, Depends, File, Form, Header,
                     HTTPException, Request, Response, UploadFile)
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import branch_scope
from .. import schedule_policy as _schedule_policy
from .. import auth, helpers, schemas
from ..auth import get_current_user, require_role
from ..database import get_db
from ..services import bins, demand, order_approval, order_send, sold, sourcing, spreadsheet, stock_watch, paging, price_history
from ..services import (config, levels, quarantine, stepup, stock_reasons,
                        supplier_returns, valuation, order_messages)
from ..services import permissions
from ..services import posting
from ..services import grv
from ..services import receiving
from ..services import fefo
from ..services import export_name
from ..models import (
    # GOODSRECEIPTLINE WAS USED AND NEVER IMPORTED, so taking a line
    # back off a delivery raised NameError and 500'd - on the same
    # screen whose add-line was also broken. Both halves of booking
    # in stock were down and the DELETE had never once been called.
    Dispensing, GoodsReceipt, GoodsReceiptLine, PrescriptionItem,
    Product, PurchaseOrder,
    PurchaseOrderItem,
    Branch, Sale, SaleItem, StockAlert, StockBatch, StockMovement, Supplier,
    SupplierReturn, User,
)

router = APIRouter(prefix="/api", tags=["stock"], dependencies=[Depends(get_current_user)])


# ---------- products ----------
def _product_search(db: Session, q: str, category: str, low_stock: bool,
                    category_id: int = 0, branch_id: int | None = None,
                    include_hidden: bool = False):
    """Every product search on this router.

    `include_hidden` is for the products list and NOTHING else. A manager has
    to see what they have hidden in order to put it back - "the only place
    where they can undo that action is in the product" - so that one screen
    gets the row back, marked. A picker, a typeahead or a counter search gets
    a catalogue with the hidden lines simply not in it.
    """
    query = db.query(Product).filter(Product.active)
    if not include_hidden:
        from ..services import product_visibility
        query = product_visibility.only_visible(query, db, branch_id)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(
            Product.name.ilike(like),
            Product.barcode.ilike(like),
            Product.nappi_code.ilike(like),
            # The code the shop's own staff know the line by, which is what
            # they read off a shelf label when the name is ambiguous.
            Product.stock_code.ilike(like),
        ))
    if category:
        query = query.filter(Product.category == category)
    if category_id:
        # The pharmacy's own department, which is a different question from
        # `category` above — see StockCategory.
        query = query.filter(Product.category_id == category_id)
    if low_stock:
        query = query.filter(Product.quantity_on_hand <= Product.reorder_level)
    return query.order_by(Product.name)


@router.get("/products", response_model=list[schemas.ProductOut])
def list_products(q: str = "", category: str = "", category_id: int = 0,
                  low_stock: bool = False, limit: int = 300,
                  counter_only: bool = False, include_hidden: bool = False,
                  at_branch: int = 0,
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Capped list, for pickers and typeaheads that want a shortlist.

    `counter_only` narrows it to what may lawfully be sold at a till: the
    schedules the jurisdiction pack puts on the `otc` route. Opt-in rather than
    the default, because this same list is the stock catalogue, where a
    pharmacy must be able to see every line it owns.

    The till searched this endpoint unfiltered, so a cashier could find a PP10
    and basket it. The sale itself is refused in `pos_router.create_sale`
    whatever the client sends; this is what stops somebody being offered a
    medicine they will then be told they may not sell, which reads as the
    software being broken rather than as the rule it is.

    Carries `here` as well as `quantity_on_hand`, because this list feeds the
    pickers somebody chooses a medicine from and the two numbers are different
    questions: the group holds forty, and this counter can reach none of them.
    Filled in one query for the page rather than one per row.
    """
    # The same branch the stock figures below are counted at, deliberately.
    # A row saying "12 in stock here" beside a line hidden somewhere else
    # would be two answers to "where am I standing".
    #
    # `at_branch` lets a caller ask about a shop other than its own, and the
    # transfer note is the case: it is choosing what to send FROM Chinamano
    # while the person doing it sits at Central Avenue.
    #
    # IT HAS TO NAME A REAL SHOP OF THIS PHARMACY. `standing_at` checks a
    # named branch against what the caller may SEE, and for somebody with
    # the run of the group that check is "no restriction" - which answered
    # `at_branch=99999` with a straight face and a shelf of zeroes for every
    # row. Zero is a claim about a shelf. A branch that does not exist has
    # no shelf, so the question falls back to where the caller is standing
    # rather than being answered with a number nobody should act on.
    if at_branch and not db.query(Branch.id).filter(
            Branch.id == at_branch).first():
        at_branch = 0
    standing = _branch_of(db, user, at_branch)
    search = _product_search(db, q, category, low_stock, category_id,
                             branch_id=standing,
                             include_hidden=include_hidden)
    rows = search.limit(limit).all()
    if counter_only:
        from .. import schedule_policy
        over_the_counter = set(schedule_policy.schedules_for_route("otc"))
        # SAID, NOT HIDDEN.
        #
        # This filtered the scheduled lines OUT of the result. The intent was
        # sound - do not offer a cashier something the sale will refuse - but
        # the counter then typed the exact name of a medicine with 9 units on
        # the shelf and read "Nothing on file matches". 193 of the 382
        # products at one branch answered that way. A line that exists, in
        # stock, two feet from the person asking, reported as not existing,
        # which is a worse account of the rule than the refusal would have
        # been.
        #
        # So the rows come back and carry their verdict. The sale is still
        # refused by `pos_router.create_sale` whatever any client sends - the
        # control has not moved, only the explanation has.
        #
        # An unclassified line is still NOT counter stock: `policy_for` falls
        # back to the freest schedule for a null, and inheriting that here
        # would put sixteen thousand unclassified imports on the till.
        for row in rows:
            ok = row.schedule in over_the_counter
            row.counter_sale = ok
            if not ok:
                code = schedule_policy.code_for(row.schedule)
                row.counter_note = (
                    f"{code}. Dispense it against a prescription - it cannot "
                    f"be sold at the till."
                    if row.schedule is not None else
                    "Not classified yet, so it cannot be sold at the till "
                    "until somebody says what it is.")
    branch_id = standing
    # WHAT IS HIDDEN, AND WHY, on the one screen that is shown it. Asked once
    # for the whole page rather than per row.
    if include_hidden and rows:
        from ..services import product_visibility
        from ..models import HiddenProduct
        marks = {h.product_id: h for h in db.query(HiddenProduct)
                 .filter(HiddenProduct.branch_id == standing,
                         HiddenProduct.product_id.in_(
                             [r.id for r in rows])).all()}
        for row in rows:
            mark = marks.get(row.id)
            row.hidden = mark is not None
            row.hidden_reason = (product_visibility.said(mark.reason)
                                 if mark is not None else None)
    if branch_id is not None and rows:
        from ..services import branches as branch_svc
        ids = [r.id for r in rows]
        here = branch_svc.on_hand_many(
            db, ids, branch_id, sellable_only=True)
        # WHAT IS HERE AND CANNOT GO OUT YET, alongside what can.
        #
        # `sellable_only` is right for `here` and is only half the answer on a
        # stock list. The dispensary search and the scanner have both sent
        # `here_undated` since they were written; this list, which is where
        # somebody decides whether to reorder, sent `here` alone - so a shelf
        # holding 287,935 undated units read "0 on hand" and the next action
        # was to order more of what was already there.
        everything = branch_svc.on_hand_many(db, ids, branch_id)
        for row in rows:
            # Set on the ORM object so the response model picks it up. The
            # attribute is not a column, which is exactly why it has to be set
            # here rather than left to a default: `response_model` drops what
            # it is not given and the field would silently stay null.
            row.here = here.get(row.id, 0)
            # The difference, floored at zero. Quarantined and expired stock
            # is in it too, which is honest: all of it is here and none of it
            # can be handed over, and the product page breaks it down further
            # for anybody who needs to know which.
            row.here_undated = max(
                0, int(everything.get(row.id, 0)) - int(here.get(row.id, 0)))
    return rows


@router.delete("/products/{product_id}")
def deactivate_product(product_id: int, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user),
                       _may=Depends(auth.requires("stock.deactivate"))):
    """Retire a product. Deactivates rather than deletes.

    A product that has ever been sold or dispensed cannot be removed: the sale
    line, the batch, the movement and the controlled-register entry all point at
    it, and an auditor asking what was dispensed last March is entitled to a
    name rather than a dangling id. Deactivating takes it out of every picker
    and every reorder list while leaving the history readable, which is what
    "delete this product" actually means in a pharmacy.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if not product.active:
        raise HTTPException(status_code=400,
                            detail=f"{product.name} is already retired.")
    on_hand = product.quantity_on_hand or 0
    product.active = False
    db.commit()
    return {
        "id": product.id,
        "name": product.name,
        "active": False,
        "message": f"{product.name} has been retired. Its history is kept.",
        # Said out loud rather than discovered at the next stock count.
        "warning": (f"{on_hand} unit(s) are still on hand. Write them off or "
                    "transfer them before the next count.") if on_hand else "",
    }


@router.get("/products/paged")
def list_products_paged(
    q: str = "", category: str = "", low_stock: bool = False,
    page: int = 1, per_page: int = paging.DEFAULT_PER_PAGE,
    include_hidden: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The browse list, which reports how many products there are.

    542 products behind a cap of 300 is not a shorter answer, it is a wrong one:
    242 lines of stock that the screen said nothing about.
    """
    # The browse list is the manager's screen, so it is shown what it has
    # hidden - marked by the envelope below - rather than quietly short.
    standing = _branch_of(db, user)
    result = paging.page(
        _product_search(db, q, category, low_stock, branch_id=standing,
                        include_hidden=include_hidden),
        page=page, per_page=per_page)
    # WHAT IS ACTUALLY ON THE SHELF. The sibling `list_products` has filled
    # this since the day somebody read "0 on hand" over 287,935 undated units
    # and ordered more of what was already there. THIS endpoint - the browse
    # list, the one the inventory page actually calls - never did, and
    # `ProductOut.here` is not a column, so `model_validate` left it null and
    # every row on the products page read zero. At every branch, for everyone,
    # for as long as paging has existed. A delivery of 424 lines went onto the
    # Kwekwe shelf and the screen that exists to show it said nothing had
    # arrived.
    #
    # Same two figures as the sibling, for the same reason: `here` is what can
    # be handed over, `here_undated` is what is here and cannot go out yet.
    # Reporting only the first is how a full shelf reads as an empty one.
    from ..services import branches as branch_svc
    ids = [r.id for r in result.items]
    if ids:
        sellable = branch_svc.on_hand_many(
            db, ids, standing, sellable_only=True)
        everything = branch_svc.on_hand_many(db, ids, standing)
        for row in result.items:
            row.here = sellable.get(row.id, 0)
            row.here_undated = max(
                0, int(everything.get(row.id, 0)) - int(sellable.get(row.id, 0)))

    if include_hidden:
        from ..models import HiddenProduct
        from ..services import product_visibility
        marks = {h.product_id: h for h in db.query(HiddenProduct)
                 .filter(HiddenProduct.branch_id == standing,
                         HiddenProduct.product_id.in_(
                             [r.id for r in result.items])).all()}
        for row in result.items:
            mark = marks.get(row.id)
            row.hidden = mark is not None
            row.hidden_reason = (product_visibility.said(mark.reason)
                                 if mark is not None else None)
    return result.envelope(
        lambda x: schemas.ProductOut.model_validate(x, from_attributes=True).model_dump()
    )


# Looking a product up by barcode used to be here: one query matching the code
# against two columns. POST /api/scan is the real one — it reads the symbology,
# resolves a pack multiplier, carries its warnings, and knows about the codes a
# product has been taught. A till that used the shallow one would scan an outer
# and sell a single.

@router.get("/products/{product_id}/variants")
def product_variants(product_id: int, db: Session = Depends(get_db)):
    """Other products that are the same medicine.

    A pharmacy stocks one molecule several times over: the brand and two
    generics, the same generic from two importers, 20s and 30s of the same pack.
    They are separate products because they have separate stock and separate
    prices, and they must stay that way, but the person at the counter is
    holding a script for a *medicine*, and needs to see the alternatives before
    telling a patient the price.

    Grouped on the active ingredient, which is the only thing that makes two
    products interchangeable. Not on the name: "Atorvastatin" and "Atorva-Gen"
    share nothing in their names and are the same medicine, while "Panado" and
    "Panadeine" nearly share theirs and are not.

    Strength is reported rather than filtered on. A 10mg and a 20mg atorvastatin
    are the same molecule and the substitution is a clinical judgement about
    halving a tablet, not something this endpoint should make silently.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="That product no longer exists.")

    molecule = (product.active_ingredient or "").strip()
    if not molecule:
        # Said plainly rather than answered with an empty list. No alternatives
        # and "we cannot tell" are different answers, and only one of them is a
        # reason to go and fill in the field.
        return {
            "product": product.name,
            "molecule": "",
            "known": False,
            "reason": ("No active ingredient is recorded for this product, so "
                       "there is no way to tell what it is interchangeable with."),
            "variants": [],
        }

    rows = (
        db.query(Product)
        .filter(func.lower(Product.active_ingredient) == molecule.lower())
        .filter(Product.id != product.id)
        .filter(Product.active.is_(True))
        .order_by(Product.unit_price)
        .all()
    )
    here = round(product.unit_price or 0, 2)
    return {
        "product": product.name,
        "molecule": molecule,
        "known": True,
        "reason": "",
        "this_price": here,
        "variants": [{
            "id": v.id,
            "name": v.name,
            "strength": v.strength or "",
            "pack_size": v.pack_size or "",
            "manufacturer": v.manufacturer or "",
            "schedule": v.schedule or 0,
            "price": round(v.unit_price or 0, 2),
            # What the patient would save, which is the number the conversation
            # at the counter is actually about.
            "difference": round((v.unit_price or 0) - here, 2),
            "on_hand": v.quantity_on_hand or 0,
            "same_strength": (v.strength or "").strip().lower()
                             == (product.strength or "").strip().lower(),
        } for v in rows],
    }


@router.get("/products/{product_id}/usage")
def product_usage(product_id: int, months: int = 12,
                  db: Session = Depends(get_db)):
    """What has gone out, month by month, and what came in to replace it.

    A stock item's page can say how much is on the shelf today. It cannot say
    whether that is a lot, and the difference between "forty is plenty" and
    "forty is a fortnight" is the whole of buying. The incumbent gives this its
    own tab for the same reason.

    Read off the stock movements rather than off sales and dispensings
    separately: every way a unit leaves the shelf writes one, including the
    ones a sales report never sees — a write-off, a transfer to another branch,
    a correction after a count. A buyer looking at a month that dropped wants
    to know it was breakages and not demand.

    Grouped in Python, not in SQL. `strftime` is SQLite's and `to_char` is
    PostgreSQL's, and this application runs on both; one product over a year is
    a few hundred rows and the portability is worth more than the grouping.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    months = max(1, min(int(months or 12), 36))
    # From the first of the month, so the earliest bar is a whole month rather
    # than whatever part of one the window happened to start in.
    first = (date.today().replace(day=1)
             - timedelta(days=31 * (months - 1))).replace(day=1)
    rows = (db.query(StockMovement)
            .filter(StockMovement.product_id == product_id,
                    StockMovement.created_at >= datetime(first.year, first.month, 1))
            .order_by(StockMovement.created_at).all())

    buckets: dict[str, dict] = {}
    cursor = first
    while cursor <= date.today():
        buckets[f"{cursor.year:04d}-{cursor.month:02d}"] = {
            "month": f"{cursor.year:04d}-{cursor.month:02d}",
            "out": 0, "in": 0, "adjusted": 0, "written_off": 0, "moved": 0,
        }
        cursor = (cursor.replace(day=28) + timedelta(days=7)).replace(day=1)

    for m in rows:
        when = m.created_at or datetime.utcnow()
        key = f"{when.year:04d}-{when.month:02d}"
        bucket = buckets.get(key)
        if bucket is None:
            continue
        delta = int(m.quantity_delta or 0)
        kind = (m.movement_type or "").lower()
        if kind == "sale":
            bucket["out"] += -delta
        elif kind in ("receive", "purchase"):
            bucket["in"] += delta
        elif kind in ("write_off", "writeoff", "waste"):
            bucket["written_off"] += -delta
        elif kind.startswith("transfer"):
            bucket["moved"] += delta
        else:
            bucket["adjusted"] += delta

    series = list(buckets.values())
    went_out = sum(b["out"] for b in series)
    # The months that have actually happened, so a window longer than the
    # product's history does not divide the average down to nothing.
    counted = max(1, len([b for b in series if any(
        b[k] for k in ("out", "in", "adjusted", "written_off", "moved"))]))
    return {
        "months": series,
        "out_total": went_out,
        "in_total": sum(b["in"] for b in series),
        "written_off_total": sum(b["written_off"] for b in series),
        "a_month": round(went_out / counted, 1),
        "busiest": max(series, key=lambda b: b["out"])["month"] if series else "",
    }


def _branch_of(db: Session, user: User, asked: int = 0) -> int:
    """Which shelf this person is standing at.

    `asked` is a shop the REQUEST named, and it is checked rather than
    trusted: `standing_at` only honours a branch this caller may see, and
    falls back to where they are placed for one they may not. The transfer
    note needs it - it counts the stock at the branch the van is leaving
    FROM, which for head office is not the branch they are standing in, and
    without it the screen offers a picker twelve hundred units that are in
    another city.

    One line now, because the question is the same one the till, the
    dispensary and the mixing bench ask, and it was being answered five
    different ways. This copy read the placement but never the `X-Branch`
    header, so somebody with the run of the group who had PICKED a shop was
    answered with their own instead of the one they chose.
    """
    from ..services import branches as branch_svc
    return branch_svc.standing_at(db, user, asked or None)


@router.get("/products/hide-reasons")
def hide_reasons(_: User = Depends(get_current_user)):
    """The reasons a line may be taken off a branch's searches.

    Served rather than written into the screen, so there is one list. The
    codes are stored on the row and the sentences are shown; keeping the
    wording here means it can be improved without migrating rows that
    managers are relying on.

    Mounted ABOVE `/products/{product_id}`: a path parameter would otherwise
    swallow "hide-reasons" and answer 422 for a word.
    """
    from ..services import product_visibility
    return [{"code": code, "said": said}
            for code, said in product_visibility.REASONS.items()]


@router.post("/products/{product_id}/hide")
def hide_product(product_id: int, body: schemas.HideProduct,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 _may=Depends(auth.requires("product.hide"))):
    """Take this line off this branch's searches.

    NOT A WRITE-OFF, and the difference is the point. The quantity on hand
    is untouched; what changes is whether anybody can FIND the line to put
    it in a bag. A recalled batch, a line whose price is wrong, a shelf
    holding nothing but expired packs - in each case the medicine has to
    stop being offered today and none of them destroys stock.

    Branch-scoped, so a manager at one shop is not deciding for the other
    two. The row carries who, when and why.
    """
    from ..services import product_visibility
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail="No such product.")
    if body.reason not in product_visibility.REASONS:
        # Named rather than silently accepted. A reason outside the list
        # would be stored and then read back as "no reason was recorded",
        # which is worse than refusing.
        raise HTTPException(
            status_code=400,
            detail="Pick one of the reasons on the list: "
                   + ", ".join(product_visibility.REASONS.values()) + ".")
    branch_id = _branch_of(db, user)
    row = product_visibility.hide(db, product_id, branch_id, body.reason,
                                  user, body.note)
    db.commit()
    where = db.query(Branch).filter(Branch.id == branch_id).first()
    return {
        "hidden": True,
        "said": f"{product.name} is no longer offered at "
                f"{(where.name if where else 'this branch')}. "
                f"{product_visibility.said(row.reason)}. The stock figure is "
                f"unchanged, and a script already written for it still "
                f"dispenses.",
        "reason": product_visibility.said(row.reason),
    }


@router.delete("/products/{product_id}/hide")
def show_product(product_id: int, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 _may=Depends(auth.requires("product.hide"))):
    """Put it back on this branch's searches."""
    from ..services import product_visibility
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail="No such product.")
    branch_id = _branch_of(db, user)
    was = product_visibility.show(db, product_id, branch_id)
    db.commit()
    return {
        "hidden": False,
        "said": (f"{product.name} can be found again."
                 if was else
                 f"{product.name} was already being offered here."),
    }


@router.get("/products/{product_id}", response_model=schemas.ProductDetail)
def get_product(product_id: int, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Everything the product record page needs in one call."""
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    batches = (
        db.query(StockBatch)
        .filter(StockBatch.product_id == product_id, StockBatch.quantity_remaining > 0)
        .order_by(StockBatch.expiry_date.is_(None), StockBatch.expiry_date)
        .all()
    )
    movements = (
        db.query(StockMovement)
        .filter(StockMovement.product_id == product_id)
        .order_by(StockMovement.created_at.desc())
        .limit(40)
        .all()
    )
    # Dispensings hang off prescription items, not products directly
    dispensed = (
        db.query(func.coalesce(func.sum(Dispensing.quantity), 0))
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .filter(PrescriptionItem.product_id == product_id)
        .scalar()
    )
    sold = (
        db.query(func.coalesce(func.sum(SaleItem.quantity), 0))
        .join(Sale, SaleItem.sale_id == Sale.id)
        # Both ways a sale is reversed put the goods back, so neither counts as sold.
        .filter(SaleItem.product_id == product_id,
                Sale.status.notin_(("void", "credited")))
        .scalar()
    )
    return {
        "product": product,
        "batches": batches,
        "movements": movements,
        "units_dispensed": int(dispensed or 0),
        "units_sold": int(sold or 0),
        # Per PACK cost against a UNIT count. This page showed 5,560,312.00
        # here while `shelf.at_cost` beside it showed the true 11,120.62.
        "stock_value": valuation.at_cost(product),
        "shelf": _shelf_figures(db, product, batches, user),
        # What this line has been priced at, and who moved it. Carried with
        # the product rather than behind another click: "why is this the
        # price" is asked while looking at the price.
        "price_history": price_history.for_product(db, product.id),
        # Where it comes from and what was last paid, which is the other half
        # of the same question and was only answerable from the supplier's
        # side until now.
        "buying": _recent_purchases(db, product.id),
        # And who to buy it from next time, on their actual record rather
        # than on a rating somebody invented.
        "sourcing": sourcing.for_product(db, product.id),
        # Where it has lived. The one stock event that left no trace anywhere
        # else, which is exactly the one asked about when stock cannot be found.
        "bin_history": bins.history(db, product.id),
    }


def _recent_purchases(db: Session, product_id: int, limit: int = 8) -> list[dict]:
    """Who this line was last bought from, and what was paid.

    The data was always there and could only be read from the supplier's side:
    open a supplier and see every line they supply. That answers a buyer's
    question and not a pharmacist's, which is asked while looking at one
    medicine and is "who do we get this from, when did it last come in, and
    has the price moved".

    Ordered by when the order was raised rather than when it arrived, because
    an order that has not arrived is the interesting one when a shelf is
    empty. Whether it arrived is said on the row.
    """
    rows = (
        db.query(PurchaseOrderItem, PurchaseOrder, Supplier)
        .join(PurchaseOrder, PurchaseOrderItem.order_id == PurchaseOrder.id)
        .outerjoin(Supplier, PurchaseOrder.supplier_id == Supplier.id)
        .filter(PurchaseOrderItem.product_id == product_id)
        .order_by(PurchaseOrder.created_at.desc())
        .limit(max(1, min(limit, 50)))
        .all()
    )
    out = []
    for item, order, supplier in rows:
        ordered = item.quantity_ordered or 0
        got = item.quantity_received or 0
        out.append({
            "order_id": order.id,
            "order_number": order.order_number or "",
            "at": order.created_at,
            "received_at": order.received_at,
            "supplier_id": order.supplier_id,
            "supplier": supplier.name if supplier else "",
            "ordered": ordered,
            "received": got,
            "unit_cost": round(item.unit_cost or 0.0, 2),
            "status": order.status or "",
            # Said in words, because "sent" beside "3 of 10" is the finding.
            "standing": ("Received in full" if got and got >= ordered
                         else f"{got} of {ordered} received" if got
                         else "Nothing received yet"),
        })
    return out


def _shelf_figures(db: Session, product: Product, batches: list, user: User) -> dict:
    """The figures a buyer decides on, rather than the ones a record happens to hold.

    The product page showed what the catalogue stores: a quantity, a cost and a
    price. None of those answers the question somebody opens this page with,
    which is always one of "have I got any", "what did it really cost me" and
    "when do I run out".

      packs and units      the shelf holds units and a buyer orders packs. The
                           incumbent shows both side by side for that reason,
                           and a pharmacy that reads one as the other orders
                           thirty times too many.
      here                 what THIS branch holds, as against the group. The
                           difference between those two has caused more trouble
                           in this system than any other single thing.
      average cost         weighted over the stock actually on the shelf, not
                           the catalogue's idea of cost. Two deliveries at
                           different prices and the catalogue is wrong about
                           both.
      days of cover        on hand divided by what actually goes out. The only
                           figure here that answers "when do I reorder", and
                           the one the record never held.
    """
    per_pack = max(1, product.units_per_pack or 1)
    units = int(product.quantity_on_hand or 0)

    branch_id = _branch_of(db, user)
    here = int(db.query(func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
               .filter(StockBatch.product_id == product.id,
                       StockBatch.branch_id == branch_id,
                       StockBatch.quantity_remaining > 0,
                       helpers.may_go_out()).scalar() or 0)
    here_undated = int(db.query(func.coalesce(func.sum(StockBatch.quantity_remaining), 0))
                       .filter(StockBatch.product_id == product.id,
                               StockBatch.branch_id == branch_id,
                               StockBatch.quantity_remaining > 0,
                               StockBatch.expiry_date.is_(None)).scalar() or 0)

    # Weighted over what is left, so a large old batch does not go on setting
    # the average after it has been sold.
    on_shelf = [b for b in batches if (b.quantity_remaining or 0) > 0]
    held = sum(b.quantity_remaining for b in on_shelf)
    avg_cost = (round(sum((b.unit_cost or 0.0) * b.quantity_remaining for b in on_shelf)
                      / held, 4) if held else round(product.unit_cost(), 4))

    on_order = int(db.query(func.coalesce(
        func.sum(PurchaseOrderItem.quantity_ordered - PurchaseOrderItem.quantity_received), 0))
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.order_id)
        .filter(PurchaseOrderItem.product_id == product.id,
                PurchaseOrder.status.notin_(("received", "cancelled"))).scalar() or 0)

    # What actually leaves the shelf, over a window long enough to mean
    # something and short enough to still be true.
    #
    # Counted off sale lines, not off the stock ledger. This read movements of
    # type "sale" and was therefore ZERO for every product of every pharmacy
    # that brought its trading history in, because an invoice import writes no
    # movements on purpose. Days of cover is described above as the only figure
    # on this page that answers "when do I reorder", and on a real catalogue it
    # was blank on all sixteen thousand lines. See services/sold.
    ninety = date.today() - timedelta(days=90)
    recent = sold.for_product(db, product.id, ninety)
    out_90 = recent["units"]
    a_day = round(out_90 / 90.0, 3) if out_90 > 0 else 0.0

    # And what the line has actually earned, over a year, which is the
    # question "how much have we made from this drug" asked plainly. The two
    # percentages below answer a different one: what the margin WOULD be on
    # the next sale at today's prices. That is the same number whether four
    # boxes went out this year or four hundred.
    earned = sold.for_product(db, product.id, date.today() - timedelta(days=365))
    # And how many people it reached, over the same year, from the same table.
    # A line worth four thousand a year to six patients and one worth four
    # thousand a year to four hundred are not the same line, and this page
    # showed them identically.
    reached = sold.people_for_product(db, product.id,
                                      date.today() - timedelta(days=365))

    each = product.per_unit()
    return {
        "units": units,
        "packs": round(units / per_pack, 2),
        "per_pack": per_pack,
        "here": here,
        "here_undated": here_undated,
        "on_order": on_order,
        "avg_cost": avg_cost,
        "unit_cost": round(product.unit_cost(), 4),
        "each": round(each, 4),
        # What the pharmacy makes on it, from the cost the shelf actually
        # carries rather than the one the catalogue remembers.
        "markup_percent": (round(100.0 * (each - avg_cost) / avg_cost, 1)
                           if avg_cost > 0 else None),
        "margin_percent": (round(100.0 * (each - avg_cost) / each, 1)
                           if each > 0 else None),
        "at_cost": round(units * avg_cost, 2),
        "at_retail": round(units * each, 2),
        "a_day": a_day,
        "out_90": out_90,
        "sold_90_revenue": recent["revenue"],
        # A year of trade in this one line: units, takings, and what was kept.
        "year": earned,
        # And who it went to over the same year.
        "reached": reached,
        # Blank rather than infinity where nothing moves: "never runs out" is
        # not a fact about the medicine, it is the absence of one. Blank too
        # where the record has gone negative, because "minus thirty days of
        # cover" is not a shortage measured, it is a count that needs fixing —
        # and the page says that separately.
        "days_cover": (round(units / a_day) if a_day > 0 and units > 0 else None),
        # The record and the batches behind it disagreeing is worth saying out
        # loud. It is the difference between a shelf that is empty and a shelf
        # nobody has counted, and only one of those is fixed by ordering.
        "disagrees": units != (here + here_undated),
        # What an adjustment of this line may be worth before a second person
        # is asked. Sent so the modal knows whether it may close on the click:
        # an optimistic dialog that unmounts before the answer has nowhere to
        # show a password prompt, so it has to know beforehand which kind of
        # adjustment this is. Zero means nobody is ever asked.
        "adjust_threshold": config.number(db, "stock.adjust_threshold", 0.0),
        "reorder_level": int(product.reorder_level or 0),
        "max_level": int(product.max_level or 0),
        "reorder_quantity": int(product.reorder_quantity or 0),
        # How much to order to reach the ceiling. The question that follows
        # "order now", and the one a floor on its own cannot answer.
        "to_max": (max(0, int(product.max_level or 0) - units)
                   if (product.max_level or 0) > 0 else None),
    }


#: Which kinds are asked for a brand and a generic, and which for one plain
#: name. It mirrors `KIND_FIELDS` in Stock.tsx, where the form decides what to
#: draw; the two have to agree or the screen asks for something the server
#: will not accept.
_CLINICAL_KINDS = {"medicine"}


def _needs_a_name(category: str) -> str:
    if (category or "medicine") in _CLINICAL_KINDS:
        return "A medicine needs a generic name, a brand name, or both."
    return "Give this a product name."


@router.post("/products", response_model=schemas.ProductOut)
def create_product(body: schemas.ProductCreate, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user),
                   _may=Depends(auth.requires("stock.create"))):
    data = body.model_dump()

    # A stock code is the pharmacy's own name for a line, and it is what an
    # import matches on. Two products answering to the same one means an
    # upload updates whichever the query returns first, silently, and the
    # other drifts. Checked here rather than left to a unique index because a
    # constraint violation reaches the counter as a 500.
    code = (data.get("stock_code") or "").strip()
    if code:
        clash = (db.query(Product)
                 .filter(func.upper(Product.stock_code) == code.upper())
                 .first())
        if clash:
            raise HTTPException(409, f"Stock code {code} already belongs to "
                                     f"{clash.name}. Two lines cannot share one.")
    # THE DISPLAY NAME IS COMPOSED, NOT TYPED.
    #
    # The form asks for the brand and the generic; `name` is what 379 other
    # places read, what the label prints and what a claim carries, so it is
    # built here rather than left to the browser. Doing it on the server
    # means an importer, a script and the screen cannot each invent their
    # own spelling of the same rule.
    #
    # A caller that sends neither keeps whatever `name` it sent, which is
    # every importer and every integration written before this.
    data["name"] = Product.compose_name(
        data.get("brand_name", ""), data.get("generic_name", ""),
        data.get("name", ""))
    if not data["name"]:
        # SAID IN THE WORDS OF THE KIND BEING CREATED. A bottle of water and
        # a box of gloves are not medicines and are not asked for a generic
        # name, so telling whoever is adding one that "a medicine needs a
        # generic name" names three fields, two of which are not on their
        # screen.
        raise HTTPException(400, _needs_a_name(data.get("category", "")))

    opening = data.pop("quantity_on_hand", 0)
    product = Product(**data, quantity_on_hand=0)
    db.add(product)
    db.flush()
    if opening > 0 and product.category != "airtime":
        helpers.receive_stock_batch(db, product, opening, user.id, batch_number="OPENING", reference="opening stock")
    elif opening > 0:
        product.quantity_on_hand = opening
    db.commit()
    db.refresh(product)
    return product


def _bin_field(slot: int) -> str:
    """The column for one of a product's three shelves."""
    return "bin_location" if slot == 1 else f"bin_location_{slot}"


@router.put("/products/{product_id}", response_model=schemas.ProductOut)
def update_product(product_id: int, body: schemas.ProductWrite,
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    # Read before the loop overwrites them. This endpoint rewrites every field
    # whether or not it moved, so the only way to know a price changed is to
    # have held the old one.
    before = {"selling": product.unit_price, "cost": product.cost_price}

    # WHO MAY MOVE A PRICE.
    #
    # `stock.price` was declared in the capability list and enforced nowhere,
    # so it read as a rule and was not one: any signed-in account could change
    # what the shop charges for anything, through the ordinary product form,
    # and nothing about the screen would have looked wrong.
    #
    # Gated on the CHANGE rather than on the endpoint, deliberately. A
    # pharmacist holds `stock.create` and not `stock.price`, and locking the
    # whole form would stop them correcting a strength or a pack size, which
    # is most of what this form is for and none of what the rule is about.
    # THE TWO PRICES ARE TWO DIFFERENT ACTS and are asked about separately.
    #
    # Both were `stock.price`, so recording what a supplier charged needed a
    # manager. The person who knows that figure is whoever is holding the
    # invoice when the delivery lands, and a rule they cannot satisfy does not
    # produce a manager - it produces a cost price that stays wrong until
    # somebody notices the margin. Every valuation and reorder in between
    # reads the stale number. So `stock.cost` is broad and `stock.price`,
    # which faces the public and is a judgement rather than a transcription,
    # is not.
    def _changed(was, now) -> bool:
        return round(float(was or 0), 4) != round(float(now or 0), 4)

    refused = []
    if (_changed(before["selling"], body.unit_price)
            and not permissions.can(db, user, "stock.price")):
        refused.append("selling price")
    if (_changed(before["cost"], body.cost_price)
            and not permissions.can(db, user, "stock.cost")):
        refused.append("cost price")
    if refused:
        raise HTTPException(
            status_code=403,
            detail=(f"Changing the {' and the '.join(refused)} is not yours to "
                    "do. Everything else on this form you may edit: save it "
                    "with that figure left as it is."))
    # All three shelves, because a line can be kept in three places and a
    # change to the second one is as much a move as a change to the first.
    # The first version read only `bin_location`, so setting a back store
    # location through this form wrote no trail at all.
    was_bins = {slot: getattr(product, _bin_field(slot)) for slot in (1, 2, 3)}

    for key, value in body.model_dump().items():
        setattr(product, key, value)

    # AND THE DISPLAY NAME RE-COMPOSED, BUT ONLY FROM SOMETHING.
    #
    # The form sends the brand and the generic; `name` follows from them, by
    # the same rule the create path uses. The guard on it is the one that
    # matters: a product made before these columns existed has NEITHER, and
    # composing from two empty strings would blank the only name it has -
    # on an ordinary edit of a bin location, through a form where nobody
    # typed a name at all. So the fallback is the name already on the row,
    # and a row with nothing to compose from keeps it untouched.
    composed = Product.compose_name(
        body.brand_name, body.generic_name, product.name or "")
    if composed:
        product.name = composed
    if not (product.name or "").strip():
        # THE CONSTRAINT THAT USED TO LIVE ON THE SCHEMA.
        #
        # `name` was required and non-empty on the way in, which refused this
        # request before the route could compose anything - the reason no
        # product of any kind could be created from the form. Relaxing it
        # moved the rule here, and it has to be here on BOTH write paths or
        # an edit that clears the brand and the generic saves a row with no
        # name at all, which is the fault the constraint existed to stop.
        raise HTTPException(400, _needs_a_name(product.category or ""))

    # Trimmed and cut to the column width on the way in, so a bin typed with a
    # trailing space is the same shelf as one typed without, everywhere.
    for slot in (1, 2, 3):
        field = _bin_field(slot)
        setattr(product, field, bins.normalise(getattr(product, field)))
        bins.record(db, product, was_bins[slot], user=user, source="form", slot=slot)

    for field, was in before.items():
        price_history.record(
            db, product, field=field, was=was,
            now=product.unit_price if field == "selling" else product.cost_price,
            user=user, source="form")

    db.commit()
    db.refresh(product)
    return product


# ---------- movements / adjustments ----------
@router.get("/stock/upload/example")
def stock_upload_example(
        user: User = Depends(require_role("admin", "pharmacist", "manager"))):
    """A file that loads, for somebody who has not sent one before.

    Declared before the POST beside it for readability only; the two differ by
    method, so order does not decide which one answers.

    The commonest way this feature failed was that nobody knew what to put in
    the file: the screen named a few columns in a hint and left the rest to be
    guessed, so a first attempt was usually a refusal and a second was a phone
    call. The headings come from the same module that reads a file, so the
    example cannot drift away from what the parser accepts.
    """
    from fastapi.responses import Response
    from ..services import stock_upload as up

    return Response(
        content=up.example_csv(),
        media_type="text/csv",
        headers={"Content-Disposition":
                 'attachment; filename="'
                 + export_name.export_filename(
                     "RX5000 stock upload example", extension="csv") + '"'},
    )


@router.post("/stock/upload")
def stock_upload(csv_text: str = Body(..., embed=True),
                 apply: bool = Body(default=False, embed=True),
                 reference: str = Body(default="", embed=True),
                 branch_id: int | None = Body(default=None, embed=True),
                 db: Session = Depends(get_db),
                 user: User = Depends(require_role("admin", "pharmacist", "manager"))):
    """Load a catalogue or a delivery from a spreadsheet.

    Two steps, always: `apply=false` returns exactly what would happen and
    writes nothing. The price import beside this can only update; this one
    creates as well, which is the half a pharmacy needs on the day it arrives
    from another system.
    """
    from ..services import stock_upload as up

    try:
        rows, mapping = up.read(csv_text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    lines = up.plan(db, rows, mapping, branch_id=branch_id)
    counts = {a: sum(1 for l in lines if l.action == a)
              for a in ("create", "update", "skip", "refuse")}
    result = {
        "applied": False,
        "columns_read": sorted(mapping.keys()),
        "columns_ignored": [c for c in (rows[0].keys() if rows else [])
                            if c not in mapping.values()],
        "rows": len(rows),
        **counts,
        "units": sum(l.quantity for l in lines if l.action in ("create", "update")),
        "lines": [{
            "row": l.row, "key": l.key, "name": l.name, "action": l.action,
            "reason": l.reason, "product_id": l.product_id,
            "changes": l.changes, "quantity": l.quantity,
            "batch": l.batch, "expiry": l.expiry, "warning": l.warning,
        } for l in lines[:400]],
        "truncated": len(lines) > 400,
        # Carried OUTSIDE the truncated list on purpose. `lines` stops at 400
        # and the row that prompted this check was 11,701 of 16,038: a warning
        # that only ever appears inside the first four hundred rows is a
        # warning nobody will ever be shown.
        "questions": [{"row": l.row, "name": l.name, "says": l.warning}
                      for l in lines if l.warning],
    }
    if not apply:
        return result

    written = up.apply(db, rows, mapping, lines, user_id=user.id,
                       branch_id=branch_id, reference=reference)
    result["applied"] = True
    result.update(written)
    result["message"] = (
        f"{written['created']} product(s) created, {written['updated']} updated, "
        f"{written['units']:,} unit(s) received into {written['batches']} batch(es).")
    return result


@router.post("/stock/adjust")
def adjust_stock(body: schemas.StockAdjust, request: Request,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 acting: User = Depends(auth.acting_user),
                 x_step_up: str = Header(default=""),
                 _may=Depends(auth.requires("stock.adjust"))):
    product = db.get(Product, body.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    # AGAINST THE SHELF THIS PERSON IS STANDING AT, NOT `quantity_on_hand`.
    #
    # This refused on `product.quantity_on_hand`, which is a product-level
    # column and not a shelf - `quantity-on-hand-is-never-a-shelf`. The two
    # drift, and when they do the refusal is unarguable and wrong:
    #
    #   ACETAZOLAMIDE 250MG 100S, 21 December. The modal said "Currently 102
    #   on hand" - `here`, the branch's own batches, which is what the
    #   screen has shown all along. A dispenser wrote off one pack of 100.
    #   `quantity_on_hand` on that row was FOUR, so 4 - 100 came to -96 and
    #   the adjustment was refused as making stock negative, over a shelf
    #   that had enough.
    #
    # So the check asks the question the screen is answering: the same
    # branch, the same batches, the same `may_go_out` filter that decides
    # what can actually leave. One number, read twice, instead of two
    # numbers disagreeing - and the refusal now says which shelf it means,
    # because "would make stock negative" over a shelf showing 102 is a
    # sentence nobody can act on.
    # THE SAME FUNCTION THE MODAL READS, not a second query that agrees
    # today. `branch_svc.on_hand_many` is what fills `here`, which is the
    # figure printed as "Currently N on hand" directly above the box being
    # typed into - so the check and the sentence cannot come apart.
    #
    # IT DELIBERATELY COUNTS EXPIRED STOCK, and that is right here even
    # though it would be wrong for dispensing: writing off a pack that has
    # expired is the commonest reason to open this dialog at all, and a
    # guard that excluded expired stock would refuse exactly the adjustment
    # somebody came to make. Quarantined stock is already out of it.
    from ..services import branches as branch_svc

    branch_id = _branch_of(db, user)
    shelf = int(branch_svc.on_hand_many(
        db, [product.id], branch_id).get(product.id, 0) or 0)
    if shelf + body.quantity_delta < 0:
        raise HTTPException(
            status_code=400,
            detail=f"There are {shelf} unit(s) of {product.name} on this "
                   f"branch's shelf, so {body.quantity_delta} cannot come "
                   f"off it. Adjust by {-shelf} or less, or move stock in "
                   f"first.")

    # A PASSWORD ON THE LARGE ONES, AND ONLY THE LARGE ONES.
    #
    # `stock.adjust` has been a registered step-up action all along, with the
    # reason written out — "an adjustment with no invoice or script behind it
    # is how shrinkage is hidden, it should cost somebody a password" — and no
    # endpoint has ever asked for it. The control existed on paper only.
    #
    # Asking on every adjustment would undo something deliberate: the
    # pharmacist is the person standing at the shelf who can SEE the count is
    # wrong, and a correction that cannot be made at the moment it is noticed
    # is a correction that does not get made. That is why they hold the
    # capability at all, and why the dialog closes on the click.
    #
    # So it is worth, not act. `stock.adjust_threshold` is the money above
    # which a second person is asked, and it ships at zero, which asks for
    # nobody: a pharmacy turns it on by naming a figure that means something
    # to them. Priced per unit, because the delta is in units.
    threshold = config.number(db, "stock.adjust_threshold", 0.0)
    worth = abs(valuation.at_cost(product, body.quantity_delta))
    if threshold > 0 and worth > threshold:
        # The person standing here, matching the grant they were just issued.
        stepup.demand(db, action_key="stock.adjust", token=x_step_up, actor=acting)

    # WHY, from the list, and refused if it is not on it.
    #
    # A code the client invents would sail straight through and the column
    # would be free text again with fewer characters in it. Empty is still
    # allowed: a receipt and a transfer say why in movement_type, and every
    # movement written before this column existed has none.
    reason = stock_reasons.get(body.reason_code)
    if body.reason_code and reason is None:
        raise HTTPException(
            400, f"{body.reason_code!r} is not a reason this system knows. "
                 + "Use one of: "
                 + ", ".join(r.code for r in stock_reasons.REASONS) + ".")

    # A correction and a write-off arrive on the same endpoint, and they are not
    # the same act: one says the count was wrong, the other says goods left the
    # building. They are separate capabilities for that reason, and this is the
    # one place the caller chooses which of the two it is writing. Without this
    # check, widening stock.adjust to the pharmacist — who should be able to
    # correct the shelf they are standing at — would have handed them write-offs
    # as well, through a dropdown, with no screen anywhere looking wrong.
    #
    # The reason now says which of the two it is, so a caller cannot label a
    # write-off as a miscount to get past the capability: damaged, expired,
    # recalled and missing all write off whatever movement_type was sent.
    if reason is not None and reason.writes_off:
        body.movement_type = "write_off"
    # AND WHAT IT IS WORTH, WEIGHED AGAINST THE PERSON MAKING IT.
    #
    # `worth` is already in hand above, where the threshold uses it to decide
    # whether to ask a second person. That threshold is the pharmacy's one
    # figure for everybody. This is the other half, and it is the half that
    # never worked: a grant can say "this assistant may adjust up to fifty
    # dollars, and no more than two hundred dollars in a day", and until now
    # it could be typed, saved, shown on the permissions screen, and weighed
    # against nothing at all.
    #
    # One stamp, and the capability recorded is the one that describes the
    # act. A correction and a write-off arrive on this endpoint together, as
    # the comment above sets out, and they are bounded separately because
    # "the count was wrong" and "goods left the building" are not the same
    # thing to bound. The acting person, matching the gate on the signature.
    worth_of_it = abs(float(worth or 0.0))
    if body.movement_type == "write_off":
        permissions.spend(db, request, acting, "stock.write_off",
                          amount=worth_of_it)
    else:
        permissions.spend(db, request, acting, "stock.adjust",
                          amount=worth_of_it)

    # The script that was on screen, carried into whichever of the three
    # paths this correction takes, so the trail reads the same either way.
    rx_id = body.prescription_id or None

    if product.category == "airtime":
        helpers.move_stock(db, product, body.quantity_delta, body.movement_type, acting.id,
                           reference=body.reference, notes=body.notes,
                           prescription_id=rx_id, reason_code=body.reason_code)
    elif body.quantity_delta > 0:
        helpers.receive_stock_batch(
            db, product, body.quantity_delta, user.id,
            batch_number=body.batch_number, expiry_date=body.expiry_date,
            reference=body.reference, movement_type=body.movement_type, notes=body.notes,
            prescription_id=rx_id, reason_code=body.reason_code,
        )
    else:
        # write-offs / stocktake variances may consume expired stock
        helpers.consume_stock_fefo(
            db, product, -body.quantity_delta, body.movement_type, user.id,
            reference=body.reference, notes=body.notes, allow_expired=True,
            prescription_id=rx_id, reason_code=body.reason_code,
        )
    entry_type = "receive" if body.quantity_delta > 0 else "adjustment"
    helpers.record_register_entry(db, product, body.quantity_delta, entry_type, user.id, reference=body.reference or body.movement_type)
    db.commit()
    # BOTH NUMBERS, BECAUSE THE CALLER IS TALKING ABOUT ONE SHELF.
    #
    # This returned the group total and the dialog announced it as "12 to 52 on
    # this shelf": a branch figure before, a group figure after, and a sentence
    # asserting they are the same shelf. The adjustment moved one branch's
    # batches, so that is the number the person who made it is owed.
    from ..services import branches as branch_svc
    _branch = _branch_of(db, user)
    _here = (branch_svc.on_hand_many(db, [product.id], _branch).get(product.id, 0)
             if _branch is not None else product.quantity_on_hand)
    return {"ok": True, "quantity_on_hand": product.quantity_on_hand,
            "here": _here}


# ---------- batches / expiry ----------
# GET /stock/batches was here, unpaged. /stock/batches/paged replaced it.


@router.get("/stock/batches/paged")
def list_batches_paged(
    product_id: int | None = None,
    expiring_within_days: int | None = None,
    include_empty: bool = False,
    page: int = 1, per_page: int = paging.DEFAULT_PER_PAGE,
    db: Session = Depends(get_db),
    # Behind `stock.view`, for the reason written out on the movement
    # history below: a batch register is the shelf's own record and
    # nothing but the Inventory screen reads it.
    _may=Depends(auth.requires("stock.view")),
):
    """Batches on hand, paged.

    1,606 batches behind a cap of 500. Batch records are what an expiry sweep
    and a recall both work from, so a list that stops a third of the way through
    is the wrong tool for the two jobs it exists to do.
    """
    # Every batch row names its medicine, and that was a query a batch: two
    # hundred and forty-eight batches came to a hundred and twelve queries and
    # eleven seconds in production, for a screen an expiry sweep lives on.
    query = db.query(StockBatch).options(joinedload(StockBatch.product))
    if product_id:
        query = query.filter(StockBatch.product_id == product_id)
    if not include_empty:
        query = query.filter(StockBatch.quantity_remaining > 0)
    if expiring_within_days is not None:
        query = query.filter(StockBatch.expiry_date <= date.today() + timedelta(days=expiring_within_days))
    result = paging.page(query.order_by(StockBatch.expiry_date.asc()), page=page, per_page=per_page)
    return result.envelope(
        lambda x: schemas.BatchOut.model_validate(x, from_attributes=True).model_dump()
    )


@router.get("/stock/reconcile")
def stock_reconcile(limit: int = 200, db: Session = Depends(get_db)):
    """Does each product's own count agree with the batches behind it?

    The ledger has had a control-versus-subledger check since it was written.
    Stock is kept in two places the same way and had none.
    """
    from ..services import stock_reconcile as recon
    return recon.reconcile(db, limit=limit)


@router.post("/stock/batches/{batch_id}/write-off")
def write_off_batch(batch_id: int, request: Request,
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user),
                    acting: User = Depends(auth.acting_user),
                    _may=Depends(auth.requires("stock.write_off"))):
    """Write off a batch's remaining stock (expired / damaged).

    The second door to a write-off, and it has to be bounded by the same
    figure as the first. `/stock/adjust` is where a write-off is usually
    made and where a grant's ceiling is weighed; a bound enforced on one of
    two routes to the same act is a bound somebody finds their way around
    without ever meaning to, because both routes are offered by the product.
    """
    batch = db.get(StockBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    if batch.quantity_remaining <= 0:
        raise HTTPException(status_code=400, detail="Batch has no remaining stock")
    product = batch.product
    qty = batch.quantity_remaining
    # Priced the same way `/stock/adjust` prices its own, so one grant means
    # one figure whichever screen the write-off was made from.
    permissions.spend(db, request, acting, "stock.write_off",
                      amount=abs(float(valuation.at_cost(product, qty) or 0.0)))
    batch.quantity_remaining = 0
    # Never below nothing.
    #
    # This subtracted the batch's remainder from the product's own count
    # whether or not the product had ever held that much, and the two are
    # allowed to drift, so writing off a batch could leave a product at minus
    # seven, which every screen then showed to a dispenser as its stock. A
    # negative shelf count is not information, it is arithmetic showing
    # through; /stock/reconcile is where the drift itself is read.
    product.quantity_on_hand = max(0, (product.quantity_on_hand or 0) - qty)
    db.add(StockMovement(
        product_id=product.id, movement_type="adjustment", quantity_delta=-qty,
        balance_after=product.quantity_on_hand,
        reference=f"WRITE-OFF {batch.batch_number}",
        notes=f"batch write-off (exp {batch.expiry_date})", user_id=user.id,
    ))
    helpers.record_register_entry(db, product, -qty, "adjustment", user.id, reference=f"WRITE-OFF {batch.batch_number}")
    db.commit()
    # BOTH NUMBERS, BECAUSE THE CALLER IS TALKING ABOUT ONE SHELF.
    #
    # This returned the group total and the dialog announced it as "12 to 52 on
    # this shelf": a branch figure before, a group figure after, and a sentence
    # asserting they are the same shelf. The adjustment moved one branch's
    # batches, so that is the number the person who made it is owed.
    from ..services import branches as branch_svc
    _branch = _branch_of(db, user)
    _here = (branch_svc.on_hand_many(db, [product.id], _branch).get(product.id, 0)
             if _branch is not None else product.quantity_on_hand)
    return {"ok": True, "written_off": qty,
            "quantity_on_hand": product.quantity_on_hand, "here": _here}


# GET /stock/movements was here, capped at 200 against 5,143 rows —
# ninety-six per cent of the stock history unreachable, and nothing said
# so. /stock/movements/paged replaced it.


@router.get("/stock/movements/paged")
def list_movements_paged(
    product_id: int | None = None,
    q: str = "",
    movement_type: str = "",
    reason_code: str = "",
    user_id: int | None = None,
    branch_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1, per_page: int = paging.DEFAULT_PER_PAGE,
    db: Session = Depends(get_db),
    # WHAT `stock.view` ACTUALLY CLOSES.
    #
    # The capability names seeing the shelf, and it was added so the Inventory
    # tab could be opened to every role rather than only to the ones who COUNT
    # stock. A capability the browser consults and the server does not is the
    # worst of both: an administrator switches it off on the role matrix, the
    # tab disappears, and the data is still there to anybody who types the URL.
    #
    # It is enforced here and on the batch register - the two reads only the
    # Inventory screen makes. The product search is deliberately NOT behind
    # it: the till and the dispensary look a product up in order to sell or
    # dispense it, those acts have their own capabilities, and a shop whose
    # administrator narrows who may browse stock must not stop being able to
    # serve the person at the counter.
    _may=Depends(auth.requires("stock.view")),
):
    """Movement history, paged and filtered HERE.

    This was the worst of them: 5,143 movements behind a cap of 200. Ninety-six
    per cent of the stock history was unreachable from the screen that exists to
    show it, and nothing said so.

    THE FILTERS USED TO RUN ON THE PAGE, WHICH IS WORSE THAN NOT HAVING THEM

    The screen filtered the twenty five rows it had already been given. Type a
    medicine's name and it searched a twenty fifth of one per cent of the
    history and said "no matches" with complete confidence. A filter that
    quietly narrows to what is already on screen does not fail loudly — it
    gives a wrong answer that looks like a right one, and somebody acts on it.

    So every filter is a predicate on the query, applied before the count and
    before the page is cut.
    """
    # Each row names its medicine, and naming them one at a time is a round trip
    # a row: fifty-five queries for a page of fifty, and sixteen seconds against
    # the hosted database. One more query loads the lot. Who and where are
    # loaded the same way, now that the row says them.
    query = (db.query(StockMovement)
             .options(selectinload(StockMovement.product),
                      selectinload(StockMovement.user),
                      selectinload(StockMovement.branch)))
    if product_id:
        query = query.filter(StockMovement.product_id == product_id)
    if movement_type:
        query = query.filter(StockMovement.movement_type == movement_type)
    if reason_code:
        query = query.filter(StockMovement.reason_code == reason_code)
    if user_id:
        query = query.filter(StockMovement.user_id == user_id)
    if branch_id:
        query = query.filter(StockMovement.branch_id == branch_id)
    if date_from:
        query = query.filter(StockMovement.created_at >= date_from)
    if date_to:
        # Through the end of that day, not up to midnight at the start of it.
        # Off by one here loses a whole day's corrections and looks like data
        # that is simply missing.
        query = query.filter(
            StockMovement.created_at < datetime.combine(date_to, time.max))
    if q.strip():
        like = f"%{q.strip()}%"
        query = (query.join(Product, Product.id == StockMovement.product_id)
                 .filter(or_(Product.name.ilike(like),
                             Product.stock_code.ilike(like),
                             Product.barcode.ilike(like),
                             StockMovement.reference.ilike(like),
                             StockMovement.notes.ilike(like))))
    result = paging.page(query.order_by(StockMovement.created_at.desc()),
                         page=page, per_page=per_page)
    return result.envelope(
        lambda x: schemas.StockMovementOut.model_validate(x, from_attributes=True).model_dump()
    )


# ---------- suppliers ----------
@router.get("/suppliers", response_model=list[schemas.SupplierOut])
def list_suppliers(db: Session = Depends(get_db)):
    return db.query(Supplier).order_by(Supplier.name).all()


@router.post("/suppliers", response_model=schemas.SupplierOut)
def create_supplier(body: schemas.SupplierBase, db: Session = Depends(get_db),
                    _: User = Depends(auth.requires("supplier.manage"))):
    supplier = Supplier(**body.model_dump())
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.put("/suppliers/{supplier_id}", response_model=schemas.SupplierOut)
def update_supplier(supplier_id: int, body: dict = Body(...),
                    db: Session = Depends(get_db),
                    _: User = Depends(auth.requires("supplier.manage"))):
    """Correct a supplier.

    Suppliers could be created and listed and never changed. A wholesaler
    changes its bank account, which they do, and which is exactly the message
    a fraudster imitates, and the pharmacy had nowhere to record the new one
    except a note beside the old one. A payment made against a stale account
    number is not a data-entry problem.
    """
    supplier = db.get(Supplier, supplier_id)
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")

    if "name" in body:
        name = str(body["name"] or "").strip()
        if not name:
            raise HTTPException(
                status_code=400,
                detail="A supplier needs a name. It is on every order and "
                       "every invoice they send.")
        supplier.name = name[:160]
    # EVERY FIELD IS WIDTH-LIMITED HERE, which is why the creditors ones are
    # added to this tuple rather than taken from the body wholesale: the
    # column widths are the contract, and a 400-character "VAT number" is a
    # database error at the end of a long form rather than a trimmed value.
    for field, width in (("contact_person", 120), ("phone", 30), ("email", 120),
                         ("account_number", 60), ("payment_terms", 60),
                         ("vendor_number", 40), ("vat_number", 40),
                         ("tin_number", 40), ("address", 400),
                         ("bank_account_name", 120), ("bank_name", 120),
                         ("bank_branch", 120),
                         ("notes", 400)):
        if field in body and hasattr(supplier, field):
            setattr(supplier, field, str(body[field] or "").strip()[:width])
    if "active" in body and hasattr(supplier, "active"):
        supplier.active = bool(body["active"])
    db.commit()
    db.refresh(supplier)
    return supplier


@router.delete("/suppliers/{supplier_id}")
def retire_supplier(supplier_id: int, db: Session = Depends(get_db),
                    _: User = Depends(require_role("admin", "manager"))):
    """Retire a supplier. Never deleted. Their name is on every order.

    Refused while money is still owed. A supplier taken off the list with an
    outstanding balance is a debt that stops appearing on the creditors ageing,
    and a debt nobody can see is one nobody pays.
    """
    supplier = db.get(Supplier, supplier_id)
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")
    if not hasattr(supplier, "active"):
        raise HTTPException(
            status_code=400,
            detail="Suppliers on this database cannot be retired.")

    # What is still owed, from the invoices themselves. Computed here rather
    # than trusting a stored balance, because a stored balance is the thing
    # that drifts and this is the one moment it must not.
    from ..models import SupplierInvoice

    # By status rather than by a paid-to-date column, because there is no such
    # column: payments are allocated to invoices in their own table, and an
    # invoice is "paid" when that allocation covers it. Summing the unsettled
    # ones is the same question asked the way the schema answers it.
    owed = float(
        db.query(func.coalesce(func.sum(SupplierInvoice.total), 0.0))
        .filter(SupplierInvoice.supplier_id == supplier.id,
                SupplierInvoice.status.notin_(
                    ("paid", "cancelled", "written_off")))
        .scalar() or 0.0)
    if owed and abs(owed) > 0.005:
        raise HTTPException(
            status_code=400,
            detail=f"{supplier.name} is still owed {owed:.2f}. Settle or write "
                   f"it off first. Retiring them takes the balance off the "
                   f"creditors ageing, and a debt nobody can see is one nobody "
                   f"pays.")
    supplier.active = False
    db.commit()
    return {"ok": True, "message": f"{supplier.name} retired."}



# ---------- purchase orders ----------
# GET /orders was here: the same list capped at 100, superseded by
# /orders/paged, which every screen uses. Two hundred and seventeen orders
# behind a cap of a hundred is the bug the paged one was written to fix,
# and leaving the capped twin in place leaves that bug where somebody can
# wire it again by accident.


@router.get("/orders/paged")
def list_orders_paged(
    status: str = "",
    page: int = 1, per_page: int = paging.DEFAULT_PER_PAGE,
    db: Session = Depends(get_db),
):
    """Purchase orders, paged. 217 orders behind a cap of 100."""
    # The supplier and every ordered line with its product, in one go rather
    # than four round trips an order.
    query = db.query(PurchaseOrder).options(
        joinedload(PurchaseOrder.supplier),
        selectinload(PurchaseOrder.items).joinedload(PurchaseOrderItem.product),
    )
    if status:
        query = query.filter(PurchaseOrder.status == status)
    result = paging.page(query.order_by(PurchaseOrder.created_at.desc()), page=page, per_page=per_page)
    return result.envelope(
        lambda x: schemas.POOut.model_validate(x, from_attributes=True).model_dump()
    )


# DECLARED BEFORE /orders/{order_id}, AND IT HAS TO BE.
#
# FastAPI matches routes in declaration order, so with the parameterised one
# first this path is read as an order id, fails to parse as an integer, and
# answers 422 — a queue that exists and cannot be reached.
@router.get("/orders/awaiting-approval")
def orders_awaiting_approval(db: Session = Depends(get_db),
                             _: User = Depends(get_current_user)):
    """Draft orders over the threshold that nobody has signed off.

    The queue. Without one, approval is a thing somebody discovers at the
    moment they try to send — the worst time, and usually the wrong person.
    """
    rows = order_approval.awaiting(db)
    return {
        "threshold": order_approval.threshold(db),
        "orders": [{
            **schemas.POOut.model_validate(o, from_attributes=True).model_dump(),
            "value": order_approval.value_of(o),
        } for o in rows],
        "count": len(rows),
    }


# Declared BEFORE /orders/{order_id}, and it has to stay that way.
#
# FastAPI matches paths in the order they are registered, so with the
# parameterised route first, "suggest" is handed to it as an order id and
# the buying screen gets a 422 saying "Input should be a valid integer".
# This was a POST until it became a proposal, which is why it has never
# collided before: nothing else posts to /orders/{id}. The same trap is
# written up in pharmacies_router.py, where it cost a screen.
@router.get("/orders/suggest")
def suggest_orders(branch_id: int | None = None, db: Session = Depends(get_db),
                   _user: User = Depends(get_current_user)):
    """What is worth buying, why, and from whom. Writes nothing.

    THIS USED TO BE A POST THAT RAISED REAL ORDERS AND SHOWED NOBODY ANYTHING

    One press created a purchase order per supplier, committed, and reported a
    count. The buyer's first sight of what had been decided was a list of
    drafts already in the database, and the only way to disagree with a line
    was to go and cancel an order. A suggestion nobody sees before it happens
    is not a suggestion.

    So the sweep proposes and `POST` accepts. The split matters more here than
    it looks: the proposal can now carry the reasoning, and the reasoning is
    the whole of the difference between this and a reorder level. A buyer who
    cannot see why a line is on the list cannot tell a good suggestion from an
    arithmetic error, so they either take all of it or none of it, and taking
    none of it is what happens.

    WHAT IS LEFT OUT, AND SAID

    Lines nobody has ever bought have no supplier to address an order to; they
    are named rather than guessed at, because an order a wholesaler cannot
    fill is worse than a line on a list. Lines whose count has drifted below
    nothing are named too: they are treated as empty for the arithmetic, and
    the count is what actually needs fixing.
    """
    rows = demand.for_branch(db, branch_id=branch_id)

    suppliers: dict[int, dict] = {}
    unassigned: list[dict] = []
    miscounted: list[dict] = []
    capped: list[dict] = []
    # ONE QUERY FOR THE CATALOGUE, NOT ONE PER LINE.
    #
    # `demand` has already walked every active product to work out what is
    # short; fetching each one again inside this loop asked the database for
    # the same two thousand rows a second time, one at a time, on a screen
    # somebody opens to decide a morning's buying.
    goods: dict[int, Product] = {
        product.id: product for product in
        db.query(Product).filter(Product.active).all()}

    for row in rows.values():
        if row["counted_below_nothing"] is not None:
            miscounted.append({
                "product_id": row["product_id"], "product": row["product"],
                "counted": row["counted_below_nothing"],
            })

        want = int(round(row["short"]))
        if want <= 0:
            continue

        # Never above what the shop has said it wants to hold. A forecast that
        # ignores the ceiling fills a stockroom on one busy fortnight.
        #
        # AND IT SAYS WHEN IT CUT SOMETHING. A maximum below what a line will
        # actually sell is the stale min-max table this whole sweep exists to
        # replace, and the only moment anybody could notice is this one. Cut
        # quietly, the shop runs out and the forecast gets the blame.
        ceiling = row["max_level"]
        if ceiling:
            room = ceiling - row["on_hand"] - row["on_order"]
            allowed = max(0, int(room))
            if allowed < want:
                capped.append({
                    "product_id": row["product_id"], "product": row["product"],
                    "wanted": want, "allowed": allowed,
                    "max_level": ceiling, "on_hand": row["on_hand"],
                    "on_order": row["on_order"],
                })
            want = min(want, allowed)
            if want <= 0:
                continue

        product = goods.get(row["product_id"])
        if product is None:
            continue

        supplier_id = row["supplier_id"]
        if not supplier_id:
            # Who has actually supplied this line before, cheapest among those
            # who deliver what they promised.
            advice = sourcing.for_product(db, product.id).get("advice") or {}
            supplier_id = advice.get("supplier_id")
        if not supplier_id:
            unassigned.append({
                "product_id": product.id, "product": product.name,
                "quantity": want, "why": demand.because(row),
            })
            continue

        bucket = suppliers.setdefault(supplier_id, {
            "supplier_id": supplier_id,
            "supplier": "",
            "lines": [],
            "total": 0.0,
        })
        cost = float(product.cost_price or 0.0)
        bucket["lines"].append({
            "product_id": product.id,
            "product": product.name,
            "quantity": want,
            "unit_cost": round(cost, 2),
            "line_total": round(cost * want, 2),
            "on_hand": row["on_hand"],
            "on_order": row["on_order"],
            "expected": row["expected"],
            "window_days": row["window_days"],
            "why": demand.because(row),
        })
        bucket["total"] = round(bucket["total"] + cost * want, 2)

    named = {s.id: s.name for s in db.query(Supplier).filter(
        Supplier.id.in_(suppliers.keys())).all()} if suppliers else {}
    for supplier_id, bucket in suppliers.items():
        bucket["supplier"] = named.get(supplier_id, "")
        bucket["lines"].sort(key=lambda line: -line["line_total"])

    proposed = sorted(suppliers.values(), key=lambda b: -b["total"])
    lines = sum(len(b["lines"]) for b in proposed)

    # Whether the seasonal half of the forecast is doing anything yet, said
    # once rather than on every line. See services/demand.py: an index built
    # from one year is not spent against.
    live = sum(1 for r in rows.values() if r["season_factor"])
    return {
        "suppliers": proposed,
        "lines": lines,
        "worth": round(sum(b["total"] for b in proposed), 2),
        "needs_a_supplier": unassigned,
        "counts_below_nothing": miscounted,
        #: Lines a maximum level held back, and by how much. A maximum below
        #: what a line will sell is the stale table this sweep replaces, and
        #: this is the only moment anybody sees it.
        "held_back_by_a_maximum": capped,
        "assumptions": {
            "history_days": demand.HISTORY_DAYS,
            "review_days": demand.REVIEW_DAYS,
            "default_lead_days": demand.DEFAULT_LEAD_DAYS,
            "seasonal_lines": live,
            "seasonal_note": (
                f"{live} line(s) had a season settled enough to spend money on."
                if live else
                "No line has a season settled enough to spend money on yet: "
                "that needs the same months seen in two different years. The "
                "forecast is running on usage and promised repeats until then."),
        },
        "message": (
            f"{lines} line(s) worth buying from {len(proposed)} supplier(s)."
            if lines else "Nothing needs ordering."),
    }


@router.get("/orders/{order_id}", response_model=schemas.POOut)
def get_order(order_id: int, db: Session = Depends(get_db)):
    order = db.get(PurchaseOrder, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return order


@router.post("/orders", response_model=schemas.POOut)
def create_order(body: schemas.POCreate, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    if not body.items:
        raise HTTPException(status_code=400, detail="Order needs at least one line")
    order = PurchaseOrder(
        order_number=helpers.next_number(db, PurchaseOrder, "PO", "order_number"),
        supplier_id=body.supplier_id,
        notes=body.notes,
        # Who decided to spend this. Without it, "the raiser may not approve
        # their own order" has nothing to compare against.
        created_by_id=user.id,
    )
    db.add(order)
    db.flush()
    for line in body.items:
        product = db.get(Product, line.product_id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {line.product_id} not found")
        db.add(PurchaseOrderItem(
            order_id=order.id,
            product_id=line.product_id,
            quantity_ordered=line.quantity_ordered,
            unit_cost=line.unit_cost or product.cost_price,
        ))
    db.commit()
    db.refresh(order)
    return order


@router.post("/orders/suggest")
def raise_suggested_orders(body: dict, db: Session = Depends(get_db),
                           user: User = Depends(get_current_user)):
    """Raise drafts for the lines a buyer has accepted.

    Takes what the buyer approved rather than re-running the sweep, because
    between seeing the proposal and pressing the button they may have changed
    a quantity, dropped a line, or split one supplier off. Re-computing here
    would quietly discard all of that and raise something they never saw —
    which is the fault this split exists to end, in the other direction.

    Everything is still checked: a product has to exist, a supplier has to
    exist, and a quantity has to be a positive number. A draft is raised, not
    a sent order, so nothing reaches a wholesaler without the usual step.
    """
    wanted = body.get("lines") or []
    if not isinstance(wanted, list) or not wanted:
        raise HTTPException(status_code=400,
                            detail="Nothing was chosen, so nothing was ordered.")

    # The chosen lines name a handful of products and suppliers; both are
    # fetched once rather than per line, for the same reason as above.
    chosen_products: dict[int, Product] = {}
    chosen_suppliers: set[int] = set()
    try:
        product_ids = {int(line.get("product_id")) for line in wanted}
        supplier_ids = {int(line.get("supplier_id")) for line in wanted}
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="A line was not a product, a supplier and a quantity.")
    if product_ids:
        chosen_products = {
            product.id: product for product in
            db.query(Product).filter(Product.id.in_(product_ids)).all()}
    if supplier_ids:
        chosen_suppliers = {
            row.id for row in
            db.query(Supplier.id).filter(Supplier.id.in_(supplier_ids)).all()}

    by_supplier: dict[int, list[tuple[Product, int]]] = {}
    for line in wanted:
        try:
            product_id = int(line.get("product_id"))
            supplier_id = int(line.get("supplier_id"))
            quantity = int(line.get("quantity"))
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=400,
                detail="A line was not a product, a supplier and a quantity.")
        if quantity <= 0:
            continue
        product = chosen_products.get(product_id)
        if product is None:
            raise HTTPException(status_code=400,
                                detail="A line names a product that is not here.")
        if supplier_id not in chosen_suppliers:
            raise HTTPException(status_code=400,
                                detail="A line names a supplier that is not here.")
        by_supplier.setdefault(supplier_id, []).append((product, quantity))

    if not by_supplier:
        raise HTTPException(status_code=400,
                            detail="Every line was for nothing, so nothing was "
                                   "ordered.")

    created = []
    for supplier_id, lines in by_supplier.items():
        order = PurchaseOrder(
            order_number=helpers.next_number(db, PurchaseOrder, "PO", "order_number"),
            supplier_id=supplier_id,
            notes="Raised from the buying suggestion",
            created_by_id=user.id,
        )
        db.add(order)
        db.flush()
        for product, quantity in lines:
            db.add(PurchaseOrderItem(
                order_id=order.id,
                product_id=product.id,
                quantity_ordered=quantity,
                unit_cost=product.cost_price,
            ))
        created.append(order)
    db.commit()
    for order in created:
        db.refresh(order)

    return {
        "orders": [schemas.POOut.model_validate(o, from_attributes=True).model_dump()
                   for o in created],
        "message": (f"{len(created)} draft order(s) raised. Nothing has been "
                    f"sent to a wholesaler yet."),
    }


@router.post("/orders/{order_id}/approve")
def approve_order(order_id: int, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  _may=Depends(auth.requires("stock.approve"))):
    """Sign an order off so it can be sent."""
    order = db.get(PurchaseOrder, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    try:
        said = order_approval.approve(db, order, user=user)
    except order_approval.CannotApprove as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    db.refresh(order)
    return {**said,
            "order": schemas.POOut.model_validate(order, from_attributes=True).model_dump()}


@router.get("/orders/{order_id}/document")
def order_document(order_id: int, db: Session = Depends(get_db),
                   _: User = Depends(get_current_user)):
    """The order as the wholesaler will read it, before it is sent.

    Shown rather than described. Nobody should have to send a document to
    find out what it says, and a pharmacy that faxes or hands orders over
    needs the same text without sending anything.
    """
    order = db.get(PurchaseOrder, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    return {"order_number": order.order_number,
            "document": order_send.document(
                db, order, pharmacy_name=_pharmacy_name(db))}


@router.get("/orders/{order_id}/messages")
def order_messages_for(order_id: int, db: Session = Depends(get_db),
                       _: User = Depends(get_current_user)):
    """The order written out ready to paste into WhatsApp, email or an SMS.

    BESIDE `/document` RATHER THAN INSTEAD OF IT. That one is the order as a
    wholesaler's order desk reads it, in columns. This one is the same order
    in three shapes, because the supplier a Zimbabwean pharmacy actually
    buys from is on WhatsApp: at the live pharmacy 190 suppliers have no
    email address and no telephone number between them, so the Send button
    can reach none of them, and no order has ever been transmitted from any
    pharmacy on the estate.

    Nothing is sent and nothing is recorded by reading this. See
    `order_messages` for why pressing Copy must not write `sent_at`.
    """
    order = db.get(PurchaseOrder, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    return order_messages.for_order(db, order,
                                    pharmacy_name=_pharmacy_name(db))


@router.post("/orders/{order_id}/send")
def send_order(order_id: int, db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               _may=Depends(auth.requires("stock.receive"))):
    """Email the order to its supplier, and record that it went.

    This replaces a button that set a string and sent nothing. See
    `services/order_send` for why that was worse than having no button.
    """
    order = db.get(PurchaseOrder, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    if order.status not in ("draft", "sent"):
        raise HTTPException(
            409, f"{order.order_number} is {order.status} and cannot be sent.")
    # The second signature, where this pharmacy has asked for one. Checked
    # here rather than on the button, because a control that lives in the
    # screen is not a control.
    refused = order_approval.why_refused(db, order)
    if refused:
        raise HTTPException(409, refused)
    try:
        said = order_send.send(db, order, user=user,
                               pharmacy_name=_pharmacy_name(db))
    except order_send.NotSendable as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    db.refresh(order)
    return {**said,
            "order": schemas.POOut.model_validate(order, from_attributes=True).model_dump()}


def _pharmacy_name(db: Session) -> str:
    """This pharmacy's name, for the top of the document."""
    from ..models import Pharmacy
    from ..tenancy import current_pharmacy_id
    pid = current_pharmacy_id()
    row = db.get(Pharmacy, pid) if pid else None
    return (row.trading_name or row.name) if row else ""


#: What a purchase order may become, from where it is.
#:
#: Received and cancelled are terminal on purpose. Goods that have been booked
#: in have moved stock, written a goods receipt and posted to the ledger, and
#: "undo" for that is a supplier return, not an edit to a status field.
ORDER_FLOW: dict[str, set[str]] = {
    "draft": {"sent", "received", "cancelled"},
    # Received directly from draft is allowed: a van turns up against an order
    # somebody never formally sent, which is ordinary and not worth blocking.
    "sent": {"received", "cancelled"},
    "received": set(),
    "cancelled": set(),
}


@router.post("/orders/{order_id}/status", response_model=schemas.POOut)
def set_order_status(
    order_id: int,
    status: str,
    body: schemas.ReceiveOrderBody | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    _may=Depends(auth.requires("stock.receive")),
):
    order = db.get(PurchaseOrder, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if status not in ORDER_FLOW:
        raise HTTPException(
            status_code=400,
            detail=f"'{status}' is not an order status. Use one of: "
                   + ", ".join(ORDER_FLOW) + ".")
    # A STATE MACHINE, NOT A SETTER.
    #
    # This validated that the word was one of four and nothing else, so any
    # status could become any other: a received order could be walked back to
    # draft while its stock stayed on the shelf, and a cancelled one could be
    # marked received and book goods in against an order nobody placed. The
    # figures would not disagree loudly — they would just be wrong.
    allowed = ORDER_FLOW[order.status or "draft"]
    if status != order.status and status not in allowed:
        raise HTTPException(
            status_code=409,
            detail=(f"{order.order_number} is {order.status}, and a "
                    f"{order.status} order cannot become {status}. "
                    + (f"From here it can only be {' or '.join(sorted(allowed))}."
                       if allowed else
                       "It has reached the end of its life; raise a new order "
                       "or a supplier return.")))
    sep_breaches: list[dict] = []
    grv_number = ""
    if status == "received" and order.status != "received":
        batch_info = {l.item_id: l for l in (body.lines if body else [])}
        # THE DELIVERY, AS A DOCUMENT.
        #
        # Opened before the first line is booked and signed at the end. Until
        # this existed, two vans a week apart against one order left batches
        # stamped with the same order number and nothing saying which arrived
        # when, on whose note, or who signed for it.
        receipt = grv.open_for(
            db, supplier_id=order.supplier_id, user=user, order=order,
            branch_id=order.branch_id,
            delivery_note=(body.delivery_note if body else ""),
            invoice_number=(body.invoice_number if body else ""))
        for line in order.items:
            product = line.product
            # Booking new stock IN against a line nobody may sell puts goods
            # on a shelf that cannot lawfully leave it.
            helpers.refuse_if_retired(product, "received")
            info = batch_info.get(line.id)

            # WHAT ARRIVED, NOT WHAT WAS ORDERED.
            #
            # This set `quantity_received = quantity_ordered` for every line
            # and closed the order, whatever turned up. A supplier who sent
            # eight of ten was recorded as having sent ten: the shelf gained
            # two units that were not on it, the outstanding quantity the
            # column exists to hold was never anything but zero, and the
            # short delivery could not be chased because nothing said it was
            # short.
            #
            # None still means "all of it", so every caller that sent no
            # quantity behaves exactly as before.
            outstanding = (line.quantity_ordered or 0) - (line.quantity_received or 0)
            if outstanding <= 0:
                continue
            arrived = outstanding if (info is None or info.quantity is None)                 else int(info.quantity)
            if arrived <= 0:
                continue
            if arrived > outstanding:
                raise HTTPException(
                    400,
                    f"{product.name}: {outstanding} pack(s) are outstanding on "
                    f"this order and {arrived} were entered. Book in what "
                    "arrived; a delivery larger than the order is a separate "
                    "receipt.")
            line.quantity_received = (line.quantity_received or 0) + arrived

            # THE REGULATED MAXIMUM, CHECKED WHERE THE MONEY IS AGREED.
            #
            # There is a report for this, and a report is read afterwards. The
            # blueprint asks for the comparison at goods receipt, which is the
            # only moment somebody can still telephone the wholesaler with the
            # delivery note in their hand. After it is booked in, an overcharge
            # is a credit to chase rather than a line to query.
            #
            # Advisory, not blocking. Zimbabwe does not operate a single exit
            # price the way South Africa does, the column is empty on 40% of
            # this catalogue, and refusing a delivery standing in the
            # dispensary over a price is not a trade any pharmacy would take.
            # So it is reported back and the goods go on the shelf either way.
            if (product.sep_price or 0) > 0 and (line.unit_cost or 0) > product.sep_price:
                over = round(line.unit_cost - product.sep_price, 2)
                sep_breaches.append({
                    "product_id": product.id, "product": product.name,
                    "sep": round(product.sep_price, 2),
                    "cost": round(line.unit_cost, 2),
                    "over": over, "packs": arrived,
                    "says": (f"{product.name}: invoiced at {line.unit_cost:,.2f} "
                             f"against a published maximum of "
                             f"{product.sep_price:,.2f}, {over:,.2f} over on each "
                             f"of {arrived} pack(s). Recoverable if it is queried."),
                })

            if product.category == "airtime":
                helpers.move_stock(db, product, arrived, "receive", user.id,
                                   reference=order.order_number, in_packs=True)
                grv.line(db, receipt, product=product, packs=arrived,
                         unit_cost=line.unit_cost, order_item_id=line.id)
            else:
                # The same refusal the scanner gives. Two ways in to one act
                # and only one of them checked: a delivery keyed by hand could
                # book in stock that had already expired, and FEFO would then
                # hold it on the shelf unsellable until somebody noticed.
                # ONE LINE, AS MANY LOTS AS THE CARTONS SAY.
                #
                # A supplier sending three cartons of one product from three
                # lots is ordinary, and the body carried a single batch number
                # per line, so two of the three had to be discarded or
                # invented. `batches` takes precedence where it is given; a
                # line without it is the single batch it always was.
                lots = list(info.batches) if (info and info.batches) else []
                explicit = bool(lots)
                if not lots:
                    lots = [schemas.ReceivedBatch(
                        batch_number=(info.batch_number if info else ""),
                        expiry_date=(info.expiry_date if info else None),
                        quantity=arrived)]
                named = sum(int(l.quantity or 0) for l in lots)
                # Checked for ONE named lot as much as for several. The first
                # version only tested a list of more than one, so a single lot
                # saying two packs against a delivery of six recorded six as
                # received and put two on the shelf: the order closed, the
                # shelf was four packs light, and nothing disagreed with
                # anything. A quantity that is named has to be right.
                if explicit and named != arrived:
                    raise HTTPException(
                        400,
                        f"{product.name}: the batches add up to {named} pack(s) "
                        f"and {arrived} arrived. Every pack has to be on a lot, "
                        "or a recall cannot find it.")
                for lot in lots:
                    # The same refusal the scanner gives. Two ways in to one
                    # act and only one of them checked: a delivery keyed by
                    # hand could book in stock that had already expired, and
                    # FEFO would then hold it on the shelf unsellable until
                    # somebody noticed.
                    if lot.expiry_date and lot.expiry_date <= date.today():
                        raise HTTPException(
                            400,
                            f"{product.name}: that batch expired on "
                            f"{lot.expiry_date.isoformat()}. Do not book it in. "
                            "Quarantine it and raise it with the supplier.")
                    # An order line counts packs. Ten tubs of a thousand is ten
                    # thousand capsules on the shelf.
                    made = helpers.receive_stock_batch(
                        db, product, int(lot.quantity or arrived), user.id,
                        in_packs=True,
                        batch_number=lot.batch_number or f"{order.order_number}-{line.id}",
                        expiry_date=lot.expiry_date,
                        unit_cost=line.unit_cost or None,
                        reference=order.order_number,
                    )
                    # DAMAGED GOODS ARE RECEIVED, THEN HELD.
                    #
                    # A cracked carton is ours the moment it is signed for, and
                    # writing it off at the door loses the claim against the
                    # wholesaler, which is the money in the box. So it comes on
                    # to the books, counted, and straight into quarantine where
                    # it cannot be dispensed while the credit is chased.
                    hurt = (lot.condition or "good") == "damaged"
                    # Flushed so the batch has an id. Without this the receipt
                    # line files a null, and the whole point of the link is
                    # that a supplier return can walk backwards from a lot on
                    # the shelf to the delivery it came off.
                    db.flush()
                    grv.line(db, receipt, product=product,
                             packs=int(lot.quantity or arrived),
                             unit_cost=line.unit_cost, batch=made,
                             batch_number=lot.batch_number,
                             expiry_date=lot.expiry_date,
                             order_item_id=line.id,
                             condition="damaged" if hurt else "good")
                    if hurt:
                        quarantine.hold(
                            db, made, reason="damaged", user=user,
                            note=f"Damaged on arrival, {receipt.grv_number}.")
            helpers.record_register_entry(db, product, arrived, "receive", user.id, reference=order.order_number)
            if line.unit_cost:
                product.cost_price = line.unit_cost

        # AN ORDER IS ONLY RECEIVED WHEN ALL OF IT IS.
        #
        # This closed the order whatever turned up, which is what made a short
        # delivery vanish: the order said received, every line said fully
        # received, and the two packs nobody sent were on the shelf figure. A
        # part delivery now leaves the order open, so the outstanding quantity
        # is visible and the next van can be booked against it.
        short = [l for l in order.items
                 if (l.quantity_received or 0) < (l.quantity_ordered or 0)]
        if short:
            status = "sent"
        else:
            order.received_at = datetime.utcnow()
        # Signed for. A keyed delivery is entered in one go, so the document
        # is final the moment the last line is booked; a scanned one stays
        # open while somebody is still working down the pallet.
        grv.close(db, receipt, notes=(body.delivery_notes if body else ""))
        grv_number = receipt.grv_number
    order.status = status
    db.commit()
    if status == "received":
        # The liability exists the moment the goods are on the shelf, not when
        # the supplier is paid. Non-fatal, like every other posting: the stock
        # arrived whatever the ledger thinks.
        posting.post_stock_receipt(db, order, user.id)
    db.refresh(order)
    # Handed back with the order so the receiving screen can say it while the
    # delivery note is still on the counter, rather than leaving it to a
    # report somebody opens next month.
    if sep_breaches or grv_number:
        # Attached to the order rather than replacing it, so every existing
        # caller keeps the shape it already reads and the screen that wants
        # to say something gets what it needs.
        said = schemas.POOut.model_validate(order)
        said.sep_breaches = [schemas.SepBreach(**b) for b in sep_breaches]
        said.grv_number = grv_number
        return said
    return order


# ---------- stock categories ----------


@router.get("/stock-categories")
def list_stock_categories(db: Session = Depends(get_db),
                          _: User = Depends(get_current_user)):
    """The pharmacy's own departments, with how much sits in each.

    Counted and valued in one grouped query rather than one per category. The
    value is what the shelf actually cost, because that is the figure a
    department is judged on — a thousand cosmetics lines worth two hundred
    dollars and forty dispensary lines worth nine thousand are not comparable
    on a count.
    """
    from ..models import StockCategory

    rows = dict(db.query(Product.category_id, func.count(Product.id))
                .filter(Product.active)
                .group_by(Product.category_id).all())
    value = dict(db.query(Product.category_id,
                          func.coalesce(func.sum(Product.quantity_on_hand
                                                 * Product.average_cost), 0.0))
                 .filter(Product.active)
                 .group_by(Product.category_id).all())
    stocked = dict(db.query(Product.category_id, func.count(Product.id))
                   .filter(Product.active, Product.quantity_on_hand > 0)
                   .group_by(Product.category_id).all())

    cats = db.query(StockCategory).order_by(StockCategory.name).all()
    out = [{
        "id": c.id, "code": c.code or "", "name": c.name,
        "target_margin": c.target_margin or 0.0,
        # Null means "whatever the pharmacy's own setting says", which is how
        # every department starts and how most of them stay.
        "expiry_alert_days": c.expiry_alert_days,
        "active": bool(c.active),
        # Whether the dispensary offers what is filed here.
        "dispensable": bool(c.dispensable),
        "products": rows.get(c.id, 0),
        "in_stock": stocked.get(c.id, 0),
        "at_cost": round(value.get(c.id, 0.0) or 0.0, 2),
    } for c in cats]

    # Anything nobody has filed. Shown rather than left out, because an
    # untagged line is invisible on every department report and that is how a
    # product quietly stops being counted.
    untagged = rows.get(None, 0)
    return {"items": out, "untagged": untagged}


@router.post("/stock-categories")
def create_stock_category(body: dict, db: Session = Depends(get_db),
                          _: User = Depends(require_role("admin", "manager"))):
    """Add a department."""
    from ..models import StockCategory

    name = " ".join((body.get("name") or "").split())
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Give the department a name.")
    existing = (db.query(StockCategory)
                .filter(func.lower(StockCategory.name) == name.lower()).first())
    if existing:
        return {"id": existing.id, "name": existing.name, "code": existing.code or ""}
    cat = StockCategory(name=name, code=(body.get("code") or "").strip()[:20],
                        target_margin=float(body.get("target_margin") or 0),
                        # On unless the pharmacy says otherwise: a department
                        # somebody has just made is usually about to hold
                        # medicines, and a switch that hides them silently is
                        # worse than one that shows a jar of sweets.
                        dispensable=bool(body.get("dispensable", True)),
                        active=True)
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "code": cat.code or "",
            "dispensable": bool(cat.dispensable)}


@router.put("/stock-categories/{category_id}")
def update_stock_category(category_id: int, body: dict, db: Session = Depends(get_db),
                          _: User = Depends(require_role("admin", "manager"))):
    """Change a department: its name, its code, or what it should earn.

    The target margin is the one that gets edited. It is a commercial decision
    that moves — a department carrying more consignment stock this quarter than
    last should not be measured against a figure somebody typed once, and it
    could be set when the department was created and never again.
    """
    from ..models import StockCategory

    cat = db.get(StockCategory, category_id)
    if cat is None:
        raise HTTPException(status_code=404, detail="No such department.")

    if "name" in body:
        name = " ".join((body.get("name") or "").split())
        if len(name) < 2:
            raise HTTPException(status_code=400, detail="Give the department a name.")
        clash = (db.query(StockCategory)
                 .filter(func.lower(StockCategory.name) == name.lower(),
                         StockCategory.id != cat.id).first())
        if clash:
            raise HTTPException(
                status_code=400,
                detail=f"{clash.name} already uses that name.")
        cat.name = name
    if "code" in body:
        cat.code = (body.get("code") or "").strip()[:20]
    if "expiry_alert_days" in body:
        given = body.get("expiry_alert_days")
        if given in (None, ""):
            cat.expiry_alert_days = None          # back to the pharmacy's own
        else:
            days = int(given)
            if days < 1 or days > 720:
                raise HTTPException(
                    400, "Warn between 1 and 720 days ahead. Shorter than a day "
                         "is not a warning and longer than two years is not "
                         "short dated.")
            cat.expiry_alert_days = days
    if "target_margin" in body:
        margin = float(body.get("target_margin") or 0)
        # A margin above a hundred per cent is a keying slip — 30 typed as 300 —
        # and it would quietly mark every line in the department as failing.
        if margin < 0 or margin > 100:
            raise HTTPException(
                status_code=400,
                detail="A target margin is a percentage between 0 and 100.")
        cat.target_margin = margin
    if "active" in body:
        cat.active = bool(body.get("active"))
    if "dispensable" in body:
        cat.dispensable = bool(body.get("dispensable"))

    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "code": cat.code or "",
            "target_margin": cat.target_margin, "active": cat.active,
            "dispensable": bool(cat.dispensable)}


@router.post("/stock-categories/tag")
def tag_everything(apply: bool = Body(default=False, embed=True),
                   retag: bool = Body(default=False, embed=True),
                   db: Session = Depends(get_db),
                   user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Put every product that has no department into one.

    Preview first, always. A department is what every stock report groups on,
    so placing four thousand products wrongly is worse than leaving them
    unplaced: the totals would look right and be wrong.
    """
    from ..services import stock_tagging

    if user.pharmacy_id is None:
        raise HTTPException(400, "This account belongs to no pharmacy.")
    return stock_tagging.tag(db, pharmacy_id=user.pharmacy_id,
                             apply=apply, retag=retag)


@router.get("/stock-categories/unplaced")
def unplaced_products(limit: int = 200, db: Session = Depends(get_db)):
    """Products in no department, worth most first.

    The ones the rules cannot place are not a failure to be hidden — they are a
    short list somebody can work down, and the value on the shelf says which to
    do first.
    """
    rows = (db.query(Product)
            .filter(Product.active, Product.category_id.is_(None))
            .order_by(valuation.cost_column().desc())
            .limit(limit).all())
    total = (db.query(func.count(Product.id))
             .filter(Product.active, Product.category_id.is_(None)).scalar())
    return {
        "total": int(total or 0),
        "showing": len(rows),
        "items": [{
            "id": p.id, "name": f"{p.name} {p.strength or ''}".strip(),
            "stock_code": p.stock_code or "", "schedule": p.schedule or 0,
            "on_hand": p.quantity_on_hand or 0,
            "value": valuation.at_cost(p),
        } for p in rows],
    }


@router.post("/products/{product_id}/category")
def tag_product(product_id: int, body: dict, db: Session = Depends(get_db),
                _: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """File a product under a department."""
    from ..models import StockCategory

    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    raw = body.get("category_id")
    if raw in (None, "", 0):
        product.category_id = None
    else:
        cat = db.get(StockCategory, int(raw))
        if cat is None:
            raise HTTPException(status_code=404, detail="No such department.")
        product.category_id = cat.id
    db.commit()
    return {"id": product.id, "category_id": product.category_id}

# ---------- what the shelves are trying to tell somebody ----------
@router.get("/stock/alerts")
def stock_alerts(unseen_only: bool = False, db: Session = Depends(get_db)):
    """Stock findings that still stand, most pressing first.

    Read rather than computed: the sweep decides what is NEW, which is the
    question a list of alerts answers and a report does not. A report can
    always say what is wrong now; only a record of what was already known can
    say what has changed since somebody last looked.
    """
    return {"items": stock_watch.standing(db, include_seen=not unseen_only)}


@router.post("/stock/alerts/sweep")
def stock_alerts_sweep(db: Session = Depends(get_db),
                       _: User = Depends(require_role("admin", "manager"))):
    """Look now, rather than waiting for the morning.

    The job runs on its own at ten past seven. This exists because somebody
    who has just booked in a delivery wants the list to stop saying they are
    out of it, and telling them to wait until tomorrow is how a screen loses
    its credibility.
    """
    return stock_watch.sweep(db)


@router.post("/stock/alerts/{alert_id}/seen")
def stock_alert_seen(alert_id: int, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Acknowledge one, without pretending it is fixed.

    Seen and resolved are deliberately different columns. Reading that a batch
    expires in a fortnight does not make it stop expiring, and a screen that
    treats acknowledgement as a fix is one that loses the finding.
    """
    row = db.get(StockAlert, alert_id)
    if not row:
        raise HTTPException(404, "That alert is not on file.")
    row.seen_at = datetime.utcnow()
    row.seen_by_id = user.id
    db.commit()
    return {"ok": True, "seen_at": row.seen_at}

@router.post("/stock/upload/spreadsheet")
async def stock_upload_spreadsheet(
    file: UploadFile = File(...),
    sheet: str = Form(default=""),
    _: User = Depends(require_role("admin", "manager")),
):
    """Turn an uploaded workbook into the CSV text the planner already reads.

    A separate endpoint rather than a second shape on the planner itself. The
    planner takes a JSON body and is used by the paste box as well as the file
    drop; giving it a multipart twin would mean two ways in to one piece of
    reasoning. This converts and hands back, and the screen then previews and
    applies exactly as it always did.

    Nothing is written here. The two phase plan, where `apply=false` shows what
    would happen and writes nothing, is the whole safety of the import and this
    does not step around it.
    """
    raw = await file.read()
    try:
        csv_text, used, rows = spreadsheet.read_any(raw, file.filename or "", sheet=sheet)
        names = (spreadsheet.sheets(raw)
                 if (file.filename or "").lower().endswith((".xlsx", ".xlsm")) else [])
    except spreadsheet.SpreadsheetError as exc:
        raise HTTPException(400, str(exc)) from exc

    return {
        "csv_text": csv_text,
        "sheet": used,
        # So the screen can offer the others. A workbook with four sheets is a
        # question, and picking the first one silently is how somebody imports
        # last year's price list.
        "sheets": names,
        "rows": rows,
        "filename": file.filename or "",
    }


# ---------- bins: the shelf, as something that can be run ----------
@router.get("/stock/bins")
def bin_directory(q: str = "", db: Session = Depends(get_db)):
    """Every bin and what it holds, plus the count of stock in none of them."""
    return bins.directory(db, q=q)


@router.get("/stock/bins/unbinned")
def bin_unbinned(limit: int = 300, db: Session = Depends(get_db)):
    """Stock on hand with no shelf recorded, dearest first.

    Literal path before the `/{bin_name}` one below, or FastAPI matches this
    as a bin called "unbinned".
    """
    return {"lines": bins.unbinned(db, limit=limit)}


@router.get("/stock/bins/{bin_name}")
def bin_contents(bin_name: str, db: Session = Depends(get_db)):
    """One shelf, in the order somebody reads the labels. The picking list."""
    return bins.contents(db, bin_name)


@router.post("/stock/bins/move")
def move_to_bin(body: dict = Body(...), db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                _may=Depends(auth.requires("stock.adjust"))):
    """Put one or more lines on a shelf, and write down that it happened.

    Takes a list because the real act is a list: somebody reorganises the
    dispensary and forty lines move at once, and doing that one product form
    at a time is why the field stayed empty.

    Carries `stock.adjust` rather than a permission of its own. Moving a line
    to another shelf is correcting the record of the shelf a person is standing
    at, which is the same act and the same trust as correcting its count.
    """
    ids = [int(i) for i in (body.get("product_ids") or []) if str(i).strip()]
    if not ids:
        raise HTTPException(400, "No products were chosen to move.")

    target = bins.normalise(body.get("bin") or "")
    reason = str(body.get("reason") or "").strip()
    # Which of the three. A line kept in the dispensary and the back store
    # has two, and moving it "to bin 14" without saying which one is being
    # set is how the back store location gets silently overwritten.
    slot = int(body.get("slot") or 1)
    if slot not in (1, 2, 3):
        raise HTTPException(400, "A product has up to three bins: 1, 2 or 3.")
    field = _bin_field(slot)
    # Clearing a bin is a legitimate act — a shelf is taken out, its lines go
    # back to unplaced — but it is also what an empty form field looks like, so
    # it has to be asked for rather than defaulted into.
    if not target and not body.get("clear"):
        raise HTTPException(400, "Give a bin to move these to, or tick clear "
                                 "to take them off the shelf.")

    products = db.query(Product).filter(Product.id.in_(ids)).all()
    if not products:
        raise HTTPException(404, "Those products were not found.")

    moved = 0
    for product in products:
        was = getattr(product, field)
        # Left alone when it is already on that shelf, INCLUDING when the only
        # difference is capitals. "a3" and "A3" are one shelf to the person
        # standing in front of it, and quietly restyling what a pharmacy typed
        # on sixteen thousand rows is not a decision to take on their behalf.
        if (was or "").strip().upper() == target.upper():
            continue
        setattr(product, field, target)
        if bins.record(db, product, was, user=user, source="form", reason=reason,
                       slot=slot):
            moved += 1

    db.commit()
    # Says what happened rather than what was asked for: a line already on that
    # shelf is not a move, and reporting forty when thirty eight moved is how a
    # trail and a toast start disagreeing.
    where = f"bin {target}" if target else "no bin"
    return {"moved": moved, "asked": len(products), "bin": target,
            "message": (f"{moved} line(s) moved to {where}." if moved
                        else f"Nothing moved. Those lines were already in {where}.")}


@router.get("/stock/reasons")
def stock_reason_list():
    """Why a stock figure may be changed, as the server knows it.

    Published rather than kept in the screen so the chips a person presses and
    the codes the endpoint accepts cannot drift apart. `writes_off` says which
    of them mean goods have left the building, which is a different capability
    and a different report.
    """
    return {"reasons": stock_reasons.catalogue()}


@router.post("/stock/bins/rename")
def rename_bin(body: dict = Body(...), db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               _may=Depends(auth.requires("stock.adjust"))):
    """Rename a shelf, merge two, or empty one. They are the same act.

    A BIN IS NOT A RECORD, WHICH IS WHY THIS IS ONE ENDPOINT

    There is no bin table. A bin is whatever somebody typed into a product's
    location field, so "renaming B12 to B14" means moving every line in B12 to
    B14, and if B14 already exists that is a merge. Emptying a shelf is the
    same loop with nothing to move to. Three names for one operation, and
    pretending otherwise would mean three endpoints that could disagree.

    WHY IT HAD TO EXIST

    A shelf gets relabelled, two shelves become one, a fixture is taken out.
    None of that could be recorded: the only way to change a bin was to open
    the directory, tick every line on the shelf by hand and retype the name.
    A hundred-line shelf is a hundred ticks and a mistake, so it does not get
    done, and the bin map drifts away from the room it describes — at which
    point nobody trusts it and everybody walks the aisle instead.

    It also answers the "spelt N ways" badge the directory has always shown
    and never offered to fix.
    """
    was = bins.normalise(body.get("from") or "")
    now = bins.normalise(body.get("to") or "")
    reason = str(body.get("reason") or "").strip()
    slot = int(body.get("slot") or 0)
    if slot not in (0, 1, 2, 3):
        raise HTTPException(400, "A product has up to three bins: 1, 2 or 3.")
    if not was:
        raise HTTPException(400, "Say which shelf is being changed.")
    if not now and not body.get("clear"):
        raise HTTPException(
            400, "Give the new name, or tick clear to empty the shelf and put "
                 "its lines back among the unplaced.")
    if was.upper() == now.upper():
        raise HTTPException(400, f"{was} is already called that.")

    # WHETHER THIS IS A MERGE IS DECIDED BEFORE ANYTHING MOVES.
    #
    # Asked afterwards it cannot be answered: `contents` counts only active
    # lines and the move touches every line, so a straight rename came back
    # reporting fewer on the shelf than it had just put there and called a
    # merge a rename. Counted first, the question is simply "did that shelf
    # already hold something".
    def _holding(name: str) -> int:
        if not name:
            return 0
        folded = name.upper()
        return (db.query(Product)
                .filter(or_(*[func.upper(func.trim(getattr(Product, _bin_field(n))))
                              == folded for n in (1, 2, 3)]))
                .count())

    already = _holding(now)

    # Every slot unless one was named. A shelf relabelled in the room is
    # relabelled for every line kept there, whichever of its three places
    # that happens to be.
    slots = (slot,) if slot else (1, 2, 3)
    moved = 0
    touched: set[int] = set()
    for which in slots:
        field = _bin_field(which)
        column = getattr(Product, field)
        for product in db.query(Product).filter(
                func.upper(func.trim(column)) == was.upper()).all():
            before = getattr(product, field)
            setattr(product, field, now)
            if bins.record(db, product, before, user=user, source="rename",
                           reason=reason or f"shelf {was} became {now or 'nothing'}",
                           slot=which):
                moved += 1
                touched.add(product.id)
    db.commit()

    if not moved:
        raise HTTPException(404, f"Nothing is kept in {was}.")
    # Said as what it was, not as what was asked for. Merging into a shelf that
    # already held stock is a different fact from renaming an empty one, and
    # the person doing it should be told which happened.
    return {
        "moved": moved,
        "products": len(touched),
        "from": was, "to": now,
        "merged": bool(now and already),
        "message": (
            f"{was} emptied. {moved} line(s) are now unplaced."
            if not now else
            f"{was} merged into {now}, which already held {already} line(s) "
            f"and now holds {already + moved}."
            if already else
            f"{was} is now called {now}. {moved} line(s) moved."),
    }


# ---------- quarantine: owned, on a shelf, and not allowed out ----------
@router.get("/stock/quarantine")
def quarantined_stock(limit: int = 300, db: Session = Depends(get_db)):
    """Everything being held, dearest first, with why and since when."""
    held = quarantine.held_stock(db, limit=limit)
    return {
        "lines": held,
        "value": round(sum(l["value"] for l in held), 2),
        "units": sum(l["quantity"] for l in held),
    }


@router.post("/stock/batches/{batch_id}/quarantine")
def quarantine_batch(batch_id: int, body: dict = Body(default={}),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user),
                     _may=Depends(auth.requires("stock.adjust"))):
    """Take one batch out of circulation without writing it off.

    Carries `stock.adjust` rather than `stock.write_off`: holding goods is
    reversible and decides nothing about the money, and the person who notices
    a cracked bottle should be able to stop it going out without also being
    the person who can decide it is worthless.
    """
    batch = db.get(StockBatch, batch_id)
    if not batch:
        raise HTTPException(404, "That batch no longer exists.")

    reason = str(body.get("reason") or "").strip()
    known = stock_reasons.get(reason)
    if known is None:
        raise HTTPException(
            400, "Say why this is being held. One of: "
                 + ", ".join(r.code for r in stock_reasons.REASONS) + ".")

    if not quarantine.hold(db, batch, reason=reason, user=user,
                           note=str(body.get("note") or "")):
        raise HTTPException(400, "That batch is already being held.")
    db.commit()
    return {"ok": True, "batch_id": batch.id, "status": batch.status,
            "message": (f"{batch.quantity_remaining} unit(s) of batch "
                        f"{batch.batch_number} held. They stay on the books and "
                        "cannot be dispensed, sold or transferred.")}


@router.post("/stock/batches/{batch_id}/release")
def release_batch(batch_id: int, body: dict = Body(default={}),
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  _may=Depends(auth.requires("stock.approve"))):
    """Put a held batch back on the shelf.

    A heavier capability than holding one, deliberately, and the asymmetry is
    the point: stopping stock going out is a thing anybody responsible should
    be able to do the moment they see a problem, and deciding the problem is
    over is not.
    """
    batch = db.get(StockBatch, batch_id)
    if not batch:
        raise HTTPException(404, "That batch no longer exists.")
    if not quarantine.release(db, batch, user=user,
                              note=str(body.get("note") or "")):
        raise HTTPException(400, "That batch is not being held.")
    db.commit()
    return {"ok": True, "batch_id": batch.id, "status": batch.status,
            "message": (f"Batch {batch.batch_number} is back on the shelf and "
                        "can be dispensed again.")}


# ---------- which lot is going out ----------
@router.get("/stock/lots/{product_id}")
def lots_on_the_shelf(product_id: int, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """The lots of one medicine at this branch, in the order they will go out.

    A dispenser cannot choose a lot they cannot see. The first row is the one
    the rotation will take, said plainly, so the ordinary act stays one tap
    and only a departure from it costs anybody anything.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(404, "That medicine is not on file.")
    from ..services import branches as _br
    branch_id = _br.branch_of(db, user.id) or _br.default_branch(db).id
    rows = (db.query(StockBatch)
            .filter(StockBatch.product_id == product.id,
                    StockBatch.quantity_remaining > 0,
                    StockBatch.branch_id == branch_id)
            .order_by(StockBatch.expiry_date.asc(), StockBatch.id.asc())
            .limit(40).all())
    today = date.today()
    out = []
    for i, b in enumerate(rows):
        expired = bool(b.expiry_date and b.expiry_date < today)
        held = (b.status or "") == "quarantined"
        out.append({
            "batch_id": b.id,
            "batch_number": b.batch_number or "",
            "expiry": b.expiry_date.isoformat() if b.expiry_date else "",
            "remaining": b.quantity_remaining or 0,
            "held": held,
            "expired": expired,
            # The lot the rotation takes: the first one that may actually go
            # out, which is not always the first one on the shelf.
            "next_out": False,
            "may_dispense": not (expired or held),
        })
    for row in out:
        if row["may_dispense"]:
            row["next_out"] = True
            break
    return {"product_id": product.id, "product": product.name,
            "lots": out,
            "reasons": [{"code": c, "says": s} for c, s in fefo.REASONS]}


# ---------- deliveries, as documents ----------
@router.get("/goods-receipts")
def list_goods_receipts(supplier_id: int = 0, order_id: int = 0,
                        status: str = "", db: Session = Depends(get_db),
                        _: User = Depends(get_current_user)):
    """Deliveries on file, newest first.

    The document that was missing between the order and the invoice. Stock
    used to arrive stamped with the ORDER number, so two vans a week apart
    against one order were indistinguishable afterwards: no delivery note, no
    date, nobody's name on it.
    """
    query = db.query(GoodsReceipt)
    if supplier_id:
        query = query.filter(GoodsReceipt.supplier_id == supplier_id)
    if order_id:
        query = query.filter(GoodsReceipt.order_id == order_id)
    if status:
        query = query.filter(GoodsReceipt.status == status)
    rows = query.order_by(GoodsReceipt.received_at.desc()).limit(200).all()
    return {"receipts": [grv.shape(r) for r in rows],
            "count": len(rows)}


@router.get("/goods-receipts/{receipt_id}")
def get_goods_receipt(receipt_id: int, db: Session = Depends(get_db),
                      _: User = Depends(get_current_user)):
    row = db.get(GoodsReceipt, receipt_id)
    if not row:
        raise HTTPException(404, "That delivery is not on file.")
    return grv.shape(row)


@router.post("/goods-receipts/{receipt_id}/close")
def close_goods_receipt(receipt_id: int, body: dict = Body(default={}),
                        db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """Sign for a delivery somebody is still scanning."""
    row = db.get(GoodsReceipt, receipt_id)
    if not row:
        raise HTTPException(404, "That delivery is not on file.")
    if row.status != "open":
        raise HTTPException(400, f"{row.grv_number} is already signed for.")
    grv.close(db, row,
              delivery_note=(body.get("delivery_note") or ""),
              invoice_number=(body.get("invoice_number") or ""),
              notes=(body.get("notes") or ""))
    db.commit()
    return {"ok": True, "receipt": grv.shape(row),
            "message": (f"{row.grv_number} signed for. "
                        f"{sum(l.quantity or 0 for l in row.lines):,} pack(s) "
                        "on the shelf.")}


@router.post("/goods-receipts")
def open_goods_receipt(body: dict = Body(...),
                       db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    """Start a delivery that arrived with no purchase order behind it.

    `GoodsReceipt.order_id` has been nullable since it was written and
    `grv.open_for` has always taken `order=None`, but the only way in walked
    `order.items` - so in practice a rep who turned up with six lines and an
    invoice had to be preceded by a purchase order keyed for goods already on
    the counter. This is the door that was missing.

    The supplier may be given by id or BY NAME, and a name nobody has bought
    from before is created. Opening another screen while somebody waits is
    how a delivery ends up booked against whichever supplier was nearest in
    the list, which is worse than a thin record because it is a wrong one.
    """
    decision = permissions.check(db, user, "stock.count_in")
    if not decision["allowed"]:
        raise HTTPException(403, decision.get("why")
                            or "You cannot book stock in.")
    supplier = receiving.supplier_for(
        db, supplier_id=int(body.get("supplier_id") or 0) or None,
        name=str(body.get("supplier_name") or ""),
        # WHAT THE COUNTER TYPED ABOUT A WHOLESALER IT HAS NOT BOUGHT FROM
        # BEFORE. Kept only if the record is actually new - see `supplier_for`.
        details={k: body.get(k) or "" for k in
                 ("contact_person", "phone", "email",
                  "account_number", "payment_terms")})
    total = body.get("invoice_total")
    receipt = receiving.open_receipt(
        db, user=user, supplier=supplier,
        invoice_number=str(body.get("invoice_number") or ""),
        invoice_total=(float(total) if total not in (None, "") else None),
        delivery_note=str(body.get("delivery_note") or ""),
        branch_id=int(body.get("branch_id") or 0) or getattr(
            user, "branch_id", None))
    db.commit()
    return {"ok": True, "receipt": grv.shape(receipt),
            "supplier": {"id": supplier.id, "name": supplier.name},
            "standing": receiving.standing(db, receipt)}


@router.post("/goods-receipts/{receipt_id}/lines")
def add_receipt_line(receipt_id: int, body: dict = Body(...),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Book one lot onto the shelf against this delivery.

    The product may be given by id, by stock code or BY BARCODE, because the
    carton in somebody's hand has a barcode on it and the catalogue number is
    on a screen they are not looking at.
    """
    decision = permissions.check(db, user, "stock.count_in")
    if not decision["allowed"]:
        raise HTTPException(403, decision.get("why")
                            or "You cannot book stock in.")
    receipt = db.get(GoodsReceipt, receipt_id)
    if not receipt:
        raise HTTPException(404, "That delivery is not on file.")

    product = None
    if body.get("product_id"):
        product = db.get(Product, int(body["product_id"]))
    else:
        typed = str(body.get("code") or body.get("barcode") or "").strip()
        if not typed:
            raise HTTPException(400, "Say which product arrived.")
        # SCANNED FIRST, because that is what the hand is holding. A barcode
        # and a stock code are different namespaces and a code that is both
        # should resolve to the thing that was physically scanned.
        product = (db.query(Product)
                   .filter(func.upper(Product.barcode) == typed.upper())
                   .first()
                   or db.query(Product)
                   .filter(func.upper(Product.stock_code) == typed.upper())
                   .first())
        if product is None:
            raise HTTPException(
                404, f"Nothing in the catalogue answers to {typed!r}. Add the "
                     f"product first - a delivery is not the place to invent "
                     f"one, because nothing here knows what it is.")
    if product is None:
        raise HTTPException(404, "That product is not in the catalogue.")

    expiry = None
    if body.get("expiry_date"):
        try:
            expiry = date.fromisoformat(str(body["expiry_date"])[:10])
        except ValueError:
            raise HTTPException(400, "An expiry date reads as 2027-03-31.")

    def number(key):
        value = body.get(key)
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{key} has to be a number.")

    done = receiving.add_line(
        db, user=user, receipt=receipt, product=product,
        packs=int(body.get("packs") or 0),
        pack_cost=number("pack_cost") or 0.0,
        batch_number=str(body.get("batch_number") or ""),
        expiry_date=expiry,
        markup_pct=number("markup_pct"),
        pack_price=number("pack_price"),
        schedule=str(body.get("schedule") or ""),
        # GOOD OR DAMAGED. The order path has always sent this; this one had
        # no way to, so a cracked carton booked in without an order went onto
        # the shelf as sellable stock and the claim against the wholesaler
        # went with it. See `receiving.add_line`.
        condition=str(body.get("condition") or "good"))
    db.commit()
    return {"ok": True,
            # THE LINE IT JUST FILED, so the screen can take it back off.
            # The DELETE route existed with nothing able to name a line to it.
            "line_id": done["line"].id,
            "product": {"id": product.id, "name": product.name,
                        "per_pack": product.per_pack,
                        "pack_price": product.unit_price,
                        "pack_cost": product.cost_price,
                        # The stored letter where there is one, else
                        # derived from the rank. Never read raw: it is blank
                        # on every medicine filed before the column existed.
                        "schedule_code": _schedule_policy.code_of(product)},
            "says": done["says"],
            "standing": receiving.standing(db, receipt)}


def _delivery_as_a_file(receipt_id: int, db: Session, *, which: str
                        ) -> Response:
    """One delivery as a PDF: the receival note, or the voucher.

    WHY A FILE AND NOT A PRINT, which is the same answer the transfer note
    gives: the note is attached to an email to the wholesaler when a line is
    queried, filed by accounts, and argued about three weeks later. A page
    that can only be printed is a page somebody prints and scans back in.

    BUILT FROM `grv.shape`, which is what the screen was given. Two
    arrangements of one figure is how a document comes to disagree with the
    system that produced it.

    `every_branch` because a delivery belongs to the shop it arrived at and
    head office has every right to the paper. The tenancy scope still
    applies, so this is not a way to read another pharmacy's delivery.
    """
    from ..services import pharmacy_identity, receipt_pdf

    with branch_scope.every_branch():
        receipt = db.get(GoodsReceipt, receipt_id)
        if not receipt:
            raise HTTPException(404, "That delivery is not on file.")
        said = grv.shape(receipt)
        shop = pharmacy_identity.of(db)

    if not said.get("items"):
        # SAID RATHER THAN SERVED EMPTY. A note with no lines is a page of
        # headings that looks like a delivery of nothing, and it would be
        # filed as one.
        raise HTTPException(
            409, f"Nothing has been booked in against "
                 f"{said.get('grv_number') or 'this delivery'} yet, so there "
                 f"is no {'receival note' if which == 'note' else 'voucher'} "
                 f"to download.")

    # THE ADDRESS IS A STRING HERE, NOT A LIST, and spreading a string gives
    # one line per CHARACTER. `pharmacy_identity.of` returns it comma-joined;
    # the FRONT END's letterhead returns it as a list, which is where the
    # wrong assumption came from. Split on the commas it was joined with.
    raw = shop.get("address") or ""
    lines = (raw if isinstance(raw, list)
             else [part.strip() for part in str(raw).split(",")])
    here = [shop.get("name") or "", *[ln for ln in lines if ln]]
    if shop.get("phone"):
        here.append(f"Tel {shop['phone']}")
    them = [said.get("supplier") or "no supplier recorded"]
    if said.get("invoice_number"):
        them.append(f"Invoice {said['invoice_number']}")
    if said.get("delivery_note"):
        them.append(f"Delivery note {said['delivery_note']}")

    body = {
        "note": receipt_pdf.receival_note_bytes,
        "grv": receipt_pdf.grv_bytes,
    }[which](said, pharmacy=shop.get("name") or "", here=here, them=them,
             logo_uri=shop.get("logo") or "")
    safe = "".join(c for c in (said.get("grv_number") or "delivery")
                   if c.isalnum() or c in "-_") or "delivery"
    tail = "receival-note" if which == "note" else "grv"
    return Response(content=body, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{safe}-{tail}.pdf"',
    })


@router.get("/goods-receipts/{receipt_id}/receival-note.pdf")
def receival_note(receipt_id: int, db: Session = Depends(get_db),
                  _: User = Depends(get_current_user)) -> Response:
    """The trading document, priced at cost AND at retail."""
    return _delivery_as_a_file(receipt_id, db, which="note")


@router.get("/goods-receipts/{receipt_id}/grv.pdf")
def receipt_voucher(receipt_id: int, db: Session = Depends(get_db),
                    _: User = Depends(get_current_user)) -> Response:
    """The ledger entry: what went on the shelf, by batch, at cost."""
    return _delivery_as_a_file(receipt_id, db, which="grv")


@router.put("/goods-receipts/{receipt_id}/lines/{line_id}")
def amend_receipt_line(receipt_id: int, line_id: int, body: dict = Body(...),
                       db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    """Correct a line that is already booked in, without retyping it.

    WHAT THIS REPLACES. There was no way to change a line - only DELETE and
    key it again. So a dispenser who had booked in twenty cartons and then
    found the cost a cent out had to take the line off the shelf, remember
    the batch number, the expiry, the condition and the markup, and type all
    five back in. What actually happens is that they leave it wrong, because
    retyping is how the OTHER four fields get broken.

    REVERSED AND RE-BOOKED, NOT EDITED IN PLACE. The goods were booked in and
    something has to take them out again, leaving the same trail the
    receiving left - which is exactly what `remove_line` says and why it
    exists. Editing the row would leave the stock figure and the movement log
    disagreeing, and the next count with no explanation for the difference.
    So this runs the two audited paths in order, inside one transaction.

    WHAT IS NOT GIVEN IS KEPT. A screen correcting the cost sends the cost;
    it should not have to send the batch number back unchanged to avoid
    losing it, because a client that forgets is a client that silently wipes
    an expiry date off a controlled line.
    """
    decision = permissions.check(db, user, "stock.count_in")
    if not decision["allowed"]:
        raise HTTPException(403, decision.get("why")
                            or "You cannot book stock in.")
    receipt = db.get(GoodsReceipt, receipt_id)
    if not receipt:
        raise HTTPException(404, "That delivery is not on file.")
    line = db.get(GoodsReceiptLine, line_id)
    if not line or line.receipt_id != receipt.id:
        raise HTTPException(404, "That line is not on this delivery.")
    if receipt.status != "open":
        raise HTTPException(
            400, f"{receipt.grv_number} has been signed off, so its lines "
                 f"cannot be changed. Correct it with a stock adjustment, "
                 f"which records who decided.")
    product = db.get(Product, line.product_id)
    if product is None:
        raise HTTPException(404, "That line's product is no longer on file.")

    def number(key, fallback):
        value = body.get(key)
        if value in (None, ""):
            return fallback
        try:
            return float(value)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{key} has to be a number.")

    expiry = line.expiry_date
    if "expiry_date" in body:
        raw = str(body.get("expiry_date") or "")[:10]
        if not raw:
            expiry = None
        else:
            try:
                expiry = date.fromisoformat(raw)
            except ValueError:
                raise HTTPException(400, "An expiry date reads as 2027-03-31.")

    packs = int(body.get("packs") or line.quantity or 0)
    if packs <= 0:
        raise HTTPException(
            400, "A line of nought packs is a line to remove, not to "
                 "correct. Take it off the delivery instead.")

    was = {"packs": line.quantity, "cost": line.unit_cost,
           "batch": line.batch_number, "condition": line.condition}
    receiving.remove_line(db, user=user, receipt=receipt, line=line)
    outcome = receiving.add_line(
        db, user=user, receipt=receipt, product=product,
        packs=packs,
        pack_cost=number("pack_cost", line.unit_cost or 0.0),
        batch_number=str(body.get("batch_number", was["batch"]) or ""),
        expiry_date=expiry,
        markup_pct=number("markup_pct", None),
        pack_price=number("pack_price", None),
        schedule=str(body.get("schedule") or ""),
        condition=str(body.get("condition", was["condition"]) or "good"))
    db.commit()
    return {"ok": True,
            "line_id": outcome["line"].id,
            "says": outcome["says"],
            "standing": receiving.standing(db, receipt)}


@router.delete("/goods-receipts/{receipt_id}")
def drop_receipt(receipt_id: int, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Throw away a delivery somebody started and will not finish.

    A DRAFT ONLY. A receipt that has been signed off is the record of goods
    that arrived and money that is owed; it is corrected line by line, never
    deleted. A draft has been keyed and not signed, and until now there was
    no way to be rid of one - so the Receive Stock list grew a tail of
    abandoned deliveries, one of them a supplier typed as "123445", and
    nobody could tell an unfinished delivery from a forgotten one.

    THE LINES COME OFF THE SHELF FIRST, through `receiving.remove_line`,
    which is the same reversal used to correct a mis-keyed line: the stock
    goes back the way it was booked and the movement stays behind it.
    Deleting the rows outright would leave the shelf holding goods with no
    paperwork, which is exactly the fault that put 2,496 phantom units into
    one branch.
    """
    decision = permissions.check(db, user, "stock.count_in")
    if not decision["allowed"]:
        raise HTTPException(403, decision.get("why")
                            or "You cannot book stock in.")
    receipt = db.get(GoodsReceipt, receipt_id)
    if not receipt:
        raise HTTPException(404, "That delivery is no longer on file.")
    if receipt.status != "open":
        raise HTTPException(
            400, f"{receipt.grv_number} has been signed off, so it is the "
                 f"record of what arrived. Correct it line by line instead "
                 f"of deleting it.")
    lines = (db.query(GoodsReceiptLine)
             .filter(GoodsReceiptLine.receipt_id == receipt.id).all())
    # The branch in force, so the reversal's movements belong to the shop the
    # delivery was booked at rather than to nobody. A movement with no branch
    # appears in every branch's figures and reconciles against none.
    mark = branch_scope.set_visible_branches(
        frozenset({receipt.branch_id}) if receipt.branch_id else None)
    try:
        for line in lines:
            receiving.remove_line(db, user=user, receipt=receipt, line=line)
        number = receipt.grv_number
        db.delete(receipt)
        db.commit()
    finally:
        branch_scope.reset_visible_branches(mark)
    return {"deleted": number, "lines_reversed": len(lines)}


@router.delete("/goods-receipts/{receipt_id}/lines/{line_id}")
def drop_receipt_line(receipt_id: int, line_id: int,
                      db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """Take a line keyed in error back off the shelf."""
    decision = permissions.check(db, user, "stock.count_in")
    if not decision["allowed"]:
        raise HTTPException(403, decision.get("why")
                            or "You cannot book stock in.")
    receipt = db.get(GoodsReceipt, receipt_id)
    if not receipt:
        raise HTTPException(404, "That delivery is not on file.")
    line = db.get(GoodsReceiptLine, line_id)
    if not line or line.receipt_id != receipt.id:
        raise HTTPException(404, "That line is not on this delivery.")
    receiving.remove_line(db, user=user, receipt=receipt, line=line)
    db.commit()
    return {"ok": True, "standing": receiving.standing(db, receipt)}


@router.get("/goods-receipts/{receipt_id}/standing")
def receipt_standing(receipt_id: int, db: Session = Depends(get_db),
                     _: User = Depends(get_current_user)):
    """What has been booked in, against what the invoice says it should be."""
    receipt = db.get(GoodsReceipt, receipt_id)
    if not receipt:
        raise HTTPException(404, "That delivery is not on file.")
    return receiving.standing(db, receipt)


@router.post("/goods-receipts/{receipt_id}/sign-off")
def sign_off_receipt(receipt_id: int, body: dict = Body(default={}),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Sign for the delivery, refusing once where it does not match the bill.

    Overrulable, and the overrule is recorded against the receipt. A delivery
    that does not add up is usually a keying slip and occasionally a real
    dispute with the supplier; a wall would send the counter to book the
    difference in as a fictional line.
    """
    decision = permissions.check(db, user, "stock.count_in")
    if not decision["allowed"]:
        raise HTTPException(403, decision.get("why")
                            or "You cannot book stock in.")
    receipt = db.get(GoodsReceipt, receipt_id)
    if not receipt:
        raise HTTPException(404, "That delivery is not on file.")
    if receipt.status != "open":
        raise HTTPException(400, f"{receipt.grv_number} is already signed for.")
    if body.get("invoice_total") not in (None, ""):
        receipt.invoice_total = round(float(body["invoice_total"]), 2)
    if body.get("invoice_number"):
        receipt.invoice_number = str(body["invoice_number"]).strip()[:40]
    how = receiving.sign_off(db, user=user, receipt=receipt,
                             force=bool(body.get("force")))
    db.commit()
    return {"ok": True, "receipt": grv.shape(receipt), "standing": how,
            "message": f"{receipt.grv_number} signed for. {how['says']}"}


@router.get("/goods-receipts/{receipt_id}/invoice-candidates")
def invoice_candidates(receipt_id: int, db: Session = Depends(get_db),
                       _: User = Depends(get_current_user)):
    """Bills this delivery could be the goods for.

    Narrowed to the same supplier and to invoices nothing else has claimed,
    because those are the only ones it could honestly be. Ordered by how close
    the money is: an invoice for what this delivery cost is almost certainly
    the one, and putting it first saves reading a list.
    """
    from ..models import SupplierInvoice

    receipt = db.get(GoodsReceipt, receipt_id)
    if receipt is None:
        raise HTTPException(404, "That delivery is not on file.")

    taken = {row.invoice_id for row in
             db.query(GoodsReceipt).filter(GoodsReceipt.invoice_id.isnot(None)).all()}
    rows = (db.query(SupplierInvoice)
            .filter(SupplierInvoice.supplier_id == receipt.supplier_id)
            .order_by(SupplierInvoice.invoice_date.desc()).limit(60).all())
    goods = round(receipt.goods_total or 0.0, 2)
    out = []
    for inv in rows:
        if inv.id in taken and inv.id != receipt.invoice_id:
            continue
        total = round(inv.total or 0.0, 2)
        out.append({
            "id": inv.id,
            "invoice_number": inv.invoice_number or "",
            "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else "",
            "total": total,
            "status": inv.status or "",
            # What the two differ by, said rather than left to be worked out.
            # A delivery and its bill agreeing is the ordinary case, and the
            # gap is the whole reason anybody looks.
            "differs_by": round(total - goods, 2),
            "mine": inv.id == receipt.invoice_id,
        })
    out.sort(key=lambda r: abs(r["differs_by"]))
    return {"goods_total": goods, "invoices": out,
            "matched": receipt.invoice_id}


@router.post("/goods-receipts/{receipt_id}/match")
def match_goods_receipt(receipt_id: int, body: dict = Body(...),
                        db: Session = Depends(get_db),
                        user: User = Depends(get_current_user),
                        _may=Depends(auth.requires("stock.receive"))):
    """Say which bill this delivery is on.

    Kept apart from signing for the goods because it happens on the
    supplier's timetable, often weeks later, and a delivery with no invoice
    against it yet is an ordinary state rather than a gap. It is the other
    half of the number on the Deliveries screen: goods received that cannot
    be checked against a bill.
    """
    from ..models import SupplierInvoice

    receipt = db.get(GoodsReceipt, receipt_id)
    if receipt is None:
        raise HTTPException(404, "That delivery is not on file.")

    invoice_id = body.get("invoice_id")
    if invoice_id in (None, "", 0):
        # Unmatching is a real act: somebody matched the wrong one and the
        # way back has to exist, or the mistake is permanent.
        receipt.invoice_id = None
        db.commit()
        return {"ok": True, "receipt": grv.shape(receipt),
                "message": f"{receipt.grv_number} is no longer against an invoice."}

    invoice = db.get(SupplierInvoice, int(invoice_id))
    if invoice is None:
        raise HTTPException(404, "That invoice is not on file.")
    if invoice.supplier_id != receipt.supplier_id:
        raise HTTPException(
            400, "That invoice is from a different supplier. A delivery and "
                 "its bill come from the same wholesaler.")
    clash = (db.query(GoodsReceipt)
             .filter(GoodsReceipt.invoice_id == invoice.id,
                     GoodsReceipt.id != receipt.id).first())
    if clash is not None:
        raise HTTPException(
            409, f"Invoice {invoice.invoice_number} is already against "
                 f"{clash.grv_number}. One bill, one delivery.")

    grv.match_invoice(db, receipt, invoice)
    db.commit()
    gap = round((invoice.total or 0.0) - (receipt.goods_total or 0.0), 2)
    return {
        "ok": True, "receipt": grv.shape(receipt), "differs_by": gap,
        "message": (f"{receipt.grv_number} is on invoice "
                    f"{invoice.invoice_number}."
                    + (f" The bill is {abs(gap):,.2f} "
                       f"{'more' if gap > 0 else 'less'} than the goods, which "
                       "is worth querying." if abs(gap) >= 0.01 else
                       " The bill and the goods agree.")),
    }


# ---------- returning goods to the wholesaler ----------
@router.get("/supplier-returns")
def list_supplier_returns(status: str = "", db: Session = Depends(get_db)):
    """Returns on file, newest first, optionally of one status."""
    query = db.query(SupplierReturn)
    if status:
        query = query.filter(SupplierReturn.status == status)
    rows = query.order_by(SupplierReturn.created_at.desc()).limit(200).all()
    return {"returns": [supplier_returns.shape(r) for r in rows]}


@router.get("/supplier-returns/outstanding")
def supplier_returns_outstanding(db: Session = Depends(get_db)):
    """Approved and not yet credited. Literally the money to chase.

    Declared before the `/{return_id}` route below, or FastAPI hands it
    "outstanding" as an id and answers 422.
    """
    return supplier_returns.outstanding(db)


@router.get("/supplier-returns/{return_id}")
def get_supplier_return(return_id: int, db: Session = Depends(get_db)):
    out = db.get(SupplierReturn, return_id)
    if not out:
        raise HTTPException(404, "That return is not on file.")
    return supplier_returns.shape(out)


@router.post("/supplier-returns")
def raise_supplier_return(body: dict = Body(...), db: Session = Depends(get_db),
                          user: User = Depends(get_current_user),
                          _may=Depends(auth.requires("stock.adjust"))):
    """Start a return and hold the goods.

    `stock.adjust` rather than `stock.write_off`, because nothing has left the
    building yet: this stops stock moving and asks somebody to agree. The
    approval below is where the goods actually go, and that carries the
    heavier capability.
    """
    out = supplier_returns.raise_return(
        db, supplier_id=int(body.get("supplier_id") or 0),
        lines=body.get("lines") or [],
        reason=str(body.get("reason") or ""),
        notes=str(body.get("notes") or ""),
        branch_id=body.get("branch_id"),
        user=user)
    db.commit()
    db.refresh(out)
    said = supplier_returns.shape(out)
    said["message"] = (
        f"{out.reference} raised for {out.supplier.name}. "
        f"{len(out.lines)} batch(es) held and cannot be dispensed until this "
        "is approved or cancelled.")
    return said


@router.post("/supplier-returns/{return_id}/approve")
def approve_supplier_return(return_id: int, db: Session = Depends(get_db),
                            user: User = Depends(get_current_user),
                            _may=Depends(auth.requires("stock.approve"))):
    """Agree it and take the goods off the books."""
    out = db.get(SupplierReturn, return_id)
    if not out:
        raise HTTPException(404, "That return is not on file.")
    supplier_returns.approve(db, out, user=user)
    db.commit()
    db.refresh(out)
    # The goods left the shelf, so the liability leaves with them. Posted here
    # rather than when the credit note arrives: waiting for the supplier's
    # paperwork would leave the pharmacy owing money for stock it had sent
    # back, on its own books, for as long as they took. Non-fatal, like every
    # other posting: the stock has gone whatever the ledger thinks.
    posting.post_supplier_return(db, out, user.id)
    said = supplier_returns.shape(out)
    said["message"] = (f"{out.reference} approved. {money_words(out.total)} of "
                       f"stock has left the shelf and is owed by "
                       f"{out.supplier.name}.")
    return said


@router.post("/supplier-returns/{return_id}/cancel")
def cancel_supplier_return(return_id: int, db: Session = Depends(get_db),
                           user: User = Depends(get_current_user),
                           _may=Depends(auth.requires("stock.adjust"))):
    """Call it off before approval. The goods go back on the shelf."""
    out = db.get(SupplierReturn, return_id)
    if not out:
        raise HTTPException(404, "That return is not on file.")
    supplier_returns.cancel(db, out, user=user)
    db.commit()
    return {"ok": True, "reference": out.reference,
            "message": (f"{out.reference} cancelled and the stock is back on "
                        "the shelf.")}


@router.post("/supplier-returns/{return_id}/credit")
def credit_supplier_return(return_id: int, body: dict = Body(...),
                           db: Session = Depends(get_db),
                           user: User = Depends(get_current_user),
                           _may=Depends(auth.requires("stock.adjust"))):
    """Record the supplier's credit note against it."""
    out = db.get(SupplierReturn, return_id)
    if not out:
        raise HTTPException(404, "That return is not on file.")
    supplier_returns.record_credit(
        db, out, credit_note=str(body.get("credit_note") or ""), user=user)
    db.commit()
    return {"ok": True, "reference": out.reference,
            "credit_note": out.credit_note,
            "message": (f"Credit note {out.credit_note} recorded against "
                        f"{out.reference}. Nothing further is owed on it.")}


def money_words(amount: float) -> str:
    """A figure for a sentence, without dragging a formatter in."""
    return f"{amount:,.2f}"


# ---------- what one branch wants of a line ----------
@router.get("/branches/{branch_id}/levels")
def branch_levels(branch_id: int, db: Session = Depends(get_db)):
    """Every line this branch has chosen to treat differently, and how.

    The list is the point. A group that cannot see where its branches have
    departed from the standard cannot tell a deliberate decision from an
    experiment somebody forgot about.
    """
    rows = levels.differences(db, branch_id)
    return {"branch_id": branch_id, "lines": rows, "count": len(rows)}


@router.put("/branches/{branch_id}/levels/{product_id}")
def set_branch_level(branch_id: int, product_id: int, body: dict = Body(...),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user),
                     _may=Depends(auth.requires("stock.adjust"))):
    """Say what THIS branch wants of a line, or clear it back to the group's.

    A field sent as null is cleared, which is how a branch goes back to the
    group's figure without having to know what that figure is.
    """
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(404, "That product is not on file.")
    branch = db.get(Branch, branch_id)
    if not branch:
        raise HTTPException(404, "That branch is not on file.")

    given = {f: body[f] for f in levels.FIELDS if f in body}
    if not given:
        raise HTTPException(
            400, "Say which figure this branch wants: "
                 + ", ".join(levels.FIELDS) + ".")
    for field, value in given.items():
        if value not in (None, "") and int(value) < 0:
            raise HTTPException(400, f"{field} cannot be negative.")

    levels.set_for(db, product=product, branch_id=branch_id, values=given,
                   user=user, note=str(body.get("note") or ""))
    db.commit()
    resolved = levels.for_product(db, product, branch_id)
    own = sorted(resolved["from_branch"].keys())
    return {
        "product_id": product.id, "branch_id": branch_id,
        **{f: resolved[f] for f in levels.FIELDS},
        "overridden": own,
        "message": (f"{branch.name} now keeps its own figures for "
                    f"{product.name}." if own else
                    f"{branch.name} is back to the group's figures for "
                    f"{product.name}."),
    }


# ------------------------------------------------------ who to ring there
#
# A wholesaler is not one person. The one who takes an order, the one who
# answers a query about an invoice and the one who reschedules a delivery
# are three, and `Supplier` carries one name, one telephone number and one
# address. Asked for: "a supplier can have more than one email and phone
# number and contacts, so add that flexibility."
#
# The row marked primary is mirrored back onto the supplier's own columns, so
# the dozen places that read `supplier.email` keep working untouched. See
# `services/supplier_contacts` for why that mirroring lives in one place.


@router.get("/suppliers/{supplier_id}/contacts")
def supplier_contacts_list(supplier_id: int, db: Session = Depends(get_db)):
    from ..services import supplier_contacts

    return {"items": supplier_contacts.listing(db, supplier_id)}


@router.post("/suppliers/{supplier_id}/contacts")
def supplier_contact_add(supplier_id: int, body: dict = Body(...),
                         db: Session = Depends(get_db),
                         _: User = Depends(auth.requires("supplier.manage"))):
    from ..services import supplier_contacts

    try:
        row = supplier_contacts.add(
            db, supplier_id=supplier_id,
            name=str(body.get("name") or ""),
            role=str(body.get("role") or ""),
            email=str(body.get("email") or ""),
            phone=str(body.get("phone") or ""),
            notes=str(body.get("notes") or ""),
            is_primary=bool(body.get("is_primary")))
    except supplier_contacts.ContactError as exc:
        raise HTTPException(400, str(exc)) from exc
    return supplier_contacts.describe(row)


@router.put("/suppliers/contacts/{contact_id}")
def supplier_contact_change(contact_id: int, body: dict = Body(...),
                            db: Session = Depends(get_db),
                            _: User = Depends(
                                auth.requires("supplier.manage"))):
    from ..services import supplier_contacts

    try:
        row = supplier_contacts.change(db, contact_id=contact_id, **body)
    except supplier_contacts.ContactError as exc:
        raise HTTPException(400, str(exc)) from exc
    return supplier_contacts.describe(row)


@router.delete("/suppliers/contacts/{contact_id}")
def supplier_contact_remove(contact_id: int, db: Session = Depends(get_db),
                            _: User = Depends(
                                auth.requires("supplier.manage"))):
    from ..services import supplier_contacts

    try:
        supplier_contacts.remove(db, contact_id=contact_id)
    except supplier_contacts.ContactError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}
