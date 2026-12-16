"""Does loyalty redemption actually move any drawer figure?"""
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
    for r in db.execute(text("""
        select pharmacy_id, count(*) n, sum(loyalty_points_redeemed) pts,
               sum(case when coalesce(amount_tendered,0)=0 then 1 else 0 end) tenderless
          from sales where coalesce(loyalty_points_redeemed,0) > 0
         group by 1 order by 2 desc""")):
        print(f"  pharmacy {r.pharmacy_id}: {r.n} sales redeemed {r.pts} points, "
              f"{r.tenderless} of them recorded no tendered figure")
    print("total sales with a redemption:",
          db.execute(text("select count(*) from sales where coalesce(loyalty_points_redeemed,0)>0")).scalar())
