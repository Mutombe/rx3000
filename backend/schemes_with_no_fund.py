"""Scheme rows carrying patients but no fund, and what that bills them in.

READ ONLY. When a scheme row links no funder, `currency.for_a_patient` has
nothing to read and falls back to the BASE currency - so the claim is
denominated in base whatever the funder actually settles in. That is the same
financial error as a drawn fund, from a different cause: a row nobody linked.
"""
import io, os, pathlib, sys


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
import sqlalchemy as sa                                          # noqa: E402
from app import nexus_funders as nf                              # noqa: E402
from app.database import engine                                  # noqa: E402

#: What each administrator actually settles in, from their own register.
money_of = {}
for name, cur, fc, sub, fund in nf.FUNDS:
    money_of.setdefault((fc or "").upper(), set()).add((cur or "").upper())

with engine.connect() as cx:
    rows = cx.execute(sa.text("""
        select a.id, a.name, a.currency_code as label,
               (select count(*) from funders f
                 where f.medical_aid_id = a.id and f.active) as funds,
               (select count(*) from patients p
                 where p.medical_aid_id = a.id and p.pharmacy_id = 5) as patients,
               (select count(*) from claims c
                 where c.medical_aid_id = a.id and c.claim_number is not null)
                 as claims
        from medical_aids a
        order by 5 desc""")).fetchall()

bare = [r for r in rows if r.funds == 0 and r.patients > 0]
print(f"scheme rows at Care Xpress with patients : "
      f"{len([r for r in rows if r.patients > 0])}")
print(f"  ...of those, linking NO fund at all    : {len(bare)}")
print(f"  patients on them                       : {sum(r.patients for r in bare):,}")
print(f"  claims already filed on them           : {sum(r.claims for r in bare):,}")
print()
print(f"  {'scheme row':<34} {'label':<6} {'patients':>8} {'claims':>7}")
for r in sorted(bare, key=lambda r: -r.patients)[:24]:
    print(f"  {(r.name or '')[:33]:<34} {(r.label or '(none)'):<6} "
          f"{r.patients:>8} {r.claims:>7}")
