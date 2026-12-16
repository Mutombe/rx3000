"""Read-only: do the department names the picker offers match products.category?"""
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
names = [r.name for r in db.execute(sa.text(
    "select name from stock_categories where pharmacy_id=5 order by name")).all()]
print(f"the picker offers {len(names)} departments:")
print("  ", names[:14])
print()
cats = {(r.c or "").strip().lower(): r.n for r in db.execute(sa.text(
    "select category c, count(*) n from products where pharmacy_id=5 and active"
    " group by 1")).all()}
print("products.category holds:", cats)
print()
hits = [(n, cats.get(n.strip().lower(), 0)) for n in names]
work = [h for h in hits if h[1] > 0]
print(f"departments that match any product: {len(work)} of {len(names)}")
for n, c in hits[:14]:
    print(f"   {n!r:<28} -> {c} product(s)")
