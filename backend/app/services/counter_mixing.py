"""Something made up at the counter, while the patient waits.

A dispenser mixes calamine with menthol, or halves a cream into an ointment
base, and hands it over on the same script. The incumbent called it a free-type
label: type a name, print a sticker, and nothing else in the system ever heard
of it. That is fast and it is untraceable — no stock came off the ingredients,
the preparation has no batch, and a recall on the menthol cannot reach the
patient who was given it.

So a preparation made here is a real thing from the moment it exists:

  its ingredients leave stock through the ordinary FEFO path, batch by batch,
    and a controlled ingredient writes its register entry like any other;
  it becomes a product of its own, with a batch number, an expiry taken from
    its shelf life, and the schedule of its strongest ingredient;
  it goes onto the script as a line like any other, so it is dispensed,
    labelled, priced, claimed and recalled by everything already built.

The schedule is the strongest ingredient's, never lower: a cream with tramadol
in it is a schedule 5 preparation, and the dispenser is told so before they
make it up rather than after they have handed it over.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from .. import helpers
from ..models import Mixture, MixtureIngredient, Product, StockCategory
from . import compounding
from .. import schedule_policy

#: Where preparations are filed, so the dispensary searches them and the shop
#: reports on them separately from bought-in stock.
DEPARTMENT = "COMPOUNDED PREPARATIONS"


class MixingError(Exception):
    """Something about the request makes the preparation impossible."""


def _department(db: Session, pharmacy_id: int | None) -> StockCategory:
    existing = (db.query(StockCategory)
                .filter(StockCategory.name == DEPARTMENT).first())
    if existing:
        return existing
    made = StockCategory(name=DEPARTMENT, code="MIX", dispensable=True, active=True,
                         pharmacy_id=pharmacy_id)
    db.add(made)
    db.flush()
    return made


def quote(db: Session, *, ingredients: list[dict], fee: float = 0.0,
          branch_id: int | None = None) -> dict:
    """What it would cost, what schedule it would be, and whether stock allows it.

    Asked while the dispenser is still typing, so nothing is written and the
    mixture it is costed against never reaches the database.

    `branch_id` IS THE BENCH THE DISPENSER IS STANDING AT, and leaving it out
    is not harmless. `compounding.cost` falls back to `quantity_on_hand`, the
    group total, which counts another shop's shelf and stock that is out of
    date. The note at the top of `compounding.cost` describes both halves of
    what that costs: a dispenser told every ingredient is in, who starts the
    preparation and is then refused halfway through by the FEFO walk with a
    patient waiting; and, in this database, the opposite — a product with
    nothing in the group column and three thousand in-date units on this
    branch's shelf, reported as short of stock that is in the room.
    """
    if not ingredients:
        raise MixingError("A preparation needs at least one ingredient.")
    draft = Mixture(code="DRAFT", name="draft", yield_quantity=1.0,
                    compounding_fee=fee, shelf_life_days=30)
    draft.ingredients = []
    for line in ingredients:
        product = db.get(Product, int(line.get("product_id") or 0))
        if product is None:
            raise MixingError("One of the ingredients is not a product this pharmacy has.")
        quantity = float(line.get("quantity") or 0)
        if quantity <= 0:
            raise MixingError(f"Say how much {product.name} goes into it.")
        draft.ingredients.append(
            MixtureIngredient(product_id=product.id, quantity=quantity))
    # The relationship is not loaded from the database here, so the products the
    # costing walks to are attached by hand.
    for ing, line in zip(draft.ingredients, ingredients):
        ing.product = db.get(Product, int(line["product_id"]))
    return compounding.cost(db, draft, 1.0, branch_id=branch_id)


def make(db: Session, *, name: str, ingredients: list[dict], user_id: int,
         makes: int = 1, unit: str = "", shelf_life_days: int = 30,
         directions: str = "", price: float = 0.0, fee: float = 0.0,
         keep_formula: bool = False, branch_id: int | None = None,
         pharmacy_id: int | None = None,
         # How much the formula makes and how its strengths are measured. Only
         # meaningful where somebody worked in percentages; a mix typed as
         # straight quantities leaves them empty and behaves exactly as before.
         target: float | None = None, target_unit: str = "",
         basis: str = "", form: str = "", route: str = "") -> dict:
    """Make it up: draw the ingredients, and give the result a batch of its own."""
    name = " ".join((name or "").split())
    if len(name) < 3:
        raise MixingError("Give the preparation a name the patient will read.")
    if makes < 1:
        raise MixingError("Say how many it makes.")
    summary = quote(db, ingredients=ingredients, fee=fee, branch_id=branch_id)
    if not summary["can_prepare"]:
        raise MixingError("Not enough stock to make it up: short of "
                          + ", ".join(summary["short_of"]))

    # NUMBERED FROM THE PRODUCT, WHICH IS ALWAYS WRITTEN.
    #
    # This read the highest MIX code on the Mixture table. A counter mix only
    # creates a Mixture when the pharmacist ticks "keep this formula", which is
    # off by default, so the counter never advanced: four different
    # preparations on this database all carry MIX260900001 as their stock code,
    # their batch number and the reference on every ingredient movement.
    #
    # That is worse than a failed insert. A recall on that batch returns four
    # preparations, and there is no way to tell which ingredients went into
    # which, which is exactly what the reference exists to answer. The
    # preparation itself is always created as a Product carrying the reference
    # as its stock code, so the numbering reads from there.
    reference = helpers.next_number(db, Product, "MIX", "stock_code")
    schedule = int(summary["effective_schedule"] or 0)
    unit_cost = round(float(summary["total_cost"]) / max(1, makes), 2)

    # The preparation as a product, so everything downstream — dispensing, the
    # label, the claim, a recall — works on it without knowing it was mixed here.
    preparation = Product(
        name=name[:200],
        stock_code=reference,
        category="medicine",
        category_id=_department(db, pharmacy_id).id,
        dosage_form=(unit or "preparation")[:40],
        schedule=schedule,
        units_per_pack=1,
        unit_price=round(float(price or 0) or unit_cost * 2, 2),
        cost_price=unit_cost,
        vat_rate=0.0,
        reorder_level=0,
        reorder_quantity=0,
        # Made for this patient, on this day. Not something to reorder, and not
        # something anybody should find on tomorrow's shelf report as a gap.
        active=True,
        pharmacy_id=pharmacy_id,
    )
    db.add(preparation)
    db.flush()

    # The ingredients leave stock, batch by batch, exactly as a dispensing does.
    for line in ingredients:
        product = db.get(Product, int(line["product_id"]))
        needed = float(line["quantity"])
        units = int(needed) if float(needed).is_integer() else int(needed) + 1
        helpers.consume_stock_fefo(db, product, units, "compound", user_id,
                                   reference=reference, branch_id=branch_id)
        helpers.record_register_entry(db, product, -units, "compound", user_id,
                                      reference=reference)

    expiry = date.today() + timedelta(days=max(1, shelf_life_days))
    helpers.receive_stock_batch(db, preparation, makes, user_id,
                                batch_number=reference, expiry_date=expiry,
                                unit_cost=unit_cost, reference=reference,
                                movement_type="compound", branch_id=branch_id)

    formula_id = None
    if keep_formula:
        # Worth keeping: a pharmacy that makes this up twice a week should not
        # rebuild it from memory each time.
        #
        # WHAT MAKES IT WORTH KEEPING IS THE STRENGTH, NOT THE WEIGHT. A formula
        # saved as "0.5g of this, 49.5g of that" can only ever be made up at
        # 50g; the next person who needs 200g has to work backwards to the
        # percentage before they can scale it. Saved as "1%, and base to make
        # up", it is a formula. So `percent`, `qs` and the preparation's basis
        # are carried through, and the quantity this batch happened to need is
        # kept beside them rather than instead of them.
        formula = Mixture(code=reference, name=name[:200],
                          # What it IS, where one was chosen. The old default
                          # was the packing unit, which answered a different
                          # question: "bottle" is not a dosage form.
                          form=(form or unit or "mixture")[:40],
                          yield_quantity=float(target or makes),
                          yield_unit=(target_unit or unit or "unit")[:20],
                          basis=(basis or None),
                          # Where it goes, which is what decides sterility.
                          route=(route or None),
                          compounding_fee=fee, shelf_life_days=shelf_life_days,
                          directions=directions, active=True, pharmacy_id=pharmacy_id)
        db.add(formula)
        db.flush()
        for line in ingredients:
            percent = line.get("percent")
            # THE UNIT IS WHAT SAYS A LINE IS COUNTED, and it was never
            # written: every ingredient of every kept formula defaulted to
            # "ml", including the tablets. Storing the real noun is what lets
            # a formula come back knowing that ten of these are counted out
            # whole rather than measured into a jug - and it needs no new
            # column, because the one that says so has been here all along.
            counted = bool(line.get("counted"))
            db.add(MixtureIngredient(
                mixture_id=formula.id,
                product_id=int(line["product_id"]),
                quantity=float(line["quantity"]),
                unit=(str(line.get("unit") or "tablets")[:20] if counted
                      else str(line.get("unit") or "ml")[:20]),
                percent=(float(percent) if percent not in (None, "") else None),
                qs=bool(line.get("qs")),
                # What the sum produced, kept even where somebody overruled it.
                # A quantity chosen and a quantity calculated look identical on
                # a shelf and only one of them is a decision.
                calculated_quantity=(float(line["calculated"])
                                     if line.get("calculated") not in (None, "")
                                     else None),
                pharmacy_id=pharmacy_id))
        formula_id = formula.id

    db.commit()
    db.refresh(preparation)
    return {
        "product_id": preparation.id,
        "name": preparation.name,
        "reference": reference,
        "batch_number": reference,
        "expiry_date": expiry.isoformat(),
        "schedule": schedule,
        "quantity": makes,
        "unit_cost": unit_cost,
        "unit_price": preparation.unit_price,
        "directions": directions,
        "formula_id": formula_id,
        "drawn": [{"product": db.get(Product, int(l["product_id"])).name,
                   "quantity": float(l["quantity"])} for l in ingredients],
        "warning": (f"This preparation is "
                    f"{schedule_policy.code_for(schedule)}: dispense it under "
                    "the rules for that schedule." if schedule >= 5 else ""),
    }


# ---------------------------------------------------------------------------
# WHAT HAS ACTUALLY BEEN MADE UP
#
# Every preparation already leaves a complete trail: the ingredients go out as
# stock movements of type "compound" carrying the reference, and the
# preparation comes back in as a batch under the same reference. Nothing
# recorded it as a *job* anybody could look at, so a pharmacy could make up
# forty preparations in a month and have no screen that said so.
#
# Read from the movements rather than stored again as a third copy: a separate
# log would be one more thing to keep in step with the stock, and the moment it
# disagreed the stock would be right and the log would be believed.
# ---------------------------------------------------------------------------

def history(db: Session, *, limit: int = 100, q: str = "",
            form: str = "", route: str = "", state: str = "",
            sterile: bool | None = None, since: str = "",
            until: str = "") -> list[dict]:
    """Every preparation made up at the counter, most recent first.

    Grouped by the reference, which since the numbering fix is unique per
    preparation. Four older rows on this database share MIX260900001 and will
    group together: that is the damage the old numbering did, shown rather than
    hidden, because pretending they were one job would be a worse lie than
    admitting the reference cannot separate them.
    """
    from ..models import StockBatch, StockMovement, User

    rows = (db.query(StockMovement)
            .filter(StockMovement.movement_type == "compound",
                    StockMovement.reference.like("MIX%"))
            .order_by(StockMovement.created_at.desc())
            .limit(max(1, min(limit, 500)) * 12)
            .all())

    made: dict[str, dict] = {}
    for m in rows:
        job = made.setdefault(m.reference, {
            "reference": m.reference, "made_at": m.created_at,
            "made_by": "", "made_by_id": m.user_id,
            "product_id": None, "preparation": "", "quantity": 0,
            "unit_cost": 0.0, "expiry": None, "schedule": 0,
            "ingredients": [], "ingredient_count": 0,
            # WHAT WAS MADE, not just what it was called. Filled in from the
            # kept formula where there is one: a preparation made from a
            # saved formula knows its form and route, and one typed in at the
            # counter does not, which is a difference worth showing rather
            # than papering over.
            "form": "", "route": "", "state": "", "basis": "",
            "sterile": False, "called": "",
        })
        # A positive movement is the preparation coming in; the negatives are
        # what went into it.
        if (m.quantity_delta or 0) > 0:
            product = db.get(Product, m.product_id)
            job["product_id"] = m.product_id
            job["preparation"] = product.name if product else ""
            job["quantity"] = m.quantity_delta
            job["unit_cost"] = round(product.cost_price or 0.0, 2) if product else 0.0
            job["schedule"] = int(product.schedule or 0) if product else 0
            if m.created_at and (not job["made_at"] or m.created_at > job["made_at"]):
                job["made_at"] = m.created_at
        else:
            product = db.get(Product, m.product_id)
            job["ingredients"].append({
                "product_id": m.product_id,
                "product": product.name if product else "",
                "quantity": abs(m.quantity_delta or 0),
            })

    # WHAT KIND OF PREPARATION EACH ONE WAS, read off the formula it was made
    # from. Matched on the reference, which is the formula's code for anything
    # that was kept. One query, not one a row.
    from ..models import Mixture
    from . import preparations as prep

    refs_so_far = list(made)
    if refs_so_far:
        for formula in (db.query(Mixture)
                        .filter(Mixture.code.in_(refs_so_far)).all()):
            job = made.get(formula.code)
            if not job:
                continue
            got = prep.implied(formula.form or "", formula.route or "")
            job["form"] = formula.form or ""
            job["route"] = formula.route or ""
            job["basis"] = formula.basis or ""
            if got.get("known"):
                job["state"] = got.get("state", "")
                job["sterile"] = bool(got.get("sterile"))
                job["called"] = got.get("called", "")

    # Who made it, and what it expires on, in two queries rather than two a row.
    who = {u.id: u.full_name for u in db.query(User).all()} if made else {}
    refs = list(made)
    if refs:
        for batch in (db.query(StockBatch)
                      .filter(StockBatch.batch_number.in_(refs)).all()):
            job = made.get(batch.batch_number)
            if job and batch.expiry_date and not job["expiry"]:
                job["expiry"] = batch.expiry_date.isoformat()

    out = []
    for job in made.values():
        job["made_by"] = who.get(job["made_by_id"], "")
        job["ingredient_count"] = len(job["ingredients"])
        job["made_at"] = job["made_at"].isoformat() if job["made_at"] else ""
        job["cost"] = round(job["unit_cost"] * (job["quantity"] or 0), 2)
        out.append(job)

    # ---- the filters ---------------------------------------------------
    #
    # Each one is skipped where it was not asked for, so an unanswered filter
    # never narrows anything. A preparation whose form was never recorded is
    # excluded by a form filter rather than quietly included, because "all the
    # creams" should not come back holding things nobody called a cream.
    if form:
        want = form.strip().lower()
        out = [j for j in out if (j["form"] or "").lower() == want]
    if route:
        want = route.strip().lower()
        out = [j for j in out if (j["route"] or "").lower() == want]
    if state:
        want = state.strip().lower()
        out = [j for j in out if (j["state"] or "").lower() == want]
    if sterile is not None:
        out = [j for j in out if bool(j["sterile"]) is bool(sterile)]
    # Dates compare as ISO text, which sorts the same way it reads.
    if since:
        out = [j for j in out if j["made_at"] and j["made_at"][:10] >= since[:10]]
    if until:
        out = [j for j in out if j["made_at"] and j["made_at"][:10] <= until[:10]]

    needle = (q or "").strip().lower()
    if needle:
        out = [j for j in out
               if needle in j["preparation"].lower()
               or needle in j["reference"].lower()
               or needle in (j["made_by"] or "").lower()
               or any(needle in i["product"].lower() for i in j["ingredients"])]

    out.sort(key=lambda j: j["made_at"], reverse=True)
    return out[:limit]
