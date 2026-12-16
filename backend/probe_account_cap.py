"""Read-only: how many credit accounts, and where does Sam Leon fall?"""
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
n = db.execute(sa.text(
    "select count(*) from credit_accounts where pharmacy_id=5 "
    "and closed_at is null")).scalar()
print(f"open credit accounts at pharmacy 5: {n}")
print("the list is ordered by name and capped at 300.")
print()
for want in ("SAM LEON THEATRE", "SAMUEL LEON", "SAM LEON CLINIC, SM"):
    place = db.execute(sa.text(
        "select count(*) from credit_accounts where pharmacy_id=5 "
        "and closed_at is null and name < :n"), {"n": want}).scalar()
    print(f"  {want!r:<24} is #{place + 1} alphabetically "
          f"-> {'VISIBLE' if place < 300 else 'BELOW THE CAP, never drawn'}")
print()
print("=== branch columns on these rows ===")
for r in db.execute(sa.text(
        "select branch_id, count(*) n from credit_accounts "
        "where pharmacy_id=5 group by 1 order by n desc")).all():
    print(f"   branch_id={r.branch_id}: {r.n}")
