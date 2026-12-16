"""The FLIMAS members whose fund their own platform could name, and has not been asked.

Read only. Patient ids and counts only - no names, no membership numbers.
"""
from __future__ import annotations
import io, os, pathlib, sys
def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
import sqlalchemy as sa                                          # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402
set_current_pharmacy(5)
db = SessionLocal()

print("=== every FLIMAS scheme row at CareXpress ===")
for r in db.execute(sa.text("""
    select a.id, a.name, coalesce(a.currency_code,'') as label,
           coalesce(a.scheme_code,'') as scheme_code,
           count(p.id) as patients,
           count(p.id) filter (where coalesce(p.funder_fund_code,'') <> '') as fund_named,
           count(p.id) filter (where p.funder_fund_seen_at is not null) as asked
      from medical_aids a
      left join patients p on p.medical_aid_id = a.id and p.pharmacy_id = 5
     where a.name ilike '%flimas%' or a.name ilike '%fidelity%'
     group by a.id, a.name, a.currency_code, a.scheme_code
     order by count(p.id) desc""")).all():
    print(f"  {r.id:>5} {r.name[:38]:<39} label {r.label or '(none)':<5} "
          f"code {r.scheme_code or '(none)':<9} {r.patients:>5} patients, "
          f"asked {r.asked:>5}, named {r.fund_named}")

print("\n=== which funds the register holds for FLIMAS ===")
for r in db.execute(sa.text("""
    select f.funder_id, f.name, coalesce(f.currency_code,'') as cur,
           coalesce(f.switch_fund_code,'') as fund,
           coalesce(f.switch_funder_code,'') as admin,
           f.switch_id, f.active
      from funders f
     where coalesce(f.switch_funder_code,'') = 'FLIMAS'
        or f.name ilike '%flimas%' or f.name ilike '%fidelity%'
     order by f.name""")).all():
    print(f"  {r.funder_id:<16} {r.name[:38]:<39} {r.cur:<4} fund {r.fund:<9} "
          f"admin {r.admin:<8} {r.switch_id:<12} active={r.active}")

print("\n=== the money each FLIMAS row prices in today ===")
import app.services.currency as cur                              # noqa: E402
from app.models import Patient                                   # noqa: E402
rows = db.execute(sa.text("""
    select a.id as aid, a.name, count(p.id) as n, min(p.id) as one
      from medical_aids a join patients p on p.medical_aid_id = a.id
     where p.pharmacy_id = 5 and (a.name ilike '%flimas%' or a.name ilike '%fidelity%')
     group by a.id, a.name order by count(p.id) desc""")).all()
for r in rows:
    p = db.get(Patient, r.one)
    money = cur.for_a_patient(db, p)
    print(f"  {r.name[:38]:<39} {r.n:>5} patients -> prices in {money}")
