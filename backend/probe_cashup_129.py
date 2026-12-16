"""What the cash office sheet says for Chinamano shift 129. Read only."""
import io, os, sys
def _t():
    for l in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip()
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()

from app import branch_scope, tenancy                     # noqa: E402
from app.database import SessionLocal                     # noqa: E402
from app.models import Sale, SaleTender, Shift            # noqa: E402
from app.services import cashup                           # noqa: E402

tok = tenancy.set_current_pharmacy(5)
try:
    with branch_scope.every_branch():
        db = SessionLocal(); tenancy.stamp(db); branch_scope.stamp(db)
        shift = db.get(Shift, 129)
        print("shift", shift.id, "branch", shift.branch_id,
              "opened", shift.opened_at, "closed", getattr(shift, "closed_at", None))
        print("\nsystem_totals:", cashup.system_totals(db, shift))

        sales = (db.query(Sale).filter(Sale.shift_id == 129)
                 .filter(Sale.status.in_(("paid", "part_paid"))).all())
        print(f"\n{len(sales)} settled sales in this shift")
        gross = taken = 0.0
        for s in sales:
            n = db.query(SaleTender).filter(SaleTender.sale_id == s.id).count()
            gross += float(s.total or 0)
            taken += float(s.amount_tendered or 0)
            flag = ""
            if n == 0 and float(s.amount_tendered or 0) and \
               abs(float(s.amount_tendered) - float(s.total or 0)) > 0.01:
                flag = "  <-- counted as total, took less"
            print(f"  {s.sale_number} {s.status:9} method={s.payment_method:8} "
                  f"total={float(s.total or 0):8.2f} tendered="
                  f"{float(s.amount_tendered or 0):8.2f} tenders={n}{flag}")
        print(f"\nsum of totals   {gross:.2f}")
        print(f"sum of tendered {taken:.2f}")
        db.close()
finally:
    tenancy.reset_current_pharmacy(tok)
