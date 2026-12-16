"""Manual claims typed in one money and recorded in another.

`record_by_hand` has read `paid_by_line` as the FUND's currency since
21aea13b, 10 December 2026 - and the backend deploys on every push. The
console only began supplying it in the fund's currency in 8e67154c, 13
December, and that did not reach a till until release 1.8.214 at 20:27 on 15
December. Between 1.8.186 (12 December 08:35) and 1.8.214 every till typed a
BASE-currency figure into a field the server read as the fund's, so on any
fund that settles in ZiG the funder's share was divided by the rate and the
till asked for the difference.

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

print("=== every claim recorded by hand, and whether its money matched the "
      "till's ===")
rows = db.execute(sa.text("""
    select c.id, c.claim_number, c.created_at, c.status, c.currency_code,
           c.amount_claimed, c.amount_approved, c.patient_liable,
           s.total as sale_total, s.currency_code as sale_cur,
           a.name as scheme
      from claims c
      join sales s on s.id = c.sale_id
      left join medical_aids a on a.id = c.medical_aid_id
     where c.pharmacy_id = 5 and c.recorded_by_hand is true
     order by c.created_at""")).all()

rate = db.execute(sa.text("""
    select units_per_base from exchange_rates
     where pharmacy_id = 5 and currency_code = 'ZWG'
     order by effective_from desc limit 1""")).scalar() or 35.0
print(f"    (the ZiG rate on file is {rate} to the dollar)\n")

hurt = []
for r in rows:
    mixed = (r.currency_code or "") != (r.sale_cur or "")
    mark = ""
    if mixed and r.amount_approved:
        typed = float(r.amount_approved)
        whole = float(r.sale_total or 0)
        # WHICH MONEY THE PERSON MEANT, decided by the only evidence there is.
        #
        # A figure LARGER than the whole sale cannot be dollars - a funder
        # does not allow more than was asked - so it was typed in ZiG and the
        # server read it correctly. A figure that fits inside the sale reads
        # as a plausible dollar amount, and as ZiG it is a thirty-fifth of
        # itself, which on these sales is implausibly small. Only the second
        # kind is counted, so the total below is the floor and not a guess.
        if typed > whole + 0.005:
            mark = "  (larger than the sale, so it can only have been ZiG)"
        else:
            would_have = round(max(whole - typed, 0.0), 2)
            over = round(float(r.patient_liable) - would_have, 2)
            if over > 0.5:
                mark = f"  <-- OVER-ASKED by {over:.2f}"
                hurt.append((r, over, would_have))
    print(f"  {r.claim_number} {r.created_at:%m-%d %H:%M} {r.status:<9} "
          f"claim {r.currency_code} approved {r.amount_approved:>9} | "
          f"sale {r.sale_cur} {r.sale_total:>7} | till asked "
          f"{r.patient_liable:>8}{mark}")

print(f"\n=== {len(hurt)} manual claim(s) where the till asked for more than "
      f"the typed figure meant ===")
total = 0.0
for r, over, would_have in hurt:
    total += over
    print(f"  {r.claim_number} {r.created_at:%Y-%m-%d %H:%M} "
          f"{str(r.scheme)[:26]:<27} sale {r.sale_total:>7} "
          f"till asked {r.patient_liable:>8}, should have been "
          f"{would_have:>8}, over by {over:>8.2f}")
print(f"  total over-asked: {total:.2f} (in the till's own money)")
