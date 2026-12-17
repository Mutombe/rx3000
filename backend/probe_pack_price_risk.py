"""If units_per_pack is corrected on these, what happens to the price?

`Product.per_unit()` divides the pack price by per_pack. A product whose pack
size is unrecorded therefore prices one tablet at the price of a box. Setting
the pack size corrects that - or, if somebody has already compensated by
typing a unit price into the pack field, it breaks it. Measured before
anything is written.
"""
import io, os, sys
def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
from sqlalchemy import text
from app.database import SessionLocal
Q = """
with safe as (
  select id, name, trim(pack_size)::int as would_be, unit_price as price, cost_price,
         quantity_on_hand
    from products
   where pharmacy_id = 5 and active and coalesce(units_per_pack,1) <= 1
     and trim(pack_size) ~ '^[0-9]+$' and trim(pack_size)::int > 1)
select s.*, 
       (select count(*) from sale_items si where si.product_id = s.id) sold_lines,
       (select round(avg(si.unit_price)::numeric,2) from sale_items si
         where si.product_id = s.id) avg_sold_at
  from safe s order by sold_lines desc, s.quantity_on_hand desc limit 14
"""
with SessionLocal() as db:
    print("=== the 152, worst-case first: what they cost and how they sold ===")
    for r in db.execute(text(Q)):
        now = float(r.price or 0)
        after = round(now / r.would_be, 4) if r.would_be else now
        print(f"  {r.name[:38]:38} pack={r.would_be:>5} price={now:>8} "
              f"unit now={now:>8} -> after={after:<8} "
              f"sold={r.sold_lines:>4} at avg {r.avg_sold_at}")
    for r in db.execute(text("""
        select count(*) n, sum(case when exists (select 1 from sale_items si
                 where si.product_id = p.id) then 1 else 0 end) ever_sold
          from products p
         where p.pharmacy_id = 5 and p.active and coalesce(p.units_per_pack,1) <= 1
           and trim(p.pack_size) ~ '^[0-9]+$' and trim(p.pack_size)::int > 1""")):
        print(f"\n  {r.n} products in all; {r.ever_sold} of them have ever been sold")
