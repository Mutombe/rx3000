"""Where can a part-pack NOT be written as a whole number of units?

Two integer boxes express any fraction of a pack whose remainder is whole
units - half of a 30 is 15, and 15 is a count of tablets. The only thing
they cannot express is a fraction of a single dispensable UNIT: half a
bottle, half a tub. Whether that is real depends on how the liquids and
creams are set up, so this counts them.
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
with SessionLocal() as db:
    print("=== active products, by whether a part-pack is expressible ===")
    for r in db.execute(text("""
        select case
                 when coalesce(units_per_pack,1) > 1
                   then 'pack of many units - any fraction is a unit count'
                 when trim(coalesce(pack_size,'')) ~* '(ml|g|gm|mg|l)$'
                   then 'ONE unit, measured (ml/g) - a half cannot be written'
                 else 'one unit, countable - a half is not a thing'
               end what,
               count(*) n
          from products where pharmacy_id = 5 and active
         group by 1 order by 2 desc""")):
        print(f"  {r.what:52} {r.n}")
    print("\n=== the measured single-unit ones, which are the real question ===")
    for r in db.execute(text("""
        select pack_size, count(*) n
          from products
         where pharmacy_id = 5 and active and coalesce(units_per_pack,1) <= 1
           and trim(coalesce(pack_size,'')) ~* '(ml|g|gm|mg|l)$'
         group by 1 order by 2 desc limit 10""")):
        print(f"  {r.pack_size!r}: {r.n}")
    print("\n=== have any of them ever moved between branches? ===")
    for r in db.execute(text("""
        select count(*) n
          from branch_transfers t join products p on p.id = t.product_id
         where t.pharmacy_id = 5 and coalesce(p.units_per_pack,1) <= 1
           and trim(coalesce(p.pack_size,'')) ~* '(ml|g|gm|mg|l)$'""")):
        print(f"  {r.n} transfer lines on measured single-unit products")
