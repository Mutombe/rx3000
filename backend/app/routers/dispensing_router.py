"""Dispensing routes split by medicine schedule.

Three distinct workflows:
  * OTC / pharmacy medicine (S0-S2) — counter sale, no script, counselling recorded
  * Prescription (S3-S4)            — ordinary script dispensing
  * Controlled / dangerous drugs    — S5/S6, with the full compliance record
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from sqlalchemy import and_, case, func, or_, true
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import auth, helpers, schedule_policy, schemas
from ..auth import get_current_user
from .. import audit
from ..database import get_db
from ..services import (adjustments, directions, dispense_attempts, dispensing_reversal, doses, fefo, interactions, non_dispense, pack_dates, paging, permissions, searching, supply_facts, willcall)
from ..models import (
    Claim, ClaimDocumentLink, Dispensing, OTCSale, Patient, Prescription,
    PrescriptionItem,
    Product, ProductDirection, Sale,
    SaleItem, StockBatch, User, Waybill,
)
from . import shifts_router

router = APIRouter(prefix="/api/dispensing", tags=["dispensing"], dependencies=[Depends(get_current_user)])


@router.get("/policy", response_model=list[schemas.SchedulePolicyOut])
def dispensing_policy():
    """The schedule rulebook the UI uses to pick the right workflow."""
    return schedule_policy.all_policies()


@router.post("/expiry-needed")
def expiry_needed(lines: list[dict] = Body(..., embed=True),
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Which lines can only go out from stock with no expiry recorded.

    Asked before Finish, so the dispenser can be asked for the date on the pack
    in their hand before paying rather than refused after (see
    helpers.date_undated_stock). A line needs one when this branch's in-date
    stock does not cover it and undated stock exists to make up the rest.
    `lines` is [{product_id, quantity}], quantity in units, as dispensed.
    """
    from ..models import Product

    wanted = []
    for line in lines:
        product = db.get(Product, int(line.get("product_id") or 0))
        if product is not None:
            wanted.append((product, int(line.get("quantity") or 0)))
    return pack_dates.needed(db, _branch_of(db, user), wanted)


