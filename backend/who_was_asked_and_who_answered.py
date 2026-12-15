"""2,325 memberships have been asked which fund they are on. 13 got an answer.

Read only. No patient names, no membership numbers.

WHY THIS AND NOT THE 320. The fund walk is the thing everything downstream
rests on - the fingerprint, the routing and the money all read
`patients.funder_fund_code`. This counts, per scheme row, how often it was
asked and how often the funder said anything, so the 0.56% is attributed to
the administrators that are fund-blind rather than left as a mystery.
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

print("=" * 92)
print("ASKED vs ANSWERED, PER SCHEME ROW (only rows that were asked)")
print("=" * 92)
print(f"  {'scheme':<36} {'label':<5} {'patients':>8} {'asked':>6} "
      f"{'named':>6} {'linked fund':<14}")
for r in db.execute(sa.text("""
    select a.name as scheme, coalesce(a.currency_code,'') as label,
           count(*) as pts,
           count(*) filter (where p.funder_fund_seen_at is not null) as asked,
           count(*) filter (where coalesce(p.funder_fund_code,'') <> '') as named,
           (select string_agg(distinct f.switch_fund_code, '/')
              from funders f where f.medical_aid_id = a.id and f.active) as fund
      from patients p join medical_aids a on a.id = p.medical_aid_id
     where p.pharmacy_id = 5
     group by a.id, a.name, a.currency_code
    having count(*) filter (where p.funder_fund_seen_at is not null) > 0
     order by count(*) filter (where p.funder_fund_seen_at is not null) desc""")).all():
    print(f"  {r.scheme[:36]:<36} {r.label or '-':<5} {r.pts:>8} {r.asked:>6} "
          f"{r.named:>6} {(r.fund or '(none)')[:14]:<14}")

t = db.execute(sa.text("""
    select count(*) filter (where p.funder_fund_seen_at is not null) as asked,
           count(*) filter (where coalesce(p.funder_fund_code,'') <> '') as named,
           count(*) filter (where p.funder_fund_seen_at is not null
                              and coalesce(p.funder_fund_code,'') = '') as empty
      from patients p where p.pharmacy_id = 5
        and p.medical_aid_id is not null""")).first()
print(f"\n  asked {t.asked}; named {t.named}; asked and told nothing {t.empty}")

print()
print("=" * 92)
print("WHEN THE ASKING HAPPENED")
print("=" * 92)
for r in db.execute(sa.text("""
    select date_trunc('day', p.funder_fund_seen_at)::date as day,
           count(*) as asked,
           count(*) filter (where coalesce(p.funder_fund_code,'') <> '') as named
      from patients p where p.pharmacy_id = 5
       and p.funder_fund_seen_at is not null
     group by 1 order by 1""")).all():
    print(f"  {r.day}   asked {r.asked:>5}   named {r.named:>3}")
db.close()
