"""Reversing a receipt line takes the goods off the shelf, not just the total.

THE BUG. `receiving.remove_line` reduced the batch only `if line.batch_id` -
and batch_id was not recorded at all until the flush that now precedes
`grv.line`. For every line booked before that, reversing it wrote the
movement, took the group figure down, and LEFT THE STOCK ON THE SHELF. The
branch then held goods no paperwork accounted for, the group total and the
branch total disagreed, and nothing on any screen looked wrong. 30 products
at Kwekwe drifted that way - 2,496 units, one of them holding 300 against a
net movement of nought.

RUN AGAINST THE REAL FUNCTION, NOT A READING OF IT. An earlier guard in this
suite passed over a feature that could not fire because the fixture built the
end state itself; this one books a line in through `receiving.add_line`, the
way the counter does, then reverses it and asks the shelf. On SQLite, in a
database made for this run and thrown away after.

THE LINE IS STRIPPED OF ITS batch_id BEFORE THE REVERSAL, deliberately: that
is the state the bug lives in, and a line that knows its batch was never the
broken case.
"""
import io
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
PLANT = "--plant" in sys.argv

BODY = r'''
import os, sys, tempfile, pathlib
db_path = pathlib.Path(tempfile.mkdtemp()) / "reversal.db"
os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
sys.path.insert(0, r"BACKEND_PATH")

from app.database import Base, engine, job_session
from app import models
from app.models import (Branch, GoodsReceipt, GoodsReceiptLine, Pharmacy,
                        Product, StockBatch, User)
from app.services import receiving
from app import branch_scope, tenancy

Base.metadata.create_all(bind=engine)
# `job_session`, NOT a bare `SessionLocal`. Only the wired factories hang
# `tenancy.stamp` on the session, and without it `add_line` writes its batch
# with no pharmacy_id at all - which the read filter then hides, so the shelf
# reads empty and the guard blames the code it is testing.
db = job_session()
shop = Pharmacy(name="Guard Pharmacy"); db.add(shop); db.flush()
# THE SCOPES ARE ON IN HERE TOO. Both tenancy and branch_scope hang loader
# criteria on every select, and with neither set a query narrows to rows
# belonging to nobody - which is why the line came back as None and the fault
# looked like a missing row rather than a filtered one.
tenancy.set_current_pharmacy(shop.id)
branch = Branch(pharmacy_id=shop.id, name="Guard Branch", code="GRD")
db.add(branch); db.flush()
who = User(pharmacy_id=shop.id, username="guard", password_hash="x",
           full_name="Guard Person", role="pharmacist", branch_id=branch.id)
db.add(who); db.flush()
product = Product(pharmacy_id=shop.id, name="GUARD TABS 30S",
                  pack_size="30", unit_price=10.0, cost_price=5.0,
                  quantity_on_hand=0, schedule=0)
db.add(product); db.flush()

supplier = models.Supplier(pharmacy_id=shop.id, name="Guard Supplier")
db.add(supplier); db.flush()
receipt = GoodsReceipt(pharmacy_id=shop.id, branch_id=branch.id,
                       grv_number="GRVGUARD1", invoice_number="INVGUARD1",
                       supplier_id=supplier.id, status="open",
                       received_by_id=who.id, goods_total=0.0)
db.add(receipt); db.flush()

# Booked in the way the counter books it.
receiving.add_line(db, user=who, receipt=receipt, product=product,
                   packs=4, pack_cost=5.0)
db.commit()

def shelf():
    # The branch filter is lifted to READ, so the figure is the shelf itself
    # and not the shelf as some particular reader is allowed to see it.
    with branch_scope.every_branch():
        return sum(int(b.quantity_remaining or 0) for b in db.query(StockBatch)
                   .filter(StockBatch.product_id == product.id,
                           StockBatch.branch_id == branch.id).all())

after_booking = shelf()
if after_booking <= 0:
    print(f"  SETUP FAILED: booking 4 packs put {after_booking} on the shelf, "
          f"so this guard would prove nothing.")
    raise SystemExit(2)

with branch_scope.every_branch():
    line = (db.query(GoodsReceiptLine)
            .filter(GoodsReceiptLine.receipt_id == receipt.id).first())
if line is None:
    print("  SETUP FAILED: the booked line cannot be read back, so this "
          "guard would prove nothing.")
    raise SystemExit(2)
# THE STATE THE BUG LIVES IN: a line that does not know which batch it filled.
line.batch_id = None
db.flush()

receiving.remove_line(db, user=who, receipt=receipt, line=line)
db.commit()
after_reversal = shelf()

print(f"  booked 4 packs -> shelf {after_booking}")
print(f"  reversed        -> shelf {after_reversal}")
if after_reversal != 0:
    print(f"\n  THE REVERSAL LEFT {after_reversal} UNIT(S) ON THE SHELF.")
    print("  The movement and the group figure came down and the batch did")
    print("  not, so the branch holds goods no paperwork accounts for and")
    print("  nothing on any screen looks wrong.")
    raise SystemExit(1)
print("  ok: the shelf is empty again, with no batch_id to go on")
'''


def main() -> int:
    script = BODY.replace("BACKEND_PATH", str(BACKEND).replace("\\", "\\\\"))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    restore = None
    target = BACKEND / "app" / "services" / "receiving.py"

    if PLANT:
        # THE PLANT IS THE ORIGINAL CODE: reduce the batch only when the line
        # says which one it was.
        original = io.open(target, encoding="utf-8", newline="").read()
        restore = original
        start = original.index("        taken = int(line.quantity) * product.per_pack")
        end = original.index("    receipt.goods_total = round(", start)
        planted = (original[:start] +
                   "        if line.batch_id:\n"
                   "            batch = db.query(StockBatch).filter(\n"
                   "                StockBatch.id == line.batch_id).first()\n"
                   "            if batch is not None:\n"
                   "                taken = int(line.quantity) * product.per_pack\n"
                   "                batch.quantity_remaining = max(\n"
                   "                    0, (batch.quantity_remaining or 0) - taken)\n" +
                   original[end:])
        io.open(target, "w", encoding="utf-8", newline="").write(planted)

    try:
        done = subprocess.run([sys.executable, "-E", "-"], input=script,
                              capture_output=True, text=True, env=env,
                              cwd=str(BACKEND), timeout=240)
    finally:
        if restore is not None:
            io.open(target, "w", encoding="utf-8", newline="").write(restore)

    out = (done.stdout or "") + (done.stderr or "")
    if PLANT:
        # A CRASH IS NOT A CATCH. The first run of this plant "passed" because
        # the setup raised and raising also exits 1. A plant is only caught
        # when the guard got as far as READING THE SHELF and found stock on
        # it, so the sentence it prints is the evidence, not the exit code.
        caught = ("LEFT" in out and "ON THE SHELF" in out
                  and done.returncode == 1)
        if "SETUP FAILED" in out or "Traceback" in out:
            print("  PLANT INCONCLUSIVE: the run did not reach the shelf.")
            print(out[-700:])
            return 1
        if caught:
            print("  plant caught: the original code left the stock on the "
                  "shelf, and this guard said so.")
            for line in out.strip().splitlines()[-5:]:
                print(f"    {line.strip()}")
            return 0
        print("  PLANT NOT CAUGHT. Output:")
        print(out)
        return 1

    print(out.rstrip())
    return done.returncode


if __name__ == "__main__":
    raise SystemExit(main())
