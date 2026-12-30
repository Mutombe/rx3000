"""Dispensing routes split by medicine schedule.

Three distinct workflows:
  * OTC / pharmacy medicine (S0-S2) — counter sale, no script, counselling recorded
  * Prescription (S3-S4)            — ordinary script dispensing
  * Controlled / dangerous drugs    — S5/S6, with the full compliance record
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from sqlalchemy import and_, case, func, not_, or_, true
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import auth, helpers, schedule_policy, schemas
from ..auth import get_current_user
from .. import audit
from .. import branch_scope
from ..database import get_db
from ..services import (adjustments, directions, dispense_attempts, dispensing_reversal, doses, fefo, interactions, non_dispense, pack_dates, paging, permissions, searching, supply_facts, willcall)
from ..models import (
    Claim, ClaimDocumentLink, Dispensing, OTCSale, Patient, Prescription,
    PrescriptionItem,
    Product, ProductDirection, Sale,
    SaleItem, StockBatch, User, Waybill, ScriptDocument, Doctor,
    # MEDICALAID WAS IMPORTED INSIDE ONE FUNCTION AND USED IN ANOTHER.
    # `history_views` joins and filters on it around line 1390 with nothing
    # in scope, so every call raised NameError. 24 of them on production -
    # the most frequent fault on the system, and the Dispensing history
    # filter bar was simply dead for weeks.
    MedicalAid,
    # AT THE TOP, for the same reason MedicalAid is. The history row says
    # whether a script was corrected, which is a question about these rows.
    ScriptChange,)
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
    # AND WHERE IT IS INSTEAD, WHICH IS THE QUESTION THE DISPENSER ASKS NEXT.
    #
    #     "why do i keep seeing this error ... its happening even when the
    #      stock is there"
    #
    # It was there. At another shop. ELTROXIN 50MCG: 870 units across the
    # three CareXpress branches, 15 of them at Central Ave. The check is
    # branch-scoped and right to be - the patient is at THIS counter - but
    # "wants more than the shelf holds" reads as a miscount when the figure
    # beside it on screen is the group's 870. (That figure was the other half
    # of this: see `prescriptions_router.get_prescription`, which now sends
    # the branch's.)
    #
    # NOT undated stock, which was the first answer and was wrong:
    # `helpers.may_go_out` admits a null expiry, so the console's count and
    # this check already agree to the unit on every branch. Measured, not
    # reasoned about.
    #
    # One more query, and the sentence can name the shop to ring.
    elsewhere = _branches.where_else(db, ids, branch_id)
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
            #: Other branches that could supply it, biggest shelf first.
            #: Empty where nobody else holds any, so the screen can tell
            #: "somewhere else has it" from "the group is out".
            "elsewhere": (elsewhere or {}).get(pid, []),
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
    # BOTH HALVES OF THE NAME, because a dispenser types whichever one they
    # are holding. `name` is composed as "AMARIL (GLIMEPIRIDE)" so it does
    # happen to contain both - for a product created since these columns
    # existed. Everything older has only the one free-text name it was given,
    # and anything imported later may fill these and not rewrite `name`.
    # Searching the columns themselves is the only reading that does not
    # depend on how the name happened to be built.
    Product.generic_name,
    Product.brand_name,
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
                      near: bool = False, ingredients: bool = False,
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

    `ingredients` is the compounding bench asking, and it drops the department
    filter alone — see the comment on that filter below. A raw material is not
    a dispensable medicine and the shop has never filed it as one: aqueous
    cream, the commonest q.s. vehicle in the place, sits in MISC along with
    5,375 other lines, so the filter that keeps crisps off a prescription also
    keeps the base out of every cream the pharmacist mixes. Everything else
    still applies: inactive lines, lines this branch has hidden, schedules this
    person may not hand over, and airtime.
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
    # LINES THIS BRANCH HAS TAKEN OFF THE FLOOR.
    #
    # This is the search the request was about - "once they make it
    # invisible it should not be visible in the dispensary console". A
    # recalled batch that is still offered here is offered to the one person
    # who can put it in a bag, which is the whole point of hiding it.
    #
    # Searches only. A script line already written against a hidden product
    # still opens and still dispenses: see `product_visibility`. Hiding
    # stops a medicine being FOUND, it does not reach back into work
    # somebody is already responsible for.
    from ..services import product_visibility
    query = product_visibility.only_visible(query, db, _branch_of(db, user))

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
    #
    # NOT WHEN THE BENCH IS ASKING. The question a compounder asks is "what may
    # I weigh out", and the answer to that includes things this shop would
    # never dispense on their own: emulsifying wax, white soft paraffin,
    # glycerine, aqueous cream. The dialog that mixes them already requires a
    # pharmacist, and the preparation takes the schedule of its strongest
    # ingredient, so nothing here is standing between anybody and a refusal.
    # The filter was written to keep merchandise off a prescription, and a
    # prescription is not what this lane is writing.
    if not ingredients:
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
    # The same three lines stood in five files, and `default_branch` at the
    # end of them is Central Avenue. Asked once, in one place, now.
    return branch_svc.standing_at(db, user)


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
        n = int(units or 0)
        if expiry is None:
            # AVAILABLE, AND ALSO COUNTED IN THE NOTE. Both, deliberately.
            #
            # Undated stock used to go in the second bucket ONLY, so `here`
            # at Lobengula read 234 against 287,935 units on the shelf. The
            # console marks a line short when `quantity > here`, so every
            # line drew as out of stock and the dispenser was asked to
            # override the shelf to hand over medicine in front of them.
            # Reported three times.
            #
            # `on_hand_many(sellable_only=True)` has used `helpers.may_go_out`
            # - which admits a null expiry - for weeks, so the check at Finish
            # already counted these and the quantity column did not. Two
            # screens, one shelf, two answers.
            #
            # So the second figure is now a SUBSET of the first: how many of
            # the units already counted still need a date off the pack, not a
            # second pile beside them. The console says "(N undated)" rather
            # than "+N undated" for the same reason.
            counted[product_id][0] += n
            counted[product_id][1] += n
        elif expiry >= today:
            counted[product_id][0] += n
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
        if (policy.requires_pharmacist
                and user.role not in auth.REGISTERED_TO_DISPENSE):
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
        # The AHFoZ number first, for the reason the claim form gives at
        # length: it is the one a funder identifies a prescriber by, and this
        # record is what a query six months later is answered from.
        "prescriber_number": (((doctor.ahfoz_number or "").strip()
                               or (doctor.practice_number or "").strip())
                              if doctor else ""),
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
    # ITS OWN LIST, over the claims. Left as a dispensing view it read
    # nought for ever: 20 CareXpress claims are reversed and not one has a
    # dispensing behind it. See `_reversed_query`.
    ("reversed", "Reversed",
     "Taken back. The claim, what the funder had said, and when it went "
     "back."),
    # FOUR CHIPS THAT PARTITION, which the first cut of them did not.
    #
    # "Rx linked (claims)" meant "has a claim" and "Rx unlinked (claims)"
    # meant "has no paper on file" - two different senses of linked, in
    # adjacent chips. Measured on CareXpress it showed: "Rx linked (cash)"
    # read 131 and "Rx unlinked (cash)" read 131, the same 131 rows, and a
    # screen where two opposite-sounding chips return the same list is a
    # screen nobody can reason about.
    #
    # Linked now means ONE thing in all four: the prescription is on file.
    # 45 + 114 = 159 claims, 0 + 131 = 131 cash, 290 in all.
    ("rx_claim", "Rx linked (claims)",
     "Sent to a funder, with the prescription on file. If they ask for it, "
     "it can be sent."),
    ("rx_cash", "Rx linked (cash)",
     "Paid for by the patient, with the prescription on file."),
    # WHAT HAS NO PAPER BEHIND IT, ASKED AT THE TOP RATHER THAN UNDERNEATH.
    #
    # This was a sub-filter: pick a claim view, then pick "no paper on file"
    # beneath it. Which meant the question a pharmacy actually asks - "what
    # have we not filed yet" - took four visits and a pencil, once for
    # rejected, once for shortfalls, once for fully claimed, once for the
    # rest. A funder ringing up about a script does not care what status the
    # claim is in.
    #
    # Two of them, because the paper is filed in two different places and a
    # single chip would have to lie about one of them. A claim's pages hang
    # off the claim (`ClaimDocumentLink`, one photograph serving six claims
    # on a repeat); a cash sale has no claim to hang anything from, so its
    # page is filed against the script itself (`ScriptDocument`).
    ("rx_claim_unlinked", "Rx unlinked (claims)",
     "Sent to a funder with no prescription on file. If they ask, there is "
     "nothing to send. Refused claims are not here - nobody asks for the "
     "script behind one - and they keep their own chip."),
    ("rx_cash_unlinked", "Rx unlinked (cash)",
     "Paid for by the patient with no prescription on file."),
    # KEYED BY HAND, AND WHETHER THE PAPER IS BEHIND IT.
    #
    # A claim the switch answered and a claim somebody typed off a printed
    # advice read identically once they are both "approved" - and they are
    # not the same thing. One is the funder's word; the other is ours, and
    # ours is the one an auditor asks to see the advice for. 59 of
    # CareXpress's claims are hand-keyed.
    #
    # Partitioned the same way the four chips above are, and by the same
    # question: linked means THE PRESCRIPTION IS ON FILE, in all of them.
    # A third sense of "linked" on one screen is how the first cut of those
    # four came to have two.
    ("manual", "Manual claims",
     "Recorded by hand off a printed advice rather than answered by the "
     "switch. The figure is ours, not theirs."),
    ("manual_linked", "Manual (Rx linked)",
     "Keyed by hand, with the prescription on file. If the advice is "
     "queried, the script behind it can be produced."),
    ("manual_unlinked", "Manual (Rx unlinked)",
     "Keyed by hand with no prescription on file - the figure is ours and "
     "there is no page behind it. The pile to work down."),
]

#: What may sit UNDER a view rather than beside it. Only the claim views have
#: one, because "is the paper on file" is a question about a claim and
#: nonsense about a cash sale.
#: THE PAPER SUB-FILTER IS GONE.
#:
#: It was a second row of controls under the views - "paper, either way",
#: "paper on file", "no paper on file" - applying to four of the seven
#: chips and nothing else, which is a control that is live on some screens
#: and dead on others with no way to tell which from looking. The question
#: it answered is now two chips of its own in the row above, where it can
#: be asked across every claim at once.
PAPER_APPLIES_TO: set[str] = set()


def _only_these_branches(query, chosen: int = 0):
    """Narrow a dispensing query to the shops this person may read.

    THE ANSWER IS ALREADY COMPUTED, so this asks rather than works it out.
    `TenancyMiddleware` reads the branches off the token and intersects them
    with the `X-Branch` header the top-bar picker sends, which is why the
    filter the counter asked for needs no new control: the picker has been
    there all along and this list was the one that did not obey it. Reading
    the context variable also costs no query, where resolving the user's
    branches again would cost one on every page of history.

    WHY THIS IS A FILTER ON THESE QUERIES AND NOT ON THE MODEL.

    `Dispensing` belongs in `branch_scope.branch_scoped_models` and is
    commented out of it. Putting it there was correct and was ROLLED BACK:
    the API booted clean, served for about two minutes under ordinary
    counter traffic and died on 2GB, over and over. An index on
    `branch_id` took the measured query from 0.40s to 0.24s and came
    nowhere near explaining two gigabytes, so the cause was never
    established - and the note left behind says plainly that a pharmacy
    mid-trading is not where an unproven theory gets tested.

    That rollback left the reported fault in place: a dispenser at Central
    Avenue reads what Chinamano handed over. So the scoping is done HERE,
    on the three queries that actually serve the history, instead of on
    every query in the product that touches a dispensing - including every
    relationship load and every eager join, which is the population the
    global filter reached and the one nobody could account for.

    NULL IS KEPT, and that is load-bearing rather than tolerated: 332,273
    dispensings came out of the system this pharmacy used before and have
    no branch recoverable from anywhere. Hiding those would make every
    branch's history start on the day this shipped. It is the same rule
    `__branch_optional__` states on the model.
    """
    allowed = branch_scope.visible_branch_ids()
    if chosen:
        # ONE SHOP, ASKED FOR BY NAME, and checked against what this person
        # may read - or the picker becomes the way around the filter rather
        # than a way through it. Intersected rather than validated, for the
        # reason `TenancyMiddleware` gives about its own header: a check is
        # something a later edit can forget to keep.
        if allowed is not None and chosen not in allowed:
            raise HTTPException(
                status_code=403,
                detail="That is not a branch whose history you can read.")
        # A branch asked for BY NAME wants that branch's work, not the
        # group's unbranched history as well. The whole-group reading keeps
        # the NULLs; a named shop does not.
        return query.filter(Dispensing.branch_id == chosen)
    if allowed is None:
        return query
    return query.filter(or_(Dispensing.branch_id.in_(allowed),
                            Dispensing.branch_id.is_(None)))


def _history_base(db: Session, *, q: str = "", patient_id: int = 0,
                  product_id: int = 0, schedule: int = -1,
                  dispensed_by: int = 0, days: int = 0,
                  uncollected_only: bool = False, supply: str = "",
                  payment: str = "", rated: str = "",
                  branch_id: int = 0,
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
    # BEFORE ANYTHING ELSE NARROWS IT, so the tab counts and the list agree
    # and neither can be read past the person's own shops.
    query = _only_these_branches(query, branch_id)
    # THE SALE AND THE CLAIM, ALWAYS, AND IN ONE PLACE.
    #
    # Outer, because "dispensed against a script and paid in cash" is a row
    # with NO claim and an inner join cannot express the absence of a thing.
    #
    # Unconditional, because three callers need them - the search reads the
    # claim number and the sale number, every claim view filters on the
    # claim, and the counts count them - and each of them joining for itself
    # is how one query came to join Sale twice and raise.
    query = _with_claim(query)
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
        # WHAT SOMEBODY ACTUALLY HAS IN THEIR HAND WHEN THEY SEARCH HERE.
        #
        # It was the Rx number, the medicine and the patient. But a funder
        # rings up quoting a CLAIM number, a patient brings a till slip with
        # a SALE number on it, and a query about a doctor's scripts starts
        # with the doctor's name. All three returned "nothing matches that",
        # which on this screen reads as "it never happened" rather than as
        # "I do not search for that".
        #
        # The sale and the claim are joined here rather than left to
        # `_with_claim`, because the search has to see them and runs first.
        # `narrow_to_view` checks before joining them again.
        query = query.outerjoin(Doctor, Prescription.doctor_id == Doctor.id)
        for word in q.strip().split()[:5]:
            like = f"%{word}%"
            query = query.filter(or_(
                Prescription.rx_number.ilike(like),
                Product.name.ilike(like),
                Patient.first_name.ilike(like),
                Patient.last_name.ilike(like),
                Claim.claim_number.ilike(like),
                Sale.sale_number.ilike(like),
                Doctor.name.ilike(like),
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


def _taken_back():
    """A claim or a dispensing that was withdrawn, however it was withdrawn.

    TWO DIFFERENT REVERSALS, AND A DISPENSER MEANS EITHER.

    Measured on the real data: 0 dispensings carry `reversed_at` and 20
    claims do. Written as the dispensing's own reversal alone - which is how
    the Reversed chip read first - that tab was permanently empty while
    twenty reversals sat in the system with nowhere to be seen.

    WRITTEN ONCE because two chips now ask it. The Reversed chip shows these
    and "Rx unlinked (claims)" must not count them, and the file above
    already says what happens when one question is answered in three places:
    two chips end up disagreeing about the same row, which on a screen made
    of chips that are supposed to partition is the whole game.
    """
    return or_(Dispensing.reversed_at.isnot(None),
               Claim.reversed_at.isnot(None),
               Claim.status == "reversed")


def _paper_on_file(db: Session):
    """The claim ids whose paper is on file, as a scalar subquery.

    A subquery rather than a join: a claim with two documents would
    otherwise return its dispensing twice, and a history that shows the same
    row twice is a history nobody trusts.
    """
    return (db.query(ClaimDocumentLink.claim_id)
              .filter(ClaimDocumentLink.claim_id.isnot(None)))


def _script_on_file(db: Session):
    """The prescription ids that have a photograph against them.

    The cash-sale half of the same question `_paper_on_file` answers for
    claims, and a subquery for the same reason: a script photographed twice
    must not return its dispensing twice.
    """
    return (db.query(ScriptDocument.prescription_id)
              .filter(ScriptDocument.prescription_id.isnot(None)))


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
        where = _taken_back()
    elif view == "manual":
        where = Claim.recorded_by_hand.is_(True)
    elif view == "manual_linked" and db is not None:
        where = and_(Claim.recorded_by_hand.is_(True),
                     Claim.id.in_(_paper_on_file(db)))
    elif view == "manual_unlinked" and db is not None:
        # THE SAME TWO EXCLUSIONS THE OTHER UNLINKED CHIP CARRIES, and for
        # the same reason: this is a worklist, and a refused or withdrawn
        # claim is not work. Written as the same expressions rather than
        # re-stated, so three chips cannot come to disagree about what
        # "refused" means.
        where = and_(Claim.recorded_by_hand.is_(True),
                     Claim.status != "rejected",
                     not_(_taken_back()),
                     ~Claim.id.in_(_paper_on_file(db)))
    elif view == "rx_claim" and db is not None:
        where = and_(Claim.id.isnot(None), Claim.id.in_(_paper_on_file(db)))
    elif view == "rx_cash" and db is not None:
        where = and_(Claim.id.is_(None),
                     PrescriptionItem.prescription_id.in_(_script_on_file(db)))
    elif view == "rx_claim_unlinked" and db is not None:
        # A REJECTED CLAIM IS NOT WAITING FOR PAPER.
        #
        # This chip is a WORKLIST: the sentence under it is "if they ask,
        # there is nothing to send", and it is read as the pile to work
        # down. A rejected claim has been answered and refused. Nobody will
        # ever ring up asking for the prescription behind a claim they
        # declined, so filing one buys nothing and the row is only ever in
        # the way of the rows that do need doing.
        #
        # `Rejected` has its own chip, where a refused claim belongs and
        # where it still appears, so this removes nothing from the screen -
        # it stops one pile carrying another pile's rows. Same definition as
        # that chip and as `shortfall`'s exclusion, deliberately: three
        # places asking "is this refused" and answering it three ways is how
        # two chips end up disagreeing about the same row.
        #
        # NOT extended to the paid-for-in-cash chip beside it. A cash script
        # has no funder and so cannot be rejected by one, and the page it
        # wants filed is the pharmacy's own record - which is wanted whatever
        # anybody said about money.
        #: AND NOT ONE THAT WAS TAKEN BACK. 256 of the 397 claims in this
        #: pile at CareXpress are reversed - nearly two thirds of a worklist
        #: made of rows nobody will ever be asked about. A funder does not
        #: ring up for the prescription behind a claim that was withdrawn
        #: any more than for one they refused, and the Reversed chip beside
        #: this one is where they belong. Same expression as that chip, so
        #: the two cannot disagree about a row.
        where = and_(Claim.id.isnot(None),
                     Claim.status != "rejected",
                     not_(_taken_back()),
                     Claim.id.notin_(_paper_on_file(db)))
    elif view == "rx_cash_unlinked" and db is not None:
        # NOT "no ClaimDocumentLink": a cash sale has no claim, so it could
        # never have one, and written that way this chip would have matched
        # every cash sale in the pharmacy. The paper for a cash script is
        # filed against the script.
        where = and_(Claim.id.is_(None),
                     PrescriptionItem.prescription_id.notin_(_script_on_file(db)))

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
    # THE SALE AND THE CLAIM ARE ALREADY ON THE QUERY. `_history_base` joins
    # them for every query it builds, because the search reads the claim
    # number and the sale number and runs before this does. Joining them a
    # second time here raised; doing it in one place is what stops that
    # being a question.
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
    #: One shop. Nought means every shop this person may read.
    branch_id: int = 0,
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
    # NOT `_with_claim(...)` ROUND THIS. `_history_base` joins the sale and
    # the claim itself now, and wrapping it again raised
    # "table name sales specified more than once" - a 500 on the counts, on
    # every load of the screen.
    base = (_history_base(
        db, q=q, patient_id=patient_id, product_id=product_id,
        schedule=schedule, dispensed_by=dispensed_by, days=days,
        uncollected_only=uncollected_only, supply=supply, payment=payment,
        # The counts come through the same base, so a chip cannot promise
        # twenty where the tab under it holds four.
        rated=rated, branch_id=branch_id, eager=False))
    asked = []
    for name, _, _ in VIEWS:
        # `reversed` is answered off the claims, not the dispensings, so it
        # is not one of the CASE columns. Counting it here would put a nought
        # on the chip while its own list held twenty rows.
        if name == "reversed":
            continue
        where = view_condition(name, paper, db)
        asked.append(
            func.count(func.distinct(Dispensing.id)).label(name) if where is None
            else func.count(func.distinct(
                case((where, Dispensing.id)))).label(name))
    row = base.with_entities(*asked).one()
    counts = {name: int(getattr(row, name) or 0)
              for name, _, _ in VIEWS if name != "reversed"}
    # THE TWO THAT ARE NOT DISPENSINGS AT ALL, counted from their own
    # tables so the screen can draw every chip from one answer.
    counts["reversed"] = int(
        _reversed_query(db, q=q, days=days)
        .with_entities(func.count(func.distinct(Claim.id))).scalar() or 0)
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


def _reversed_query(db: Session, *, q: str = "", days: int = 0):
    """Reversed claims, over the CLAIM table rather than the dispensings.

    WHY THIS IS NOT A VIEW LIKE THE OTHERS

    It was one, and it read nought for ever. Measured on CareXpress: 20
    claims are reversed and NOT ONE of them has a dispensing behind it, so a
    chip filtering the dispensing list could never show a single one. The
    screen was not wrong about the rows it had; it was asking the wrong
    table, and a tab that is permanently empty on a pharmacy with twenty
    reversals in it is worse than no tab - it says "this never happens here".

    Same shape as `_not_dispensed_query`: its own list over its own table,
    sitting beside the others on screen, because somebody asking "what was
    taken back" does not care which table the answer is in.
    """
    query = db.query(Claim).filter(
        or_(Claim.reversed_at.isnot(None), Claim.status == "reversed"))

    # THIS SHOP'S REVERSALS, AND THE GROUP'S.
    #
    # The other three tabs on this screen are `Dispensing` queries and the
    # session filters those by branch on its own. This one is not, and so it
    # was the last list on the dispensary history every branch still saw
    # whole: a pharmacist at a shop opened three days ago reading what
    # another town had taken back.
    #
    # It cannot be done the same way. `Claim` has no `branch_id` - not on the
    # model and not in the database - so there is nothing for
    # `branch_scoped_models` to filter on. What a claim does have is its
    # SALE, and a sale has been stamped with its shop all along, so the
    # branch is reached through that rather than invented on the claim.
    #
    # WRITTEN AS "NOT SOMEWHERE ELSE", AND OVER THE TABLE RATHER THAN THE
    # MAPPED CLASS. Both of those are the fix for a trap this walked into.
    #
    # The obvious version is an outer join to `Sale` and
    # `or_(Sale.branch_id.in_(seen), Sale.branch_id.is_(None))`, keeping a
    # claim whose sale has no branch. It does not work, and it does not fail
    # loudly either - it quietly keeps EVERYTHING, which is the bug it was
    # written to fix.
    #
    # `Sale` is in `branch_scoped_models`, so the session has already hung
    # `with_loader_criteria` on it, and on an OUTER join that criteria lands
    # in the ON clause. A sale at another shop therefore does not fail the
    # filter - it drops out of the join and arrives as a row of NULLs, where
    # `branch_id IS NULL` is perfectly true. "Its sale is at a shop I cannot
    # see" and "its sale has no shop" become the same sentence.
    #
    # So the question is asked of the sales TABLE, which carries no loader
    # criteria, and asked the other way round: drop a claim whose sale is
    # definitely somewhere I cannot see. A claim with no sale, and a claim
    # whose sale has no branch, are both kept - the same rule the session
    # keeps for a NULL branch, and for the same reason: history from before
    # branches belongs to the pharmacy, not to whichever shop is reading.
    from sqlalchemy import exists as _exists

    from ..branch_scope import visible_branch_ids

    seen = visible_branch_ids()
    if seen is not None:
        sales = Sale.__table__
        elsewhere = (_exists().where(sales.c.id == Claim.sale_id)
                     .where(sales.c.branch_id.isnot(None))
                     .where(sales.c.branch_id.notin_(list(seen) or [-1])))
        query = query.filter(~elsewhere)

    if days:
        since = datetime.utcnow() - timedelta(days=days)
        query = query.filter(
            func.coalesce(Claim.reversed_at, Claim.submitted_at,
                          Claim.created_at) >= since)
    if q.strip():
        # NOT `Claim.scheme_name`: that is a derived property reading
        # `medical_aid.name`, so in a filter it raises rather than compares.
        # The funder's own column is what it returns.
        query = (query.outerjoin(Patient, Claim.patient_id == Patient.id)
                      .outerjoin(MedicalAid,
                                 Claim.medical_aid_id == MedicalAid.id))
        for word in q.strip().split()[:5]:
            like = f"%{word}%"
            query = query.filter(or_(
                Claim.claim_number.ilike(like),
                MedicalAid.name.ilike(like),
                Patient.first_name.ilike(like),
                Patient.last_name.ilike(like),
            ))
    return query


@router.get("/history/reversed")
def history_reversed(
    q: str = "",
    days: int = 0,
    page: int = 1,
    per_page: int = paging.DEFAULT_PER_PAGE,
    db: Session = Depends(get_db),
):
    """What was taken back, with the claim metadata that explains it."""
    query = _reversed_query(db, q=q, days=days)
    result = paging.page(
        query.order_by(func.coalesce(Claim.reversed_at,
                                     Claim.created_at).desc()),
        page=page, per_page=per_page)

    ids = [c.id for c in result.items]
    papered: dict[int, int] = {}
    if ids:
        for cid, n in (db.query(ClaimDocumentLink.claim_id,
                                func.count(ClaimDocumentLink.id))
                         .filter(ClaimDocumentLink.claim_id.in_(ids))
                         .group_by(ClaimDocumentLink.claim_id).all()):
            papered[cid] = n

    out = []
    for c in result.items:
        patient = c.patient
        out.append({
            "id": c.id,
            "claim_id": c.id,
            "claim_number": c.claim_number or "",
            "scheme_name": c.scheme_name or "",
            "status": c.status or "",
            "patient_id": c.patient_id,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else ""),
            "membership_no": getattr(c, "membership_no", "") or "",
            "sent_at": c.submitted_at or c.created_at,
            "reversed_at": c.reversed_at,
            # WHY IT WENT BACK. Their words where there are any; a claim
            # reversed with nothing recorded says so rather than showing an
            # empty cell somebody has to go and ask about.
            "reason": (getattr(c, "reversal_reason", "") or "").strip()
                      or "No reason was recorded against the reversal",
            "amount_claimed": round(c.amount_claimed or 0.0, 2),
            "amount_approved": round(c.amount_approved or 0.0, 2),
            "patient_liable": round(c.patient_liable or 0.0, 2),
            "currency_code": getattr(c, "currency_code", "") or "",
            "documents": papered.get(c.id, 0),
        })
    # `items`, matching every other paged list on this screen. Called `rows`
    # it would have been one more shape for the same idea.
    return {"items": out, "total": result.total, "page": result.page,
            "pages": result.pages, "per_page": result.per_page}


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
    #: One shop. Nought means every shop this person may read.
    branch_id: int = 0,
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
        payment=payment, rated=rated, branch_id=branch_id, eager=True)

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

    # WHETHER THE SCRIPT IS ON FILE AGAINST THE CLAIM.
    #
    # One query for the page. A row's own button has to say LINK or VIEW
    # before anybody presses it - "attach the script" and "look at the
    # script" are different intentions, and a button that only finds out
    # which after it opens is a button people stop trusting. Counted rather
    # than flagged, because a claim can carry several pages and "3 on file"
    # is worth seeing on the row.
    papered: dict[int, int] = {}
    claim_ids = [c.id for c in claims.values()]
    if claim_ids:
        for cid, n in (db.query(ClaimDocumentLink.claim_id,
                                func.count(ClaimDocumentLink.id))
                         .filter(ClaimDocumentLink.claim_id.in_(claim_ids))
                         .group_by(ClaimDocumentLink.claim_id).all()):
            papered[cid] = n

    # AND THE SAME QUESTION FOR A SCRIPT PAID FOR IN CASH.
    #
    # `papered` counts paper hanging off a CLAIM. A cash sale has no claim to
    # hang anything from, so that count is nought on every cash row and says
    # nothing about whether the pharmacy has the page - it has only ever meant
    # "this claim has nothing to send". The script's own paper is the other
    # half of the question and the chips above this table have read it since
    # they were written (`_script_on_file`); the ROW never carried it, so the
    # screen could not draw a button that knew.
    #
    # `rx_ids` is already gathered for the page above, so this is one more
    # query for the whole page and none per row.
    from ..services import script_documents as _script_docs
    script_paper = _script_docs.counts_for_scripts(db, list(rx_ids))

    # HOW MANY TIMES EACH SCRIPT WAS CORRECTED AFTER CAPTURE.
    #
    # The scripts list has carried this for a long time and the dispensary's
    # own screens never did, so the one place a dispenser looks after handing
    # medicine over could not say that the script had been changed. A
    # correction is now a first-class thing that happens at the counter - the
    # medicine, the shelf and the funder's record all move with it - and a
    # history that does not show it is a history of something else.
    #
    # One query for the page, like the paper counts above it, never one a row.
    altered_count = dict(
        db.query(ScriptChange.prescription_id, func.count(ScriptChange.id))
          .filter(ScriptChange.prescription_id.in_(list(rx_ids) or [0]))
          .group_by(ScriptChange.prescription_id).all()) if rx_ids else {}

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
            "claim_number": claim.claim_number if claim else "",
            # Named on the row because the link-the-script dialog opens with
            # these facts in its header, and the row already holds them.
            "scheme_name": claim.scheme_name if claim else "",
            # How many pages are filed against this claim. Nought on a claim
            # is a row somebody has to act on; nought on a CASH sale is
            # nothing at all, which is why the screen reads this beside
            # `claim_id` and never alone.
            "documents": papered.get(claim.id, 0) if claim else 0,
            # AND THE SAME QUESTION FOR A CASH ROW, which `documents` cannot
            # answer: it counts paper on a CLAIM and a cash sale has none.
            # Sent on every row, not only the cash ones - a script that also
            # raised a claim has both, they are different numbers, and the
            # screen should never have to guess which it is looking at.
            "script_documents": script_paper.get(rx.id, 0) if rx else 0,
            # WHETHER THIS SCRIPT WAS CORRECTED, on a claim row and a cash
            # row alike. The counter asked for it on both: a correction is
            # the same event whoever is paying, and showing it only where
            # there is a funder would say it is a claims matter.
            "alterations": altered_count.get(rx.id, 0) if rx else 0,
            "claim_status": claim.status if claim else "",
            # KEYED BY HAND, OR ADJUDICATED BY THE SWITCH.
            #
            # Two claims with the same status got there by different routes:
            # one the funder answered, one somebody typed off a printed
            # advice. For a counter reading a list that is the difference
            # between "they said so" and "we said so", and it is the first
            # thing an auditor separates. 59 of CareXpress's claims are
            # keyed by hand.
            "recorded_by_hand": bool(
                getattr(claim, "recorded_by_hand", False)) if claim else False,
            "scheme_pays": round(claim.amount_approved, 2) if claim else 0.0,
            # WHAT THE FUNDER LEFT ON THE PATIENT, which is not the same
            # number as `outstanding` below: that one is what is still owed
            # on the till, and a shortfall that has been paid is nil there
            # while remaining a shortfall. The row needs this one to agree
            # with the "Shortfalls" tab above it, which counts on exactly
            # this column - see `view_condition`.
            "patient_liable": round(claim.patient_liable or 0.0, 2)
                              if claim else 0.0,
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

    # WHAT EACH LINE COST, FOR THE RESULT THAT HAS NO FUNDER IN IT.
    #
    # A cash dispensing ends on `components/HandedOver`, which listed the
    # medicine and the quantity and no money at all - so the one question a
    # patient actually asks at the counter, what each of these costs, was
    # answered by the receipt and nowhere on the screen. The figure is the
    # sale's own line total, read off the sale rather than re-priced, so it
    # cannot disagree with what the till is about to take.
    #
    # Keyed by script line, which is what a dispensing names. A line
    # dispensed in two parts shares one sale line and both rows show it;
    # that is the same limitation every per-line join on this sale has.
    money = {si.prescription_item_id: float(si.line_total or 0.0)
             for si in (sale.items or []) if si.prescription_item_id}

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
            # THE TILL'S OWN MONEY. There is no funder on this path and
            # nothing to convert: a cash dispensing is priced, billed and
            # paid in one currency.
            "gross": round(money.get(d.prescription_item_id, 0.0), 2),
        })
    return {"sale_id": sale.id, "sale_number": sale.sale_number,
            "status": sale.status,
            "currency": (sale.currency_code or "").strip().upper(),
            "lines": out}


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
