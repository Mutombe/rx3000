"""Claims filed under a fund whose currency contradicts the patient's scheme.

READ ONLY. No funder is contacted. This is the money already out of the door
because `the_fund_they_answer_on` trusted a fund NH263 drew rather than one it
named.
"""
import io, os, pathlib, sys


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    for line in io.open(env, encoding="utf-8", newline=""):
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()
import sqlalchemy as sa  # noqa: E402
from app.database import engine  # noqa: E402

SUSPECT = """
with named as (
  select distinct on (p.id)
         p.id as patient_id, p.medical_aid_id,
         a.name as scheme, a.currency_code as label,
         f.name as fund, f.currency_code as settles_in,
         f.switch_fund_code as code
  from patients p
  join medical_aids a on a.id = p.medical_aid_id
  join funders f on upper(f.switch_fund_code) = upper(p.funder_fund_code)
                and f.active
  where coalesce(p.funder_fund_code,'') <> ''
  order by p.id, f.id
)
select n.scheme, n.label, n.fund, n.code, n.settles_in,
       c.currency_code as claimed_in, c.status,
       count(*) as claims,
       sum(c.amount_claimed)  as claimed,
       sum(c.amount_approved) as approved
from named n
join claims c on c.patient_id = n.patient_id
where n.label is not null and n.settles_in is not null
  and n.label <> n.settles_in
  and c.claim_number is not null
group by 1,2,3,4,5,6,7
order by sum(c.amount_claimed) desc
"""

with engine.connect() as cx:
    rows = cx.execute(sa.text(SUSPECT)).fetchall()

print("=" * 92)
print("CLAIMS FILED FOR A PATIENT WHOSE FUND CONTRADICTS THEIR SCHEME")
print("=" * 92)
if not rows:
    print("none")
    raise SystemExit(0)

print(f"{'scheme (what the counter saw)':<30} {'fund the claim went to':<28} "
      f"{'sent':<5} {'status':<10} {'n':>4} {'claimed':>13}")
for r in rows:
    print(f"  {(r.scheme or '')[:28]:<30} {(r.fund or '')[:26]:<28} "
          f"{(r.claimed_in or '?'):<5} {(r.status or '?')[:9]:<10} "
          f"{r.claims:>4} {float(r.claimed or 0):>13,.2f}")

print()
by_money = {}
for r in rows:
    k = r.claimed_in or "?"
    by_money[k] = by_money.get(k, [0, 0.0, 0.0])
    by_money[k][0] += r.claims
    by_money[k][1] += float(r.claimed or 0)
    by_money[k][2] += float(r.approved or 0)
print("exposure, by the money the claim was denominated in:")
for k, (n, asked, paid) in sorted(by_money.items()):
    print(f"  {k:<5} {n:>4} claims   asked {asked:>14,.2f}   "
          f"funder allowed {paid:>14,.2f}")
print()
print(f"claims affected in total : {sum(r.claims for r in rows)}")
