"""Two faults the live-claim probe exposed, measured whole.

Read only.

1. TWO CLAIMS CARRIED THE SAME CLAIM NUMBER. A claim number is what a
   pharmacy, a funder and NH263 all name a claim by. If it repeats, two
   claims are one claim on every screen and in every statement.

2. THE CLAIM ROWS CARRIED NO PHARMACY. A row with no pharmacy and none in
   force is invisible to every tenant - the same class of fault as the
   audit rows fixed on 15 December.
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
from app.tenancy import unscoped                                 # noqa: E402

db = SessionLocal()
with unscoped():
    q = db.execute

    print("=" * 74)
    print("1. CLAIM NUMBERS THAT NAME MORE THAN ONE CLAIM")
    print("=" * 74)
    total = q(sa.text("select count(*) from claims")).scalar_one()
    dup = q(sa.text("""
        select count(*) from (select claim_number from claims
         where coalesce(claim_number,'') <> ''
         group by claim_number having count(*) > 1) x""")).scalar_one()
    rows = q(sa.text("""
        select claim_number, count(*) as n, min(id) as lo, max(id) as hi
          from claims where coalesce(claim_number,'') <> ''
         group by claim_number having count(*) > 1
         order by n desc, max(id) desc limit 12""")).all()
    print(f"   claims in all            : {total}")
    print(f"   numbers used twice or more: {dup}")
    for r in rows:
        print(f"      {r.claim_number}  x{r.n}  claims {r.lo}..{r.hi}")

    print()
    print("=" * 74)
    print("2. CLAIMS WITH NO PHARMACY ON THEM")
    print("=" * 74)
    none_ph = q(sa.text(
        "select count(*) from claims where pharmacy_id is null")).scalar_one()
    print(f"   claims with no pharmacy  : {none_ph} of {total}")
    for r in q(sa.text("""
        select date_trunc('day', created_at)::date as d, count(*) as n
          from claims where pharmacy_id is null
         group by 1 order by 1 desc limit 10""")):
        print(f"      {r.d}  {r.n}")
    print()
    for r in q(sa.text("""
        select coalesce(pharmacy_id, 0) as ph, count(*) as n
          from claims group by 1 order by 1""")):
        print(f"      pharmacy {r.ph}: {r.n}")

    print()
    print("=" * 74)
    print("3. AND THE SAME QUESTION OF THE SALES AND SCRIPTS BEHIND THEM")
    print("=" * 74)
    for t in ("sales", "prescriptions", "claim_events", "dispensings"):
        n = q(sa.text(f"select count(*) from {t} where pharmacy_id is null")
              ).scalar_one()
        a = q(sa.text(f"select count(*) from {t}")).scalar_one()
        print(f"      {t:<16} {n} of {a} carry no pharmacy")
db.close()
