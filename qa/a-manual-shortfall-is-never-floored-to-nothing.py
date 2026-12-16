# -*- coding: utf-8 -*-
"""A manual claim records the shortfall, or refuses the figure.

`record_by_hand` computed the patient's share as `max(gross - nett, 0.0)`.
An allowance larger than the line it is against is impossible, and that
`max` turned it into a shortfall of NOTHING: the patient owed nothing, the
till asked for nothing, the result page drew blank labels, and the only
trace was a claim saying a funder had allowed more than the bill.

16 December 2026. A ZiG fund's claim was denominated in US dollars, so 770
read off the funder's screen was taken as 770.00 USD against a 30.00 sale.
max(30 - 770, 0) is nought. A patient went to the till owing nothing on a
script they owed 8.00 on.

Run: python qa/a-manual-shortfall-is-never-floored-to-nothing.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "backend" / "app" / "services" / "claims_engine.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-manual-shortfall.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from app import tenancy                                     # noqa: E402
    from app.database import Base, engine, SessionLocal         # noqa: E402
    from app.models import (Branch, ExchangeRate, Funder,       # noqa: E402
                            MedicalAid, Patient, Pharmacy, Sale,
                            SaleItem, Product, User)
    from app.services import claims_engine, currency            # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="ONE", name="Branch one"))
    db.flush()      # the branch exists before a user points at it
    db.add(User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard", role="pharmacist",
                password_hash="x", active=True))
    #: A ZiG SCHEME WITH A ZiG FUND, which is the shape production is in and
    #: the shape the fault appeared on.
    db.add(MedicalAid(id=1, name="GUARD HEALTH ZWG", scheme_code="GH",
                      currency_code="ZWG"))
    db.flush()
    #: `funder_id` is the switch's own id for the funder and is NOT
    #: NULL, so a fixture that leaves it out never reaches the test.
    db.add(Funder(id=1, funder_id=1, medical_aid_id=1,
                  name="GUARD HEALTH",
                  switch_fund_code="GHZW", switch_funder_code="GH",
                  currency_code="ZWG", active=True))
    db.add(ExchangeRate(id=1, pharmacy_id=1, currency_code="ZWG",
                        units_per_base=35.0,
                        effective_from=datetime(2026, 1, 1), source="guard"))
    db.add(Product(id=1, pharmacy_id=1, name="ENAT 400MG", active=True,
                   units_per_pack=30, cost_price=5.0))
    db.flush()
    db.add(Patient(id=1, pharmacy_id=1, first_name="A", last_name="Patient",
                   medical_aid_id=1, medical_aid_number="M1",
                   funder_fund_code="GHZW"))
    sale = Sale(id=1, pharmacy_id=1, branch_id=1, sale_number="INV1",
                patient_id=1, total=30.0, status="pending",
                currency_code="USD", created_at=datetime.utcnow())
    db.add(sale)
    db.flush()
    db.add(SaleItem(id=1, pharmacy_id=1, sale_id=1, product_id=1,
                    description="ENAT 400MG", quantity=2, unit_price=15.0,
                    line_total=30.0))
    db.commit()
    db.refresh(sale)

    out: list[str] = []
    patient = db.get(Patient, 1)
    code, rate = currency.for_a_claim(db, patient)
    if (code, rate) != ("ZWG", 35.0):
        out.append(f"the fixture's claim resolves to {code} at {rate}, not "
                   f"ZWG at 35 - the rest of this guard is about the wrong "
                   f"thing")
        return out

    # 1. THE ORDINARY CASE, IN THE FUND'S OWN MONEY.
    #    30.00 on the shelf is 1050 ZiG asked. The funder allows 770 ZiG,
    #    which is 22.00 at the till, so the patient owes 8.00.
    claim = claims_engine.record_by_hand(
        db, sale, patient, paid_by_line={"1": 770.0}, paid_currency="ZWG",
        reason="guard", by="guard")
    db.flush()
    if round(claim.amount_claimed, 2) != 1050.0:
        out.append(f"the funder was asked {claim.amount_claimed}, not the "
                   f"1050 ZiG that 30.00 comes to")
    if round(claim.amount_approved, 2) != 770.0:
        out.append(f"the allowance was recorded as {claim.amount_approved}, "
                   f"not the 770 that was typed")
    if round(claim.patient_liable, 2) != 8.0:
        out.append(f"THE SHORTFALL IS {claim.patient_liable}, NOT 8.00. A "
                   f"patient walks to the till owing nothing on a script "
                   f"they owe money on, and the result page draws blank "
                   f"labels where the figure should be.")

    #: AND THE LINE'S OWN SHARE, which is a different figure from the claim's
    #: total and is what the result page prints. The claim total is worked
    #: out from the sale; the line's comes off the line. Zeroing one leaves
    #: the other right, so a guard that reads only the total passes over a
    #: result page full of noughts.
    import json
    capture = json.loads(claim.capture_json or "{}")
    lines = capture.get("lines") or []
    if not lines:
        out.append("the claim carries no lines, so the result page has "
                   "nothing to draw")
    elif round(float(lines[0].get("patient_pays") or 0), 2) != 280.0:
        out.append(f"THE SHORTFALL IS {lines[0].get('patient_pays')} on the "
                   f"line, not the 280 ZiG that 1050 less 770 comes to. The "
                   f"result page prints this one.")

    # 2. AN ALLOWANCE LARGER THAN THE LINE IS REFUSED, NOT FLOORED.
    #    This is the fault itself: the same 770 against a claim denominated
    #    in the shop's money. It must not quietly become a nought.
    db.add(ExchangeRate(id=2, pharmacy_id=1, currency_code="ZWG",
                        units_per_base=1.0,
                        effective_from=datetime(2026, 6, 1), source="guard"))
    db.commit()
    refused = None
    try:
        claims_engine.record_by_hand(
            db, sale, patient, paid_by_line={"1": 770.0},
            paid_currency="ZWG", reason="guard", by="guard")
    except ValueError as said:
        refused = str(said)
    if refused is None:
        out.append("an allowance of 770 against a line billed at 30 was "
                   "accepted. Floored to nought it becomes a shortfall of "
                   "nothing, which is exactly the bug: the money is simply "
                   "never asked for.")
    else:
        if "770" not in refused or "30" not in refused:
            out.append(f"the refusal does not name both figures, so nobody "
                       f"at the counter can tell what to retype: {refused!r}")
    db.close()
    return out


PLANTS = [
    (ENGINE, "            if nett > gross + 0.01:",
     "            if False:",
     "an impossible allowance is floored to nothing again",
     "was accepted"),
    (ENGINE, "            pays = round(max(gross - nett, 0.0), 2)",
     "            pays = 0.0",
     "the shortfall stops being worked out at all",
     "THE SHORTFALL IS"),
    (ENGINE, "    theirs = (allowed if rate == 1.0\n"
             "              else currency.to_base(allowed, code, rate))",
     "    theirs = allowed",
     "the allowance stops coming back across the rate",
     "THE SHORTFALL IS"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: a manual claim records the shortfall in the till's "
              "money, and refuses a figure that cannot be true.")
    raise SystemExit(1 if problems else 0)
