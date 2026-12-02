"""Duplicates in the awaiting-payment list: how many, and what made them.
READ ONLY - counts and reads only.

    python duplicate_sales_remote.py            # CareXpress, pharmacy 5
    python duplicate_sales_remote.py 13

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHY THE GAP IN SECONDS IS THE WHOLE DIAGNOSIS

"The same bag twice in the awaiting-payment list" has at least four causes and
they need four different fixes, so guessing is worse than not looking:

  under ~2 seconds   one press that reached the server twice - a double click,
                     a retried fetch, a barcode gun firing the Enter key
                     twice. Fixed at the door, with an idempotency key or a
                     disabled button.
  2-60 seconds       the counter was told the sale failed when it had not, and
                     rang it again. That is the failure `_filing_step` in
                     pos_router was written for: marks 57990786 and 58472785
                     on 14 November, where "Something went wrong at our end"
                     was shown about a sale that had completely succeeded.
  minutes to hours   two people serving one patient, or the dispensary raising
                     a second sale for a script already billed. Fixed by
                     showing the first one, not by refusing the second.
  no pattern         two genuine visits. Not a duplicate at all, and a rule
                     that refuses these is a rule that loses real money.

So this groups the unpaid sales by what a human would call "the same bag" -
same patient, same total, same day - and prints the gap between them, the
cashier, and whether the lines match.
"""
from __future__ import annotations

import os
import pathlib
import sys
from collections import defaultdict


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
PHARMACY = int(sys.argv[1]) if len(sys.argv) > 1 else 5

from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped       # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY}\n")

db = SessionLocal()
with unscoped():
    shop = db.query(m.Pharmacy).filter(m.Pharmacy.id == PHARMACY).first()
    print(f"shop: {shop.name if shop else '(no such pharmacy)'}")
set_current_pharmacy(PHARMACY)

S = m.Sale
#: The list the till actually shows. `pending` and `part_paid` both, because
#: "awaiting payment" is two states - a part payment leaves a sale still owed
#: for, and the till's own list asks for both.
unpaid = (db.query(S)
          .filter(S.pharmacy_id == PHARMACY,
                  S.status.in_(("pending", "part_paid")))
          .order_by(S.created_at).all())
print(f"sales awaiting payment: {len(unpaid):,}\n")
if not unpaid:
    sys.exit("nothing is awaiting payment; there is nothing to group.")

# ------------------------------------------------- group the look-alikes
groups: dict[tuple, list] = defaultdict(list)
for sale in unpaid:
    when = sale.created_at
    key = (sale.patient_id or 0,
           round(float(sale.total or 0), 2),
           when.date() if when else None)
    groups[key].append(sale)

dupes = {k: v for k, v in groups.items() if len(v) > 1}
copies = sum(len(v) - 1 for v in dupes.values())
print(f"groups that look like one bag rung up more than once: {len(dupes):,}")
print(f"extra copies inside them:                             {copies:,}")
if not dupes:
    sys.exit("\nno duplicates by that definition.")

# ------------------------------------------------- what made them
bands = {"under 2 seconds": 0, "2 to 60 seconds": 0,
         "1 to 60 minutes": 0, "over an hour": 0, "no timestamp": 0}
same_user = 0
pairs = 0
for rows in dupes.values():
    rows = sorted(rows, key=lambda s: (s.created_at or 0))
    for before, after in zip(rows, rows[1:]):
        pairs += 1
        if not (before.created_at and after.created_at):
            bands["no timestamp"] += 1
            continue
        gap = (after.created_at - before.created_at).total_seconds()
        if gap < 2:
            bands["under 2 seconds"] += 1
        elif gap < 60:
            bands["2 to 60 seconds"] += 1
        elif gap < 3600:
            bands["1 to 60 minutes"] += 1
        else:
            bands["over an hour"] += 1
        if (before.cashier_id or before.user_id or 0) == \
           (after.cashier_id or after.user_id or 0):
            same_user += 1

print("\nthe gap between one copy and the next")
for label, n in bands.items():
    if n:
        print(f"  {label:20} {n:>6,}   "
              f"({100 * n / pairs:.0f}% of {pairs:,} pairs)")
print(f"\n  rung up by the SAME person: {same_user:,} of {pairs:,} pairs")

# ------------------------------------------------- the worst few, in full
print("\nthe five largest groups, in full")
for key, rows in sorted(dupes.items(), key=lambda kv: -len(kv[1]))[:5]:
    who_id, total, day = key
    rows = sorted(rows, key=lambda s: (s.created_at or 0))
    name = "(no customer)"
    if who_id:
        got = db.get(m.Patient, who_id) or db.get(m.Customer, who_id) \
            if hasattr(m, "Customer") else db.get(m.Patient, who_id)
        if got is not None:
            name = (f"{getattr(got, 'first_name', '')} "
                    f"{getattr(got, 'last_name', '')}").strip() \
                or getattr(got, "name", "") or f"#{who_id}"
    print(f"\n  {name} - {total:,.2f} on {day} - {len(rows)} copies")
    for sale in rows:
        lines = len(sale.items or [])
        print(f"    {sale.sale_number:>16}  {sale.created_at}  "
              f"{sale.status:10} {lines} line(s)")

db.close()
