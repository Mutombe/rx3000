"""A price the shelf does not say, for the lines where that is allowed.

WHERE THIS DOES NOT APPLY, WHICH IS THE FIRST THING TO SAY

`services/pricing.py` prices a DISPENSED medicine, and that price is derived
and never typed: single exit price, a professional fee that steps by band, then
the scheme's cap, discount and levy, in the order a scheme audits. It is
regulated. A promotion cannot reach into it, and a pharmacy that discounted a
dispensed medicine off its own bat would be explaining itself to the Medicines
Control Authority rather than to a customer.

So nothing here touches a scheduled medicine. These rules apply to what a
pharmacy sells across the counter at a price it sets — front shop, S0 and S1,
the toothpaste and the paracetamol — which is where a pensioner discount, a
promotion and a bundle belong and where all three were being done by hand.

WHY THIS EXISTS

Three things the pharmacy already does by hand: a pensioner discount, a
promotion on a slow line, and buy-two-get-one on something overstocked. All
three were a cashier remembering, typing an override, and an authorisation code
being approved by somebody who had to be found — for terms agreed months ago
that apply every single time.

The override machinery is right for a one-off haggle at the counter. It is
wrong for a standing agreement, because a discount that depends on a cashier
remembering is a discount the pharmacy honours unevenly, which is worse for the
customer who does not get it than never offering it.

WHAT THIS GUARANTEES, AND THEY ARE THE INTERESTING PART

ONE RULE APPLIES, NEVER TWO. A pensioner buying a promoted item in a bundle
matches three rules. Stacking a 20% group discount on a 30% promotion gives 44%
off, which nobody agreed to and nobody notices until the margin report. So the
highest priority wins outright, the rest are recorded as considered, and the
receipt names the one that applied.

THE MORE SPECIFIC RULE WINS A TIE. A rule on one product beats a rule on its
category, which beats a rule on everything; and a rule for one group beats a
rule for everybody. Priority is for the pharmacist to override that order, not
to have to express it.

NEVER BELOW COST. Checked here and refused when the rule is written, not when
it is rung up. A till that silently sells at a loss is worse than one that
refuses a price, because the loss surfaces at stocktake, months later, as a
number nobody can explain.

AND IT SAYS WHY. Every answer carries a sentence naming the rule, because a
price nobody can account for gets withdrawn from everybody the first time a
manager queries it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models import (Patient, PriceGroup, PriceGroupMember, PriceRule,
                      Product)


@dataclass
class Priced:
    """What a line costs, and why."""
    #: What one unit charges after the rule. The shelf price when none applied.
    each: float
    #: What the whole line charges. Not `each * quantity` for a bundle, where
    #: some units are free and the rest are full price.
    total: float
    #: The shelf price for one unit, so a receipt can show what was given.
    was_each: float
    #: What the customer saved on this line. Zero when no rule applied.
    saved: float = 0.0
    rule_id: int | None = None
    rule_name: str = ""
    #: The sentence that goes on the receipt and the audit trail.
    says: str = ""
    #: Rules that matched and lost, by name, so a pharmacist can see why the
    #: one they expected did not apply.
    passed_over: list[str] = field(default_factory=list)


def groups_for(db: Session, patient_id: int | None) -> list[int]:
    """Which price groups this customer belongs to.

    A list rather than one, because a patient can be staff AND on a scheme, and
    the rules decide between them explicitly rather than losing it to whichever
    membership was written last.
    """
    if not patient_id:
        return []
    rows = (db.query(PriceGroupMember.group_id)
            .join(PriceGroup, PriceGroup.id == PriceGroupMember.group_id)
            .filter(PriceGroupMember.patient_id == patient_id)
            .filter(PriceGroup.active.is_(True))
            .all())
    return [g for (g,) in rows]


def _specificity(rule: PriceRule) -> tuple[int, int]:
    """How narrowly a rule is aimed, for breaking a tie on priority.

    A rule on one product beats one on its category beats one on everything;
    and a rule for one group beats one for everybody. The pharmacist sets
    `priority` to override this order, and should not have to set it to get it.
    """
    what = 3 if rule.product_id else 2 if rule.category_id else 1
    who = 2 if (rule.price_group_id or rule.medical_aid_id) else 1
    return (what, who)


def candidates(db: Session, product: Product, *, patient: Patient | None = None,
               on: date | None = None) -> list[PriceRule]:
    """Every live rule that could apply to this product for this customer."""
    today = on or date.today()
    group_ids = groups_for(db, patient.id if patient is not None else None)
    aid_id = getattr(patient, "medical_aid_id", None) if patient else None

    q = (db.query(PriceRule)
         .filter(PriceRule.active.is_(True))
         # Aimed at this product, its category, or everything.
         .filter(or_(PriceRule.product_id == product.id,
                     PriceRule.product_id.is_(None)))
         .filter(or_(PriceRule.category_id == product.category_id,
                     PriceRule.category_id.is_(None)))
         # Within its window. A rule with no dates runs until switched off.
         .filter(or_(PriceRule.starts_on.is_(None),
                     PriceRule.starts_on <= today))
         .filter(or_(PriceRule.ends_on.is_(None), PriceRule.ends_on >= today)))

    rules = []
    for rule in q.all():
        # A rule aimed at a category must be aimed at THIS product's category,
        # and `None` on the product side already allowed everything through.
        if rule.product_id and rule.product_id != product.id:
            continue
        if rule.category_id and rule.category_id != product.category_id:
            continue
        # Aimed at a group or a scheme this customer is not in.
        if rule.price_group_id and rule.price_group_id not in group_ids:
            continue
        if rule.medical_aid_id and rule.medical_aid_id != aid_id:
            continue
        rules.append(rule)

    # Highest priority first, then the more specific rule, so a tie does not
    # depend on the order rows came back in.
    rules.sort(key=lambda r: (r.priority or 0, *_specificity(r)), reverse=True)
    return rules


def _apply(rule: PriceRule, shelf: float, quantity: int) -> tuple[float, str]:
    """What the whole line charges under one rule, and how to say it."""
    if rule.how == "fixed_price":
        each = max(0.0, float(rule.amount or 0.0))
        return round(each * quantity, 2), f"{rule.name}: {each:.2f} each"

    if rule.how == "percent_off":
        pct = max(0.0, min(100.0, float(rule.percent or 0.0)))
        each = round(shelf * (1 - pct / 100), 2)
        return round(each * quantity, 2), f"{rule.name}: {pct:g}% off"

    if rule.how == "buy_n_pay_for_m":
        buy = max(1, int(rule.buy_n or 0))
        pay = max(0, int(rule.pay_for_m or 0))
        if pay >= buy:
            # Not a bundle at all. Charged in full rather than guessed at.
            return round(shelf * quantity, 2), f"{rule.name}: no reduction"
        # SETS, THEN THE REMAINDER AT FULL PRICE. Nine units on a
        # buy-three-pay-two is three sets of two plus nothing over; ten is
        # three sets plus one full unit. Dividing and rounding gets this wrong
        # in the customer's favour at every boundary.
        sets, over = divmod(quantity, buy)
        units = sets * pay + over
        free = quantity - units
        return (round(shelf * units, 2),
                f"{rule.name}: {free} free on {quantity}"
                if free else f"{rule.name}: no reduction at this quantity")

    return round(shelf * quantity, 2), ""


#: The schedules a price rule may not touch.
#:
#: Anything above S1 is a dispensed medicine whose price is derived by
#: `services/pricing.py` from the single exit price and the professional fee.
#: A promotion on one of those is not a commercial decision, it is a regulatory
#: finding, so it is refused here rather than being left to whoever writes the
#: rule to remember.
REGULATED_FROM = 2


def price_line(db: Session, product: Product, quantity: int, *,
               patient: Patient | None = None,
               on: date | None = None) -> Priced:
    """What to charge for this line, and the reason.

    The shelf price when nothing applies, which is almost every line — so the
    answer is the same shape either way and no caller has to branch on whether
    a rule was found.
    """
    shelf = round(float(product.unit_price or 0.0), 2)
    quantity = max(1, int(quantity or 1))

    # A SCHEDULED MEDICINE IS PRICED BY LAW, NOT BY A PROMOTION.
    if int(getattr(product, "schedule", 0) or 0) >= REGULATED_FROM:
        return Priced(
            each=shelf, total=round(shelf * quantity, 2), was_each=shelf,
            says="A scheduled medicine. Its price is derived from the single "
                 "exit price and the professional fee, so no price rule "
                 "applies to it.")

    plain = Priced(each=shelf, total=round(shelf * quantity, 2),
                   was_each=shelf,
                   says="The shelf price, with no rule applied.")

    rules = candidates(db, product, patient=patient, on=on)
    if not rules:
        return plain

    cost = float(getattr(product, "cost_price", 0.0) or 0.0)
    considered: list[str] = []

    for rule in rules:
        if quantity < max(1, int(rule.min_quantity or 1)):
            considered.append(f"{rule.name} (needs {rule.min_quantity})")
            continue

        total, says = _apply(rule, shelf, quantity)

        # NEVER BELOW COST, CHECKED AGAIN HERE. The rule was refused when it
        # was written, but a cost price changes after the rule is saved — a
        # supplier raises a price and a promotion that was thin becomes a loss.
        # The rule is passed over and the next one considered, rather than the
        # line being refused: the sale should still go through at a price that
        # does not lose money.
        if cost > 0 and total < round(cost * quantity, 2):
            considered.append(f"{rule.name} (would sell under cost)")
            continue

        if total >= plain.total:
            # A rule that charges more than the shelf is not a price rule,
            # it is a mistake. Ignored rather than honoured.
            considered.append(f"{rule.name} (no cheaper than the shelf)")
            continue

        each = round(total / quantity, 2)
        return Priced(each=each, total=total, was_each=shelf,
                      saved=round(plain.total - total, 2),
                      rule_id=rule.id, rule_name=rule.name, says=says,
                      passed_over=considered)

    plain.passed_over = considered
    plain.says = ("The shelf price. "
                  + ("; ".join(considered) + " — so none applied."
                     if considered else "No rule applied."))
    return plain


def would_lose_money(db: Session, rule: PriceRule) -> list[str]:
    """Which products this rule would sell below cost, before it is saved.

    Checked when the rule is written rather than when it is rung up, because a
    till that silently sells at a loss hides it until stocktake. Returns the
    products by name so the pharmacist can see what they are about to do, and
    an empty list when the rule is safe.
    """
    q = (db.query(Product).filter(Product.active.is_(True))
         # Scheduled medicines are priced by law; a rule cannot reach them, so
         # there is nothing to warn about.
         .filter(Product.schedule < REGULATED_FROM))
    if rule.product_id:
        q = q.filter(Product.id == rule.product_id)
    elif rule.category_id:
        q = q.filter(Product.category_id == rule.category_id)

    bad = []
    for product in q.limit(2000).all():
        shelf = float(product.unit_price or 0.0)
        cost = float(getattr(product, "cost_price", 0.0) or 0.0)
        if cost <= 0 or shelf <= 0:
            continue
        quantity = max(1, int(rule.buy_n or rule.min_quantity or 1))
        total, _ = _apply(rule, shelf, quantity)
        if total < round(cost * quantity, 2):
            bad.append(product.name)
    return bad
