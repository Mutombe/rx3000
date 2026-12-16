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
print("=== opening-balance columns ===")
print([r[0] for r in db.execute(sa.text(
  "select column_name from information_schema.columns where table_schema='public'"
  " and table_name='account_opening_balances'")).all()])
print()
print("=== any table that could hold legacy/imported detail ===")
for r in db.execute(sa.text("""
    select table_name, (select count(*) from information_schema.columns c
        where c.table_schema='public' and c.table_name=t.table_name) cols
      from information_schema.tables t
     where table_schema='public' and (table_name ilike '%legacy%'
       or table_name ilike '%import%' or table_name ilike '%propharm%'
       or table_name ilike '%opening%' or table_name ilike '%ledger%'
       or table_name ilike '%statement%' or table_name ilike '%history%')
     order by table_name""")).all():
    n = db.execute(sa.text(f"select count(*) from {r.table_name}")).scalar()
    print(f"   {r.table_name:<34} {r.cols} cols, {n} rows")
