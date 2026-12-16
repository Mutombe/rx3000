"""Read-only: which accounts have real bills, and do the Sam Leons?"""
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
db = SessionLocal()
print("=== accounts with the most sales on them ===")
for r in db.execute(sa.text("""
    select a.id, a.name, count(s.id) n,
           coalesce(sum(s.total),0) billed
      from credit_accounts a
      join sales s on s.account_id = a.id
     where a.pharmacy_id = 5
     group by a.id, a.name order by n desc limit 8""")).all():
    print(f"   #{r.id:<5} {r.name[:34]:<34} {r.n} sale(s)  {r.billed:,.2f}")
print()
print("=== the Sam Leon accounts ===")
for r in db.execute(sa.text("""
    select a.id, a.name,
           (select count(*) from sales s where s.account_id=a.id) sales,
           (select coalesce(sum(o.current+o.days_30+o.days_60+o.days_90+o.days_older),0) from account_opening_balances o
             where o.account_id=a.id) carried
      from credit_accounts a
     where a.pharmacy_id=5 and a.id in (86,87,385)""")).all():
    print(f"   #{r.id} {r.name[:30]:<30} {r.sales} sale(s), "
          f"carried {r.carried:,.2f}")
print()
n = db.execute(sa.text(
    "select count(*) from sales where pharmacy_id=5 "
    "and account_id is not null")).scalar()
print(f"sales charged to any account at this pharmacy: {n}")
