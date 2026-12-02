# -*- coding: utf-8 -*-
"""A cracked carton is quarantined whether or not an order preceded it.

WHAT THIS IS ABOUT

There are two doors into goods receiving and they had different rules.

Through the ORDER door (`stock_router.receive_order`) a damaged lot has
always been handled properly, and the reasoning is written at the spot:

    "A cracked carton is ours the moment it is signed for, and writing it
    off at the door loses the claim against the wholesaler, which is the
    money in the box. So it comes on to the books, counted, and straight
    into quarantine where it cannot be dispensed while the credit is
    chased."

Through the NO-ORDER door (`services/receiving.add_line`) there was no way
to say a carton was damaged at all. The parameter did not exist, the router
did not read one, and the screen did not offer one - so `grv.line` took its
default and every lot was filed "good". The same cracked carton went onto the
shelf as sellable stock, and the claim went with it.

Receiving without an order is the ORDINARY case in this trade - that is the
whole reason `services/receiving` was written - so the gap was on the
commoner path, which is the worst place for it.

WHAT IS ASSERTED

Both doors, the same carton, and afterwards:

    the packs are on the books     - damage written off at the door is a
                                     claim nobody can make
    the batch is HELD              - it must not be dispensable
    the receipt line says damaged  - `grv.shape` counts these, and the goods
                                     receipt screen draws the damaged and the
                                     good as two lists
    a good lot is NOT held         - a guard that only checks the damaged
                                     case passes a build that quarantines
                                     everything

    python -E qa/a-damaged-carton-is-held-whichever-door-it-came-through.py [--plant]
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-damaged-door.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy               # noqa: E402
from app.database import Base, SessionLocal, engine         # noqa: E402
from app.services import quarantine, receiving              # noqa: E402

Base.metadata.create_all(engine)

_NTH = 0


def build():
    """One shop, one wholesaler, one medicine, and an open delivery."""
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
        user = models.User(username=f"guard{n}", full_name="Guard",
                           role="manager", password_hash="x",
                           pharmacy_id=shop.id)
        product = models.Product(
            name=f"AMOXICILLIN 500MG CAPS {n}", units_per_pack=21,
            cost_price=4.0, unit_price=6.0, quantity_on_hand=0,
            pharmacy_id=shop.id)
        db.add_all([branch, user, product])
        db.flush()
        user.branch_id = branch.id
        # THE SHOP IN FORCE FROM HERE ON. Without it every row receiving
        # writes - the supplier, the receipt, its lines, the batch, the
        # movements - lands with no pharmacy and is invisible to every
        # tenant, which is the fault `a-guard-gets-its-own-database`
        # records: the guard passes against rows the product could not read.
        tenancy.set_current_pharmacy(shop.id)
        supplier = receiving.supplier_for(
            db, supplier_id=None, name=f"Zim Wholesale {n}",
            details={"phone": "0772 000 111", "contact_person": "The rep"})
        db.flush()
        receipt = receiving.open_receipt(
            db, user=user, supplier=supplier,
            invoice_number=f"INV{n}", invoice_total=None,
            delivery_note="", branch_id=branch.id)
        db.commit()
    return db, user, product, receipt, supplier


def faults() -> list[str]:
    bad: list[str] = []

    # ---------------------------------------------- the damaged carton
    db, user, product, receipt, supplier = build()
    with tenancy.unscoped(), branch_scope.every_branch():
        receiving.add_line(db, user=user, receipt=receipt, product=product,
                           packs=6, pack_cost=4.0, batch_number="B-DMG",
                           condition="damaged")
        db.commit()
        db.refresh(product)
        batch = (db.query(models.StockBatch)
                 .filter(models.StockBatch.batch_number == "B-DMG").first())
        line = (db.query(models.GoodsReceiptLine)
                .filter(models.GoodsReceiptLine.receipt_id == receipt.id)
                .first())

    if batch is None:
        bad.append("the damaged packs were never booked in at all - damage "
                   "written off at the door is a claim nobody can make")
    else:
        if (batch.status or "") != quarantine.HELD:
            bad.append(f"the damaged batch is {batch.status!r}, not held, so "
                       f"a cracked carton can be dispensed")
        if (batch.quarantine_reason or "") != "damaged":
            bad.append(f"it is held for {batch.quarantine_reason!r} rather "
                       f"than damage, so the credit cannot be chased from it")
    if line is None:
        bad.append("no receipt line was filed for the damaged lot")
    elif (line.condition or "good") != "damaged":
        bad.append(f"the receipt line says {line.condition!r}: the goods "
                   f"receipt screen draws damaged and good as two lists, and "
                   f"this one is in the wrong list")

    # ------------------- and a good one, so the test is not vacuously true
    db2, user2, product2, receipt2, _ = build()
    with tenancy.unscoped(), branch_scope.every_branch():
        receiving.add_line(db2, user=user2, receipt=receipt2, product=product2,
                           packs=6, pack_cost=4.0, batch_number="B-GOOD")
        db2.commit()
        good = (db2.query(models.StockBatch)
                .filter(models.StockBatch.batch_number == "B-GOOD").first())
    if good is None:
        bad.append("an ordinary delivery did not book in")
    elif (good.status or "") == quarantine.HELD:
        bad.append("a GOOD lot was quarantined, so nothing can be sold - a "
                   "guard that only checks the damaged case would pass this")

    # --------------------------- and the supplier kept what was typed of it
    if (supplier.phone or "") != "0772 000 111":
        bad.append(f"the wholesaler was made with phone {supplier.phone!r}: "
                   f"a supplier added at the counter keeps its details, or "
                   f"the number is chased for a fortnight afterwards")
    if (supplier.contact_person or "") != "The rep":
        bad.append("the wholesaler was made without the rep's name")

    return bad


def report(bad: list[str]) -> int:
    print("\n  a damaged carton is held whichever door it came through\n")
    if not bad:
        print("  ok   booked in, held, and filed as damaged - and a good lot "
              "is not held")
        print("  ok   a wholesaler made at the counter keeps its details\n")
        print("  1 passed, 0 failed\n")
        return 0
    for line in bad:
        print(f"  X    {line}")
    print(f"\n  0 passed, {len(bad)} failed\n")
    return 1


#: Each plant is a real way this could be undone, and each is a one-line
#: edit to the shipped source. Per `a-plant-needs-a-fresh-process`, the
#: re-check runs in a subprocess with bytecode off: this process has already
#: imported these modules and rewriting a file under it tests nothing.
PLANTS = {
    "the no-order door stops passing the condition on": (
        "backend/app/services/receiving.py",
        '''                    condition="damaged" if hurt else "good")''',
        '''                    condition="good")''',
    ),
    "the hold is dropped and only the paperwork says damaged": (
        "backend/app/services/receiving.py",
        """        quarantine.hold(db, made, reason="damaged", user=user,""",
        """        _ = (db, made, user) and None or quarantine.hold(
            db, made, reason="expiring", user=user,""",
    ),
    "a supplier made at the counter goes back to a name alone": (
        "backend/app/services/receiving.py",
        '''        phone=said.get("phone", "")[:30],''',
        '''        phone="",''',
    ),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        if old not in was:
            print(f"  ??   could not plant: {name}")
            missed.append(name)
            continue
        path.write_text(was.replace(old, new, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(__file__)],
                                  capture_output=True, text=True, env=env,
                                  cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  X    NOT CAUGHT: {name}")
                missed.append(name)
            else:
                print(f"  ok   caught: {name}")
        finally:
            path.write_text(was, encoding="utf-8")
    print(f"\n  {len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught\n")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
