"""What is different about the claimed sales that carry no tender rows."""
import io, os, sys
from sqlalchemy import text
def _t():
    for l in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip()
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
from app import tenancy                                   # noqa: E402
from app.database import SessionLocal                     # noqa: E402

tok = tenancy.set_current_pharmacy(5)
try:
    db = SessionLocal(); tenancy.stamp(db)
    rows = db.execute(text("""
        SELECT s.sale_number, s.created_at, s.branch_id, s.status,
               s.payment_method, s.total, coalesce(s.amount_tendered,0) AS got,
               u.username AS rang, p.username AS took,
               cl.claim_number, cl.status AS claim_status,
               cl.recorded_by_hand, cl.currency_code,
               (SELECT count(*) FROM sale_tenders t WHERE t.sale_id = s.id) AS tenders
          FROM sales s
          JOIN claims cl ON cl.sale_id = s.id
          LEFT JOIN users u ON u.id = s.user_id
          LEFT JOIN users p ON p.id = s.paid_by_id
         WHERE s.pharmacy_id = 5 AND s.status IN ('paid','part_paid')
         ORDER BY s.created_at DESC LIMIT 400
    """)).fetchall()
    no, yes = [], []
    for r in rows:
        (no if r.tenders == 0 else yes).append(r)
    print(f"claimed settled sales read: {len(rows)}  "
          f"no tenders {len(no)}  with tenders {len(yes)}\n")
    print("THE ONES WITH NO TENDER ROWS")
    print(f"{'sale':<14} {'when':<17} {'br':>3} {'method':<7} {'total':>8} "
          f"{'got':>8} {'rang':<12} {'took':<12} {'claim':<15} byhand cur")
    for r in no:
        print(f"{r.sale_number:<14} {str(r.created_at)[:16]:<17} {r.branch_id:>3} "
              f"{str(r.payment_method):<7} {float(r.total):>8.2f} "
              f"{float(r.got):>8.2f} {str(r.rang)[:11]:<12} {str(r.took)[:11]:<12} "
              f"{str(r.claim_number):<15} {str(r.recorded_by_hand):<6} "
              f"{r.currency_code}")
    print("\nFOR CONTRAST, THE FIVE MOST RECENT WITH TENDER ROWS")
    for r in yes[:5]:
        print(f"{r.sale_number:<14} {str(r.created_at)[:16]:<17} {r.branch_id:>3} "
              f"{str(r.payment_method):<7} {float(r.total):>8.2f} "
              f"{float(r.got):>8.2f} {str(r.rang)[:11]:<12} {str(r.took)[:11]:<12} "
              f"{str(r.claim_number):<15} {str(r.recorded_by_hand):<6} "
              f"{r.currency_code}  tenders={r.tenders}")
    db.close()
finally:
    tenancy.reset_current_pharmacy(tok)
