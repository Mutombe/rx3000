"""How far `products.quantity_on_hand` has drifted from the batches.

The column is documented as the pharmacy's dispensable units across every
branch, kept incrementally by `helpers.move_stock` and its neighbours. The
batches are the same thing counted a different way. Where they disagree, one
of the two is lying to a screen, and which screen depends only on which
figure that screen happened to read.

Reports the size and shape of the gap before anything is changed.
"""
import io, os, sys
def _t():
    for l in io.open('.env', encoding='utf-8', newline=''):
        if l.startswith('SEED_TARGET_URL='): return l.split('=',1)[1].strip()
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
from sqlalchemy import text
from app import branch_scope, tenancy
from app.database import job_session

SQL = text("""
  with shelf as (
    select product_id, sum(quantity_remaining) units
      from stock_batches where pharmacy_id = :p and quantity_remaining > 0
     group by product_id)
  select p.id, left(p.name, 40), coalesce(p.quantity_on_hand, 0) col,
         coalesce(shelf.units, 0) batches,
         coalesce(p.quantity_on_hand,0) - coalesce(shelf.units,0) drift
    from products p left join shelf on shelf.product_id = p.id
   where p.pharmacy_id = :p
""")

db = job_session()
for pid, label in ((5, "CareXpress"), (10, "RX5000 Pharmacies Inc (demo)")):
    tenancy.set_current_pharmacy(pid)
    with branch_scope.every_branch():
        rows = db.execute(SQL, {"p": pid}).all()
    bad = [r for r in rows if r[4] != 0]
    over = [r for r in bad if r[4] > 0]
    under = [r for r in bad if r[4] < 0]
    print(f"\n  === {label} ===")
    print(f"  {len(rows):,} products, {len(bad):,} disagree with their batches")
    print(f"     {len(over):,} where the COLUMN IS HIGHER than the shelf "
          f"({sum(r[4] for r in over):,} units)")
    print(f"     {len(under):,} where the COLUMN IS LOWER than the shelf "
          f"({sum(-r[4] for r in under):,} units)")
    both = sorted(bad, key=lambda r: -abs(r[4]))[:6]
    for r in both:
        print(f"       {r[0]:>6} {r[1]:42s} column={r[2]:>7,} "
              f"batches={r[3]:>7,} drift={r[4]:>+8,}")
    zero_col = [r for r in rows if r[2] == 0 and r[3] > 0]
    print(f"     {len(zero_col):,} read ZERO in the column over real stock "
          f"- the ones a screen refuses outright")
db.close()
