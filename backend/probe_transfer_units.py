"""Is a transfer quantity packs or units? The data says which."""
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
    print("=== transfers of products that come in packs ===")
    for r in db.execute(text("""
        select t.reference, p.name, p.units_per_pack, t.quantity,
               t.quantity_received
          from branch_transfers t join products p on p.id = t.product_id
         where t.pharmacy_id = 5 and coalesce(p.units_per_pack,1) > 1
         order by t.id desc limit 10""")):
        each = r.units_per_pack
        packs = r.quantity / each if each else None
        print(f"  {r.reference} {r.name[:30]:30} pack={each:>4} "
              f"qty={r.quantity:>5} -> {packs:.2f} packs"
              f"{'  <- NOT a whole number of packs' if packs and packs % 1 else ''}")
    print("\n=== how many transfer lines are not a whole number of packs ===")
    for r in db.execute(text("""
        select count(*) n,
               sum(case when t.quantity % p.units_per_pack <> 0 then 1 else 0 end) part
          from branch_transfers t join products p on p.id = t.product_id
         where t.pharmacy_id = 5 and coalesce(p.units_per_pack,1) > 1""")):
        print(f"  {r.n} lines on packed products, {r.part} of them part-pack")
