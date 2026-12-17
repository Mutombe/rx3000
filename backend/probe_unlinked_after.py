"""What the chip counts before and after, asked of the real query."""
import io, os, sys
def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
from sqlalchemy import text
from app.database import SessionLocal
SQL = """
select
  sum(case when c.status <> 'rejected' then 1 else 0 end) as before_,
  sum(case when c.status <> 'rejected'
            and c.status <> 'reversed' and c.reversed_at is null
           then 1 else 0 end) as after_,
  sum(case when c.status = 'reversed' or c.reversed_at is not null
           then 1 else 0 end) as taken_back
  from claims c
 where c.pharmacy_id = 5
   and not exists (select 1 from claim_document_links l where l.claim_id = c.id)
"""
with SessionLocal() as db:
    r = db.execute(text(SQL)).one()
    print(f"  Rx unlinked (claims) counted : {r.before_}")
    print(f"  with reversals excluded      : {r.after_}")
    print(f"  rows that move to Reversed   : {r.taken_back}")
