"""How many products would show a packs field, and how many only a single box?"""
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
    cols = [r[0] for r in db.execute(text(
        "select column_name from information_schema.columns "
        "where table_name='products' and table_schema='public' "
        "and column_name like '%pack%'"))]
    print("pack columns on products:", cols)
    print("\n=== CareXpress active products by pack size ===")
    for r in db.execute(text("""
        select case when coalesce(units_per_pack,1) > 1 then 'packs shown'
                    else 'single field only' end as what,
               count(*) n
          from products where pharmacy_id = 5 and active group by 1 order by 2 desc""")):
        print(f"  {r.what:20} {r.n}")
    print("\n=== the commonest pack sizes that ARE set ===")
    for r in db.execute(text("""
        select units_per_pack, count(*) n from products
         where pharmacy_id = 5 and active and coalesce(units_per_pack,1) > 1
         group by 1 order by 2 desc limit 8""")):
        print(f"  {r.units_per_pack} per pack: {r.n} products")
    print("\n=== of the lines actually holding stock ===")
    for r in db.execute(text("""
        select case when coalesce(units_per_pack,1) > 1 then 'packs shown'
                    else 'single field only' end as what,
               count(*) n
          from products
         where pharmacy_id = 5 and active and coalesce(quantity_on_hand,0) <> 0
         group by 1 order by 2 desc""")):
        print(f"  {r.what:20} {r.n} lines with stock on them")
