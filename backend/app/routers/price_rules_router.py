"""Price groups and price rules: the standing agreements, written down once.

A pensioner discount, a promotion on a slow line, buy-two-get-one on something
overstocked. All three were a cashier remembering, typing an override, and an
authorisation code being approved by somebody who had to be found — for terms
agreed months ago that apply every single time.

The override machinery stays exactly as it is, because it is right for a
one-off haggle at the counter and recorded for that reason. What is new is the
standing case, where depending on a cashier's memory means the pharmacy
honours a discount unevenly, which is worse for the customer who does not get
it than never offering it.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import audit
from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import (MedicalAid, Patient, PriceGroup, PriceGroupMember,
                      PriceRule, Product, StockCategory, User)
from ..services import price_rules

router = APIRouter(prefix="/api/pricing", tags=["pricing"],
                   dependencies=[Depends(get_current_user)])

#: What a rule may do. Named here so a typo in `how` is refused at the door
#: rather than silently charging the shelf price for a month.
HOWS = ("percent_off", "fixed_price", "buy_n_pay_for_m")
KINDS = ("group", "promotion", "bundle")


def _group_out(db: Session, group: PriceGroup) -> dict:
    members = (db.query(PriceGroupMember)
               .filter(PriceGroupMember.group_id == group.id).count())
    return {"id": group.id, "name": group.name, "note": group.note or "",
            "active": bool(group.active), "members": members}


def _rule_out(db: Session, rule: PriceRule) -> dict:
    product = db.get(Product, rule.product_id) if rule.product_id else None
    category = (db.get(StockCategory, rule.category_id)
                if rule.category_id else None)
    group = (db.get(PriceGroup, rule.price_group_id)
             if rule.price_group_id else None)
    aid = (db.get(MedicalAid, rule.medical_aid_id)
           if rule.medical_aid_id else None)

    # WHAT IT DOES, IN WORDS. A row reading "percent_off 20.0" needs decoding
    # by whoever reads it; a sentence does not, and this is a screen a
    # pharmacist visits twice a year and has to re-understand each time.
    if rule.how == "percent_off":
        does = f"{rule.percent:g}% off"
    elif rule.how == "fixed_price":
        does = f"{rule.amount:,.2f} each"
    elif rule.how == "buy_n_pay_for_m":
        does = (f"buy {rule.buy_n}, pay for {rule.pay_for_m}"
                if rule.buy_n and rule.pay_for_m else "no reduction set")
    else:
        does = "nothing recognised"

    on = (product.name if product is not None
          else f"everything in {category.name}" if category is not None
          else "everything")
    who = (group.name if group is not None
           else f"patients on {aid.name}" if aid is not None
           else "everybody")

    return {
        "id": rule.id, "name": rule.name, "kind": rule.kind,
        "how": rule.how, "percent": rule.percent, "amount": rule.amount,
        "buy_n": rule.buy_n, "pay_for_m": rule.pay_for_m,
        "min_quantity": rule.min_quantity,
        "price_group_id": rule.price_group_id,
        "medical_aid_id": rule.medical_aid_id,
        "product_id": rule.product_id, "category_id": rule.category_id,
        "starts_on": rule.starts_on.isoformat() if rule.starts_on else None,
        "ends_on": rule.ends_on.isoformat() if rule.ends_on else None,
        "active": bool(rule.active), "priority": rule.priority,
        "on": on, "who": who, "does": does,
        "says": f"{who} pay {does} on {on}.",
        # Whether it is doing anything TODAY, which is the question somebody
        # opening this screen actually has.
        "live": bool(rule.active)
                and (rule.starts_on is None or rule.starts_on <= date.today())
                and (rule.ends_on is None or rule.ends_on >= date.today()),
    }


@router.get("/groups")
def list_groups(db: Session = Depends(get_db)):
    """The customer groups the pharmacy charges differently."""
    rows = db.query(PriceGroup).order_by(PriceGroup.name).all()
    return {"groups": [_group_out(db, g) for g in rows]}


@router.post("/groups")
def make_group(name: str = Body(...), note: str = Body(default=""),
               db: Session = Depends(get_db),
               user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Start a group. The terms come after, as rules on it."""
    if not name.strip():
        raise HTTPException(400, "A group needs a name somebody will recognise.")
    group = PriceGroup(name=name.strip()[:80], note=note.strip(), active=True)
    db.add(group)
    db.commit()
    return _group_out(db, group)


