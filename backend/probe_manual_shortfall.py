"""Read-only: what did the manual claim store? No patient names printed."""
import io, json, os, sys
def _t():
    for l in io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no url")
os.environ["DATABASE_URL"] = _t(); os.environ.setdefault("DB_CONNECT_TIMEOUT","45")
import sqlalchemy as sa
from app.database import SessionLocal
db = SessionLocal()
who = (sys.argv[1] if len(sys.argv) > 1 else "").lower()
rows = db.execute(sa.text("""
    select c.id, c.claim_number, c.status, c.recorded_by_hand,
           c.amount_claimed, c.amount_approved, c.patient_liable,
           c.currency_code, c.created_at, c.sale_id, c.capture_json,
           s.total sale_total, s.status sale_status, s.currency_code sale_ccy
      from claims c
      join patients p on p.id = c.patient_id
      left join sales s on s.id = c.sale_id
     where c.pharmacy_id = 5
       and lower(p.first_name || ' ' || p.last_name) like :w
     order by c.created_at desc limit 4"""), {"w": f"%{who}%"}).all()
print(f"{len(rows)} claim(s)\n")
for r in rows:
    print(f"  {r.claim_number}  {r.created_at:%d %b %H:%M}  status={r.status}"
          f"  by_hand={r.recorded_by_hand}  ccy={r.currency_code}")
    print(f"     claimed={r.amount_claimed}  approved={r.amount_approved}"
          f"  patient_liable={r.patient_liable}")
    print(f"     sale #{r.sale_id} total={r.sale_total} ({r.sale_ccy})"
          f" {r.sale_status}")
    cap = r.capture_json
    if isinstance(cap, str):
        try: cap = json.loads(cap)
        except Exception: cap = None
    if not cap:
        print("     capture_json: EMPTY -- the result page has nothing to draw")
    else:
        t = cap.get("totals") or {}
        print(f"     capture totals: {t}")
        for l in (cap.get("lines") or [])[:6]:
            print(f"       L{l.get('line_number')} asked={l.get('amount_claimed')}"
                  f" allowed={l.get('amount_approved')}"
                  f" pays={l.get('patient_liable')}")
        print(f"     capture keys: {sorted(cap.keys())}")
    print()
