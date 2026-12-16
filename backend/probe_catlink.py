"""Read-only: is category_id the real department link?"""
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
r = db.execute(sa.text("""
    select count(*) filter (where category_id is not null) linked, count(*) total
      from products where pharmacy_id=5 and active""")).one()
print(f"{r.linked} of {r.total} active products carry a category_id")
print()
for row in db.execute(sa.text("""
    select c.name, count(p.id) n
      from stock_categories c
      left join products p on p.category_id = c.id and p.active
     where c.pharmacy_id = 5
     group by c.name order by n desc""")).all():
    print(f"   {row.name!r:<28} -> {row.n} product(s)")
