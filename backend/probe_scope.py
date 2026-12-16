"""Read-only: what do the scope pickers actually offer, and do they match?"""
import io, os, sys
def _t():
    for l in io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no url")
os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
import sqlalchemy as sa
from app.database import SessionLocal
from app.tenancy import set_current_pharmacy
set_current_pharmacy(5)
db = SessionLocal()
print("=== categories on active products, pharmacy 5 ===")
for r in db.execute(sa.text("""
    select coalesce(category,'(null)') as c, count(*) n
      from products where pharmacy_id=5 and active
     group by 1 order by n desc limit 12""")).all():
    print(f"  {r.n:>7}  {r.c!r}")
print()
print("=== how many active products have a bin ===")
r = db.execute(sa.text("""
    select count(*) filter (where coalesce(trim(bin_location),'')<>'') as with_bin,
           count(*) as total
      from products where pharmacy_id=5 and active""")).one()
print(f"  {r.with_bin} of {r.total} active products have a shelf recorded")
print()
print("=== top bins ===")
for r in db.execute(sa.text("""
    select trim(bin_location) b, count(*) n from products
     where pharmacy_id=5 and active and coalesce(trim(bin_location),'')<>''
     group by 1 order by n desc limit 8""")).all():
    print(f"  {r.n:>6}  {r.b!r}")
