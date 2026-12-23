"""`quantity_on_hand` is what the batches hold, however the stock got there.

THE BUG. The opening-stock import worked the total out as
`elsewhere + dated + keep` - stock at the other branches, plus the batches
HERE that somebody had dated, plus the opening batch. A batch at this branch
with no expiry and a number other than OPENING is in none of those three
terms, so it was dropped from the total in silence. The import then wrote a
"stock count" movement for the difference, which made the wrong figure look
like somebody's decision.

1,979 products at CareXpress disagreed with their own batches. 1,901 read
LOW, by 886,104 units in all, and 1,280 read zero or less over real stock -
which no screen shows as a discrepancy. It shows as "none in stock" to
somebody standing there holding the box.

WHY THE ASSERTION IS THE COLUMN AND NOT THE IMPORT. A guard on the import
would have passed every day the import was not the thing that broke it:
`realseed` sets the column with no batch at all, which left the demo tenant
with 100 products, 99 figures and NOT ONE BATCH - a prospect's till refusing
every line on the shelf it had just been shown. The invariant is what
matters, so the invariant is what is checked, against the awkward batch the
old formula could not see.
"""
import io
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
PLANT = "--plant" in sys.argv

BODY = r'''
import os, sys, tempfile, pathlib
db_path = pathlib.Path(tempfile.mkdtemp()) / "qoh.db"
os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
sys.path.insert(0, r"BACKEND_PATH")

from datetime import date
from app.database import Base, engine, job_session
from app import branch_scope, helpers, tenancy
from app.models import Branch, Pharmacy, Product, StockBatch

Base.metadata.create_all(bind=engine)
db = job_session()
shop = Pharmacy(name="Count Pharmacy"); db.add(shop); db.flush()
tenancy.set_current_pharmacy(shop.id)
here = Branch(pharmacy_id=shop.id, name="Here", code="HERE", is_default=True)
away = Branch(pharmacy_id=shop.id, name="Away", code="AWAY")
db.add_all([here, away]); db.flush()

product = Product(pharmacy_id=shop.id, name="COUNTED TABS",
                  pack_size="30", unit_price=1.0, cost_price=1.0,
                  quantity_on_hand=0, schedule=0)
db.add(product); db.flush()

# FOUR BATCHES, AND THE THIRD IS THE ONE THE OLD FORMULA COULD NOT SEE:
# at this branch, no expiry, and a batch number that is not OPENING.
db.add_all([
    StockBatch(pharmacy_id=shop.id, product_id=product.id, branch_id=away.id,
               batch_number="OPENING", quantity_received=40,
               quantity_remaining=40, status="available"),
    StockBatch(pharmacy_id=shop.id, product_id=product.id, branch_id=here.id,
               batch_number="B-DATED", expiry_date=date(2030, 1, 1),
               quantity_received=25, quantity_remaining=25,
               status="available"),
    StockBatch(pharmacy_id=shop.id, product_id=product.id, branch_id=here.id,
               batch_number="B-UNDATED", expiry_date=None,
               quantity_received=70, quantity_remaining=70,
               status="available"),
    StockBatch(pharmacy_id=shop.id, product_id=product.id, branch_id=here.id,
               batch_number="OPENING", quantity_received=15,
               quantity_remaining=15, status="available"),
])
db.commit()

SHOULD_BE = 40 + 25 + 70 + 15

with branch_scope.every_branch():
    helpers.recount_from_batches(db, [product.id])
    db.commit()
    db.refresh(product)
    got = int(product.quantity_on_hand or 0)
    batches = sum(int(b.quantity_remaining or 0) for b in
                  db.query(StockBatch)
                  .filter(StockBatch.product_id == product.id).all())

print(f"  four batches hold {batches} units "
      f"(40 away, 25 dated here, 70 UNDATED here, 15 opening here)")
print(f"  quantity_on_hand reads {got}")
if batches != SHOULD_BE:
    print(f"  SETUP FAILED: the batches hold {batches}, not {SHOULD_BE}.")
    raise SystemExit(2)
if got != SHOULD_BE:
    print(f"\n  THE FIGURE IS {got} OVER A SHELF OF {SHOULD_BE}, "
          f"{SHOULD_BE - got} UNIT(S) ADRIFT.")
    print("  A batch nobody dated, with a number that is not OPENING, is")
    print("  counted by no term of the old formula. The screen does not")
    print("  show that as a discrepancy - it shows it as none in stock.")
    raise SystemExit(1)
print("  ok: the figure is the batches, undated and unlabelled ones included")
'''


def main() -> int:
    script = BODY.replace("BACKEND_PATH", str(BACKEND).replace("\\", "\\\\"))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    target = BACKEND / "app" / "helpers.py"
    restore = None

    if PLANT:
        # THE PLANT IS THE IMPORT'S OWN ARITHMETIC, put where the derivation
        # now lives so the whole product reaches it the way it used to.
        original = io.open(target, encoding="utf-8", newline="").read()
        restore = original
        needle = "    ids = [int(p) for p in product_ids]\n    if not ids:"
        for nl in ("\n", "\r\n"):
            n = needle.replace("\n", nl)
            if original.count(n) == 1:
                planted = original.replace(n, (
                    "    from .models import Branch as _B" + nl +
                    "    ids = [int(p) for p in product_ids]" + nl +
                    "    _home = db.query(_B).filter(_B.is_default.is_(True)).first()" + nl +
                    "    _hid = _home.id if _home else None" + nl +
                    "    for _p in db.query(Product).filter(Product.id.in_(ids)).all():" + nl +
                    "        _mine = db.query(StockBatch).filter(" + nl +
                    "            StockBatch.product_id == _p.id).all()" + nl +
                    "        _else = sum(b.quantity_remaining or 0 for b in _mine" + nl +
                    "                    if b.branch_id != _hid)" + nl +
                    "        _dated = sum(b.quantity_remaining or 0 for b in _mine" + nl +
                    "                     if b.branch_id == _hid and b.expiry_date)" + nl +
                    "        _open = sum(b.quantity_remaining or 0 for b in _mine" + nl +
                    "                    if b.branch_id == _hid" + nl +
                    "                    and b.batch_number == 'OPENING')" + nl +
                    "        _p.quantity_on_hand = _else + _dated + _open" + nl +
                    "    return len(ids)" + nl +
                    "    if not ids:"), 1)
                io.open(target, "w", encoding="utf-8", newline="").write(planted)
                break
        else:
            print("  PLANT FAILED: could not find the derivation to replace.")
            return 1

    try:
        done = subprocess.run([sys.executable, "-E", "-"], input=script,
                              capture_output=True, text=True, env=env,
                              cwd=str(BACKEND), timeout=300)
    finally:
        if restore is not None:
            io.open(target, "w", encoding="utf-8", newline="").write(restore)

    out = (done.stdout or "") + (done.stderr or "")
    if PLANT:
        if "SETUP FAILED" in out or ("Traceback" in out and "ADRIFT" not in out):
            print("  PLANT INCONCLUSIVE: the run did not reach the figure.")
            print(out[-700:])
            return 1
        if done.returncode == 1 and "ADRIFT" in out:
            print("  plant caught: the old formula lost the undated batch.")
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
