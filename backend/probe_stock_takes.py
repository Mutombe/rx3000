"""Where do the stock takes actually land, and who opened them?"""
import io, os, sys
def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
from sqlalchemy import text
from app.database import SessionLocal
with SessionLocal() as db:
    print("=== stock takes at CareXpress, by branch and status ===")
    for r in db.execute(text("""
        select t.branch_id, b.name, b.is_default, t.status, count(*) n,
               max(t.created_at)::date last
          from stock_takes t left join branches b on b.id = t.branch_id
         where t.pharmacy_id = 5 group by 1,2,3,4 order by 1,4""")):
        print(f"  branch {r.branch_id} {str(r.name):26} default={r.is_default} "
              f"{str(r.status):10} {r.n:3}  last {r.last}")
    print("\n=== every OPEN one, with who opened it ===")
    for r in db.execute(text("""
        select t.id, t.reference, t.branch_id, b.name branch, t.created_at,
               u.username, u.branch_id ub, t.scope_category, t.scope_bin
          from stock_takes t
          left join branches b on b.id = t.branch_id
          left join users u on u.id = t.created_by_id
         where t.pharmacy_id = 5 and t.status = 'open'
         order by t.created_at desc""")):
        print(f"  {r.reference} on branch {r.branch_id} ({r.branch}) "
              f"opened {r.created_at} by {r.username} "
              f"(who is placed at branch {r.ub}) "
              f"scope[{r.scope_category}|{r.scope_bin}]")