@router.post("/stock-check")
def stock_check(lines: list[dict] = Body(..., embed=True),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """What this branch's shelf cannot supply, asked BEFORE Finish.

    WHY THIS EXISTS. A line with nothing on the shelf was discovered by
    `helpers.take_stock` raising a 400 from inside the dispense - which is
    after the compliance record, the scanning, the initials, the counselling
    and the claim decision, with a patient at the counter. The dispenser was
    then told to go and adjust stock and come back, and the script they had
    just built was in a state nobody wanted.

    A shelf figure is knowable the moment a line is added, so it is asked for
    then, on the same debounce as the expiry question. The quantity is in
    units, as dispensed.

    ONLY WHAT IS SHORT COMES BACK. A line the shelf covers needs no answer and
    an empty list means Finish has nothing to object to, which is the ordinary
    case and should cost the screen nothing to read.
    """
    from ..models import Product
    from ..services import branches as _branches

    branch_id = _branch_of(db, user)
    ids, want = [], {}
    for line in lines:
        pid = int(line.get("product_id") or 0)
        if pid:
            ids.append(pid)
            want[pid] = want.get(pid, 0) + int(line.get("quantity") or 0)
    if not ids:
        return []

    # `sellable_only`, because that is the stock a dispensing can actually
    # draw on: quarantined and expired lots are on the shelf and are not
    # available, and a Finish button cleared against a figure that counts them
    # would fail at `take_stock` anyway - which is the failure this route
    # exists to move earlier.
    held = _branches.on_hand_many(db, ids, branch_id, sellable_only=True)
    short = []
    for pid, wanted in want.items():
        on_hand = int((held or {}).get(pid, 0) or 0)
        if on_hand >= wanted:
            continue
        product = db.get(Product, pid)
        short.append({
            "product_id": pid,
            "name": product.name if product is not None else f"#{pid}",
            "wanted": wanted,
            "on_hand": on_hand,
            "short": wanted - on_hand,
        })
    return short


#: Everything a box of medicine is known by, which is what a dispenser types.
#:
#: Only the name was searched, and the phrase was compared against it whole.
#: So "amox 500" found nothing - the strength is in the name, but not beside
#: the stem - and a barcode, a NAPPI code off a claim, the shop's own stock
#: code and the shelf label all found nothing at all, though each of them is
#: printed on something the dispenser is holding.
MEDICINE_FIELDS = (
    Product.name,
    Product.active_ingredient,
    Product.barcode,
    Product.nappi_code,
    Product.stock_code,
    Product.manufacturer,
    Product.strength,
    Product.dosage_form,
    Product.bin_location,
)


@router.get("/products", response_model=list[schemas.ProductOut])
def products_by_route(route: str = "", q: str = "", limit: int = 40,
                      near: bool = False,
                      db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """Medicines this person may dispense, or those on one named route.

    `route` used to be required and defaulted to `otc`, because the dispensary
    had three tabs and the tab was the filter. Asking the dispenser which lane
    they were in was asking them to classify a medicine the pack had already
    classified, and the tab could disagree with what they then put in the
    basket.

    Left out, the range is worked out from what this person is actually allowed
    to dispense. That is the same question the tab was standing in for, asked of
    the permission matrix instead of the user, and it is strictly better: a
    cashier is never offered a medicine they would be refused at the end, and a
    pharmacist never has to say which kind of medicine they are about to look
    for.

    Naming a route still works, for callers that genuinely want one lane.

    `near` is the second pass, asked for by the lane when the first found
    nothing: see `services/searching.py`. It answers with the medicines whose
    names are near enough to what was typed to be worth offering back, and
    with nothing at all when the first pass did find something.
    """
    from ..models import StockCategory

    if route:
        schedules = schedule_policy.schedules_for_route(route)
        # `prohibited` is a real route in the pack and was never a real answer
        # here: it slipped past the emptiness check below and listed substances
        # nobody may dispense at all.
        if not schedules or route == "prohibited":
            raise HTTPException(
                status_code=400,
                detail="Route must be otc, prescription or controlled")
        may_prescribe = route == "prescription"
        may_control = route == "controlled"
    else:
        # WHAT THEY MAY HAND OVER, NOT WHAT THEY CLICKED.
        #
        # Built up from the lanes this person holds the capability for, using
        # the same `ROUTE_CAPABILITY` map the dispense endpoint enforces with,
        # so the search and the refusal cannot drift apart.
        from .prescriptions_router import ROUTE_CAPABILITY

        schedules = []
        allowed_routes = []
        for lane, capability in ROUTE_CAPABILITY.items():
            if permissions.check(db, user, capability)["allowed"]:
                allowed_routes.append(lane)
                schedules.extend(schedule_policy.schedules_for_route(lane))
        if not schedules:
            # Nothing at all, which the screen renders as its own refusal.
            return []
        may_prescribe = "prescription" in allowed_routes
        may_control = "controlled" in allowed_routes

    controlled = schedule_policy.schedules_for_route("controlled")
    query = db.query(Product).filter(Product.active)

    if may_prescribe:
        # Scheduled prescription medicines, and the unclassified ones.
        #
        # A catalogue that arrives from another system has no schedules on it —
        # every one of CareXpress's sixteen thousand lines is schedule 0 — so a
        # strict schedule filter offered the dispenser nothing at all on the
        # screen they spend the day in. Anything not classified is therefore
        # searchable on a script, and the department filter below is what keeps
        # the crisps out.
        query = query.filter(
            or_(Product.schedule.in_(schedules),
                func.coalesce(Product.schedule, 0) == 0))
    else:
        query = query.filter(Product.schedule.in_(schedules))

    # Controlled substances are subtracted only from somebody who may not
    # dispense them. This used to be unconditional on the prescription route,
    # which was correct while that route was a tab standing beside a separate
    # controlled one — and would now hide every controlled medicine from the
    # pharmacist who holds both capabilities, which is the entire point of
    # asking the matrix instead of the tab.
    if controlled and not may_control:
        query = query.filter(~Product.schedule.in_(controlled))

    # Airtime is not a medicine. It was dropped from the counter lane only,
    # because that was the lane it could appear in; with one search box it has
    # to be dropped from all of them.
    query = query.filter(Product.category != "airtime")

    # What this pharmacy dispenses, as the pharmacy itself has filed it.
    #
    # The shop's own departments already separate medicine from merchandise;
    # without this the medicine search offered fizzy drinks, hair food and
    # phone credit, which is both slower to use and a way to put a chocolate
    # bar on a prescription.
    query = (query.outerjoin(StockCategory, Product.category_id == StockCategory.id)
             .filter(or_(
                 # A scheduled medicine is a medicine wherever it is filed.
                 func.coalesce(Product.schedule, 0) > 0,
                 StockCategory.dispensable.is_(True),
                 # Filed nowhere: the older, coarser field decides.
                 and_(Product.category_id.is_(None), Product.category == "medicine"))))

    # WHAT A DISPENSER ACTUALLY TYPES INTO A MEDICINE BOX.
    #
    # The phrase was compared against the name whole, so "amox 500" found
    # nothing - the strength is in the name but not next to the stem, and
    # "amoxil 250 caps" found nothing for the same reason. Each word now has
    # to match somewhere on the row, so more typing narrows the list instead
    # of emptying it.
    #
    # And across the rest of what a box is known by: the generic, the barcode
    # under the scanner, the NAPPI code off a claim, the shop's own stock code
    # and the shelf it lives on. A dispenser holding a box has at least one of
    # those in their hand, and until now only the name on the front worked.
    # Kept before the search is applied, because the forgiving pass below has
    # to look at everything this person may dispense and not at the nothing
    # the spelling found.
    may_dispense = query
    if q:
        query = searching.narrowed(query, q, MEDICINE_FIELDS)

    # NOBODY FOUND, AND A SPELLING THAT IS NEARLY RIGHT.
    #
    # Asked for by the screen under an empty result, so the ordinary keystroke
    # pays nothing for it. The rows come back in the same shape as a match,
    # because a suggestion somebody accepts IS the medicine and the lane
    # should not have to hold two kinds of row.
    #
    # Searched over the same range as the search itself: a suggestion a
    # cashier may not dispense is a suggestion that ends in a refusal.
    if near:
        if not q.strip() or query.limit(1).count():
            return []
        rough = searching.roughly(
            may_dispense, q,
            (Product.name, Product.active_ingredient)).all()
        found = searching.close_to(
            q, rough,
            lambda p: f"{p.name or ''} {p.active_ingredient or ''}",
            most=min(limit, 5))
        return [schemas.ProductOut.model_validate(p, from_attributes=True)
                for p in found]

    # What this branch can hand over comes first.
    #
    # The list was ordered by name and then cut to `limit`, which is fine for a
    # shop of four hundred lines and wrong for a catalogue of sixteen thousand:
    # a dispenser typing "amox" got the first forty matches in the alphabet, and
    # the one box actually on the shelf behind them was on page two of a list
    # with no page two. Sorted this way, the medicine that can be dispensed today
    # is at the top and the rest of the catalogue is still reachable underneath.
    #
    # Grouped over this branch's batches only — a couple of thousand rows, not a
    # correlated lookup per candidate — because this runs on every keystroke.
    branch_id = _branch_of(db, user)
    shelf = (db.query(StockBatch.product_id.label("product_id"),
                      func.sum(StockBatch.quantity_remaining).label("units"))
             .filter(StockBatch.branch_id == branch_id,
                     StockBatch.quantity_remaining > 0)
             .group_by(StockBatch.product_id).subquery())
    found = (query.outerjoin(shelf, shelf.c.product_id == Product.id)
             # coalesce, not a bare comparison: a product with no row here joins
             # to NULL, and NULL sorts FIRST under DESC in PostgreSQL — which
             # would have put everything the branch does not stock at the top,
             # the exact fault this is fixing, only harder to see.
             .order_by((func.coalesce(shelf.c.units, 0) > 0).desc(), Product.name)
             .limit(limit).all())

    # What THIS branch can hand over, beside each medicine.
    #
    # `quantity_on_hand` is the whole pharmacy's shelf across every branch, and
    # this list was showing it while the counter draws from in-date stock at one
    # branch. A dispenser therefore read "5 in stock", picked it, and was told
    # "not enough stock at this branch" — two different numbers wearing one
    # label, which reads as the software contradicting itself.
    #
    # Two queries for the whole page, not two per line: this list is rebuilt on
    # every keystroke.
    rows = _stock_here(db, [p.id for p in found], _branch_of(db, user))
    out = []
    for product in found:
        here, undated = rows.get(product.id, (0, 0))
        shown = schemas.ProductOut.model_validate(product, from_attributes=True)
        shown.here = here
        shown.here_undated = undated
        out.append(shown)
    return out


def _branch_of(db: Session, user: User) -> int:
    """Which shelf this person is standing at.

    Delegates to `branches.standing_branch`, which is the same answer the till
    gets through `pos_router._till_branch`. It used to read `user.branch_id`
    alone and fall through to the group default, which is a third resolution
    of a question that already had one - and it differed in the case that
    matters: a relief pharmacist who picked a shop on the way in is placed
    nowhere and standing somewhere, and only `standing_branch` knows that.

    Still ends at the default branch rather than refusing, for the reason the
    till does: a dispensary that will not hand over medicine is not an
    acceptable answer to a configuration question, and a stamped row with a
    line in the log is better than an unattributable one.
    """
    from ..services import branches as branch_svc
    standing = branch_svc.standing_branch(db, user)
    if standing is not None:
        return int(standing)
    return branch_svc.default_branch(db).id


def _stock_here(db: Session, product_ids: list[int], branch_id: int) -> dict:
    """In-date units, and undated units, at one branch — for a whole page of
    products in two queries rather than two per row."""
    if not product_ids:
        return {}
    today = date.today()
    counted: dict[int, list] = {pid: [0, 0] for pid in product_ids}
    rows = (db.query(StockBatch.product_id, StockBatch.expiry_date,
                     func.sum(StockBatch.quantity_remaining))
            .filter(StockBatch.product_id.in_(product_ids),
                    StockBatch.branch_id == branch_id,
                    StockBatch.quantity_remaining > 0,
                    # What the counter may actually hand over. Counting
                    # quarantined goods here is how a dispenser is told there
                    # are five and then refused by the FEFO walk, which reads
                    # as the software being broken rather than as the stock
                    # being held.
                    StockBatch.status != "quarantined")
            .group_by(StockBatch.product_id, StockBatch.expiry_date).all())
    for product_id, expiry, units in rows:
        if expiry is None:
            counted[product_id][1] += int(units or 0)
        elif expiry >= today:
            counted[product_id][0] += int(units or 0)
    return {pid: (v[0], v[1]) for pid, v in counted.items()}


# ---------- OTC / pharmacy medicine ----------
@router.post("/otc", response_model=schemas.OTCSaleResult)
def otc_sale(
    body: schemas.OTCSaleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    acting: User = Depends(auth.acting_user),
    x_step_up: str = Header(default=""),
):
    """Sell pharmacy medicines over the counter and record the consultation.

    ONE SALE, NOT ONE MEDICINE. This took a single product because the screen
    behind it was a one-medicine lane with its own tab. A customer buying
    paracetamol and a cough syrup is one consultation and one payment, and
    writing it as two sales seconds apart made the register read as two
    consultations and the cash-up as two transactions.

    Every line is checked against the jurisdiction pack before anything moves,
    so a basket with one prescription medicine in it is refused whole rather
    than half sold.
    """
    lines = list(body.lines)
    if not lines and body.product_id:
        # The single-product form, folded into a one-line basket.
        lines = [schemas.OTCLine(
            product_id=body.product_id, quantity=body.quantity,
            pack_expiry=body.pack_expiry, batch_id=body.batch_id,
            batch_reason=body.batch_reason, batch_note=body.batch_note)]
    if not lines:
        raise HTTPException(
            status_code=400,
            detail="There is nothing on this sale to dispense.")

    # ---- every refusal first, before the shelf is touched -------------------
    #
    # Gathered over the whole basket rather than line by line inside the loop
    # that moves stock: a basket that fails on its third line must not have
    # sold the first two.
    basket: list[tuple[schemas.OTCLine, Product]] = []
    for line in lines:
        product = db.get(Product, line.product_id)
        if not product:
            raise HTTPException(status_code=404,
                                detail=f"Product {line.product_id} not found")
        helpers.refuse_if_retired(product, "handed over the counter")
        if line.quantity < 1:
            raise HTTPException(status_code=400,
                                detail=f"{product.name}: quantity must be at least 1")

        policy = schedule_policy.policy_for(product.schedule)
        if policy.route != "otc":
            raise HTTPException(
                status_code=400,
                detail=f"{product.name} is {policy.label}. It requires a "
                       "prescription and cannot be sold over the counter.",
            )
        if policy.requires_pharmacist and user.role not in ("pharmacist", "admin"):
            raise HTTPException(
                status_code=403,
                detail=f"{product.name} ({policy.label}) must be handed over "
                       "by a pharmacist.",
            )
        if policy.counselling_required and not body.counselling_given:
            raise HTTPException(
                status_code=400,
                detail=f"{product.name} ({policy.label}) requires the patient "
                       "to be counselled before hand-over.",
            )
        basket.append((line, product))

    shift = shifts_router.current_open_shift(db, user.id)
    # WORKED OUT BEFORE THE SALE IS BUILT, AND WRITTEN ON IT.
    #
    # This used to be left to `branch_scope.stamp`, which answers from the
    # request's own scope - and that answers nothing for somebody who may see
    # every branch. So a bag dispensed by an account with `all_branches` was
    # saved with NO branch at all, and a sale with no branch shows up in every
    # branch's awaiting-payment queue and in none of their reconciliations.
    # Sixteen were sitting in CareXpress's queue when this was found, about
    # $660 of shortfalls, each offered to all three counters at once.
    #
    # The till next door has always written its own, through `_till_branch`,
    # for exactly this reason. The dispensary writes its own now too, from the
    # same resolver, so the sale, the shift it is rung under and the stock it
    # takes off the shelf cannot disagree about which shop they happened in.
    branch_id = _branch_of(db, user)
    sale = Sale(
        sale_number=helpers.next_number(db, Sale, "INV", "sale_number"),
        patient_id=body.patient_id,
        # Whoever is standing at the counter, not whoever opened the drawer.
        cashier_id=acting.id,
        shift_id=shift.id if shift else None,
        branch_id=branch_id,
    )
    db.add(sale)
    db.flush()

    records: list[OTCSale] = []
    total = 0.0
    total_ex = 0.0

    for line, product in basket:
        # PRICED PER UNIT, BECAUSE THE QUANTITY IS IN UNITS.
        #
        # `unit_price` is what a PACK sells for and `cost_price` is what a PACK
        # cost, while the quantity counts dispensable units: the FEFO call
        # below omits `in_packs`, so selling "2" takes two tablets off the
        # shelf. Charging the pack price for each of them billed a customer
        # 12.50 for two tablets out of a box of a hundred, and filed a cost of
        # 12.50 against them, which then flowed into every margin the line
        # appears in.
        each = product.per_unit()
        line_total = round(each * line.quantity, 2)
        line_ex = round(line_total / (1 + product.vat_rate), 2)
        sale_item = SaleItem(
            sale_id=sale.id, product_id=product.id,
            description=f"{product.name} {product.strength}".strip(),
            quantity=line.quantity, unit_price=each,
            unit_cost=product.unit_cost(),
            vat_rate=product.vat_rate, line_total=line_total,
        )
        db.add(sale_item)
        db.flush()

        # The date the assistant read off the pack, onto the shelf before the
        # sale draws from it. Without this an opening count with no expiry
        # dates leaves the front shop unable to sell anything at all.
        pack_dates.apply(db, branch_id, user.id, {product.id: product},
                         {product.id: line.pack_expiry} if line.pack_expiry else None)
        # Settled before the shelf is touched, so every refusal leaves the
        # stock where it was.
        prefer, why_taken = fefo.authorise(
            db, product=product, batch_id=line.batch_id,
            branch_id=branch_id,
            reason=line.batch_reason, note=line.batch_note,
            user=user, acting=acting, token=x_step_up)
        helpers.consume_stock_fefo(
            db, product, line.quantity, "sale", acting.id,
            reference=sale.sale_number, sale_item_id=sale_item.id,
            prefer_batch_id=prefer, override_note=why_taken,
        )

        total += line_total
        total_ex += line_ex
        # One register row per medicine. The consultation is shared, because
        # there was one: the indication, the counselling and the referral
        # belong to the customer standing there, not to each box.
        records.append(OTCSale(
            product_id=product.id, quantity=line.quantity,
            schedule=product.schedule or 0,
            patient_id=body.patient_id, customer_name=body.customer_name,
            pharmacist_id=user.id, indication=body.indication,
            counselling_given=body.counselling_given,
            referred_to_doctor=body.referred_to_doctor,
            notes=body.notes, sale_id=sale.id,
        ))

    sale.subtotal = round(total_ex, 2)
    sale.total = round(total, 2)
    sale.vat_amount = round(sale.total - sale.subtotal, 2)
    # NO MONEY IS TAKEN AT A DISPENSARY, INCLUDING OVER THE COUNTER.
    #
    # This marked the sale paid on the spot and took the cash where the
    # consultation happened. The drawer, the shift and the person who answers
    # for what is in the drawer are all at the till, so money taken at a
    # dispensary counter is money outside the drawer it will be counted
    # against — and that is as true of a cough syrup sold with advice as it is
    # of a script.
    #
    # So the sale is raised pending, exactly like a dispensed script, and the
    # front shop settles it. `payment_method` is still recorded as what was
    # asked for; the till overwrites it with what was actually taken.
    #
    # The tendered amount is no longer read, and the refusal that went with it
    # is gone with it: a sale nobody has paid for yet cannot be short.
    sale.payment_method = body.payment_method
    sale.amount_tendered = 0.0
    sale.change_due = 0.0
    sale.status = "pending"

    for record in records:
        db.add(record)
    db.commit()
    # How it was paid is NOT recorded here any more, because nothing has been
    # paid. `pos_router.pay_sale` records it when the money is actually taken,
    # which also closes a gap that was already there: a script sent to the till
    # was settled without this ever being called.
    for record in records:
        db.refresh(record)
    return {"sale_id": sale.id, "total": sale.total,
            "change_due": sale.change_due or 0.0, "records": records}


def _otc_query(db: Session, days: int, schedule: int | None):
    # The medicine, the customer and the pharmacist come with the rows. Each is
    # on the response and each was being fetched a row at a time, which is a
    # round trip a row against a hosted database: this register took twelve
    # seconds to open at CareXpress for a query that returns in one.
    query = (db.query(OTCSale)
             .options(selectinload(OTCSale.product),
                      # …and the scheme with the customer, which is on the
                      # response too and would otherwise be a query for every
                      # distinct customer who carries one.
                      selectinload(OTCSale.patient).selectinload(Patient.medical_aid),
                      selectinload(OTCSale.pharmacist))
             .filter(OTCSale.created_at >= datetime.utcnow() - timedelta(days=days)))
    if schedule is not None:
        query = query.filter(OTCSale.schedule == schedule)
    return query.order_by(OTCSale.created_at.desc())


@router.get("/otc", response_model=list[schemas.OTCSaleOut])
def list_otc_sales(days: int = 30, schedule: int | None = None, limit: int = 200, db: Session = Depends(get_db)):
    """The pharmacy-medicine sales register (S1/S2 record keeping)."""
    return _otc_query(db, days, schedule).limit(limit).all()


@router.get("/otc/paged")
def list_otc_sales_paged(days: int = 30, schedule: int | None = None, page: int = 1,
                         per_page: int = paging.DEFAULT_PER_PAGE, db: Session = Depends(get_db)):
    """The same register, a page at a time, with the true total.

    A register is the wrong place to show a capped list with no total: the screen
    said nothing about the difference between "this is everything" and "this is
    the most recent two hundred".
    """
    result = paging.page(_otc_query(db, days, schedule), page=page, per_page=per_page)
    return result.envelope(lambda r: schemas.OTCSaleOut.model_validate(r, from_attributes=True).model_dump())


# ---------- controlled substances ----------
#: What makes a hand-over controlled. Schedule 5 and above is the legal line.
CONTROLLED_FROM = 5


def _controlled_query(db: Session, days: int):
    """The register, defined by the schedule rather than by a label on the row.

    This filtered on `dispense_type == "controlled"`, a field written when the
    dispensing was created. Every seeded row defaulted to "prescription", so
    the register an inspector reads was empty while two hundred and twenty-six
    schedule 5 and 6 hand-overs sat in the database — the worst possible way
    for this particular screen to be wrong.

    A schedule 5 hand-over is controlled because of what it is, not because
    something remembered to say so. Either condition puts it in the register,
    so a row typed correctly and a row typed by an older code path both appear.
    """
    return (db.query(Dispensing)
            # The medicine, the patient and the prescriber come with the row.
            # A register is read across: what went out, to whom, on whose
            # authority. Walked one row at a time this would be five queries a
            # line, which is what the round-trip sweep found everywhere else.
            .options(selectinload(Dispensing.prescription_item)
                     .selectinload(PrescriptionItem.product),
                     selectinload(Dispensing.prescription_item)
                     .selectinload(PrescriptionItem.prescription)
                     .selectinload(Prescription.patient),
                     selectinload(Dispensing.prescription_item)
                     .selectinload(PrescriptionItem.prescription)
                     .selectinload(Prescription.doctor),
                     selectinload(Dispensing.dispensed_by))
            .filter(or_(Dispensing.dispense_type == "controlled",
                        Dispensing.schedule >= CONTROLLED_FROM),
                    Dispensing.dispensed_at >= datetime.utcnow() - timedelta(days=days))
            .order_by(Dispensing.dispensed_at.desc()))


def _register_row(d: Dispensing) -> dict:
    """One line of the dangerous-drugs register, as an inspector reads it.

    `DispensingOut` carries the compliance ticks and nothing else — no medicine,
    no patient, no prescriber. That is enough for the dispensing record it was
    written for and not enough for a register, which exists precisely to say
    what controlled medicine went to which person on whose authority. The screen
    was fetching those rows and dropping them on the floor, which is how this
    went unnoticed: nothing rendered them, so nothing missed the columns.
    """
    item = d.prescription_item
    script = item.prescription if item else None
    patient = script.patient if script else None
    doctor = script.doctor if script else None
    product = item.product if item else None
    return {
        "id": d.id,
        "dispensed_at": d.dispensed_at,
        "quantity": d.quantity,
        "schedule": d.schedule,
        "is_repeat": d.is_repeat,
        "medicine": (f"{product.name} {product.strength or ''}".strip()
                     if product else ""),
        "dosage_form": (product.dosage_form or "") if product else "",
        "rx_number": (script.rx_number or "") if script else "",
        "patient": (f"{patient.first_name} {patient.last_name}".strip()
                    if patient else ""),
        # The identity document, which is the whole point of the S5/S6 check:
        # what was seen at the counter, falling back to what is on file.
        "patient_id_number": (d.id_number_seen
                              or (patient.id_number if patient else "") or ""),
        "prescriber": (doctor.name if doctor else ""),
        "prescriber_number": ((doctor.practice_number or "") if doctor else ""),
        "dispensed_by": (d.dispensed_by.full_name if d.dispensed_by else ""),
        "pharmacist_initial": d.pharmacist_initial or "",
        "id_verified": bool(d.id_verified),
        "script_sighted": bool(d.script_sighted),
        "prescriber_verified": bool(d.prescriber_verified),
        "compliance_notes": d.compliance_notes or "",
    }


# GET /controlled/log was here, capped at 200. /controlled/log/paged
# replaced it — this is the list an inspector reads, and a silent cap on it
# is not a presentation choice.


@router.get("/controlled/log/paged")
def controlled_log_paged(days: int = 90, page: int = 1,
                         per_page: int = paging.DEFAULT_PER_PAGE,
                         db: Session = Depends(get_db)):
    """The controlled register, paged, with the count over the whole period.

    This is the list an inspector reads. Showing the most recent two hundred
    hand-overs with nothing saying so is the one place a silent cap is not a
    presentation choice.
    """
    result = paging.page(_controlled_query(db, days), page=page, per_page=per_page)
    return result.envelope(_register_row)


# Four counts over a window — controlled, prescriptions, over the counter, and
# referrals — all of which the branch scorecard already computes per branch and
# with the denominators that make them mean something. A total with nothing to
# compare it against is a number somebody reads once.

@router.post("/interaction-screen")
def interaction_screen(patient_id: int | None = Body(default=None),
                       product_ids: list[int] = Body(default_factory=list),
                       lines: list[dict] = Body(default_factory=list),
                       db: Session = Depends(get_db)):
    """Screen a basket, and screen it against what the patient already takes.

    Called by the dispensing screen every time the basket changes, not from a
    button. A safety check somebody has to remember to run is a safety check that
    gets skipped on exactly the busy afternoon it was written for.

    **The medication history is the point.** Two new lines interacting with each
    other is the case that is easy to picture and uncommon in practice: one
    prescriber wrote both and has usually thought about it. The dangerous case is
    a new line against a repeat from two years ago — warfarin from a cardiologist
    in March, ibuprofen for a sore back today, different prescriber, nobody
    holding both facts. The pharmacy counter is the only place both are visible.

    Deliberately does not block on its own. The checker holds twelve pairs and
    says so in every response; blocking on twelve while missing thousands would
    teach a pharmacist that a clear result means safe, which is the failure this
    whole module is written against. The screen asks for an acknowledgement on a
    major finding and never claims more than it knows.
    """
    products = db.query(Product).filter(Product.id.in_(product_ids)).all() if product_ids else []

    history: list[dict] = []
    if patient_id:
        # What this patient is actually on: every line dispensed in the last six
        # months, most recent first, one row per product. Six months because a
        # chronic repeat cycles monthly and a quarterly script is ordinary; much
        # longer and a course finished in March starts flagging in September.
        cutoff = datetime.utcnow() - timedelta(days=182)
        rows = (db.query(Product, func.max(Dispensing.dispensed_at))
                  .join(PrescriptionItem, PrescriptionItem.product_id == Product.id)
                  .join(Dispensing, Dispensing.prescription_item_id == PrescriptionItem.id)
                  .join(Prescription, Prescription.id == PrescriptionItem.prescription_id)
                  .filter(Prescription.patient_id == patient_id,
                          Dispensing.dispensed_at >= cutoff)
                  .group_by(Product.id)
                  .all())
        basket = {p.id for p in products}
        for product, last in rows:
            # A product already in the basket is not also "history": flagging a
            # repeat against itself would report every chronic refill as a
            # duplicate.
            if product.id in basket:
                continue
            history.append({
                "product_id": product.id,
                "name": f"{product.name} {product.strength or ''}".strip(),
                "active_ingredient": product.active_ingredient or "",
                "since": last.strftime("%d %b") if last else "",
            })

    result = interactions.check(
        [{"product_id": p.id,
          "name": f"{p.name} {p.strength or ''}".strip(),
          "active_ingredient": p.active_ingredient or ""}
         for p in products],
        existing=history,
    )
    # --- dose ranges, on the same call --------------------------------------
    #
    # One request rather than two, because both screens answer the same
    # question, is this basket safe to hand over, and two requests firing on
    # every keystroke is two chances for the answers to arrive out of order and
    # contradict each other on screen.
    #
    # `lines` carries the directions and is optional: the checker needs to know
    # how often, and only the dispensing screen knows that. Called with product
    # ids alone it still reports what it could not read, which is the honest
    # answer rather than a silent pass.
    typed = {int(l.get("product_id")): l for l in lines if l.get("product_id")}
    dose_items = []
    for product in products:
        line = typed.get(product.id, {})
        dose_items.append({
            "name": f"{product.name} {product.strength or ''}".strip(),
            "active_ingredient": product.active_ingredient or "",
            "strength": product.strength or "",
            "instructions": line.get("instructions", ""),
            "quantity": line.get("quantity"),
        })

    age = None
    if patient_id:
        patient = db.get(Patient, patient_id)
        if patient and patient.date_of_birth:
            today = date.today()
            born = patient.date_of_birth
            age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))

    result["doses"] = doses.check(dose_items, age=age)
    result["patient_age"] = age

    result["history_source"] = (
        f"{len(history)} medicine(s) dispensed to this patient in the last six months"
        if history else
        ("Nothing dispensed to this patient in the last six months"
         if patient_id else "No patient selected, so nothing was checked against history")
    )
    return result


