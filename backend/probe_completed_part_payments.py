"""A part payment that was later completed: did the balance reach any sheet?

The second settlement went through the single-amount path, which wrote no
tender. The sale already HAD a tender from the part payment, so every reader
judged it on its tenders alone and the balance was invisible.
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

Q = """
with t as (
  select sale_id, round(sum(amount_in_base)::numeric,2) tendered, count(*) rows_
    from sale_tenders group by sale_id)
select s.pharmacy_id, s.sale_number, s.status, s.total,
       s.amount_tendered, s.change_due, t.tendered, t.rows_
  from sales s join t on t.sale_id = s.id
 where s.status = 'paid'
   and t.tendered + 0.005 < round((s.total - coalesce(
         (select greatest(0, s.total - coalesce(c.patient_liable,0))
            from claims c where c.sale_id = s.id limit 1), 0))::numeric, 2)
 order by s.pharmacy_id, s.sale_number limit 40
"""
with SessionLocal() as db:
    rows = list(db.execute(text(Q)))
    print(f"paid sales whose tender rows total LESS than the patient owed: {len(rows)}")
    for r in rows[:25]:
        print(f"  ph{r.pharmacy_id} {r.sale_number}: total {r.total} "
              f"tenders {r.tendered} ({r.rows_} rows) "
              f"sale says tendered {r.amount_tendered} change {r.change_due}")
