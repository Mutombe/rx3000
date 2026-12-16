# -*- coding: utf-8 -*-
"""The medicines that went to the till are on the result page as well.

WHAT WAS MISSING

A script is not all-or-nothing. At the pay-and-dispense step the dispenser
unticks the lines going straight to the till and claims the rest - and the
result page then listed only the rest. Four medicines out of six, with
nothing to say the other two existed, on the page whose whole job is to
answer "what happened to this script". The counter held the missing ones in
their head while reading a figure off the screen to a patient.

And a dispensing with NO aid on it got a list of medicine and quantity with
no money at all, so the one question a patient actually asks at the counter -
what does each of these cost - was answered by the receipt and nowhere on the
screen.

WHAT HOLDS IT NOW

`claim_capture.cash_lines` puts them on the claim result under a band of
their own, and `dispensing_router.dispensings_for_sale` carries each line's
own money so the cash result can draw the same table. Both say "Cash" on the
row and "Full" in the column that asks what the patient pays.

THE TWO RULES THAT MATTER MORE THAN THE LAYOUT

  * a medicine is on exactly ONE side. `claimable_lines` decides, and this
    asks it rather than repeating its rule - the two disagreeing would put a
    medicine on both halves of the page or on neither.
  * a line never dispensed is on NEITHER. It was not handed over, so it is on
    nobody's bill, and a result claiming the patient owes for it would be
    wrong in the expensive direction.

Run: python qa/a-cash-line-is-on-the-result-too.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAPTURE = ROOT / "backend" / "app" / "services" / "claim_capture.py"
DISPENSING = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"
CLAIM_UI = ROOT / "frontend" / "src" / "components" / "ClaimCapture.tsx"
CASH_UI = ROOT / "frontend" / "src" / "components" / "HandedOver.tsx"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-cash-line-on-the-result.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def _behaviour() -> list[str]:
    from app import tenancy                                       # noqa: E402
    from app.database import Base, engine, SessionLocal           # noqa: E402
    from app.models import (Branch, Patient, Pharmacy, Prescription,  # noqa: E402
                            PrescriptionItem, Product, Sale, SaleItem,
                            User)
    from app.services import claim_capture, claims_engine         # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="GRD", name="Guard Branch"))
    db.flush()
    user = User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard Dispenser", role="pharmacist",
                password_hash="x", active=True)
    db.add(user)
    names = ["ON THE AID", "TAKEN OFF THE AID", "NEVER HANDED OVER"]
    made = []
    for n, name in enumerate(names, start=1):
        p = Product(id=n, pharmacy_id=1, name=f"GUARD {name}", unit_price=10.0,
                    quantity_on_hand=50, schedule=2)
        db.add(p); made.append(p)
    patient = Patient(id=1, pharmacy_id=1, first_name="Guard",
                      last_name="Patient")
    db.add(patient); db.flush()
    rx = Prescription(id=1, pharmacy_id=1, patient_id=1, status="active",
                      rx_number="RXGUARDC", date_prescribed=date.today(),
                      notes="")
    db.add(rx); db.flush()
    flags = [(False, False), (True, False), (False, True)]
    sale = Sale(sale_number="GRDCASH1", patient_id=1, pharmacy_id=1,
                branch_id=1, cashier_id=1, subtotal=30.0, vat_amount=0.0,
                total=30.0, status="pending", payment_method="medical_aid",
                agreed_payment="medical_aid", currency_code="USD")
    db.add(sale); db.flush()
    for n, (product, (no_claim, undone)) in enumerate(zip(made, flags),
                                                      start=1):
        line = PrescriptionItem(id=n, prescription_id=1,
                                product_id=product.id, quantity=1,
                                repeats_allowed=0, repeats_used=0,
                                icd10_code="Z76.9", no_claim=no_claim,
                                not_dispensed=undone)
        db.add(line); db.flush()
        db.add(SaleItem(sale_id=sale.id, product_id=product.id,
                        prescription_item_id=line.id, quantity=1,
                        unit_price=10.0, line_total=10.0, vat_rate=0.0,
                        description=product.name))
    db.commit()
    db.refresh(sale)

    out: list[str] = []
    cash = claim_capture.cash_lines(db, sale)
    said = {row["description"] for row in cash}
    claimed = {item.description
               for item in claims_engine.claimable_lines(sale)}

    if "GUARD TAKEN OFF THE AID" not in said:
        out.append(f"a line the dispenser took off the aid is not on the "
                   f"result at all - the page lists the claim and says "
                   f"nothing about the rest of the bill. Cash lines found: "
                   f"{sorted(said)}")
    if "GUARD NEVER HANDED OVER" in said:
        out.append("a line that was never dispensed is being shown as cash, "
                   "so the result says the patient owes for a medicine they "
                   "were not given")
    if said & claimed:
        out.append(f"{sorted(said & claimed)} is on BOTH halves of the "
                   f"result - claimed from the funder and charged to the "
                   f"patient. `claimable_lines` is the one place that "
                   f"decides, and this no longer asks it.")
    for row in cash:
        if row.get("gross") is None or not row.get("reason"):
            out.append(f"a cash line carries no money or no reason for being "
                       f"cash: {row}")
        if abs(float(row.get("gross") or 0) - 10.0) > 0.01:
            out.append(f"a cash line's money is not the sale's own figure: "
                       f"{row.get('gross')} instead of 10.00")
    db.close()
    return out


def faults() -> list[str]:
    out: list[str] = []

    capture = _read(CAPTURE)
    if '"cash_lines": cash_lines(db, sale)' not in capture:
        out.append("the claim result no longer carries its cash lines, so a "
                   "script part on the aid lists only half of itself")
    if '"cash_currency": _currency.base_code()' not in capture:
        out.append("the cash lines travel without the money they are counted "
                   "in, so on a ZiG fund the screen labels a till figure with "
                   "the fund's code")

    dispensing = _read(DISPENSING)
    if '"gross": round(money.get(d.prescription_item_id, 0.0), 2)' \
            not in dispensing:
        out.append("the cash result's lines carry no money, so a dispensing "
                   "with no aid on it shows what was handed over and not what "
                   "any of it costs")

    claim_ui = _read(CLAIM_UI)
    for want, why in (("cap-cash-head", "the band that separates them from "
                                        "the claim's own lines"),
                      ("capture.cash_lines ?? []", "the rows themselves"),
                      ("<b>Full</b>", "what the patient pays on them")):
        if want not in claim_ui:
            out.append(f"the claim result does not draw {why} ({want})")
    # THE BAND'S OWN CONDITION, not the words anywhere in the file. Checking
    # for "cash.length > 0" passed while the band had been switched off,
    # because the same test also rules the patient column and the table.
    if "            {cash.length > 0 && (" not in claim_ui:
        out.append("the claim result does not draw the band over its cash "
                   "rows, so they read as claim lines the funder happened to "
                   "say nothing about - which is a different and much worse "
                   "fact")
    if "(capture.lines.length > 0 || cash.length > 0)" not in claim_ui:
        out.append("the claim result's table is still ruled only by the "
                   "claim's own lines, so a result that is all cash draws "
                   "nothing")

    cash_ui = _read(CASH_UI)
    for want, why in (("cap-line-verdict is-cash", "the Cash word on each row"),
                      ("<b>Full</b>", "what the patient pays"),
                      ("dt cap-lines is-ours handed-lines",
                       "the claim result's own table, so the two line up")):
        if want not in cash_ui:
            out.append(f"the cash result does not draw {why} ({want})")

    out.extend(_behaviour())
    return out


PLANTS = [
    (CAPTURE,
     '        "cash_lines": cash_lines(db, sale),',
     '        "cash_lines": [],',
     "the claim result stops carrying its cash lines",
     "lists only half of itself"),
    (CAPTURE,
     '''        if flags.get("not_dispensed"):''',
     '''        if False:''',
     "a medicine that was never handed over is billed to the patient",
     "were not given"),
    (CAPTURE,
     "        if id(item) in claimed:\n            continue",
     "        if False:\n            continue",
     "a claimed medicine is shown as cash as well",
     "on BOTH halves"),
    (DISPENSING,
     '            "gross": round(money.get(d.prescription_item_id, 0.0), 2),',
     "",
     "the cash result's lines lose their money",
     "not what any of it costs"),
    (CLAIM_UI,
     "            {cash.length > 0 && (",
     "            {false && (",
     "the band over the cash rows goes",
     "does not draw the band"),
    (CASH_UI,
     '                {anyMoney && <td className="num"><b>Full</b></td>}',
     '                {anyMoney && <td className="num" />}',
     "the cash result stops saying the patient pays in full",
     "does not draw what the patient pays"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original:
            for a, b in (("\n", "\r\n"), ("\r\n", "\n")):
                if needle.replace(a, b) in original:
                    needle, hurt = needle.replace(a, b), hurt.replace(a, b)
                    break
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
        print("PASS: the medicines that went to the till are on the result "
              "page, on exactly one side of it, with what they cost and who "
              "pays for them.")
    raise SystemExit(1 if problems else 0)