@router.get("/attempts")
def dispensing_attempts(days: int = dispense_attempts.DEFAULT_DAYS,
                        outstanding_only: bool = True,
                        patient_id: int = 0,
                        limit: int = 200,
                        db: Session = Depends(get_db)):
    """The dispensings that were tried and refused, newest first.

    A tab on the dispensing history rather than a screen of its own: it is the
    same question - what happened to this script - asked about the ones that
    did not get an answer. Every row carries the lines that were ticked, so
    the dispensary can reopen the script exactly as it was left.
    """
    return {"rows": dispense_attempts.rows(
        db, days=days, outstanding_only=outstanding_only,
        patient_id=patient_id, limit=limit)}


def _capture_point(claim) -> dict:
    """The funder's leading message for a row, and how many followed it.

    One rule for every screen: see `claim_capture.points_of`, which also
    lifts out their rehearsal stamp and their correlation id so neither is
    read as a reason a claim failed.
    """
    from ..services import claim_capture

    found = claim_capture.points_of(claim)
    first = (found["points"] or [{}])[0]
    return {"point": first.get("said", ""),
            "point_kind": first.get("kind", ""),
            "point_code": first.get("code", ""),
            "points_more": max(len(found["points"]) - 1, 0),
            "rehearsal": found["rehearsal"]}


