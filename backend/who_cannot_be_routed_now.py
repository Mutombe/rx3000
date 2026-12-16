"""Which patients a claim cannot be addressed for, and why, as it stands today.

Read only. Counts and scheme names only - no patient names, no membership
numbers, no patient ids.
"""
from __future__ import annotations
import collections, io, os, pathlib, sys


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
from app.models import Patient                                   # noqa: E402
from app.services import claim_switch                            # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

set_current_pharmacy(5)
db = SessionLocal()

print("=== 1. FLIMAS memberships their platform would not place ===")
r = db.execute(sa.text("""
    select count(*) filter (where coalesce(p.funder_fund_code,'') <> '') as named,
           count(*) filter (where coalesce(p.funder_fund_code,'') = ''
                              and p.funder_fund_seen_at is not null) as asked_silent,
           count(*) filter (where coalesce(p.funder_fund_code,'') = ''
                              and p.funder_fund_seen_at is null) as never_asked
      from patients p join medical_aids a on a.id = p.medical_aid_id
     where p.pharmacy_id = 5
       and (a.name ilike '%flimas%' or a.name ilike '%fidelity%')""")).one()
print(f"  named a fund   {r.named}")
print(f"  asked, silent  {r.asked_silent}")
print(f"  never asked    {r.never_asked}")

print("\n  and of the silent ones, what their record looks like:")
for x in db.execute(sa.text("""
    select a.name as scheme,
           count(*) as n,
           count(*) filter (where coalesce(p.medical_aid_number,'') = '') as no_number,
           count(*) filter (where coalesce(p.dependent_code,'') = '') as no_suffix,
           count(*) filter (where p.date_of_birth is null) as no_dob
      from patients p join medical_aids a on a.id = p.medical_aid_id
     where p.pharmacy_id = 5
       and (a.name ilike '%flimas%' or a.name ilike '%fidelity%')
       and coalesce(p.funder_fund_code,'') = ''
       and p.funder_fund_seen_at is not null
     group by 1 order by 2 desc""")).all():
    print(f"    {x.scheme[:32]:<33} {x.n:>4}  no number {x.no_number}, "
          f"no suffix {x.no_suffix}, no date of birth {x.no_dob}")

print("\n=== 2. insured patients whose claim cannot be addressed at all ===")
rows = db.execute(sa.text("""
    select p.id, a.name as scheme
      from patients p join medical_aids a on a.id = p.medical_aid_id
     where p.pharmacy_id = 5 and coalesce(p.medical_aid_number,'') <> ''
     order by a.name, p.id""")).all()
by_scheme: collections.Counter = collections.Counter()
stuck: collections.Counter = collections.Counter()
why: dict = {}
for row in rows:
    by_scheme[row.scheme] += 1
    patient = db.get(Patient, row.id)
    try:
        route = claim_switch.route_in(db, patient, "USD")
    except Exception as exc:                                     # noqa: BLE001
        stuck[row.scheme] += 1
        why.setdefault(row.scheme, f"{type(exc).__name__}: {str(exc)[:70]}")
        continue
    if getattr(route, "funder", None) is None:
        stuck[row.scheme] += 1
        why.setdefault(row.scheme, (getattr(route, "said", "") or "")[:70])

total = sum(by_scheme.values())
print(f"  {sum(stuck.values())} of {total} insured patients cannot be routed\n")
for scheme, n in stuck.most_common(20):
    print(f"    {scheme[:34]:<35} {n:>4} of {by_scheme[scheme]:<4} | "
          f"{why.get(scheme,'')}")
