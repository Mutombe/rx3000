"""Read-only: where does the Sam Leon account live, and which branch sees it?"""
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
print("=== tables that could hold an account ===")
names = [r[0] for r in db.execute(sa.text(
    "select table_name from information_schema.tables "
    "where table_schema='public' and (table_name like '%account%' "
    "or table_name like '%debtor%') order by table_name")).all()]
print("  ", sorted(set(names)))
print()
for t in sorted(set(names)):
    cols = [r[0] for r in db.execute(sa.text(
        "select column_name from information_schema.columns "
        "where table_schema='public' and table_name=:t"), {"t": t}).all()]
    namecol = next((c for c in ("name", "account_name", "customer_name",
                                "title") if c in cols), None)
    if not namecol:
        continue
    where = f"lower({namecol}) like '%sam%' and lower({namecol}) like '%leon%'"
    try:
        rows = db.execute(sa.text(
            f"select * from {t} where {where} limit 10")).mappings().all()
    except Exception as e:
        print(f"  {t}: {e.__class__.__name__}")
        continue
    if rows:
        print(f"=== {t}: {len(rows)} row(s) ===")
        for r in rows:
            keep = {k: r[k] for k in ("id", namecol, "pharmacy_id", "branch_id",
                                      "active", "status", "code", "number",
                                      "account_number")
                    if k in r}
            print("   ", keep)
