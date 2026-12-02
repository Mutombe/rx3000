"""Where each branch's stock batches came from, and which carry dates.
READ ONLY - counts only.

    python batch_origin_remote.py            # CareXpress, pharmacy 5
    python batch_origin_remote.py 13

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHY THIS EXISTS

Chinamano holds 738,988 dispensable units and nothing undated. Lobengula holds
288,170 and can offer 234, because 287,935 of its units carry no expiry date.
Both branches belong to one shop and were loaded from one pharmacy's records,
so the difference is not the data - it is the route the data came in by.

No importer in `app/importers` sets a real expiry: the only one that mentions
the field writes `expiry_date=None` deliberately, because the pharmacy's count
file says how many and never which batch. So Chinamano's dates came from
somewhere else, and this says where by grouping the batches on the two fields
that record their provenance - `batch_number` and `reference` - which is the
only honest way to find a route nobody documented.
"""
from __future__ import annotations

import os
import pathlib
import sys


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

from sqlalchemy import case, func                            # noqa: E402
from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped       # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY}\n")

db = SessionLocal()
with unscoped():
    branches = {b.id: (b.code or str(b.id)) for b in
                db.query(m.Branch)
                .filter(m.Branch.pharmacy_id == PHARMACY).all()}
set_current_pharmacy(PHARMACY)

B = m.StockBatch
dated = case((B.expiry_date.isnot(None), 1), else_=0)

print("batches holding stock, by branch and by what names them")
print(f"{'branch':10} {'batch_number':22} {'batches':>8} {'units':>10} "
      f"{'dated':>8}")
rows = (db.query(B.branch_id, B.batch_number,
                 func.count(B.id),
                 func.sum(B.quantity_remaining),
                 func.sum(dated))
        .filter(B.pharmacy_id == PHARMACY, B.quantity_remaining > 0)
        .group_by(B.branch_id, B.batch_number)
        .order_by(func.sum(B.quantity_remaining).desc())
        .limit(25).all())
for branch_id, name, n, units, with_date in rows:
    where = branches.get(branch_id, str(branch_id))
    said = (name or "(blank)")[:22]
    print(f"{where:10} {said:22} {n:>8,} {int(units or 0):>10,} "
          f"{int(with_date or 0):>8,}")

print("\nthe same, by the reference the movement was filed under")
print(f"{'branch':10} {'reference':28} {'batches':>8} {'units':>10} "
      f"{'dated':>8}")
rows = (db.query(B.branch_id, B.reference,
                 func.count(B.id),
                 func.sum(B.quantity_remaining),
                 func.sum(dated))
        .filter(B.pharmacy_id == PHARMACY, B.quantity_remaining > 0)
        .group_by(B.branch_id, B.reference)
        .order_by(func.sum(B.quantity_remaining).desc())
        .limit(25).all())
for branch_id, ref, n, units, with_date in rows:
    where = branches.get(branch_id, str(branch_id))
    said = (ref or "(blank)")[:28]
    print(f"{where:10} {said:28} {n:>8,} {int(units or 0):>10,} "
          f"{int(with_date or 0):>8,}")

print("\nwhen they were received, by branch")
day = func.date(B.received_at)
rows = (db.query(B.branch_id, day, func.count(B.id), func.sum(dated))
        .filter(B.pharmacy_id == PHARMACY, B.quantity_remaining > 0)
        .group_by(B.branch_id, day)
        .order_by(func.count(B.id).desc()).limit(14).all())
print(f"{'branch':10} {'received':14} {'batches':>8} {'dated':>8}")
for branch_id, when, n, with_date in rows:
    where = branches.get(branch_id, str(branch_id))
    print(f"{where:10} {str(when)[:14]:14} {n:>8,} {int(with_date or 0):>8,}")

db.close()
