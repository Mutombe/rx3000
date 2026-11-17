# -*- coding: utf-8 -*-
"""The patient said no, and nothing is left claiming they said yes.

WHAT THIS IS ABOUT

The scheme pays what the scheme pays, the shortfall comes back larger than the
patient expected, and they walk away at the counter. The bag never left. Until
`services/non_dispense` there was no way to say so, and the consequences were
all silent: the sale sat in Awaiting payment for ever, the stock stayed off the
shelf, and a claim stood against a patient who took nothing.

So this guard asserts the four things that have to be true together afterwards,
and refuses to accept any three of them:

    the sale is void              - the till's own queue filters on
                                    `till.STILL_OWED`, so this is what makes
                                    the bag stop being collectable
    the stock is back             - counted on the product, not inferred from
                                    a movement row
    the claim is cancelled        - locally; the funder is a separate act and
                                    the plan says so
    the dispensing is gone        - removed, not flagged. Medicine that never
                                    left the counter did not go out, and a row
                                    saying otherwise would put a supply into
                                    the register and the will-call shelf.

AND THE TRAIL SURVIVES ALL OF IT. The dispensing row is deleted; the
`ScriptChange` naming the script, the figure refused and the person is what
stands in its place, and it is the whole safety of the feature.

THE TWO REFUSALS ARE TESTED TOO, because a route that cannot say no is a
route that turns a paid sale into a free one: money taken makes this a refund,
and a collected bag makes it a return.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-nondispense.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy               # noqa: E402
from app.database import Base, SessionLocal, engine         # noqa: E402
from app.services import non_dispense, till                 # noqa: E402

Base.metadata.create_all(engine)


#: `build` runs three times against one scratch database - once for the act
#: and once for each refusal - so every unique column has to differ. One
#: counter rather than three hand-written sets, because a copied fixture with
#: one name changed is how a guard comes to test the same row twice.
_NTH = 0


def build():
    """One shop, one patient, one script dispensed and billed but unpaid."""
    global _NTH
    _NTH += 1
    n = _NTH
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name=f"Guard Pharmacy {n}")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        branch = models.Branch(name="Main", code=f"MAIN{n}",
                               pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        branch_scope.stamp(db)

        who = models.User(username=f"vanessa{n}", password_hash="x",
                          full_name="Vanessa Chirwa", role="pharmacist",
                          pharmacy_id=shop.id)
        aid = models.MedicalAid(name="Generation Health",
                                scheme_code=f"GEN{n}")
        patient = models.Patient(first_name="Tendai", last_name="Moyo",
                                 pharmacy_id=shop.id)
        product = models.Product(name="Atorvastatin 20mg",
                                 stock_code=f"ATO20-{n}",
                                 quantity_on_hand=100, unit_price=10.0,
                                 cost_price=6.0, pharmacy_id=shop.id)
        db.add_all([who, aid, patient, product])
        db.flush()

        rx = models.Prescription(patient_id=patient.id, rx_number=f"RX9000{n}",
                                 status="active", pharmacy_id=shop.id)
        db.add(rx)
        db.flush()
        item = models.PrescriptionItem(prescription_id=rx.id,
                                       product_id=product.id, quantity=30,
                                       repeats_allowed=2, repeats_used=1)
        db.add(item)
        db.flush()

        sale = models.Sale(sale_number=f"INV9000{n}", patient_id=patient.id,
                           subtotal=40.0, vat_amount=6.0, total=46.0,
                           status="pending", pharmacy_id=shop.id,
                           branch_id=branch.id)
        db.add(sale)
        db.flush()
        db.add(models.SaleItem(sale_id=sale.id, product_id=product.id,
                               prescription_item_id=item.id, quantity=30,
                               unit_price=10.0, line_total=46.0))
        # The shelf is down by what went out, which is the state a dispensing
        # leaves. Set here rather than moved, because this guard is about
        # putting it back, not about how it came off.
        product.quantity_on_hand = 70
        claim = models.Claim(sale_id=sale.id, medical_aid_id=aid.id,
                             patient_id=patient.id,
                             claim_number=f"CLM9000{n}", status="approved",
                             amount_claimed=46.0, amount_approved=23.0,
                             patient_liable=23.0, pharmacy_id=shop.id)
        db.add(claim)
        db.flush()
        d = models.Dispensing(prescription_item_id=item.id, quantity=30,
                              dispensed_by_id=who.id, sale_id=sale.id,
                              is_repeat=True, pharmacy_id=shop.id)
        db.add(d)
        db.commit()
        return {"db": db, "shop": shop.id, "user": who.id, "dispensing": d.id,
                "sale": sale.id, "product": product.id, "item": item.id,
                "rx": rx.id}


def faults() -> list[str]:
    bad: list[str] = []
    state = build()
    db = state["db"]
    with tenancy.unscoped(), branch_scope.every_branch():
        d = db.get(models.Dispensing, state["dispensing"])

        # --- what the plan says, before anything is written ---------------
        plan = non_dispense.plan(db, d)
        if round(plan["patient_owes"], 2) != 23.0:
            bad.append(f"the plan says the patient owes {plan['patient_owes']}, "
                       "and the claim left 23.00")
        if len(plan["lines"]) != 1:
            bad.append(f"the plan found {len(plan['lines'])} lines on a bag "
                       "with one")
        if not plan["scripts"]:
            bad.append("the plan named no script, so the dialog cannot say "
                       "what is being cancelled")

        before = db.get(models.Product, state["product"]).quantity_on_hand

        # --- and what it does ---------------------------------------------
        result = non_dispense.apply(db, d, reason="Would not pay the gap",
                                    cancel_script=True,
                                    user_id=state["user"])
        db.commit()

        sale = db.get(models.Sale, state["sale"])
        if sale.status != "void":
            bad.append(f"the sale is {sale.status} and not void, so it is "
                       "still in the till's queue")
        if sale.status in till.STILL_OWED:
            bad.append("the sale still counts as owed, which is the whole "
                       "fault this exists to clear")
        after = db.get(models.Product, state["product"]).quantity_on_hand
        if after <= before:
            bad.append(f"the shelf went from {before} to {after}: the stock "
                       "did not come back")
        claim = db.query(models.Claim).filter(
            models.Claim.sale_id == state["sale"]).first()
        if claim is not None and claim.status not in ("reversed", "cancelled"):
            bad.append(f"the claim is still {claim.status} against a patient "
                       "who took nothing")
        if db.get(models.Dispensing, state["dispensing"]) is not None:
            bad.append("the dispensing is still there, so the will-call shelf "
                       "and the register still show a supply that never left")

        # --- the trail, which is what stands instead of the row -----------
        trail = (db.query(models.ScriptChange)
                 .filter(models.ScriptChange.prescription_id == state["rx"])
                 .all())
        if not any(t.field == "not dispensed" for t in trail):
            bad.append("nothing was written to the script's trail, so the "
                       "dispensing was removed and left no record at all")
        elif not any("23.00" in (t.old_value or "") for t in trail):
            bad.append("the trail does not say what figure was refused, "
                       "which is the reason anybody reads it")

        rx = db.get(models.Prescription, state["rx"])
        if rx.status != "cancelled":
            bad.append(f"the script is {rx.status} after being cancelled")
        item = db.get(models.PrescriptionItem, state["item"])
        if item.repeats_used != 0:
            bad.append(f"the repeat was not given back: repeats_used is "
                       f"{item.repeats_used} and the dispensing that used it "
                       "is gone")
        if not result.get("said"):
            bad.append("nothing was said back, so the screen has no sentence "
                       "to show")

    # --- the two refusals -------------------------------------------------
    paid = build()
    with tenancy.unscoped(), branch_scope.every_branch():
        pdb = paid["db"]
        sale = pdb.get(models.Sale, paid["sale"])
        sale.status = "paid"
        pdb.commit()
        try:
            non_dispense.plan(pdb, pdb.get(models.Dispensing,
                                           paid["dispensing"]))
            bad.append("a sale that has been paid for was allowed through, "
                       "which turns a refund into a free bag")
        except non_dispense.CannotCancel as exc:
            if "return" not in str(exc).lower():
                bad.append("the refusal on a paid sale does not say which "
                           "route to use instead")
        pdb.close()

    taken = build()
    with tenancy.unscoped(), branch_scope.every_branch():
        tdb = taken["db"]
        from datetime import datetime
        row = tdb.get(models.Dispensing, taken["dispensing"])
        row.collected_at = datetime.utcnow()
        tdb.commit()
        try:
            non_dispense.plan(tdb, row)
            bad.append("a bag that has been collected was allowed through: "
                       "the medicine left and the register says so")
        except non_dispense.CannotCancel:
            pass
        tdb.close()

    db.close()
    return bad


# ---------------------------------------------------------------- the plants
PLANTS = {
    "the sale is left pending": (
        "backend/app/services/non_dispense.py",
        '    sale.status = "void"',
        '    sale.status = sale.status',
    ),
    "the stock is not put back": (
        "backend/app/services/non_dispense.py",
        '    helpers.return_sale_stock(db, sale, user_id,\n'
        '                              reference=f"NOT DISPENSED {sale.sale_number}")',
        '    pass',
    ),
    "the dispensing is kept instead of removed": (
        "backend/app/services/non_dispense.py",
        "        db.delete(row)",
        "        pass",
    ),
    "the repeat is not given back": (
        "backend/app/services/non_dispense.py",
        "            if row.is_repeat and (item.repeats_used or 0) > 0:\n"
        "                item.repeats_used -= 1",
        "            pass",
    ),
    "a paid sale is let through": (
        "backend/app/services/non_dispense.py",
        "    if sale.status not in NOT_YET_PAID or taken > 0.005:",
        "    if False:",
    ),
    "a collected bag is let through": (
        "backend/app/services/non_dispense.py",
        "    gone = [d for d in rows if d.collected_at]",
        "    gone = []",
    ),
    "nothing is written to the trail": (
        "backend/app/services/non_dispense.py",
        "        db.add(ScriptChange(",
        "        _ = (lambda **kw: None)(",
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a bag nobody paid for cannot be withdrawn cleanly")
        for line in bad:
            print(f"  - {line}")
        return 1
    print("ok   a withdrawn bag leaves no sale, no claim, no supply "
          "and a trail")
    return 0


def plant() -> int:
    """Break it on purpose, in a fresh process, and check the guard catches it."""
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8")
        if text.count(old) != 1:
            print(f"  ?? {name}: the line to break was not found once")
            missed.append(name)
            continue
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        try:
            # A FRESH PROCESS. This one has already imported the module, so
            # rewriting the file here would test nothing at all.
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