@router.post("/groups/{group_id}/members")
def add_member(group_id: int, patient_id: int = Body(..., embed=True),
               db: Session = Depends(get_db),
               user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Put a customer in a group.

    Attributable, because a discount nobody can account for is a discount that
    gets withdrawn from everybody the first time a manager queries it.
    """
    group = db.get(PriceGroup, group_id)
    if group is None:
        raise HTTPException(404, "There is no group with that number.")
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(404, "There is no patient with that number.")
    already = (db.query(PriceGroupMember)
               .filter(PriceGroupMember.group_id == group_id)
               .filter(PriceGroupMember.patient_id == patient_id).first())
    if already is not None:
        return {"message": f"{patient.first_name} {patient.last_name} is "
                           f"already in {group.name}."}
    db.add(PriceGroupMember(group_id=group_id, patient_id=patient_id,
                            added_by=(user.username or "")[:50]))
    db.commit()
    return {"message": f"{patient.first_name} {patient.last_name} is now in "
                       f"{group.name}, and will be charged its terms from the "
                       f"next sale."}


@router.delete("/groups/{group_id}/members/{patient_id}")
def drop_member(group_id: int, patient_id: int, db: Session = Depends(get_db),
                user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Take a customer out of a group."""
    row = (db.query(PriceGroupMember)
           .filter(PriceGroupMember.group_id == group_id)
           .filter(PriceGroupMember.patient_id == patient_id).first())
    if row is None:
        raise HTTPException(404, "They are not in that group.")
    db.delete(row)
    db.commit()
    return {"message": "They are out of the group, from the next sale on."}


@router.get("/rules")
def list_rules(live_only: bool = False, db: Session = Depends(get_db)):
    """Every price rule, highest priority first — the order they are applied in."""
    rows = (db.query(PriceRule)
            .order_by(PriceRule.priority.desc(), PriceRule.name)
            .all())
    out = [_rule_out(db, r) for r in rows]
    if live_only:
        out = [r for r in out if r["live"]]
    return {"rules": out,
            "live": sum(1 for r in out if r["live"]),
            "total": len(out)}


@router.post("/rules")
def make_rule(name: str = Body(...),
              kind: str = Body(default="promotion"),
              how: str = Body(default="percent_off"),
              percent: float = Body(default=0.0),
              amount: float = Body(default=0.0),
              buy_n: int = Body(default=0),
              pay_for_m: int = Body(default=0),
              min_quantity: int = Body(default=1),
              price_group_id: int | None = Body(default=None),
              medical_aid_id: int | None = Body(default=None),
              product_id: int | None = Body(default=None),
              category_id: int | None = Body(default=None),
              starts_on: date | None = Body(default=None),
              ends_on: date | None = Body(default=None),
              priority: int = Body(default=100),
              allow_below_cost: bool = Body(default=False),
              db: Session = Depends(get_db),
              user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Write a price rule, having first checked it does not lose money.

    REFUSED WHEN IT IS WRITTEN, NOT WHEN IT IS RUNG UP. A fixed price typed
    with a slipped decimal puts the till under cost on every unit, and a till
    that silently sells at a loss hides it until stocktake. The products it
    would lose money on are named, so the pharmacist can see what they are
    about to do rather than being told no.

    `allow_below_cost` exists because a loss leader is a real decision — but it
    has to be a decision, made by somebody, and it is recorded as one.
    """
    if not name.strip():
        raise HTTPException(400, "A rule needs a name somebody will recognise.")
    if how not in HOWS:
        raise HTTPException(400, f"A rule does one of: {', '.join(HOWS)}.")
    if kind not in KINDS:
        raise HTTPException(400, f"A rule is one of: {', '.join(KINDS)}.")
    if how == "percent_off" and not 0 < percent <= 100:
        raise HTTPException(400, "A discount is more than nothing and at most "
                                 "100 percent.")
    if how == "fixed_price" and amount <= 0:
        raise HTTPException(400, "A fixed price has to be more than nothing.")
    if how == "buy_n_pay_for_m" and not (buy_n > pay_for_m >= 0):
        raise HTTPException(400, "A bundle has to give something away: buy "
                                 "more than you pay for.")
    if starts_on and ends_on and ends_on < starts_on:
        raise HTTPException(400, "A rule cannot end before it starts.")
    if product_id and category_id:
        raise HTTPException(400, "Aim a rule at one product or at a category, "
                                 "not both — otherwise which one wins is a "
                                 "guess.")

    rule = PriceRule(
        name=name.strip()[:120], kind=kind, how=how,
        percent=percent, amount=amount, buy_n=buy_n, pay_for_m=pay_for_m,
        min_quantity=max(1, min_quantity),
        price_group_id=price_group_id, medical_aid_id=medical_aid_id,
        product_id=product_id, category_id=category_id,
        starts_on=starts_on, ends_on=ends_on, priority=priority,
        active=True, created_by=(user.username or "")[:50])

    losers = price_rules.would_lose_money(db, rule)
    if losers and not allow_below_cost:
        raise HTTPException(
            400, f"This would sell {len(losers)} product(s) below what they "
                 f"cost: {', '.join(losers[:5])}"
                 f"{' and others' if len(losers) > 5 else ''}. Fix the figure, "
                 f"or say so deliberately if it is meant as a loss leader.")

    db.add(rule)
    db.flush()
    audit.note(db, user,
               f"Price rule \"{rule.name}\": {_rule_out(db, rule)['says']}"
               + (f" Deliberately below cost on {len(losers)} product(s)."
                  if losers else ""),
               path="/api/pricing/rules")
    db.commit()
    return _rule_out(db, rule)


@router.put("/rules/{rule_id}")
def switch_rule(rule_id: int, active: bool = Body(..., embed=True),
                db: Session = Depends(get_db),
                user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Switch a rule on or off.

    Switched rather than deleted: a rule that priced last month's sales has to
    stay readable, or the figures on those receipts cannot be explained.
    """
    rule = db.get(PriceRule, rule_id)
    if rule is None:
        raise HTTPException(404, "There is no rule with that number.")
    rule.active = bool(active)
    audit.note(db, user,
               f"Price rule \"{rule.name}\" switched "
               f"{'on' if active else 'off'}",
               path=f"/api/pricing/rules/{rule_id}")
    db.commit()
    return _rule_out(db, rule)


@router.get("/quote")
def quote(product_id: int, quantity: int = 1, patient_id: int | None = None,
          db: Session = Depends(get_db)):
    """What this line would charge, and why.

    The till asks this as a basket is built, so the price a customer is quoted
    is the price that is rung up — and the reason is on screen before anybody
    has to ask why it is not the shelf price.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(404, "There is no product with that number.")
    patient = db.get(Patient, patient_id) if patient_id else None
    answer = price_rules.price_line(db, product, quantity, patient=patient)
    return {
        "product_id": product.id, "product": product.name,
        "quantity": max(1, quantity),
        "each": answer.each, "total": answer.total,
        "was_each": answer.was_each,
        "was_total": round(answer.was_each * max(1, quantity), 2),
        "saved": answer.saved,
        "rule_id": answer.rule_id, "rule": answer.rule_name,
        "says": answer.says, "passed_over": answer.passed_over,
    }
