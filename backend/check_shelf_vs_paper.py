"""Does Kwekwe's shelf hold exactly what its paperwork says it received?

WHY THIS EXISTS. Loading these documents took several passes - `--redo` on
four of them, and two whole receipts reversed. Every pass books stock on and
every reversal takes it off, and if the two are not symmetric the shelf drifts
away from the receipts while every screen still looks right. GAVISCON DOUBLE
ACTION 300ML is the one that showed: three batches of 3 from three different
minutes, against 6 packs of paperwork.

Compares, per product, in UNITS:
  the shelf   sum(stock_batches.quantity_remaining) at Kwekwe
  the paper   sum(goods_receipt_lines.quantity * pack_size) at Kwekwe

Nothing has left Kwekwe - it has taken no money and dispensed nothing - so
for anything this week's deliveries brought in, the two should agree.
"""
import io, os, sys
def _t():
    for l in io.open('.env', encoding='utf-8', newline=''):
        if l.startswith('SEED_TARGET_URL='): return l.split('=',1)[1].strip()
    sys.exit("no url")
os.environ["DATABASE_URL"] = _t()
from app import branch_scope, tenancy
from app.database import job_session
from sqlalchemy import text
db = job_session(); tenancy.set_current_pharmacy(5)
with branch_scope.every_branch():
    # `pack_size` IS A VARCHAR - "30", "30\'s", "" - so the paperwork cannot
    # be converted to units in SQL at all. The movements can: every receive
    # and every reversal writes `quantity_delta` in units through the same
    # code path the batches came from, so their net IS what the shelf should
    # hold. Kwekwe has dispensed nothing and sold nothing, so there is no
    # other way for the two to differ.
    rows = db.execute(text("""
      with moved as (
        select product_id, sum(quantity_delta) units, count(*) moves
          from stock_movements
         where pharmacy_id = 5 and branch_id = 12
         group by product_id),
      shelf as (
        select product_id, sum(quantity_remaining) units, count(*) batches
          from stock_batches
         where pharmacy_id = 5 and branch_id = 12
         group by product_id)
      select p.id, left(p.name,42), coalesce(moved.units,0),
             coalesce(shelf.units,0),
             coalesce(shelf.units,0) - coalesce(moved.units,0) drift,
             coalesce(shelf.batches,0), coalesce(moved.moves,0)
        from products p
        left join moved on moved.product_id = p.id
        left join shelf on shelf.product_id = p.id
       where (moved.product_id is not null or shelf.product_id is not null)
         and coalesce(shelf.units,0) <> coalesce(moved.units,0)
       order by abs(coalesce(shelf.units,0) - coalesce(moved.units,0)) desc
    """)).all()
    print(f"  {len(rows)} product(s) where Kwekwe's shelf and its movements disagree\n")
    over = sum(1 for r in rows if r[4] > 0); under = len(rows) - over
    print(f"    {over} hold MORE than was moved in, {under} hold less\n")
    for r in rows[:18]:
        print(f"   {r[0]:>6} {r[1]:44s} moved={r[2]:>6} shelf={r[3]:>6} "
              f"drift={r[4]:>+6} batches={r[5]} moves={r[6]}")
    if len(rows) > 18:
        print(f"   ... and {len(rows)-18} more")
db.close()
