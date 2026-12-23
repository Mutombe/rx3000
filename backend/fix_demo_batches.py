"""Give the demo tenant batches behind the figures it is showing.

THE DEMO SELLS FROM A NUMBER WITH NOTHING UNDER IT. 100 products, 99 of them
carrying a `quantity_on_hand`, and NOT ONE STOCK BATCH. `realseed` sets the
column directly and never writes a batch, so the inventory page shows a
shelf and the till refuses every line on it - exactly the fault a pharmacist
reported at Kwekwe this week, except here it is the first thing a prospect
would try.

Zeroing the column to agree with the batches would be consistent and would
empty the shop. The figures are the intent, so the batches are written to
match them instead.

SPREAD ACROSS THE BRANCHES, in the shares the tenant was built with, because
a demo where every branch but one is empty teaches the wrong thing about
what branches do. Head office holds none, as it holds no stock in the sales
either.

    python -E fix_demo_batches.py
    python -E fix_demo_batches.py --write
"""
import io
import os
import sys
from datetime import date, timedelta

WRITE = "--write" in sys.argv
PHARMACY = 10
#: The shares the tenant's sales were built with.
SHARES = {"CBD": 0.38, "AVN": 0.24, "BYO": 0.19, "MUT": 0.11, "GWE": 0.08}


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                    # noqa: E402

from app import branch_scope, helpers, tenancy                 # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import Branch, Product, StockBatch             # noqa: E402

FINGERPRINT = text("""
  select coalesce(sum(quantity_remaining),0), count(*)
    from stock_batches where pharmacy_id <> :p
""")


def main() -> int:
    db = job_session()
    tenancy.set_current_pharmacy(PHARMACY)
    try:
        with branch_scope.every_branch():
            before = db.execute(FINGERPRINT, {"p": PHARMACY}).first()
            branches = {b.code: b for b in db.query(Branch)
                        .filter(Branch.pharmacy_id == PHARMACY).all()}
            missing = [c for c in SHARES if c not in branches]
            if missing:
                raise SystemExit(f"No such branch(es): {missing}")
            if db.query(StockBatch).filter(
                    StockBatch.pharmacy_id == PHARMACY).count():
                raise SystemExit(
                    "This tenant already holds batches. Written once only, "
                    "so a second run cannot double the shelf.")

            products = (db.query(Product)
                        .filter(Product.pharmacy_id == PHARMACY,
                                Product.quantity_on_hand > 0).all())
            expiry = date.today() + timedelta(days=550)
            made = units = 0
            for product in products:
                total = int(product.quantity_on_hand or 0)
                left = total
                codes = list(SHARES)
                for at, code in enumerate(codes):
                    # The last branch takes the remainder, so the batches sum
                    # to the figure exactly rather than to a rounding of it.
                    take = (left if at == len(codes) - 1
                            else int(round(total * SHARES[code])))
                    take = max(0, min(take, left))
                    if take <= 0:
                        continue
                    if WRITE:
                        db.add(StockBatch(
                            pharmacy_id=PHARMACY, product_id=product.id,
                            branch_id=branches[code].id,
                            batch_number="OPENING", expiry_date=expiry,
                            quantity_received=take, quantity_remaining=take,
                            unit_cost=round(product.cost_price or 0, 4),
                            status="available",
                            reference="demonstration opening stock"))
                    made += 1
                    units += take
                    left -= take
            print(f"\n  {len(products)} product(s) -> {made} batch(es), "
                  f"{units:,} units across {len(SHARES)} branches")
            if not WRITE:
                print("  Nothing written. Pass --write.\n")
                return 0
            db.flush()
            helpers.recount_from_batches(db, [p.id for p in products])
            db.commit()
            after = db.execute(FINGERPRINT, {"p": PHARMACY}).first()
            print(f"  other pharmacies: {before[1]:,} batches / "
                  f"{before[0]:,} units before, {after[1]:,} / {after[0]:,} "
                  f"after - {'unchanged' if before == after else 'CHANGED'}")
            bad = db.execute(text("""
              with shelf as (select product_id, sum(quantity_remaining) u
                               from stock_batches where pharmacy_id=:p group by 1)
              select count(*) from products p left join shelf
                     on shelf.product_id=p.id
               where p.pharmacy_id=:p
                 and coalesce(p.quantity_on_hand,0) <> coalesce(shelf.u,0)
            """), {"p": PHARMACY}).scalar()
            print(f"  {bad} product(s) still disagree with their batches")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