@router.get("/captures")
def claim_captures(days: int = 30, q: str = "", only: str = "",
                   limit: int = 200, db: Session = Depends(get_db)):
    """Every claim this dispensary captured, and what became of it.

    A tab beside the dispensings rather than a screen of its own, for the
    same reason the refused attempts are: it is the same question - what
    happened to this script - asked about the money rather than the medicine.

    `only` narrows to "reversed" or to "refused", which are the two a
    pharmacist goes looking for. Everything else is read at a glance from the
    status on the row.
    """
    from ..models import Claim, MedicalAid, Patient, Sale

    rows = (db.query(Claim)
            .options(joinedload(Claim.patient), joinedload(Claim.medical_aid),
                     joinedload(Claim.sale)))
    if days:
        rows = rows.filter(Claim.created_at >= datetime.utcnow() - timedelta(days=days))
    if only == "reversed":
        rows = rows.filter(Claim.status == "reversed")
    elif only == "refused":
        rows = rows.filter(Claim.status.in_(("rejected", "deferred")))
    if q.strip():
        like = f"%{q.strip()}%"
        rows = (rows.outerjoin(Patient, Claim.patient_id == Patient.id)
                .outerjoin(Sale, Claim.sale_id == Sale.id)
                .filter(or_(Claim.claim_number.ilike(like),
                            Sale.sale_number.ilike(like),
                            Patient.first_name.ilike(like),
                            Patient.last_name.ilike(like))))
    rows = rows.order_by(Claim.created_at.desc()).limit(min(limit, 500)).all()

    # HOW MUCH PAPER IS BEHIND EACH, because this list is where a pharmacy
    # reads a capture back weeks later — which is exactly when a funder has
    # written to ask for the prescription. Without the column the answer was
    # on a different screen and the question was asked on this one.
    from ..services import script_documents

    paper = script_documents.counts_for(db, [c.id for c in rows])

    # AND WHETHER THE SWITCH WAS EVEN REACHED, which the claim's own status
    # does not say. A claim adjudicated in this pharmacy and a claim a funder
    # refused both read as a status on this row; only the calls behind it
    # distinguish "they said no" from "nobody was asked", and that is the
    # distinction somebody scanning this list for trouble is looking for.
    from ..services import claims_engine, funder_calls

    calls = funder_calls.counts_for_claims(db, [c.id for c in rows])

    return {"rows": [{
        "claim_id": c.id,
        "documents": paper.get(c.id, 0),
        "calls": calls.get(c.id, {}).get("calls", 0),
        "calls_worst": calls.get(c.id, {}).get("worst", ""),
        "calls_said": calls.get(c.id, {}).get("said", ""),
        "claim_number": c.claim_number or "",
        "at": c.submitted_at or c.created_at,
        "patient": (f"{c.patient.first_name} {c.patient.last_name}".strip()
                    if c.patient else ""),
        "patient_id": c.patient_id,
        "scheme": c.scheme_name,
        "sale_number": c.sale.sale_number if c.sale else "",
        "currency": c.currency_code or "",
        "claimed": c.amount_claimed,
        "approved": c.amount_approved,
        "patient_pays": c.patient_liable,
        "status": c.status or "",
        "said": c.response_message or "",
        # THE FIRST POINT, NOT THE WHOLE PARAGRAPH. A row has one line, and
        # the funder's four messages joined into it reached the edge of the
        # cell inside the first of them. The one that decided the claim leads
        # and the rest are counted, with all of them on the claim itself.
        **_capture_point(c),
        # Whether there is a capture result to open, which is not the same
        # question as whether the claim went through: a claim refused BY a
        # funder has one and a claim that never reached one has not.
        "has_capture": bool((c.capture_json or "").strip()),
        "reversed_at": c.reversed_at,
        "reversal_reason": c.reversal_reason or "",
        # AND THE OTHER WAY A CLAIM STOPS, which this list could not tell
        # apart from a reversal. Voiding a sale or crediting it cancels the
        # claim behind it, here and nowhere else; where the funder is holding
        # that claim, somebody still has to take it back off them, and until
        # the row says so nobody knows to. See
        # `claims_engine.reverse_claim`, which no longer writes the funder's
        # word over with ours.
        "sale_withdrawn": bool(c.sale and (c.sale.status or "")
                               in ("void", "credited")),
        "funder_holds_it": bool(not c.reversed_at
                                and claims_engine.may_reverse(c)),
    } for c in rows]}


