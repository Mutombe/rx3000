"""How many settled sales never recorded what they took.

The till has two settlement paths. One writes a SaleTender row per payment;
the other stamps `amount_tendered` on the sale and writes nothing. Every
report that asks "what reached the drawer" has had to grow a fallback for the
second. This measures how big that set actually is on live data, so the
decision to close the hole is made against a number rather than a feeling.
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

SQL = """
select s.pharmacy_id,
       count(*) as n,
       sum(case when coalesce(s.amount_tendered,0) > 0 then 1 else 0 end) as with_money,
       round(sum(coalesce(s.amount_tendered,0) - coalesce(s.change_due,0))::numeric, 2) as took,
       round(sum(s.total)::numeric, 2) as billed,
       count(distinct s.shift_id) as shifts,
       min(s.created_at)::date as first, max(s.created_at)::date as last
  from sales s
 where s.status in ('paid','part_paid')
   and not exists (select 1 from sale_tenders t where t.sale_id = s.id)
 group by s.pharmacy_id order by 2 desc
"""

PATHS = """
select case when exists (select 1 from sale_tenders t where t.sale_id = s.id)
            then 'tender rows' else 'sale only' end as path,
       s.payment_method, count(*) as n,
       round(sum(s.total)::numeric, 2) as billed
  from sales s
 where s.status in ('paid','part_paid') and s.pharmacy_id = 5
 group by 1, 2 order by 1, 3 desc
"""

RECENT = """
select to_char(date_trunc('month', s.created_at), 'YYYY-MM') as month,
       sum(case when exists (select 1 from sale_tenders t where t.sale_id=s.id)
                then 1 else 0 end) as recorded,
       sum(case when exists (select 1 from sale_tenders t where t.sale_id=s.id)
                then 0 else 1 end) as silent
  from sales s
 where s.status in ('paid','part_paid') and s.pharmacy_id = 5
 group by 1 order by 1
"""

with SessionLocal() as db:
    print("=== settled sales with NO tender row, by pharmacy ===")
    for r in db.execute(text(SQL)):
        print(f"  pharmacy {r.pharmacy_id}: {r.n} sales, {r.with_money} carry money, "
              f"took {r.took} vs billed {r.billed}, {r.shifts} shifts, {r.first}..{r.last}")
    print("\n=== CareXpress (5): which path settled it ===")
    for r in db.execute(text(PATHS)):
        print(f"  {r.path:12} {str(r.payment_method):14} {r.n:6} sales  {r.billed}")
    print("\n=== CareXpress by month: recorded vs silent ===")
    for r in db.execute(text(RECENT)):
        print(f"  {r.month}  recorded {r.recorded:5}   silent {r.silent:5}")
