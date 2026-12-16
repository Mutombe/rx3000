"""Is the till recording what it took, now that it is live?

Reads settled sales at the live pharmacy either side of the deploy and says
whether each one carries a tender row. Before 2026-12-16 21:27 UTC roughly
half recorded nothing; after it, none should.
"""
import io, os, sys
def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
from sqlalchemy import text
from app.database import SessionLocal

CUT = "2026-12-16 21:27:38"
Q = f"""
select case when s.settled_at >= timestamp '{CUT}' then 'after the deploy'
            else 'before' end as era,
       count(*) n,
       sum(case when exists (select 1 from sale_tenders t where t.sale_id=s.id)
                then 1 else 0 end) recorded,
       sum(case when exists (select 1 from sale_tenders t where t.sale_id=s.id)
                then 0 else 1 end) silent
  from sales s
 where s.pharmacy_id = 5 and s.status in ('paid','part_paid')
   and s.settled_at >= timestamp '2026-12-16 00:00:00'
 group by 1 order by 1 desc
"""
DETAIL = f"""
select s.sale_number, s.payment_method, s.total, s.amount_tendered,
       s.change_due, s.settled_at,
       (select count(*) from sale_tenders t where t.sale_id=s.id) rows_,
       (select round(coalesce(sum(t.amount_in_base),0)::numeric,2)
          from sale_tenders t where t.sale_id=s.id) netted
  from sales s
 where s.pharmacy_id = 5 and s.status in ('paid','part_paid')
   and s.settled_at >= timestamp '{CUT}'
 order by s.settled_at limit 20
"""
with SessionLocal() as db:
    for r in db.execute(text(Q)):
        print(f"  {r.era:17} {r.n:4} settled   {r.recorded:4} recorded   "
              f"{r.silent:4} silent")
    rows = list(db.execute(text(DETAIL)))
    print(f"\nsales settled since the deploy: {len(rows)}")
    for r in rows:
        print(f"  {r.sale_number} {str(r.payment_method):6} total {r.total} "
              f"tendered {r.amount_tendered} change {r.change_due} -> "
              f"{r.rows_} tender row(s) netting {r.netted}")