# -------------------------------------------------- the questions this screen answers

#: The named views, in the order a dispenser reads them, each with the words
#: that go on its tab.
#:
#: WHY NAMED VIEWS AND NOT MORE SWITCHES
#:
#: This screen had eleven independent filters - unpaid, uncollected, reversed
#: only, settled too, rated, unhappy, failed, supply, payment, schedule, a
#: date window - and answering "which claims were rejected" meant knowing
#: which three to set and which eight to leave alone. Every one of them was
#: added for a real question, and together they made the real questions hard
#: to ask. A view IS the question; the switches that remain are the ones that
#: narrow an answer rather than define it.
#:
#: `not_dispensed` is deliberately absent here: an item that was never
#: dispensed has no dispensing row to filter, so it is its own endpoint over
#: a different table. It appears beside these on the screen all the same,
#: because a dispenser asking "what happened to that script" does not care
#: which table the answer is in.
VIEWS: list[tuple[str, str, str]] = [
    ("all", "Everything", "Every dispensing, newest first."),
    ("rejected", "Rejected",
     "The funder refused it. Somebody is owed an answer."),
    ("shortfall", "Shortfalls",
     "The funder paid part of it and the patient owes the rest."),
    ("claimed", "Fully claimed",
     "The funder covered all of it and left nothing on the patient."),
    ("reversed", "Reversed",
     "Taken back - either the dispensing itself or the claim behind it."),
    ("rx_claim", "Rx linked (claims)",
     "Dispensed against a script and sent to a medical aid."),
    ("rx_cash", "Rx linked (cash)",
     "Dispensed against a script and paid for by the patient."),
]

#: What may sit UNDER a view rather than beside it. Only the claim views have
#: one, because "is the paper on file" is a question about a claim and
#: nonsense about a cash sale.
PAPER_APPLIES_TO = {"rejected", "shortfall", "claimed", "rx_claim"}


def _history_base(db: Session, *, q: str = "", patient_id: int = 0,
                  product_id: int = 0, schedule: int = -1,
                  dispensed_by: int = 0, days: int = 0,
                  uncollected_only: bool = False, supply: str = "",
                  payment: str = "", rated: str = "",
                  eager: bool = True):
    """Everything the history is asked about BEFORE a view narrows it.

    Lifted out whole so the list and the tab counts are built from the same
    query. They were about to be written twice, and the second copy is the
    one that quietly stops matching the first.

    `eager` is off for counting: a count does not read a row, so loading its
    patient, its prescriber and its product is work thrown away.
    """
    query = db.query(Dispensing).join(
        PrescriptionItem,
        Dispensing.prescription_item_id == PrescriptionItem.id)
    # THE REST OF THE JOINS ONLY IF SOMETHING FILTERS ON THEM. Unconditional,
    # they dragged the prescription and the product through the database to
    # answer a count that never mentioned either.
    if q.strip() or patient_id:
        query = query.join(
            Prescription, PrescriptionItem.prescription_id == Prescription.id)
    if q.strip():
        query = query.join(Product,
                           PrescriptionItem.product_id == Product.id)
    if eager:
        query = query.options(
            joinedload(Dispensing.prescription_item)
            .joinedload(PrescriptionItem.product),
            joinedload(Dispensing.prescription_item)
            .joinedload(PrescriptionItem.prescription)
            .joinedload(Prescription.patient),
            joinedload(Dispensing.prescription_item)
            .joinedload(PrescriptionItem.prescription)
            .joinedload(Prescription.doctor),
            joinedload(Dispensing.dispensed_by),
        )

    if q.strip():
        # WORD BY WORD, BECAUSE PEOPLE TYPE FULL NAMES.
        #
        # This compared the whole phrase against each field on its own, so
        # "Tapiwa Andela" matched nothing at all: there is no field holding
        # both halves. Somebody typing the name off the bag in front of them
        # got "Nothing matches that" and concluded the patient had no
        # dispensings. Each word now has to match somewhere, so a full name
        # narrows rather than excludes and a single word behaves as before.
        query = query.join(Patient, Prescription.patient_id == Patient.id)
        for word in q.strip().split()[:5]:
            like = f"%{word}%"
            query = query.filter(or_(
                Prescription.rx_number.ilike(like),
                Product.name.ilike(like),
                Patient.first_name.ilike(like),
                Patient.last_name.ilike(like),
            ))
    if patient_id:
        query = query.filter(Prescription.patient_id == patient_id)
    if product_id:
        query = query.filter(PrescriptionItem.product_id == product_id)
    if schedule >= 0:
        query = query.filter(Dispensing.schedule == schedule)
    if dispensed_by:
        query = query.filter(Dispensing.dispensed_by_id == dispensed_by)
    if days > 0:
        query = query.filter(
            Dispensing.dispensed_at >= datetime.utcnow() - timedelta(days=days))
    if uncollected_only:
        query = query.filter(Dispensing.collected_at.is_(None))
    # The three facts that were nowhere before. Filters rather than columns
    # somebody reads down, because "how much of what we do is delivery" is
    # the question, and a column you have to count by eye does not answer it.
    if supply.strip():
        query = query.filter(Dispensing.supply_type == supply.strip())
    if payment.strip():
        query = query.filter(Dispensing.payment_type == payment.strip())
    if rated == "any":
        query = query.filter(Dispensing.rating > 0)
    elif rated == "unhappy":
        # Three or fewer out of five. The ones worth a telephone call.
        query = query.filter(Dispensing.rating > 0, Dispensing.rating <= 3)
    return query


