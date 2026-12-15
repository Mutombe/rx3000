"""Would the fund-decides rule convert these patients' claims at 35 to 1?

Read only.

THE WORRY, STATED PLAINLY. 60 of 155 claims filed to the fund-blind
administrators at this pharmacy went out in a money that contradicts the
scheme row's own label - overwhelmingly `FIRST MUTUAL HEALTH ZWG`, a row
labelled ZWG linking a ZWG fund, whose claims were sent as USD and APPROVED.
First Mutual have been paying them.

If those patients are really USD members on a row mislabelled ZWG, then the
rule this work installed - the fund decides the money, not the label - will
start converting their claims into ZiG at 35 to 1. A USD 45.00 script would
leave as ZWG 1,575.00. That is the complaint this work exists to fix,
reproduced by the fix.

So: for every patient on a scheme row whose claims have been paid in a money
other than the row's label, what does the money rule say TODAY?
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
from app import branch_scope, tenancy                            # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.models import Patient                                   # noqa: E402
from app.services import claim_switch, currency                  # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

set_current_pharmacy(5)
db = SessionLocal()
tenancy.stamp(db); branch_scope.stamp(db)

print("=" * 78)
print("SCHEME ROWS WHOSE PAID CLAIMS DISAGREE WITH THEIR OWN LABEL")
print("=" * 78)
rows = db.execute(sa.text("""
    select a.id, a.name, upper(coalesce(a.currency_code,'')) as label,
           c.currency_code as sent_in, count(*) as claims,
           sum(c.amount_approved) as approved
      from claims c join medical_aids a on a.id = c.medical_aid_id
     where c.pharmacy_id = 5 and c.status in ('approved','partial')
       and upper(coalesce(a.currency_code,'')) <> upper(coalesce(c.currency_code,''))
     group by a.id, a.name, a.currency_code, c.currency_code
     order by count(*) desc""")).all()
for r in rows:
    print(f"   {r.name:<30} labelled {r.label:<4} but {r.claims:>3} paid "
          f"claims were sent as {r.sent_in}, {r.approved:.2f} allowed")

print()
print("=" * 78)
print("WHAT THE MONEY RULE SAYS FOR THOSE PATIENTS TODAY")
print("=" * 78)
for r in rows:
    people = db.execute(sa.text("""
        select p.id from patients p
         where p.pharmacy_id = 5 and p.medical_aid_id = :a
         order by p.id limit 4"""), {"a": r.id}).all()
    total = db.execute(sa.text(
        "select count(*) from patients where pharmacy_id = 5 "
        "and medical_aid_id = :a"), {"a": r.id}).scalar_one()
    print(f"   {r.name} - {total} patients, label {r.label}, "
          f"paid in {r.sent_in}")
    for (who,) in people:
        p = db.get(Patient, who)
        route = claim_switch.route_in(db, p, "USD")
        money, rate = currency.for_a_claim(db, p)
        flag = ""
        if r.sent_in and money != r.sent_in:
            flag = ("  <-- WOULD NOW CONVERT AWAY FROM THE MONEY THEY WERE "
                    f"PAID IN, x{rate}")
        print(f"      patient {who:<7} fund "
              f"{p.funder_fund_code or '(none)':<8} -> "
              f"{getattr(getattr(route,'funder',None),'name',None) or '-':<24}"
              f" {money} x{rate}{flag}")
    print()
db.close()
