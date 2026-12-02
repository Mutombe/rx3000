"""Why the dispensary queue holds six figures of lines. READ ONLY.

    python queue_origin_remote.py            # CareXpress, pharmacy 5
    python queue_origin_remote.py 13

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported. Counts only - it opens no
transaction that writes.

WHAT IT IS FOR

`worklist.pending` calls a line waiting when three things are true: the script
is not draft or cancelled, the line is not marked `not_dispensed`, and the
quantity ordered is greater than the quantity already handed out. On CareXpress
that is 265,897 lines dated from 2021, which is not a queue - it is the whole
dispensing history. A dispensary queue is today's and this week's.

Before anything is corrected, this answers WHICH of the three conditions is
letting history through, because the three have completely different fixes:

  no dispensings at all     the import brought scripts and not the supplies
                            against them, so every line reads as never handed
                            out. The correction is to record what went out.
  short dispensings         the supplies came but the quantities disagree, so
                            a line 29 of 30 dispensed stays in the queue for
                            ever. The correction is a tolerance or a closure.
  the flag                  `not_dispensed` is what a dispenser sets to say a
                            line was deliberately not supplied, and if the
                            import left it false on history, that is the
                            field to correct.

It also asks whether the work was PAID for or CLAIMED, because a script with
money taken against it was dispensed in the old system whatever this database
says about it, and that is the safest possible evidence that a line is history
rather than a patient still waiting.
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

from sqlalchemy import func, select                          # noqa: E402
from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped       # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY}\n")

db = SessionLocal()
with unscoped():
    shop = db.query(m.Pharmacy).filter(m.Pharmacy.id == PHARMACY).first()
    print(f"shop: {shop.name if shop else '(no such pharmacy)'}\n")
set_current_pharmacy(PHARMACY)

I, P, D = m.PrescriptionItem, m.Prescription, m.Dispensing

# How much of each line has gone out, as `worklist` computes it.
handed = (select(D.prescription_item_id.label("item_id"),
                 func.coalesce(func.sum(D.quantity), 0).label("qty"))
          .group_by(D.prescription_item_id).subquery())
already = func.coalesce(handed.c.qty, 0)

waiting = (db.query(I)
           .join(P, I.prescription_id == P.id)
           .outerjoin(handed, handed.c.item_id == I.id)
           .filter(P.pharmacy_id == PHARMACY,
                   P.status.notin_(("draft", "cancelled")),
                   I.not_dispensed.is_(False),
                   func.coalesce(I.quantity, 0) > already))
total = waiting.count()
print(f"lines the console calls waiting: {total:,}\n")
if not total:
    sys.exit("nothing is waiting; there is nothing to explain.")


def share(n: int) -> str:
    return f"{n:>9,}  ({100 * n / total:.1f}%)"


# ------------------------------------------- 1. which condition lets it in
print("WHY EACH LINE IS STILL IN THE QUEUE")
never = waiting.filter(already == 0).count()
print(f"  nothing dispensed at all   {share(never)}")
part = waiting.filter(already > 0).count()
print(f"  part dispensed             {share(part)}")

# ------------------------------------------- 2. was it paid for anyway
print("\nWAS IT PAID FOR OR CLAIMED ANYWAY")
print("  (money against a script is evidence it went out, whatever the")
print("   dispensing rows say)")
# A sale reaches a script through the dispensings on its lines.
sold = (select(D.prescription_item_id)
        .where(D.sale_id.isnot(None)))
with_sale = waiting.filter(I.id.in_(sold)).count()
print(f"  has a dispensing with a sale {share(with_sale)}")

# A claim reaches a script through the sale it was raised on, not directly -
# `Claim` carries no prescription_id. Left out rather than guessed at.
print("  (a claim carries no prescription_id, so it is reached through the")
print("   sale; the sale count above already answers the same question)")

# ------------------------------------------- 3. who captured it
print("\nWHO CAPTURED IT")
no_starter = waiting.filter(P.started_by_id.is_(None)).count()
print(f"  no starter recorded         {share(no_starter)}")
print(f"  a starter recorded          {share(total - no_starter)}")

# ------------------------------------------- 4. the status it sits in
print("\nTHE STATUS OF THE SCRIPT")
for st, n in (db.query(P.status, func.count(I.id))
              .join(I, I.prescription_id == P.id)
              .outerjoin(handed, handed.c.item_id == I.id)
              .filter(P.pharmacy_id == PHARMACY,
                      P.status.notin_(("draft", "cancelled")),
                      I.not_dispensed.is_(False),
                      func.coalesce(I.quantity, 0) > already)
              .group_by(P.status)
              .order_by(func.count(I.id).desc()).all()):
    print(f"  {str(st):>16}  {share(n)}")

# ------------------------------------------- 5. and what IS marked dispensed
print("\nFOR CONTRAST, LINES THE QUEUE DOES NOT HOLD")
every_line = (db.query(I).join(P, I.prescription_id == P.id)
              .filter(P.pharmacy_id == PHARMACY))
print(f"  prescription lines in all   {every_line.count():>9,}")
print(f"  marked not_dispensed        "
      f"{every_line.filter(I.not_dispensed.is_(True)).count():>9,}")
print(f"  on a draft or cancelled rx  "
      f"{every_line.filter(P.status.in_(('draft', 'cancelled'))).count():>9,}")
print(f"  fully dispensed             "
      f"{db.query(I).join(P, I.prescription_id == P.id)
         .outerjoin(handed, handed.c.item_id == I.id)
         .filter(P.pharmacy_id == PHARMACY,
                 func.coalesce(I.quantity, 0) <= already).count():>9,}")
print(f"  dispensing rows in all      "
      f"{db.query(D).filter(D.pharmacy_id == PHARMACY).count():>9,}")

db.close()
