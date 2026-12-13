# -*- coding: utf-8 -*-
"""Billing a combination as its ingredients asks the funder for the same money.

WHY THIS GUARD EXISTS, BEFORE THE FEATURE HAS EVER BEEN USED

A combination product is one box with two active ingredients - AMLOTEL is
amlodipine and telmisartan - and a medical aid with no code for the
combination usually has a code for each ingredient. With no code the line is
refused and the whole price falls on the patient; sent as its two ingredients
it is paid. That is the feature.

It is also a way to change a claim total by typing. The dispenser enters an
amount against each ingredient, and if those amounts went to the funder as
typed, two numbers that happen to add up to more than the line is worth would
overclaim - silently, because the screen shows the parent's price and only the
wire carries the parts. Overclaiming is fraud however accidental, and
`claims_engine.asked_of_the_funder` already carries that sentence about a
different bug on this same path.

So the typed figures are PROPORTIONS, scaled onto what the funder would have
been asked for the parent. The invariant is the one thing this feature must
never lose: **splitting a line cannot change the claim total.**

WHAT IT PROVES

  * the claim's gross is identical with components and without, to the cent,
    including on an amount that does not divide evenly;
  * the ingredients are sent under THEIR codes, not the parent's - the parent
    usually has no code at that funder, which is the whole reason;
  * every ingredient carries the script line's own diagnosis and directions,
    because the funder adjudicates each line against them;
  * and nothing was dispensed twice: the sale still has one line and the
    ingredients are nowhere in it.

Run: python qa/a-combination-billed-as-its-parts-asks-for-the-same-money.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-combination-as-its-parts.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                              # noqa: E402
from app.database import Base, engine, job_session                   # noqa: E402
from app.models import (ClaimComponent, MedicalAid, Patient,         # noqa: E402
                        Pharmacy, Prescription, PrescriptionItem,
                        Product, Sale, SaleItem, SchemeProductCode)
from app.services import claim_switch                                # noqa: E402

#: Deliberately NOT divisible by two. 33.33 split evenly is 16.665 twice, and
#: a split that rounds both up asks for 33.34 - one cent of overclaim, which
#: is the whole failure in miniature.
PRICE = 33.33


def a_script_with_a_combination_on_it():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress (guard)")
        db.add(shop)
        db.commit()
    tenancy.set_current_pharmacy(shop.id)

    aid = MedicalAid(name="A medical aid", scheme_code="GUARD")
    db.add(aid)
    db.commit()

    combo = Product(pharmacy_id=shop.id, name="AMLOTEL 5/40MG",
                    stock_code="COMBO-1", unit_price=PRICE)
    one = Product(pharmacy_id=shop.id, name="AMLODIPINE 5MG",
                  stock_code="PART-1", unit_price=12.00)
    two = Product(pharmacy_id=shop.id, name="TELMISARTAN 40MG",
                  stock_code="PART-2", unit_price=24.00)
    db.add_all([combo, one, two])
    db.commit()

    # The funder knows the ingredients and NOT the combination, which is the
    # situation the feature exists for.
    for product, code in ((one, "700111"), (two, "700222")):
        db.add(SchemeProductCode(pharmacy_id=shop.id, medical_aid_id=aid.id,
                                 product_id=product.id, code=code))
    db.commit()

    patient = Patient(pharmacy_id=shop.id, first_name="A", last_name="Patient",
                      medical_aid_id=aid.id)
    db.add(patient)
    db.commit()

    rx = Prescription(pharmacy_id=shop.id, patient_id=patient.id,
                      rx_number="RX-GUARD-1")
    db.add(rx)
    db.commit()
    line = PrescriptionItem(pharmacy_id=shop.id, prescription_id=rx.id,
                            product_id=combo.id, quantity=30,
                            dosage_instructions="One at night",
                            icd10_code="I10")
    db.add(line)
    db.commit()

    sale = Sale(pharmacy_id=shop.id, sale_number="S-GUARD-1",
                total=PRICE, created_at=datetime.utcnow())
    db.add(sale)
    db.commit()
    item = SaleItem(pharmacy_id=shop.id, sale_id=sale.id, product_id=combo.id,
                    description="AMLOTEL 5/40MG", quantity=30,
                    line_total=PRICE, prescription_item_id=line.id)
    db.add(item)
    db.commit()
    return db, shop, patient, sale, item, line, (one, two)


def gross(rows) -> float:
    return round(sum(r["total_price"] for r in rows), 2)


def faults() -> list[str]:
    bad: list[str] = []
    db, shop, patient, sale, item, line, (one, two) = \
        a_script_with_a_combination_on_it()

    # ---- as itself -----------------------------------------------------
    whole = claim_switch.lines(db, sale, patient, [item])
    if len(whole) != 1:
        bad.append(f"a line with no ingredients made {len(whole)} claim lines")
    before = gross(whole)

    # ---- as its two ingredients ----------------------------------------
    # Priced badly ON PURPOSE: 12 and 24 add up to 36, not 33.33. The whole
    # question is what the funder is asked for when they do not agree.
    db.add_all([
        ClaimComponent(pharmacy_id=shop.id, prescription_item_id=line.id,
                       product_id=one.id, quantity=30, amount=12.00, position=1),
        ClaimComponent(pharmacy_id=shop.id, prescription_item_id=line.id,
                       product_id=two.id, quantity=30, amount=24.00, position=2),
    ])
    db.commit()
    split = claim_switch.lines(db, sale, patient, [item])
    after = gross(split)

    # 1. THE HEADLINE.
    if abs(after - before) > 0.005:
        bad.append(
            f"billing the combination as its ingredients asks the funder for "
            f"{after} where billing it whole asks for {before}. A dispenser "
            f"can move a claim total by typing, and the screen shows the "
            f"parent's price either way.")
    if abs(after - PRICE) > 0.005:
        bad.append(f"the ingredients come to {after}, and the line is worth "
                   f"{PRICE}")

    # 2. SENT UNDER THEIR OWN CODES.
    if len(split) != 2:
        bad.append(f"a line with two ingredients made {len(split)} claim lines")
    else:
        sent = [r["nappi_code"] for r in split]
        if sorted(sent) != ["700111", "700222"]:
            bad.append(f"the ingredients went under {sent}, not their own "
                       f"codes. The parent has no code at this funder, which "
                       f"is why the line is being split at all.")
        if any(r["description"] == "AMLOTEL 5/40MG" for r in split):
            bad.append("a claim line is still described as the combination")

    # 3. THE SCRIPT LINE'S OWN FACTS, ON EVERY INGREDIENT.
    for row in split:
        if row.get("icd10_code") != "I10":
            bad.append(f"an ingredient went without the diagnosis "
                       f"({row.get('icd10_code')!r}), so the funder reads two "
                       f"lines as different treatments")
            break
        if row.get("directions") != "One at night":
            bad.append("an ingredient went without the directions")
            break

    # 4. NOTHING WAS DISPENSED TWICE.
    on_the_sale = db.query(SaleItem).filter(SaleItem.sale_id == sale.id).count()
    if on_the_sale != 1:
        bad.append(f"the sale has {on_the_sale} lines, so an ingredient "
                   f"reached the till. One box left the shelf and one line "
                   f"should exist.")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"FAIL  {len(bad)} fault(s):")
        for b in bad:
            print("   -", b)
        return 1
    print("ok  a combination billed as its ingredients asks for the same "
          "money, under their codes, and moves no extra stock")
    return 0


def plant() -> int:
    """Send the typed amounts as they stand, which is the obvious way to
    write this feature and the one that overclaims."""
    target = ROOT / "backend" / "app" / "services" / "claim_switch.py"
    src = target.read_text(encoding="utf-8")
    anchor = "            shares = _split_evenly(amount, [c.amount for c in mine])"
    if anchor not in src:
        print("FAIL  could not plant: the ingredient split is no longer "
              "normalised here, so plant mode is testing nothing")
        return 1
    target.write_text(
        src.replace(anchor, "            shares = [float(c.amount or 0.0) for c in mine]", 1),
        encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: the ingredients asked the funder for "
              "a different figure than the medicine they stand in for")
        for l in said.splitlines():
            if l.strip().startswith("-"):
                print("     ", l.strip()[:150])
        return 0
    print("FAIL  planted fault NOT caught - this guard does not check what it "
          "claims. It said:\n" + said[:800])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
