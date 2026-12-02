"""How many claims had more medicines than the form could print.
READ ONLY - counts only.

    python claim_lines_remote.py            # CareXpress, pharmacy 5
    python claim_lines_remote.py 13

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHY

`claim_form.FORM.table.rows` is 5, and all three renderers walked the FORM's
rows rather than the claim's lines, so a sixth medicine was dropped without a
word - on the sheet that goes to the funder and the one the patient is handed.
This says how many claims that happened to, which is the difference between a
tidy-up and a live billing fault.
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
ROWS = 5

from sqlalchemy import func                                 # noqa: E402
from app.database import SessionLocal                       # noqa: E402
from app import models as m                                 # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped      # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
with unscoped():
    db = SessionLocal()
    shop = db.query(m.Pharmacy).filter(m.Pharmacy.id == PHARMACY).first()
    print(f"pharmacy {PHARMACY}: {shop.name if shop else '(none)'}\n")
set_current_pharmacy(PHARMACY)

# -------------------------------------------------- scripts, by line count
per = (db.query(m.PrescriptionItem.prescription_id.label("rx"),
                func.count(m.PrescriptionItem.id).label("n"))
       .filter(m.PrescriptionItem.pharmacy_id == PHARMACY)
       .group_by(m.PrescriptionItem.prescription_id)
       .subquery())
rows = db.query(per.c.n, func.count(per.c.rx)).group_by(per.c.n) \
         .order_by(per.c.n).all()
total = sum(int(c) for _, c in rows)
over = sum(int(c) for n, c in rows if int(n) > ROWS)
print(f"prescriptions with any line:            {total:,}")
print(f"of those, MORE than {ROWS} medicines:        {over:,}"
      f"   ({100 * over / total:.1f}%)" if total else "")
print(f"\nmedicines per script, where it is over {ROWS}")
for n, count in rows:
    if int(n) > ROWS:
        lost = int(n) - ROWS
        print(f"  {int(n):>3} medicines   {int(count):>6,} script(s)"
              f"   {lost} would have been dropped each")
if not any(int(n) > ROWS for n, _ in rows):
    print("  none: every script fits on one sheet")

# ------------------------------------------- and the ones actually claimed
print("\nthe same, counting only scripts a claim was raised for")
claimed = (db.query(per.c.n, func.count(func.distinct(per.c.rx)))
           .join(m.SaleItem,
                 m.SaleItem.prescription_item_id.isnot(None))
           .filter(per.c.n > ROWS)
           .group_by(per.c.n).order_by(per.c.n).all())
if claimed:
    for n, count in claimed:
        print(f"  {int(n):>3} medicines   {int(count):>6,} script(s)")
else:
    print("  none reached a claim")

db.close()