def _paper_on_file(db: Session):
    """The claim ids whose paper is on file, as a scalar subquery.

    A subquery rather than a join: a claim with two documents would
    otherwise return its dispensing twice, and a history that shows the same
    row twice is a history nobody trusts.
    """
    return (db.query(ClaimDocumentLink.claim_id)
              .filter(ClaimDocumentLink.claim_id.isnot(None)))


def view_condition(view: str, paper: str = "", db: Session | None = None):
    """What a named view MEANS, as one boolean expression.

    AN EXPRESSION AND NOT A FILTER, so the same definition can be applied to
    the list with `.filter()` and counted in a `CASE WHEN` alongside the
    other seven in a single query. Written twice, the counts would be the
    copy that quietly stops agreeing with the rows - a tab reading
    "Rejected 14" over a list of eleven is exactly the hand-checking this
    screen exists to end.

    Returns None for "everything", which means no condition at all.
    """
    where = None
    if view == "rejected":
        where = Claim.status == "rejected"
    elif view == "shortfall":
        # What the patient is left with, not what the funder called it: a
        # claim "approved" with a levy on it is a shortfall to the person at
        # the counter, and `partial` with nothing left on the patient is not.
        where = and_(Claim.id.isnot(None), Claim.patient_liable > 0.005,
                     Claim.status != "rejected")
    elif view == "claimed":
        where = and_(Claim.status.in_(("approved", "settled")),
                     Claim.patient_liable <= 0.005)
    elif view == "reversed":
        # TWO DIFFERENT REVERSALS, AND A DISPENSER MEANS EITHER.
        #
        # Measured on the real data: 0 dispensings carry `reversed_at` and 20
        # claims do. Written as the dispensing's own reversal alone - which
        # is how it read first - this tab was permanently empty while twenty
        # reversals sat in the system with nowhere to be seen.
        where = or_(Dispensing.reversed_at.isnot(None),
                    Claim.reversed_at.isnot(None),
                    Claim.status == "reversed")
    elif view == "rx_claim":
        where = Claim.id.isnot(None)
    elif view == "rx_cash":
        where = Claim.id.is_(None)

    if paper and view in PAPER_APPLIES_TO and db is not None:
        on_file = _paper_on_file(db)
        if paper == "linked":
            where = and_(where, Claim.id.in_(on_file))
        elif paper == "missing":
            where = and_(where, Claim.id.notin_(on_file))
    return where


def _with_claim(query):
    """Join the sale and its claim, OUTER.

    Outer because "dispensed against a script and paid in cash" is a row with
    NO claim, and an inner join cannot express the absence of a thing.
    """
    return (query.outerjoin(Sale, Dispensing.sale_id == Sale.id)
                 .outerjoin(Claim, Claim.sale_id == Sale.id))


def narrow_to_view(query, view: str, paper: str = "", db: Session | None = None):
    """Narrow a dispensing query to one named view, and its sub-filter."""
    view = (view or "all").strip()
    if view not in {name for name, _, _ in VIEWS}:
        view = "all"
    if view == "all" and not paper:
        return query
    query = _with_claim(query)
    where = view_condition(view, paper, db or query.session)
    return query.filter(where) if where is not None else query


@router.get("/history/views")
def history_views(
    q: str = "",
    patient_id: int = 0,
    product_id: int = 0,
    schedule: int = -1,
    dispensed_by: int = 0,
    days: int = 0,
    uncollected_only: bool = False,
    supply: str = "",
    payment: str = "",
    rated: str = "",
    paper: str = "",
    db: Session = Depends(get_db),
):
    """How many rows each named view holds, under the filters now set.

    WHY THE SCREEN ASKS THIS SEPARATELY

    Because the answer is what makes the tabs worth having. A dispenser
    opening this screen wants to know there are four rejected claims waiting
    without opening the tab to find out, and a tab that says nothing has to
    be clicked to be ruled out. It is its own request so the list of rows -
    the thing somebody is waiting to read - is never held up behind seven
    counts.

    Counted through `_history_base` and `narrow_to_view`, the same two
    functions the list goes through, so a tab cannot say fourteen over a list
    of eleven.
    """
    # ONE QUERY FOR SEVEN TABS, not seven queries.
    #
    # Measured against the real data on the hosted database: seven separate
    # counts took 7.2 seconds, almost all of it round trips and four table
    # joins no count ever needed. Counted this way it is one trip, and the
    # joins are added only when something is actually filtering on them.
    base = _with_claim(_history_base(
        db, q=q, patient_id=patient_id, product_id=product_id,
        schedule=schedule, dispensed_by=dispensed_by, days=days,
        uncollected_only=uncollected_only, supply=supply, payment=payment,
        rated=rated, eager=False))
    asked = []
    for name, _, _ in VIEWS:
        where = view_condition(name, paper, db)
        asked.append(
            func.count(func.distinct(Dispensing.id)).label(name) if where is None
            else func.count(func.distinct(
                case((where, Dispensing.id)))).label(name))
    row = base.with_entities(*asked).one()
    counts = {name: int(getattr(row, name) or 0) for name, _, _ in VIEWS}
    # The one view that is not a dispensing at all. Counted here so the
    # screen can draw every tab from one answer.
    counts["not_dispensed"] = int(
        _not_dispensed_query(db, q=q, patient_id=patient_id, days=days)
        .with_entities(func.count(func.distinct(PrescriptionItem.id)))
        .scalar() or 0)
    return {
        "views": [{"name": name, "label": label, "about": about,
                   "count": counts.get(name, 0),
                   "has_paper_filter": name in PAPER_APPLIES_TO}
                  for name, label, about in VIEWS]
        + [{"name": "not_dispensed", "label": "Not dispensed",
            "about": "On the script, and it never left the shelf.",
            "count": counts["not_dispensed"], "has_paper_filter": False}],
    }


def _not_dispensed_query(db: Session, *, q: str = "", patient_id: int = 0,
                         days: int = 0):
    """Script lines that were never dispensed.

    A different table on purpose: there is no dispensing row to filter,
    which is the whole point of the view. It is shown beside the others
    because a dispenser asking "what happened to that script" does not care
    which table the answer is in.
    """
    query = (db.query(PrescriptionItem)
               .join(Prescription,
                     PrescriptionItem.prescription_id == Prescription.id)
               .join(Product, PrescriptionItem.product_id == Product.id)
               .filter(PrescriptionItem.not_dispensed.is_(True)))
    if q.strip():
        query = query.join(Patient, Prescription.patient_id == Patient.id)
        for word in q.strip().split()[:5]:
            like = f"%{word}%"
            query = query.filter(or_(
                Prescription.rx_number.ilike(like),
                Product.name.ilike(like),
                Patient.first_name.ilike(like),
                Patient.last_name.ilike(like),
            ))
    if patient_id:
        query = query.filter(Prescription.patient_id == patient_id)
    if days > 0:
        query = query.filter(
            Prescription.date_prescribed
            >= (datetime.utcnow() - timedelta(days=days)).date())
    return query


@router.get("/history/not-dispensed")
def history_not_dispensed(
    q: str = "",
    patient_id: int = 0,
    days: int = 0,
    page: int = 1,
    per_page: int = paging.DEFAULT_PER_PAGE,
    db: Session = Depends(get_db),
):
    """The script lines that never left the shelf, paged like the rest."""
    query = _not_dispensed_query(db, q=q, patient_id=patient_id, days=days)
    result = paging.page(
        query.order_by(PrescriptionItem.id.desc()), page=page,
        per_page=per_page)
    out = []
    for item in result.items:
        rx = item.prescription
        patient = rx.patient if rx else None
        out.append({
            "id": item.id,
            "prescription_id": item.prescription_id,
            "rx_number": rx.rx_number if rx else "",
            "date_prescribed": rx.date_prescribed if rx else None,
            "patient_id": rx.patient_id if rx else None,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else "Walk-in"),
            "product_id": item.product_id,
            "product": item.product.name if item.product else "",
            "quantity": item.quantity,
            # WHY IT WAS NOT SUPPLIED, as far as anything here knows.
            # Nothing records a reason against the line itself, so this says
            # that rather than drawing an empty cell somebody has to go and
            # ask about.
            "reason": "No reason is recorded against a line that was not "
                      "supplied; the script itself may say why",
        })
    return {"items": out, "total": result.total, "page": result.page,
            "pages": result.pages, "per_page": result.per_page}


