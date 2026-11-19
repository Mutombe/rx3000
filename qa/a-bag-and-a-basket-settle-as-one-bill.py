# -*- coding: utf-8 -*-
"""One customer, one bill, one payment - and the halves stay tellable apart.

    python qa/a-bag-and-a-basket-settle-as-one-bill.py
    python qa/a-bag-and-a-basket-settle-as-one-bill.py --plant

WHAT THIS IS ABOUT

A patient collecting a script with a shortfall picks a toothbrush off a shelf
on the way to the counter. That is one person in one queue and it has to be one
bill: two sales means two receipts, two card payments and two bank charges the
pharmacy carries, and it means the day's takings carry one customer twice.

The till can now put the waiting bag on the counter, show the script as the
first line of the basket, add shop goods to it, and take the whole figure in
one press. Reported from the counter in these words:

    "when we add the item in the 'awaiting payment' so that we can add more
    till products and just bill them together, i though after pressing add
    you'd put the script on the top of the contents of the till table, it
    should be the first item, and its cost will be added to the total toageter
    ... and when done she can put the tendered bill, see change and execute"

    "and the payments and totals [Payment $0.00] should be in aggregattion of
    the rx and the produts, not just the products"

WHAT IS CHECKED, AND WHY EACH ONE IS HERE

  1. THE BILL GROWS. Adding goods to a waiting bag moves the sale's total, its
     subtotal and its tax. This is the user's sentence: a total that is "just
     the products", or just the script, is a figure somebody is charged that
     nobody read out.
  2. ONE PAYMENT COVERS BOTH HALVES, and the change comes back against the
     whole of it. Tendering 60 against a 50 bill gives 10, and nothing is left
     owed on the sale afterwards.
  3. THE HALVES STAY TELLABLE APART. The dispensed line keeps its
     `prescription_item_id` and the added line has none.

     THIS IS THE LOAD-BEARING ONE and it is the least obvious. Everything the
     front end does with a mixed bill reads that column: which lines a receipt
     may name (`print.ts`, `deviceAgent.ts`), the "Rx + shop" mark in the
     register, the From column on the sale. If goods added at the till ever
     came out carrying the script's own line id, a patient's prescription
     would be itemised on a slip handed across a counter in a shop queue,
     and nothing on screen would look wrong. See `billingMix` in howPaid.ts
     and `qa/a-bill-for-two-counters-prints-both.mjs`.
  4. A SETTLED SALE IS REFUSED. The receipt has been given and may have been
     filed with the revenue authority; adding a line to it would change a
     document somebody is holding.

The planted fault is (1) with the subtotal left where it was - so the bag
settles at the dispensary's figure, the toothbrush goes out free, and every
screen shows a bill that balances.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
#: `RX_GUARD_DB` so the plant's re-check gets a database of its own. Without
#: it the child deleted and recreated the file its parent was still holding
#: open through SQLAlchemy, which on Windows is a PermissionError at the
#: child's first line - and a plant whose re-check never runs is a plant that
#: always passes.
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-onebill.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from datetime import date                                    # noqa: E402

from app import branch_scope, models, schemas, tenancy       # noqa: E402
from app.database import Base, SessionLocal, engine          # noqa: E402
from app.routers import pos_router                           # noqa: E402
from app.services import till                                # noqa: E402

Base.metadata.create_all(engine)

#: Three builds against one scratch database, so every unique column differs.
_NTH = 0


def build():
    """A dispensary bag worth 46, unpaid, and a toothbrush on the shelf."""
    global _NTH
    _NTH += 1
    n = _NTH
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name=f"One Bill Pharmacy {n}")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        branch = models.Branch(name="Main", code=f"OB{n}", pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        branch_scope.stamp(db)

        who = models.User(username=f"cashier{n}", password_hash="x",
                          full_name="Nyaradzo Shava", role="cashier",
                          pharmacy_id=shop.id)
        patient = models.Patient(first_name="Nomsa", last_name="Moyo",
                                 pharmacy_id=shop.id)
        medicine = models.Product(name="Amoxicillin 500mg",
                                  stock_code=f"AMO500-{n}",
                                  quantity_on_hand=100, unit_price=10.0,
                                  cost_price=6.0, pharmacy_id=shop.id)
        brush = models.Product(name="Colgate toothbrush",
                               stock_code=f"BRUSH-{n}",
                               quantity_on_hand=40, unit_price=4.0,
                               cost_price=2.0, vat_rate=0.0,
                               pharmacy_id=shop.id)
        db.add_all([who, patient, medicine, brush])
        db.flush()

        # The toothbrush has to be on a batch at this branch, because
        # `_basket_onto` takes stock FEFO and a shelf figure with no batch
        # behind it is refused - which is right, and is the one thing that
        # stops a till selling stock it cannot name.
        # Dated, because a pack with no expiry on record is refused until
        # somebody reads the date off the box - which is a different guard's
        # subject and not this one's.
        db.add(models.StockBatch(product_id=brush.id, batch_number=f"B{n}",
                                 expiry_date=date(2030, 1, 31),
                                 quantity_received=40, quantity_remaining=40,
                                 unit_cost=2.0, branch_id=branch.id,
                                 pharmacy_id=shop.id))
        db.flush()

        rx = models.Prescription(patient_id=patient.id, rx_number=f"RX810{n}",
                                 status="active", pharmacy_id=shop.id)
        db.add(rx)
        db.flush()
        item = models.PrescriptionItem(prescription_id=rx.id,
                                       product_id=medicine.id, quantity=30)
        db.add(item)
        db.flush()

        # The bag as the dispensary sends it: priced, billed, nothing paid.
        sale = models.Sale(sale_number=f"INV810{n}", patient_id=patient.id,
                           subtotal=40.0, vat_amount=6.0, total=46.0,
                           status="pending", pharmacy_id=shop.id,
                           branch_id=branch.id)
        db.add(sale)
        db.flush()
        db.add(models.SaleItem(sale_id=sale.id, product_id=medicine.id,
                               prescription_item_id=item.id, quantity=30,
                               unit_price=10.0, vat_rate=0.15,
                               line_total=46.0))
        db.add(models.Dispensing(prescription_item_id=item.id, sale_id=sale.id,
                                 quantity=30, dispensed_by_id=who.id))
        db.commit()
        return db, who, sale, brush


def faults() -> list[str]:
    bad: list[str] = []

    # ---- 1 and 3: the basket goes on, and the halves stay tellable apart ---
    db, who, sale, brush = build()
    with tenancy.unscoped(), branch_scope.every_branch():
        grown = pos_router.add_to_sale(
            sale.id,
            schemas.SaleAddItems(items=[schemas.SaleItemIn(
                product_id=brush.id, quantity=1)]),
            db=db, user=who, x_step_up="")

        if abs(float(grown.total) - 50.0) > 0.005:
            bad.append(
                f"a 46.00 bag with 4.00 of shop goods added comes to "
                f"{float(grown.total):.2f}, not 50.00. The figure the cashier "
                f"reads out, tenders against and gives change from is this "
                f"one, so a bill that does not grow is money the pharmacy "
                f"does not take.")
        if abs(float(grown.subtotal) - 44.0) > 0.005:
            bad.append(
                f"the bill's subtotal is {float(grown.subtotal):.2f}, not "
                f"44.00, so the tax on it is worked out from the wrong "
                f"figure and the slip is a wrong tax invoice.")

        lines = (db.query(models.SaleItem)
                 .filter(models.SaleItem.sale_id == sale.id)
                 .order_by(models.SaleItem.id).all())
        if len(lines) != 2:
            bad.append(f"the bill carries {len(lines)} line(s), not the "
                       f"script's one and the toothbrush.")
        else:
            dispensed, added = lines
            if dispensed.prescription_item_id is None:
                bad.append(
                    "the dispensed line lost its script line, so no screen "
                    "can tell the medicine from the toothbrush and the "
                    "register cannot mark the bill as one for two counters.")
            if added.prescription_item_id is not None:
                bad.append(
                    "GOODS RUNG UP AT THE TILL CAME OUT CARRYING THE "
                    "SCRIPT'S OWN LINE. Every screen reads that column to "
                    "decide what a receipt may name, so the toothbrush would "
                    "be withheld - and worse, the test that withholds the "
                    "MEDICINES is the same one, so a slip handed over in a "
                    "shop queue would itemise somebody's prescription.")
            if added.product_id != brush.id:
                bad.append("the added line is not the product that was "
                           "scanned.")

        # ---- 2: one payment, and the change against the whole of it --------
        pos_router._settle_payment(db, sale, "cash", 60.0, 0, who)
        db.commit()
        db.refresh(sale)
        if sale.status != "paid":
            bad.append(f"after one payment the bill is {sale.status}, not "
                       f"paid, so it stays on the till's own queue with a "
                       f"customer who has already walked out.")
        if abs(float(sale.change_due) - 10.0) > 0.005:
            bad.append(
                f"60.00 tendered against a 50.00 bill gives "
                f"{float(sale.change_due):.2f} change, not 10.00. The one "
                f"figure a cashier may not be left to work out at a counter "
                f"is the one in their hand.")
        # WHAT WAS HANDED OVER, KEPT. Not read back out of the tenders: a
        # sale settled in full in cash records no tender row at all - the
        # figure and the change live on the sale, and only a PART payment
        # writes a tender, because only a part payment is asked again. So the
        # check is the sale's own pair of figures.
        if abs(float(sale.amount_tendered) - 60.0) > 0.005:
            bad.append(f"the bill records {float(sale.amount_tendered):.2f} "
                       f"as handed over, not the 60.00 the cashier typed, so "
                       f"the slip and the drawer disagree about the change.")
        if sale.status in till.STILL_OWED:
            bad.append("the bill is still on the till's own queue after being "
                       "paid in full, so the counter will be called about a "
                       "customer who has gone.")
    db.close()

    # ---- 4: a settled bill is closed ---------------------------------------
    db, who, sale, brush = build()
    with tenancy.unscoped(), branch_scope.every_branch():
        sale.status = "paid"
        db.commit()
        try:
            pos_router.add_to_sale(
                sale.id,
                schemas.SaleAddItems(items=[schemas.SaleItemIn(
                    product_id=brush.id, quantity=1)]),
                db=db, user=who, x_step_up="")
            bad.append(
                "goods were added to a bill that has already been settled. "
                "The receipt is in somebody's hand and may have been filed "
                "with the revenue authority, so this changes a document that "
                "has been given out.")
        except Exception as e:                               # noqa: BLE001
            said = str(getattr(e, "detail", e))
            if "already been settled" not in said:
                bad.append(f"a settled bill is refused with "
                           f"{said[:90]!r}, which does not say what to do "
                           f"instead.")
    db.close()
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a bag and a basket settle as one bill, the change is "
              "against the whole of it, and the two halves stay tellable "
              "apart")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with one bill for two counters\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Leave the subtotal where it was, so the bill never grows.

    The quiet one. Every screen shows a bill that balances: the line is on the
    sale, the total is the dispensary's, the payment settles it, and the
    toothbrush walks out of the shop free.

    Run as a FRESH PROCESS, because `pos_router` is imported above and
    rewriting a module this process has already imported tests nothing. See
    `a-plant-needs-a-fresh-process`.
    """
    src = ROOT / "backend" / "app" / "routers" / "pos_router.py"
    was = src.read_text(encoding="utf-8", newline="")
    good = ("    sale.subtotal = round(float(sale.subtotal or 0.0) "
            "+ added_ex, 2)")
    if good not in was:
        print("PLANT could not find the line that grows the bill.")
        return 1
    broken = was.replace(
        good, "    sale.subtotal = round(float(sale.subtotal or 0.0), 2)", 1)
    # A DATABASE OF ITS OWN, AND THIS COST AN HOUR. The child re-runs this
    # file, which deletes and recreates the scratch database at import - and
    # this process is still holding the same file open through SQLAlchemy. On
    # Windows that is a PermissionError, so the child died at its first line
    # with nothing on stdout and a non-zero exit, and "non-zero" read as
    # "caught". A plant that passes because the re-check crashed is worse than
    # no plant, so the exit code is not the test: the complaint is.
    mine = pathlib.Path(tempfile.gettempdir()) / "rx-onebill-plant.db"
    if mine.exists():
        mine.unlink()
    env = {**os.environ, "RX_GUARD_DB": str(mine),
           "DATABASE_URL": f"sqlite:///{mine.as_posix()}"}
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT),
                              env=env)
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - a bill that does not grow passed, or "
                  "the re-check never ran:")
            print((done.stdout or done.stderr)[-600:])
            return 1
        print("plant caught:")
        # The first complaint, whichever it is. Hunting for one exact sentence
        # printed nothing at all when the wording moved, which reads as a
        # plant that was caught by nothing in particular.
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print("   " + line.strip()[:150])
                break
        return 0
    finally:
        src.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
