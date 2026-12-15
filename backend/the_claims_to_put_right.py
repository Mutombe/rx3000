"""The claims filed under a drawn fund, as a list somebody can act on.

READ ONLY. Writes a CSV for the dispensary. Contacts no funder, changes
nothing. The CSV holds patient names, so it is not committed and not printed
here beyond counts and totals.
"""
import csv, io, os, pathlib, sys


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    for line in io.open(env, encoding="utf-8", newline=""):
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()
import sqlalchemy as sa  # noqa: E402
from app.database import engine  # noqa: E402

#: The drawn fund has just been cleared from `patients`, so the link has to be
#: rebuilt from the claim's own history. `claims.medical_aid_id` is the scheme
#: the claim was raised under; the fund it actually reached is in the switch
#: trail. Where the trail is gone, the currency it was denominated in against
#: the scheme's own currency is still the whole tell.
Q = """
select c.claim_number, c.created_at::date as filed,
       p.first_name || ' ' || p.last_name as patient,
       p.medical_aid_number as membership,
       a.name as scheme, a.currency_code as scheme_money,
       c.currency_code as claimed_in, c.status,
       c.amount_claimed, c.amount_approved, c.patient_liable
from claims c
join patients p on p.id = c.patient_id
join medical_aids a on a.id = c.medical_aid_id
where c.claim_number is not null
  and coalesce(a.currency_code,'') <> ''
  and coalesce(c.currency_code,'') <> ''
  and a.currency_code <> c.currency_code
order by c.amount_claimed desc
"""

out = pathlib.Path.home() / "Downloads" / "claims-filed-in-the-wrong-money.csv"
with engine.connect() as cx:
    rows = cx.execute(sa.text(Q)).fetchall()

with io.open(out, "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["claim", "filed", "patient", "membership", "scheme",
                "scheme is in", "claim went out in", "status",
                "asked", "funder allowed", "patient was charged"])
    for r in rows:
        w.writerow([r.claim_number, r.filed, r.patient, r.membership, r.scheme,
                    r.scheme_money, r.claimed_in, r.status,
                    f"{float(r.amount_claimed or 0):.2f}",
                    f"{float(r.amount_approved or 0):.2f}",
                    f"{float(r.patient_liable or 0):.2f}"])

live = [r for r in rows if (r.status or "").lower() not in ("reversed", "rejected")]
print(f"claims whose money disagrees with their scheme : {len(rows)}")
print(f"  still standing (not reversed, not rejected)  : {len(live)}")
print()
for money in sorted({(r.claimed_in or "?") for r in rows}):
    these = [r for r in live if (r.claimed_in or "?") == money]
    if not these:
        continue
    print(f"  sent as {money:<4} {len(these):>3} claims   "
          f"asked {sum(float(r.amount_claimed or 0) for r in these):>12,.2f}   "
          f"allowed {sum(float(r.amount_approved or 0) for r in these):>12,.2f}   "
          f"patient charged {sum(float(r.patient_liable or 0) for r in these):>10,.2f}")
print()
print(f"written: {out}")
