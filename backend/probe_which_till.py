"""Read-only: which till is that pending sale on? No patient names printed."""
import io, os, sys
def _t():
    for l in io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no url")
os.environ["DATABASE_URL"] = _t(); os.environ.setdefault("DB_CONNECT_TIMEOUT","45")
import sqlalchemy as sa
from app.database import SessionLocal
db = SessionLocal()
sale_id = int(sys.argv[1]) if len(sys.argv) > 1 else 60261
r = db.execute(sa.text("""
    select id, sale_number, status, total, currency_code, branch_id,
           pharmacy_id, created_at, patient_id, account_id
      from sales where id = :i"""), {"i": sale_id}).one()
print(f"sale #{r.id} {r.sale_number}  status={r.status}  total={r.total} "
      f"{r.currency_code}")
print(f"   branch_id={r.branch_id}  pharmacy_id={r.pharmacy_id}  "
      f"{r.created_at:%d %b %H:%M}")
print()
print("=== branches at this pharmacy ===")
for b in db.execute(sa.text(
        "select id, code, name from branches where pharmacy_id=5 order by id")).all():
    print(f"   {b.id}  {b.code:<10} {b.name}")
print()
print("=== pending sales today, by branch ===")
for x in db.execute(sa.text("""
    select branch_id, count(*) n from sales
     where pharmacy_id=5 and status='pending'
       and created_at >= current_date
     group by 1 order by 1""")).all():
    print(f"   branch {x.branch_id}: {x.n} pending today")
print()
print("=== all pending, by branch ===")
for x in db.execute(sa.text("""
    select branch_id, count(*) n from sales
     where pharmacy_id=5 and status='pending' group by 1 order by 1""")).all():
    print(f"   branch {x.branch_id}: {x.n} pending in all")
