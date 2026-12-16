"""What the silent settlements look like, so the tender written for them is right."""
import io, os, sys

def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")

os.environ["DATABASE_URL"] = _t()
from sqlalchemy import text
from app.database import SessionLocal

Q = """
select s.currency_code, s.payment_method, count(*) n,
       sum(case when coalesce(s.change_due,0) > 0 then 1 else 0 end) gave_change,
       sum(case when s.card_last4 is not null and s.card_last4 <> '' then 1 else 0 end) has_card_last4,
       sum(case when s.shift_id is null then 1 else 0 end) no_drawer
  from sales s
 where s.status in ('paid','part_paid') and s.pharmacy_id = 5
   and not exists (select 1 from sale_tenders t where t.sale_id = s.id)
 group by 1,2 order by 3 desc
"""
INSTR = """
select t.method, t.currency_code, t.instrument, count(*) n
  from sale_tenders t join sales s on s.id = t.sale_id
 where s.pharmacy_id = 5 group by 1,2,3 order by 4 desc limit 15
"""
with SessionLocal() as db:
    print("=== shape of the 411 silent settlements ===")
    for r in db.execute(text(Q)):
        print(f"  {str(r.currency_code):6} {str(r.payment_method):14} n={r.n:5} "
              f"change={r.gave_change:4} card_last4={r.has_card_last4:4} no_drawer={r.no_drawer}")
    print("\n=== instruments the cash office already knows ===")
    for r in db.execute(text(INSTR)):
        print(f"  {str(r.method):14} {str(r.currency_code):5} {str(r.instrument):22} {r.n}")