# ---------------------------------------------------------- the will-call shelf

@router.get("/history")
def dispensing_history(
    q: str = "",
    patient_id: int = 0,
    product_id: int = 0,
    schedule: int = -1,
    dispensed_by: int = 0,
    days: int = 0,
    unpaid_only: bool = False,
    uncollected_only: bool = False,
    #: counter | will_call | delivery — how it reached the patient.
    supply: str = "",
    #: cash | card | mobile_money | medical_aid | account | split | unpaid.
    payment: str = "",
    #: Only what the patient has rated, or only what they rated badly.
    rated: str = "",
    #: One of `VIEWS`. The named question this screen is being asked, in
    #: place of the half dozen independent switches that used to be the only
    #: way to ask it - see `narrow_to_view`.
    view: str = "",
    #: Under a claim view: `linked` or `missing`, meaning whether the paper
    #: behind the claim is on file against it.
    paper: str = "",
    page: int = 1,
    per_page: int = paging.DEFAULT_PER_PAGE,
    db: Session = Depends(get_db),
):
    """What has been dispensed, and what happened to it afterwards.

    There was no such screen. The controlled register covers S5 and S6, the
    counter log covers over-the-counter sales, and everything in between — the
    ordinary prescription dispensed an hour ago — could only be found by
    knowing the patient and opening their record.

    That is the question a pharmacy actually asks: "what went out this
    morning", "did that one get paid for", "has she collected it". So the row
    carries the money and the collection alongside the medicine, because those
    are the three reasons anybody looks.
    """
    query = _history_base(
        db, q=q, patient_id=patient_id, product_id=product_id,
        schedule=schedule, dispensed_by=dispensed_by, days=days,
        uncollected_only=uncollected_only, supply=supply,
        payment=payment, rated=rated, eager=True)

    query = narrow_to_view(query, view, paper, db)

    result = paging.page(query.order_by(Dispensing.dispensed_at.desc()),
                         page=page, per_page=per_page)

    # The sale and the claim for these rows, in two queries rather than two per
    # row. Every row shows whether it was paid for, and that is a different
    # table from the dispensing.
    sale_ids = {d.sale_id for d in result.items if d.sale_id}
    sales = {s.id: s for s in db.query(Sale).filter(Sale.id.in_(sale_ids or [0])).all()}
    claims = {c.sale_id: c for c in
              db.query(Claim).filter(Claim.sale_id.in_(sale_ids or [0])).all()}

    # WAS ANYTHING ABOUT THIS ONE CHANGED BY HAND.
    #
    # A price set at the counter, or a shelf corrected with this script on
    # screen. Both are recorded already; what was missing was any way to see it
    # from the row. Two queries for the whole page rather than two per row.
    rx_ids = {d.prescription_item.prescription_id for d in result.items
              if d.prescription_item}
    touched = adjustments.summarise(db, rx_ids)

    # Which of these were signed for at the door. One query for the page, not
    # one per row: the signature itself is shown on the waybill's own screen,
    # and what a history row needs is only whether there is one.
    signed_sales = {
        sid for (sid,) in
        db.query(Waybill.sale_id)
        .filter(Waybill.sale_id.in_(sale_ids or [0]),
                Waybill.signature != "").all()}

    def row(d):
        item = d.prescription_item
        rx = item.prescription if item else None
        patient = rx.patient if rx else None
        product = item.product if item else None
        sale = sales.get(d.sale_id)
        claim = claims.get(d.sale_id)
        owed = 0.0
        if sale and sale.status != "paid":
            owed = round(claim.patient_liable if claim else (sale.total or 0.0), 2)
        return {
            "id": d.id,
            "dispensed_at": d.dispensed_at,
            "quantity": d.quantity,
            "schedule": d.schedule or 0,
            "is_repeat": bool(d.is_repeat),
            "prescription_id": rx.id if rx else None,
            "rx_number": rx.rx_number if rx else "",
            "patient_id": rx.patient_id if rx else None,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else "Walk-in"),
            "product_id": item.product_id if item else None,
            "product": (f"{product.name} {product.strength or ''}".strip()
                        if product else ""),
            "prescriber_id": rx.doctor_id if rx else None,
            "prescriber": rx.doctor.name if rx and rx.doctor else "",
            "dispensed_by_id": d.dispensed_by_id,
            "dispensed_by": d.dispensed_by.full_name if d.dispensed_by else "",
            "pharmacist_initial": d.pharmacist_initial or "",
            "collected_at": d.collected_at,
            "collected_name": d.collected_name or "",
            # HOW IT REACHED THEM, HOW IT WAS PAID, WHETHER IT WAS SIGNED
            # FOR, AND WHAT THEY THOUGHT.
            #
            # Four facts a dispensing record could not answer. The raw value
            # goes with the sentence, because the screen shows one and
            # filters on the other, and a screen that sends back the words it
            # printed is how a filter silently matches nothing.
            "supply_type": d.supply_type or "",
            "supply_said": supply_facts.SUPPLY_SAID.get(d.supply_type or "", ""),
            "payment_type": d.payment_type or "",
            "payment_said": supply_facts.PAYMENT_SAID.get(d.payment_type or "", ""),
            "signed": d.sale_id in signed_sales,
            "rating": int(d.rating or 0),
            "review_note": d.review_note or "",
            "sale_id": d.sale_id,
            "sale_number": sale.sale_number if sale else "",
            "sale_status": sale.status if sale else "",
            "sale_total": round(sale.total, 2) if sale else 0.0,
            "claim_id": claim.id if claim else None,
            "claim_status": claim.status if claim else "",
            "scheme_pays": round(claim.amount_approved, 2) if claim else 0.0,
            # What the patient still has to hand over. The reason a dispensing
            # is looked up at all, as often as not.
            "outstanding": owed,
            # Who changed what by hand on this script, and why. Flags for the
            # row, detail for whoever opens it. Empty where nothing was
            # touched, which is almost every row and is the point: the ones
            # that were touched should stand out.
            **(touched.get(rx.id, {}) if rx else {}),
        }

    rows = [row(d) for d in result.items]
    if unpaid_only:
        rows = [r for r in rows if r["outstanding"] > 0.005]
    return {**result.envelope(), "items": rows}


@router.get("/for-sale/{sale_id}")
def dispensings_for_sale(sale_id: int, db: Session = Depends(get_db),
                         _: User = Depends(get_current_user)):
    """The lines this sale put in a bag, each one addressable.

    FOR THE RESULT SCREEN AND NOTHING ELSE.

    A dispensing that has just happened is shown as a result, and every
    offer on that result needs the dispensing's own id: "the patient did not
    take this one" is `non_dispense`, which works on one dispensing at a
    time. Without this the screen holds a sale number and a list of invoice
    lines, which are not the same objects and cannot be acted on.

    `non_dispense.dispensings_on` is reused rather than queried again here,
    so what the screen offers to cancel and what the cancel route will find
    are the same set by construction.

    `may_cancel` is the service's own answer, not this route's opinion -
    money taken, or a bag already collected, and it says which in words. The
    screen draws the offer from it rather than guessing and being refused
    after the dispenser has pressed it.
    """
    sale = db.get(Sale, sale_id)
    if sale is None:
        raise HTTPException(status_code=404, detail="That sale no longer exists.")

    out = []
    for d in non_dispense.dispensings_on(db, sale):
        item = getattr(d, "prescription_item", None)
        product = getattr(item, "product", None)
        try:
            non_dispense.plan(db, d)
            may, why = True, ""
        except non_dispense.CannotCancel as exc:
            may, why = False, exc.said
        out.append({
            "dispensing_id": d.id,
            "prescription_item_id": d.prescription_item_id,
            "medicine": getattr(product, "name", "") or "this medicine",
            "strength": getattr(product, "strength", "") or "",
            "quantity": int(d.quantity or 0),
            "collected_at": d.collected_at,
            "may_cancel": may,
            "why_not": why,
        })
    return {"sale_id": sale.id, "sale_number": sale.sale_number,
            "status": sale.status, "lines": out}


@router.get("/will-call")
def will_call(limit: int = 200, band: str = "", db: Session = Depends(get_db)):
    """Everything dispensed and not yet collected, oldest first.

    `band` narrows the LIST to one ageing band. The counts and the total come
    back whole-shelf either way, because those are what the tiles report.
    """
    return willcall.waiting(db, limit=max(1, min(limit, 500)), band=band)


