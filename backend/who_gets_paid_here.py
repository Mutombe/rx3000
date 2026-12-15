"""Which memberships at this shop a funder has ACCEPTED a claim for, lately.

Read only. No patient names: a patient id and a scheme name are enough to
choose a subject and neither is PHI on its own.

WHY. Two probe claims were refused for a reason that is nobody's fault - the
member has fingerprints registered with their funder and the fund does not
accept a claim that bypasses one, so no claim this product can file will be
accepted for them until there is a reader at the counter. To show a claim
being ACCEPTED in the right money, the subject has to be a membership whose
funder has in fact been accepting claims from this counter.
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

print("=" * 74)
print("SCHEMES THAT HAVE PAID THIS COUNTER IN THE LAST FORTNIGHT")
print("=" * 74)
for r in db.execute(sa.text("""
    select a.name as scheme, a.currency_code as label,
           count(*) filter (where c.status in ('approved','partial')) as paid,
           count(*) as filed,
           max(c.created_at)::date as last_one
      from claims c
      join medical_aids a on a.id = c.medical_aid_id
     where c.pharmacy_id = 5 and c.created_at > now() - interval '14 days'
     group by a.name, a.currency_code
    having count(*) filter (where c.status in ('approved','partial')) > 0
     order by paid desc limit 12""")):
    print(f"   {r.scheme:<28} {r.label:<4} paid {r.paid:>3} of {r.filed:>3}"
          f"   last {r.last_one}")

print()
print("=" * 74)
print("AND THE MOST RECENT PAID MEMBERSHIP ON EACH, BY PATIENT ID ONLY")
print("=" * 74)
for r in db.execute(sa.text("""
    select distinct on (a.name)
           a.name as scheme, a.currency_code as label, c.patient_id,
           c.currency_code as claimed_in, c.amount_approved, c.status,
           p.funder_fund_code as fund, c.created_at::date as d
      from claims c
      join medical_aids a on a.id = c.medical_aid_id
      join patients p on p.id = c.patient_id
     where c.pharmacy_id = 5 and c.status in ('approved','partial')
       and c.created_at > now() - interval '14 days'
     order by a.name, c.created_at desc""")):
    print(f"   {r.scheme:<26} label {r.label:<4} patient {r.patient_id:<7}"
          f" paid {r.claimed_in} {r.amount_approved:<8} fund "
          f"{r.fund or '(none)':<8} {r.d}")
db.close()
