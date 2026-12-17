"""Two columns for one fact: which one actually holds the pack size?"""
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
    print("=== units_per_pack vs pack_size, CareXpress active ===")
    for r in db.execute(text("""
        select case when coalesce(units_per_pack,1) > 1 then 'upp set' else 'upp 1/null' end u,
               case when coalesce(nullif(trim(coalesce(pack_size,'')),''),'') <> '' then 'pack_size set'
                    else 'pack_size blank' end ps,
               count(*) n
          from products where pharmacy_id = 5 and active
         group by 1,2 order by 3 desc""")):
        print(f"  {r.u:12} + {r.ps:16} {r.n}")
    print("\n=== what pack_size says where units_per_pack is NOT set ===")
    for r in db.execute(text("""
        select pack_size, count(*) n from products
         where pharmacy_id = 5 and active and coalesce(units_per_pack,1) <= 1
           and coalesce(trim(pack_size),'') <> ''
         group by 1 order by 2 desc limit 12""")):
        print(f"  {r.pack_size!r}: {r.n}")