@router.get("/{dispensing_id}/reversal")
def plan_reversal(dispensing_id: int, quantity: int = 0,
                  db: Session = Depends(get_db),
                  _: User = Depends(get_current_user),
                  __=Depends(auth.requires("dispense.reverse"))):
    """What taking this supply back would do. Nothing is written.

    Read before it is done, because this moves stock and money at once and
    both are awkward to undo. The figures are the sale's own; nothing here
    chooses one.
    """
    d = db.get(Dispensing, dispensing_id)
    if not d:
        raise HTTPException(status_code=404,
                            detail="That dispensing no longer exists.")
    try:
        return dispensing_reversal.plan(db, d, quantity)
    except dispensing_reversal.ReversalError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.said) from exc


@router.post("/{dispensing_id}/reversal")
def reverse_dispensing(dispensing_id: int, request: Request,
                       quantity: int = Body(default=0),
                       reason: str = Body(default=""),
                       restock: bool = Body(default=True),
                       db: Session = Depends(get_db),
                       user: User = Depends(get_current_user),
                       acting: User = Depends(auth.acting_user),
                       _may=Depends(auth.requires("dispense.reverse"))):
    """Medicine that was supplied and has come back.

    THE WARD THAT OVER-ORDERED.

    A pharmacy near a hospital sends supplies on a phone call, and some of it
    comes back the same afternoon. Until now there was no way to say so: the
    only reversal in the product deletes the dispensing and re-opens the
    script, and it refuses outright once anybody has collected the bag — which
    is exactly the case here, because the bag went to the ward.

    So this one keeps the dispensing and records a return against it. The
    medicine did leave, a named person dispensed it, and on a controlled item
    the register has already said so; the honest record is "supplied, then
    returned", not "never supplied".

    The script line stays closed for the same reason. It was filled. What
    happened afterwards is a second event, and it is kept as one.
    """
    d = db.get(Dispensing, dispensing_id)
    if not d:
        raise HTTPException(status_code=404,
                            detail="That dispensing no longer exists.")
    try:
        # WEIGHED BEFORE IT IS DONE, and only on the real thing: the preview
        # above is the same figures read, and charging a person's daily
        # allowance for looking would mean somebody who checked twice could no
        # longer act.
        preview = dispensing_reversal.plan(db, d, quantity)
        permissions.spend(db, request, acting, "dispense.reverse",
                          amount=float(preview.get("refund") or 0.0),
                          branch_id=getattr(d, "branch_id", None))
        result = dispensing_reversal.apply(
            db, d, quantity=quantity, reason=reason, restock=restock,
            user_id=acting.id)
    except dispensing_reversal.ReversalError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.said) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # The middleware records the route and the status; it cannot see which
    # dispensing, how many units or why, and that is the whole of what
    # somebody asks this trail later.
    audit.note(db, user,
               f"Reversed dispensing {d.id}: {result.get('said', '')} "
               f"{(reason or '').strip()[:80]}",
               path=f"/api/dispensing/{d.id}/reversal", acting=acting)
    db.commit()
    return result


@router.get("/{dispensing_id}/not-dispensed")
def plan_non_dispense(dispensing_id: int, db: Session = Depends(get_db),
                      _: User = Depends(get_current_user),
                      __=Depends(auth.requires("dispense.cancel"))):
    """What withdrawing this bag would do. Nothing is written.

    Read before it is done, because it removes rows rather than flagging
    them. See `services/non_dispense` for why that is the honest record of
    medicine that never left the counter.
    """
    d = db.get(Dispensing, dispensing_id)
    if not d:
        raise HTTPException(status_code=404,
                            detail="That dispensing no longer exists.")
    try:
        return non_dispense.plan(db, d)
    except non_dispense.CannotCancel as exc:
        raise HTTPException(status_code=exc.status, detail=exc.said) from exc


@router.post("/{dispensing_id}/not-dispensed")
def cancel_dispensing(dispensing_id: int, request: Request,
                      reason: str = Body(default=""),
                      cancel_script: bool = Body(default=True),
                      db: Session = Depends(get_db),
                      user: User = Depends(get_current_user),
                      acting: User = Depends(auth.acting_user),
                      _may=Depends(auth.requires("dispense.cancel"))):
    """The patient did not go through with it.

    THE COMMONEST REASON IS THE SHORTFALL. The scheme pays what the scheme
    pays, the figure comes back larger than the patient expected, and they
    say no at the counter. It happens on cash scripts too, and on patients
    with no cover at all who came in to find out what it would cost.

    Until now there was no way to say so. The sale stayed in Awaiting
    payment, the stock stayed off the shelf and the claim stayed raised
    against a patient who took nothing - and the only way out was a void at
    a till the dispensary cannot reach.

    The whole bag goes, not one line of it: a patient refusing a shortfall is
    refusing the bill, and the bill is the sale.
    """
    d = db.get(Dispensing, dispensing_id)
    if not d:
        raise HTTPException(status_code=404,
                            detail="That dispensing no longer exists.")
    try:
        # Weighed before it is done, and only on the real thing - reading the
        # preview above must not cost somebody their daily allowance, or a
        # person who checked twice could no longer act.
        preview = non_dispense.plan(db, d)
        permissions.spend(db, request, acting, "dispense.cancel",
                          amount=float(preview.get("sale_total") or 0.0),
                          branch_id=getattr(d, "branch_id", None))
        result = non_dispense.apply(db, d, reason=reason,
                                    cancel_script=cancel_script,
                                    user_id=acting.id)
    except non_dispense.CannotCancel as exc:
        raise HTTPException(status_code=exc.status, detail=exc.said) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # The middleware records the route and the status; it cannot see which
    # bag, which scripts or why, and that is the whole of what somebody asks
    # this trail later. The `ScriptChange` rows the service writes are the
    # clinical half; this is the operational one.
    audit.note(db, user,
               f"Not dispensed: {result.get('said', '')} "
               f"{(reason or '').strip()[:80]}",
               path=f"/api/dispensing/{d.id}/not-dispensed", acting=acting)
    db.commit()
    return result


@router.post("/will-call/{dispensing_id}/collect")
def will_call_collect(dispensing_id: int,
                      taken_by: str = Body(default="", embed=False),
                      id_seen: str = Body(default=""),
                      db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """Hand a bag over, and record who took it.

    Often not the patient: a relative, a driver, a neighbour going that way. On a
    Schedule 5 or 6 item the name is required, because the register has to answer
    "who had it and when" and a blank is not an answer.
    """
    try:
        d = willcall.collect(db, dispensing_id, user_id=user.id,
                             taken_by=taken_by, id_seen=id_seen)
    except willcall.CollectionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "collected_at": d.collected_at, "collected_name": d.collected_name}


@router.post("/will-call/{dispensing_id}/uncollect")
def will_call_uncollect(dispensing_id: int, db: Session = Depends(get_db),
                        _: User = Depends(get_current_user)):
    """Put a bag back on the shelf, for a collection marked in error."""
    try:
        willcall.uncollect(db, dispensing_id)
    except willcall.CollectionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


@router.get("/directions/suggest")
def suggest_directions(product_id: int, prescribed: str = "",
                       db: Session = Depends(get_db)):
    """What to put in the directions box for this product, and why.

    Asked as a product is chosen, so the box is filled before the dispenser
    reaches it. Everything it returns is a suggestion in an ordinary editable
    box: nothing is committed by offering it.
    """
    return directions.suggest(db, product_id,
                              prescribed=prescribed).as_dict()


@router.put("/directions/{product_id}")
def pin_directions(product_id: int,
                   directions_text: str = Body(..., embed=True),
                   caution: str = Body("", embed=True),
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Pin the wording this pharmacy uses for a product.

    What is pinned beats what is merely frequent, which is the difference
    between a system that learns and one that repeats. On this pharmacy's data
    two tablets have "inject as instructed" as their commonest direction; a
    pharmacist needs to be able to settle that in one place rather than
    correcting it on every script.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(404, "There is no product with that number.")
    said = (directions_text or "").strip()
    if not said:
        raise HTTPException(400, "Directions cannot be empty.")

    # CHECKED BEFORE IT IS PINNED. Pinning is how a wrong direction becomes the
    # pharmacy's own, which is worse than a wrong one that is merely frequent.
    wrong = directions._contradicts_form(said, product)
    if wrong:
        raise HTTPException(400, wrong)

    db.add(ProductDirection(
        product_id=product_id, directions=said[:1000], source="house",
        caution=(caution or "").strip()[:200],
        set_by=(user.username or "")[:50]))
    audit.note(db, user,
               f"Directions pinned for {product.name}: {said[:80]}",
               path=f"/api/dispensing/directions/{product_id}")
    db.commit()
    return {"message": f"{product.name} will offer those directions from now on."}
