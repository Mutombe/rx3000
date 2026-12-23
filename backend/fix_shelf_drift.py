"""Bring Kwekwe's shelf back to what its movements say it holds.

WHY THERE IS A DRIFT. `receiving.remove_line` only reduced the BATCH when
the line recorded which batch it had filled, and `batch_id` was not being
written at all until today. So every reversal of an older line wrote its
movement, took the group figure down, and left the stock on the shelf. 30
products at Kwekwe ended up holding more than was ever moved in - one of
them 300 units against a net movement of nought.

The code is fixed; this corrects what the old code left behind.

THE MOVEMENTS ARE THE TRUTH, NOT THE BATCHES. Every receive and every
reversal wrote `quantity_delta` in units through the same path, and Kwekwe
has dispensed nothing and sold nothing since it opened - so the net of its
movements is exactly what should be on its shelf. Where the batches hold
more, the surplus is phantom stock from a reversal that never reached them.

NEWEST FIRST, for the same reason the fix uses that order: the surplus was
put there by the most recent booking.

    python -E fix_shelf_drift.py
    python -E fix_shelf_drift.py --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv
BRANCH = 12


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                    # noqa: E402

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import Product, StockBatch                     # noqa: E402

DRIFT = text("""
  with moved as (
    select product_id, sum(quantity_delta) units from stock_movements
     where pharmacy_id = 5 and branch_id = :b group by product_id),
  shelf as (
    select product_id, sum(quantity_remaining) units from stock_batches
     where pharmacy_id = 5 and branch_id = :b group by product_id)
  select shelf.product_id, coalesce(moved.units,0) moved, shelf.units shelf
    from shelf left join moved on moved.product_id = shelf.product_id
   where shelf.units <> coalesce(moved.units, 0)
   order by shelf.units - coalesce(moved.units,0) desc
""")


def main() -> int:
    db = job_session()
    tenancy.set_current_pharmacy(5)
    try:
        with branch_scope.every_branch():
            rows = db.execute(DRIFT, {"b": BRANCH}).all()
            surplus = [r for r in rows if r[2] > r[1]]
            short = [r for r in rows if r[2] < r[1]]
            print(f"\n  {len(rows)} product(s) adrift: {len(surplus)} holding "
                  f"a surplus, {len(short)} holding less than was moved in")
            if short:
                print("\n  LEFT ALONE - a shelf holding LESS than its "
                      "movements is a different question and not this "
                      "script's to answer:")
                for pid, moved, shelf in short:
                    name = db.get(Product, pid).name
                    print(f"    {pid:>6} {name[:40]:42s} moved={moved} "
                          f"shelf={shelf}")
            total = sum(r[2] - r[1] for r in surplus)
            print(f"\n  {total:,} phantom unit(s) to take off\n")
            for pid, moved, shelf in surplus:
                product = db.get(Product, pid)
                extra = int(shelf) - int(moved)
                print(f"    {product.name[:40]:42s} {shelf:>6} -> {moved:>6}"
                      f"  (-{extra})")
                if not WRITE:
                    continue
                left = extra
                for batch in (db.query(StockBatch)
                              .filter(StockBatch.product_id == pid,
                                      StockBatch.branch_id == BRANCH,
                                      StockBatch.quantity_remaining > 0)
                              .order_by(StockBatch.id.desc()).all()):
                    if left <= 0:
                        break
                    off = min(left, int(batch.quantity_remaining or 0))
                    batch.quantity_remaining = (
                        int(batch.quantity_remaining or 0) - off)
                    left -= off
                if left > 0:
                    print(f"      {left} could not be taken off any batch")
            if WRITE:
                db.commit()
                again = db.execute(DRIFT, {"b": BRANCH}).all()
                print(f"\n  written. {len(again)} product(s) still adrift "
                      f"(the {len(short)} holding less are expected here)")
            else:
                print("\n  Nothing written. Pass --write.\n")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
