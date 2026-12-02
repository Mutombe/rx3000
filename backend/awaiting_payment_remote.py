"""Where an unpaid bag lands, and who can see it.
READ ONLY - counts and reads only.

    python awaiting_payment_remote.py            # CareXpress, pharmacy 5

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHY

"When they dispense for cash, the item does not appear in the awaiting
payments queue. Sometimes."

Sometimes is the word that matters: a fault that happened every time would
have been reported on day one. So this asks what is DIFFERENT about the ones
that go missing, and the suspect is the branch.

`POST /prescriptions/{id}/dispense` builds its `Sale(...)` without a
`branch_id` - the till's own route sets one, that route does not. What
happens next is decided by `branch_scope.stamp`, which fills a missing branch
from the REQUEST'S SCOPE and only when that names exactly one shop:

  a dispenser placed at one branch   the sale is stamped with it
  an admin, or anybody covering      `for_user` answers None, the pharmacy
  more than one shop                 has three branches, so nothing is
                                     stamped and the sale belongs nowhere

A sale belonging nowhere is kept by the read filter - `branch_id IS NULL` is
explicitly allowed through - so it appears at EVERY branch rather than
vanishing. That is the leak the dispensary reported separately.

The disappearance has to be the other way round: a bag stamped with one
branch, looked for from another. This counts both.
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

from sqlalchemy import func, or_                            # noqa: E402
from app.database import SessionLocal                       # noqa: E402
from app import models as m                                 # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped      # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
db = SessionLocal()
with unscoped():
    shop = db.query(m.Pharmacy).filter(m.Pharmacy.id == PHARMACY).first()
    branches = {b.id: b.code for b in db.query(m.Branch).filter(
        m.Branch.pharmacy_id == PHARMACY).all()}
print(f"pharmacy {PHARMACY}: {shop.name if shop else '(none)'}\n")
set_current_pharmacy(PHARMACY)

S, SI = m.Sale, m.SaleItem
UNPAID = ("pending", "part_paid")


def where(bid):
    return branches.get(bid, "NO BRANCH - shows at every shop") if bid \
        else "NO BRANCH - shows at every shop"


# ----------------------------------------------- every unpaid bag, by branch
print("sales awaiting payment, by the branch they were stamped with")
rows = (db.query(S.branch_id, func.count(S.id))
        .filter(S.pharmacy_id == PHARMACY, S.status.in_(UNPAID))
        .group_by(S.branch_id).order_by(func.count(S.id).desc()).all())
total = sum(int(n) for _, n in rows)
for bid, n in rows:
    print(f"  {where(bid):<34} {int(n):>6,}")
print(f"  {'':<34} {total:>6,} in all")

# -------------------------------- and the same split by where it came from
# A bag raised at the dispensary has lines pointing at a script. One rung up
# at the counter does not.
from_dispensary = (db.query(SI.sale_id)
                   .filter(SI.prescription_item_id.isnot(None))
                   .distinct().subquery())
print("\nthe same, counting ONLY bags raised at the dispensary")
rows = (db.query(S.branch_id, func.count(S.id))
        .filter(S.pharmacy_id == PHARMACY, S.status.in_(UNPAID),
                S.id.in_(db.query(from_dispensary.c.sale_id)))
        .group_by(S.branch_id).order_by(func.count(S.id).desc()).all())
disp = sum(int(n) for _, n in rows)
for bid, n in rows:
    print(f"  {where(bid):<34} {int(n):>6,}")
print(f"  {'':<34} {disp:>6,} raised at a dispensary")
print(f"  {'':<34} {total - disp:>6,} rung up at a counter")

# ----------------------------------- does the sale agree with its cashier?
print("\nTHE TEST THAT MATTERS: the sale's branch against the branch of the")
print("person who rang it up. Where they disagree, the bag is waiting on a")
print("till the dispenser cannot see.")
U = m.User
pairs = (db.query(S.branch_id, U.branch_id, func.count(S.id))
         .join(U, U.id == S.cashier_id)
         .filter(S.pharmacy_id == PHARMACY, S.status.in_(UNPAID))
         .group_by(S.branch_id, U.branch_id)
         .order_by(func.count(S.id).desc()).all())
agree = disagree = homeless = 0
print(f"\n  {'sale stamped':<34} {'person placed at':<34} {'bags':>6}")
for sale_b, user_b, n in pairs:
    n = int(n)
    mark = ""
    if sale_b is None:
        homeless += n
        mark = "   <- belongs nowhere, shows everywhere"
    elif user_b is None:
        mark = "   <- person covers every shop"
    elif sale_b == user_b:
        agree += n
    else:
        disagree += n
        mark = "   <- MISMATCH"
    print(f"  {where(sale_b):<34} "
          f"{(branches.get(user_b) or 'no branch'):<34} {n:>6,}{mark}")

print(f"\n  agreeing:            {agree:,}")
print(f"  disagreeing:         {disagree:,}")
print(f"  belonging nowhere:   {homeless:,}")

# ------------------------------------------------------- and who they are
print("\nwho raises unpaid bags, and where they are placed")
people = (db.query(U.username, U.full_name, U.branch_id, func.count(S.id))
          .join(S, S.cashier_id == U.id)
          .filter(S.pharmacy_id == PHARMACY, S.status.in_(UNPAID))
          .group_by(U.username, U.full_name, U.branch_id)
          .order_by(func.count(S.id).desc()).limit(12).all())
for username, name, bid, n in people:
    placed = branches.get(bid) or "NOT PLACED - so nothing they write is stamped"
    print(f"  {str(username)[:16]:<16} {str(name or '')[:24]:<24} "
          f"{placed:<44} {int(n):>5,}")

db.close()

# ===================================================================
# THE MEASURABLE FORM OF "IT DID NOT SHOW UP"
#
# A dispensing that reached nobody's till is a script line marked dispensed
# with no sale line pointing back at it. That is the complaint stated as a
# query, and it does not depend on anybody remembering what they saw.
# ===================================================================
db2 = SessionLocal()
set_current_pharmacy(PHARMACY)
D = m.Dispensing
print()
print("=" * 64)
print("medicine handed over, and whether a sale was ever raised for it")
print()
print("`dispensings.sale_id` is the link. NULL there is the complaint stated")
print("as a query: the medicine left the shelf and no till was ever asked")
print("for the money.")
print()
handed = db2.query(func.count(D.id)).filter(
    D.pharmacy_id == PHARMACY).scalar()
nosale = db2.query(func.count(D.id)).filter(
    D.pharmacy_id == PHARMACY, D.sale_id.is_(None)).scalar()
print(f"  dispensings recorded:              {int(handed or 0):>8,}")
print(f"  WITH NO SALE AT ALL:               {int(nosale or 0):>8,}", end="")
print(f"   ({100*(nosale or 0)/handed:.2f}%)" if handed else "")

if nosale:
    print()
    print("  by how the medicine went out")
    for kind, n in (db2.query(D.dispense_type, func.count(D.id))
                    .filter(D.pharmacy_id == PHARMACY, D.sale_id.is_(None))
                    .group_by(D.dispense_type)
                    .order_by(func.count(D.id).desc()).all()):
        print(f"    {str(kind or '(not said)'):<24} {int(n):>8,}")
    print()
    print("  by month, so a fault that has been fixed looks different from")
    print("  one that is still happening")
    month = func.to_char(D.dispensed_at, "YYYY-MM")
    for when, n in (db2.query(month, func.count(D.id))
                    .filter(D.pharmacy_id == PHARMACY, D.sale_id.is_(None))
                    .group_by(month).order_by(month.desc()).limit(8).all()):
        print(f"    {str(when):<24} {int(n):>8,}")
    print()
    print("  and by who dispensed it")
    for name, n in (db2.query(m.User.full_name, func.count(D.id))
                    .join(m.User, m.User.id == D.dispensed_by_id)
                    .filter(D.pharmacy_id == PHARMACY, D.sale_id.is_(None))
                    .group_by(m.User.full_name)
                    .order_by(func.count(D.id).desc()).limit(8).all()):
        print(f"    {str(name or '(nobody recorded)')[:30]:<30} {int(n):>6,}")
db2.close()

# ===================================================================
# THE SAME QUESTION, WITHOUT THE IMPORT
#
# 264,997 of the above are "CareXpress Administrator", spread evenly over
# every month back to April: that is the legacy load, which created
# dispensing history without sales because there were no sales to create.
# It says nothing about what happens at the counter today. This asks only
# about medicine handed over by a named member of staff.
# ===================================================================
db3 = SessionLocal()
set_current_pharmacy(PHARMACY)
D = m.Dispensing
U = m.User
print()
print("=" * 64)
print("the same, counting only dispensings by named staff")
print()
imported = (db3.query(U.id).filter(
    U.full_name == "CareXpress Administrator").subquery())
real = (db3.query(D)
        .filter(D.pharmacy_id == PHARMACY,
                D.dispensed_by_id.isnot(None),
                ~D.dispensed_by_id.in_(db3.query(imported.c.id))))
handed = real.count()
nosale = real.filter(D.sale_id.is_(None)).count()
print(f"  dispensings by staff:              {handed:>8,}")
print(f"  WITH NO SALE AT ALL:               {nosale:>8,}", end="")
print(f"   ({100*nosale/handed:.2f}%)" if handed else "")

if nosale:
    print()
    print("  who, and when")
    for name, n in (db3.query(U.full_name, func.count(D.id))
                    .join(U, U.id == D.dispensed_by_id)
                    .filter(D.pharmacy_id == PHARMACY, D.sale_id.is_(None),
                            ~D.dispensed_by_id.in_(db3.query(imported.c.id)))
                    .group_by(U.full_name)
                    .order_by(func.count(D.id).desc()).limit(10).all()):
        print(f"    {str(name or '(nobody)')[:32]:<32} {int(n):>6,}")
    month = func.to_char(D.dispensed_at, "YYYY-MM")
    print()
    for when, n in (db3.query(month, func.count(D.id))
                    .filter(D.pharmacy_id == PHARMACY, D.sale_id.is_(None),
                            ~D.dispensed_by_id.in_(db3.query(imported.c.id)))
                    .group_by(month).order_by(month.desc()).limit(6).all()):
        print(f"    {str(when):<32} {int(n):>6,}")
db3.close()
