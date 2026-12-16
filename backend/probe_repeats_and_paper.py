"""Read-only: what can a 'repeat' label honestly say, and who has paper?"""
import io, os, sys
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
r = db.execute(sa.text("""
    select count(*) items,
           count(*) filter (where coalesce(repeats_allowed,0) > 0) allowed,
           count(*) filter (where coalesce(repeats_used,0) > 0) used,
           count(distinct prescription_id) filter
             (where coalesce(repeats_allowed,0) > 0) rx_allowed
      from prescription_items where pharmacy_id = 5""")).one()
print(f"script lines: {r.items:,}")
print(f"  with repeats allowed: {r.allowed:,}  ({r.rx_allowed:,} scripts)")
print(f"  with a repeat used:   {r.used:,}")
print()
n = db.execute(sa.text(
    "select count(*) from prescriptions where pharmacy_id=5")).scalar()
d = db.execute(sa.text(
    "select count(*), count(distinct prescription_id) from script_documents "
    "where pharmacy_id=5")).one()
print(f"prescriptions: {n:,}")
print(f"script documents: {d[0]:,} across {d[1]:,} script(s)")
print()
print("=== is there any other repeat signal? same patient + same medicine ===")
rep = db.execute(sa.text("""
    select count(*) from (
      select p.patient_id, i.product_id, count(distinct i.prescription_id) c
        from prescription_items i
        join prescriptions p on p.id = i.prescription_id
       where i.pharmacy_id = 5
       group by 1,2 having count(distinct i.prescription_id) > 1) x""")).scalar()
print(f"patient+medicine pairs seen on more than one script: {rep:,}")
