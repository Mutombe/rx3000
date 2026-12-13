"""Extemporaneous preparations.

A compound is assembled from stock at the moment it is needed, which makes two
things true that a shelf product never has to worry about:

* **Its cost is the sum of what went into it**, plus the labour of making it up.
  Nothing on a price file describes it.
* **Its schedule is the highest schedule of any ingredient.** A cream containing
  a controlled substance is a controlled substance. Treating the compound as a
  cream would let an S6 walk out of the shop without a register entry, so the
  schedule is derived here rather than typed anywhere.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.orm import Session

from .. import helpers
from ..config import settings
from ..models import Mixture, Product, StockBatch
from .. import schedule_policy


class CompoundingError(ValueError):
    """Raised when a preparation cannot be made up."""


@dataclass
class IngredientCost:
    product_id: int
    name: str
    quantity: float
    unit: str
    unit_cost: float
    line_cost: float
    schedule: int
    on_hand: int
    short: bool


def effective_schedule(mixture: Mixture) -> int:
    """The highest schedule among the ingredients, never lower."""
    return max((i.product.schedule or 0) for i in mixture.ingredients) if mixture.ingredients else 0


def cost(db: Session, mixture: Mixture, batches: float = 1.0,
         branch_id: int | None = None) -> dict:
    """What one (or several) preparations cost to make, and whether stock allows it."""
    if not mixture.ingredients:
        raise CompoundingError(f"{mixture.name} has no ingredients")

    # WHAT THIS BENCH CAN REACH.
    #
    # "Can I make this up" is a question about the shelf in the room, and it
    # was answered from the group total. The dispenser was told every
    # ingredient was in, started the preparation, and the FEFO walk in
    # `prepare` then refused the one that was at the other shop, halfway
    # through a mixture with a patient waiting.
    from . import branches as _branches
    here = _branches.on_hand_many(
        db, [ing.product_id for ing in mixture.ingredients],
        branch_id, sellable_only=True)

    lines: list[IngredientCost] = []
    for ing in mixture.ingredients:
        product: Product = ing.product
        needed = round(ing.quantity * batches, 3)
        # PER UNIT, WHICH IS WHAT THIS VARIABLE HAS ALWAYS BEEN CALLED.
        #
        # It was `product.cost_price`, which is a PACK cost, multiplied by a
        # quantity counted in dispensable units - `quantity_on_hand` says so
        # outright, and the `short` check below compares `needed` against it.
        # So a formula taking 50g from a 500g tub, or 30 tablets from a tub of
        # a thousand, was costed at fifty or thirty times the pack price: a
        # cream whose ingredients cost about a dollar read as thirty.
        #
        # Exactly the fault the rest of the system has already been through.
        # `quantity_on_hand` carries the note - "before this it counted packs
        # while dispensing subtracted units, so a single script took a
        # thousand capsules off the shelf figure" - and `migrate.py`'s
        # `_batch_costs_are_per_unit` repaired `stock_batches.unit_cost` for
        # holding a pack cost in a per-unit column. `Product.unit_cost()` is
        # the answer both of those arrived at, and this is the one costing
        # path that never got it.
        #
        # It bites hardest on exactly what a compounder uses: 2,786 of this
        # client's 17,602 products have a pack of more than one, and they are
        # the bases - coal tar ointment 500g is a pack of 50, chlorpheniramine
        # a pack of 1,000.
        unit_cost = product.unit_cost()
        lines.append(IngredientCost(
            product_id=product.id,
            name=f"{product.name} {product.strength}".strip(),
            quantity=needed,
            unit=ing.unit,
            unit_cost=round(unit_cost, 2),
            line_cost=round(unit_cost * needed, 2),
            schedule=product.schedule or 0,
            on_hand=here.get(product.id, product.quantity_on_hand or 0)
                    if branch_id is not None else (product.quantity_on_hand or 0),
            short=(here.get(product.id, 0) if branch_id is not None
                   else (product.quantity_on_hand or 0)) < needed,
        ))

    ingredient_cost = round(sum(l.line_cost for l in lines), 2)
    fee = round((mixture.compounding_fee or 0.0) * batches, 2)
    schedule = effective_schedule(mixture)

    return {
        "mixture": mixture.name,
        "code": mixture.code,
        "form": mixture.form,
        "batches": batches,
        # NULL IS A REAL STATE HERE AND IT USED TO CRASH.
        #
        # `yield_quantity` is nullable, nothing requires it on the way in, and
        # a formula loaded from another system does not come with one. This
        # line multiplied it unguarded, so every such formula answered the
        # costing endpoint with a 500 and the Compounding page showed nothing
        # at all - not a formula without a yield, the whole screen.
        #
        # Carried through as None rather than as 0: a yield of zero is a claim
        # about the batch, and this is the absence of one. What the screen
        # does with that is the screen's business, and it says so in words.
        "yield_quantity": (None if mixture.yield_quantity is None
                           else round(mixture.yield_quantity * batches, 3)),
        "yield_unit": mixture.yield_unit,
        "ingredient_cost": ingredient_cost,
        "compounding_fee": fee,
        "total_cost": round(ingredient_cost + fee, 2),
        "effective_schedule": schedule,
        "schedule_source": _schedule_source(mixture, schedule),
        "can_prepare": not any(l.short for l in lines),
        "short_of": [l.name for l in lines if l.short],
        "ingredients": [l.__dict__ for l in lines],
    }


def _schedule_source(mixture: Mixture, schedule: int) -> str:
    if schedule == 0:
        return "No scheduled ingredient."
    driver = next((i.product for i in mixture.ingredients
                   if (i.product.schedule or 0) == schedule), None)
    code = schedule_policy.code_for(schedule)
    return (f"{code}, inherited from {driver.name}." if driver else f"{code}.")


def prepare(db: Session, mixture: Mixture, user_id: int, batches: float = 1.0,
            reference: str = "", branch_id: int | None = None) -> dict:
    """Make the preparation up: draw the ingredients and record the result.

    Ingredients leave stock through the ordinary FEFO path, so a compound never
    quietly bypasses batch tracking or expiry rules.

    `branch_id` for the reason `cost` gives above it. Without it this asked the
    group total whether the preparation could be made, and then drew the
    ingredients through a FEFO walk that only sees this branch — so the two
    halves of one act were answering about two different shelves. The screen
    that merely COSTS a mixture was passing a branch already; the one that
    makes it up was not, which is the wrong way round.
    """
    summary = cost(db, mixture, batches, branch_id=branch_id)
    if not summary["can_prepare"]:
        raise CompoundingError(
            f"Not enough stock to make up {mixture.name}: short of "
            + ", ".join(summary["short_of"])
        )

    ref = reference or f"COMPOUND {mixture.code}"
    drawn = []
    for ing in mixture.ingredients:
        needed = ing.quantity * batches
        # Quantities are whole units at stock level; a partial draw still
        # consumes a unit, which is how a dispensary actually works.
        units = int(needed) if float(needed).is_integer() else int(needed) + 1
        helpers.consume_stock_fefo(db, ing.product, units, "compound", user_id, reference=ref)
        # A controlled ingredient going into a mixture is controlled stock
        # leaving the shelf, and the register must show where it went. This was
        # missing: preparing a Schedule 5 cream drew the Tramadol through FEFO and
        # wrote nothing to the register, so the register balanced against a
        # quantity that was no longer there and nobody could say why. The helper
        # is a no-op below S5, so ordinary ingredients cost nothing here.
        helpers.record_register_entry(
            db, ing.product, -units, "compound", user_id, reference=ref)
        drawn.append({"product": ing.product.name, "units": units})

    expiry = date.today() + timedelta(days=mixture.shelf_life_days or 30)
    db.commit()

    return {
        **summary,
        "prepared": True,
        "reference": ref,
        "expiry_date": expiry.isoformat(),
        "drawn": drawn,
        "label_directions": mixture.directions,
        "warning": ("This preparation is Schedule "
                    f"{summary['effective_schedule']}, dispense it under the "
                    "rules for that schedule, not as an ordinary preparation."
                    if summary["effective_schedule"] >= 5 else ""),
    }
