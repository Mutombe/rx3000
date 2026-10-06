"""One price rule applies, it never sells under cost, and it never touches a
scheduled medicine.

THE THREE THINGS THAT WOULD GO WRONG, AND WHY EACH IS A REAL LOSS

RULES STACKING. A pensioner buys a promoted item in a bundle: three rules
match. Twenty percent off thirty percent off is forty-four percent off, which
nobody agreed to and nobody notices until the margin report six weeks later.
The highest priority wins outright and the rest are recorded as considered.

SELLING UNDER COST. A fixed-price promotion written against a cost that has
since risen, or typed with a slipped decimal, puts the till below cost on every
unit. A till that silently sells at a loss is worse than one that refuses a
price, because the loss surfaces at stocktake as a number nobody can explain.
The rule is passed over and the next considered, so the sale still goes through
at a price that does not lose money.

DISCOUNTING A SCHEDULED MEDICINE. `services/pricing.py` derives a dispensed
price from the single exit price and the professional fee, in the order a
scheme audits. A promotion reaching into that is not a commercial decision, it
is a regulatory finding. Anything from S2 up is out of reach.

AND THE BUNDLE ARITHMETIC, because it is the easiest thing here to get wrong.
Nine units on buy-three-pay-two is three sets and nothing over; ten is three
sets plus one at full price. Dividing and rounding gets both boundaries wrong
in the customer's favour, every time, on every bundle.

Run: python qa/a-price-rule-never-stacks-or-loses-money.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import create_engine                           # noqa: E402
from sqlalchemy.orm import sessionmaker                        # noqa: E402

from app.models import (Base, MedicalAid, Patient, PriceGroup,  # noqa: E402
                        PriceGroupMember, PriceRule, Product,
                        StockCategory)
from app.services import price_rules                            # noqa: E402

CENT = 0.01


def _world(db, plant: bool):
    """A pharmacy with the overlapping rules a real one accumulates."""
    cat = StockCategory(name="Front shop")
    db.add(cat)
    db.flush()
    aid = MedicalAid(name="CIMAS", scheme_code="CIM")
    db.add(aid)
    db.flush()

    soap = Product(name="Soap", unit_price=10.0, cost_price=6.0,
                   category_id=cat.id, schedule=0, active=True)
    # S4: dispensed, priced by law, and no rule may reach it.
    amox = Product(name="Amoxil 500", unit_price=20.0, cost_price=8.0,
                   category_id=cat.id, schedule=4, active=True)
    db.add_all([soap, amox])
    db.flush()

    pensioners = PriceGroup(name="Pensioners", active=True)
    db.add(pensioners)
    db.flush()
    gogo = Patient(first_name="G", last_name="Moyo")
    db.add(gogo)
    db.flush()
    db.add(PriceGroupMember(group_id=pensioners.id, patient_id=gogo.id))
    db.flush()

    rules = [
        PriceRule(name="Pensioners 20% off", kind="group",
                  price_group_id=pensioners.id, category_id=cat.id,
                  how="percent_off", percent=20.0, priority=100),
        PriceRule(name="Soap promotion 30% off", kind="promotion",
                  product_id=soap.id, how="percent_off", percent=30.0,
                  priority=120, starts_on=date.today() - timedelta(days=1),
                  ends_on=date.today() + timedelta(days=7)),
        PriceRule(name="Soap buy 3 pay 2", kind="bundle", product_id=soap.id,
                  how="buy_n_pay_for_m", buy_n=3, pay_for_m=2,
                  min_quantity=3, priority=90),
        # The slipped decimal: 2.00 against a cost of 6.00.
        PriceRule(name="Soap at 2.00", kind="promotion", product_id=soap.id,
                  how="fixed_price", amount=2.0, priority=200),
    ]
    if plant:
        # THE FAULT: a rule aimed squarely at a dispensed medicine, at the
        # highest priority, which is what somebody writes when the screen lets
        # them pick any product.
        rules.append(PriceRule(name="Amoxil half price", kind="promotion",
                               product_id=amox.id, how="percent_off",
                               percent=50.0, priority=500))
    db.add_all(rules)
    db.commit()
    return soap, amox, gogo


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "price-rule-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    soap, amox, gogo = _world(db, plant)
    if plant:
        # Reach in and lift the regulatory floor, which is the only way the
        # planted rule can take effect — and exactly what a careless edit to
        # that constant would do.
        price_rules.REGULATED_FROM = 99

    faults: list[str] = []

    # ---- a scheduled medicine is priced by law ---------------------------
    for quantity in (1, 3):
        answer = price_rules.price_line(db, amox, quantity, patient=gogo)
        shelf = round(20.0 * quantity, 2)
        if abs(answer.total - shelf) > CENT or answer.rule_id is not None:
            faults.append(
                f"a scheduled medicine (S{amox.schedule}) was priced by the "
                f"rule \"{answer.rule_name}\" at {answer.total:,.2f} instead of "
                f"{shelf:,.2f}. Its price is derived from the single exit price "
                f"and the professional fee; a promotion reaching into it is a "
                f"regulatory finding, not a discount")

    # ---- one rule, never two ---------------------------------------------
    answer = price_rules.price_line(db, soap, 3, patient=gogo)
    stacked = round(10.0 * 3 * 0.8 * 0.7, 2)          # 20% then 30%
    if abs(answer.total - stacked) <= CENT:
        faults.append(
            f"two rules stacked on one line: {answer.total:,.2f} is 20% off "
            f"30% off, which is 44% off and nobody agreed to it")
    if answer.rule_name and ";" in answer.says:
        faults.append(f"more than one rule is named on the line: {answer.says}")

    # ---- never under cost -------------------------------------------------
    for quantity in (1, 2, 5):
        answer = price_rules.price_line(db, soap, quantity)
        floor = round(6.0 * quantity, 2)
        if answer.total < floor - CENT:
            faults.append(
                f"{quantity} soap priced at {answer.total:,.2f} against a cost "
                f"of {floor:,.2f} by \"{answer.rule_name}\" — the till would "
                f"sell at a loss and nobody would know until stocktake")

    # ---- the bundle arithmetic, at its boundaries ------------------------
    only_bundle = sessionmaker(bind=engine)()
    cheap = Product(name="Cheap soap", unit_price=10.0, cost_price=1.0,
                    schedule=0, active=True)
    only_bundle.add(cheap)
    only_bundle.flush()
    only_bundle.add(PriceRule(name="Buy 3 pay 2", kind="bundle",
                              product_id=cheap.id, how="buy_n_pay_for_m",
                              buy_n=3, pay_for_m=2, min_quantity=3,
                              priority=100))
    only_bundle.commit()
    for quantity in (1, 2, 3, 4, 5, 6, 9, 10, 11):
        answer = price_rules.price_line(only_bundle, cheap, quantity)
        sets, over = divmod(quantity, 3)
        want = round(10.0 * (sets * 2 + over), 2)
        if abs(answer.total - want) > CENT:
            faults.append(
                f"buy 3 pay 2 on {quantity} units charged {answer.total:,.2f} "
                f"where {want:,.2f} is right — {sets} set(s) of two plus "
                f"{over} at full price. Dividing and rounding gets every "
                f"boundary wrong in the customer's favour")

    if plant:
        if faults:
            print("ok  planted fault caught: a rule reaching a scheduled "
                  "medicine, which is a regulatory finding rather than a "
                  "discount")
            return 0
        print("FAIL  a dispensed medicine was discounted and nothing said so")
        return 1

    if not faults:
        print("ok  one rule applies and never two, no rule sells under cost, "
              "no rule touches a scheduled medicine, and the bundle "
              "arithmetic holds at every boundary")
        return 0

    print(f"\nFAIL  {len(faults)} pricing fault(s)\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
