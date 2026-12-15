"""The 320 on rows with no fund: has their funder ever been asked, and could it be?

Read only. No patient names, no membership numbers.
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

print("=" * 86)
print("PATIENTS ON A SCHEME ROW WITH NO FUND OF ITS OWN")
print("=" * 86)
for r in db.execute(sa.text("""
    select a.name as scheme,
           count(*) as pts,
           count(*) filter (where coalesce(p.funder_fund_code,'') <> '') as named,
           count(*) filter (where p.funder_fund_seen_at is not null) as asked,
           count(*) filter (where coalesce(p.medical_aid_number,'') = '') as nocard
      from patients p join medical_aids a on a.id = p.medical_aid_id
     where p.pharmacy_id = 5
       and not exists (select 1 from funders f
                        where f.medical_aid_id = a.id and f.active
                          and coalesce(f.currency_code,'') <> '')
     group by a.name order by count(*) desc""")).all():
    print(f"  {r.scheme[:36]:<36} {r.pts:>4} patients  named {r.named:>3}  "
          f"asked {r.asked:>3}  no card {r.nocard:>3}")

tot = db.execute(sa.text("""
    select count(*) as pts,
           count(*) filter (where coalesce(p.funder_fund_code,'') <> '') as named,
           count(*) filter (where p.funder_fund_seen_at is not null) as asked,
           count(*) filter (where coalesce(p.medical_aid_number,'') = '') as nocard
      from patients p join medical_aids a on a.id = p.medical_aid_id
     where p.pharmacy_id = 5
       and not exists (select 1 from funders f
                        where f.medical_aid_id = a.id and f.active
                          and coalesce(f.currency_code,'') <> '')""")).first()
print(f"\n  total {tot.pts}; fund named by the funder {tot.named}; "
      f"ever asked {tot.asked}; no membership number {tot.nocard}")

print()
print("=" * 86)
print("AND ACROSS THE WHOLE SHOP, FOR SCALE")
print("=" * 86)
a = db.execute(sa.text("""
    select count(*) as insured,
           count(*) filter (where coalesce(p.funder_fund_code,'') <> '') as named,
           count(*) filter (where p.funder_fund_seen_at is not null) as asked
      from patients p
     where p.pharmacy_id = 5 and p.medical_aid_id is not null""")).first()
print(f"  insured patients {a.insured}; fund named {a.named}; ever asked {a.asked}")
db.close()
