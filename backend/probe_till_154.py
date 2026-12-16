"""What the cash office will sum for INV261200763. Read only."""
import io, os, sys
def _t():
    for l in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip()
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()

from app import branch_scope, tenancy                     # noqa: E402
from app.database import SessionLocal                     # noqa: E402
from app.models import Sale, SaleTender, Claim            # noqa: E402

NUM = "INV261200763"
tok = tenancy.set_current_pharmacy(5)
try:
    with branch_scope.every_branch():
        db = SessionLocal(); tenancy.stamp(db); branch_scope.stamp(db)
        s = db.query(Sale).filter(Sale.sale_number == NUM).one()
        print("sale", s.id, "branch", s.branch_id, "shift", getattr(s, "shift_id", None))
        for f in ("status", "payment_method", "subtotal", "tax_amount", "total",
                  "amount_tendered", "change_given", "balance_due",
                  "patient_pays", "claim_covers", "currency_code",
                  "account_id", "completed_at"):
            if hasattr(s, f):
                print(f"  {f} = {getattr(s, f)!r}")
        ts = db.query(SaleTender).filter(SaleTender.sale_id == s.id).all()
        print(f"\nSaleTender rows: {len(ts)}")
        for t in ts:
            print(f"  method={t.method} instrument={t.instrument} "
                  f"amount={t.amount} in_base={t.amount_in_base} "
                  f"is_change={t.is_change} shift={getattr(t,'shift_id',None)} "
                  f"drawer={getattr(t,'drawer_id',None)}")
        cs = db.query(Claim).filter(Claim.sale_id == s.id).all()
        print(f"\nClaims: {len(cs)}")
        for c in cs:
            print(f"  {c.claim_number} status={c.status} amount_claimed={c.amount_claimed} "
                  f"amount_approved={getattr(c,'amount_approved',None)} "
                  f"patient_pays={getattr(c,'patient_pays',None)} "
                  f"currency={c.currency_code}")
        db.close()
finally:
    tenancy.reset_current_pharmacy(tok)
