"""What each branch of a shop actually holds, read from the hosted database.
READ ONLY - it opens no transaction that writes and calls no service.

    python branches_remote.py            # CareXpress, pharmacy 5
    python branches_remote.py 13         # another tenant

Same contract as `check_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported, because that module reads
`DATABASE_URL` once and never looks again.

WHY THIS EXISTS

"Has that branch got its prices and stock?" cannot be answered from a screen,
because the three things in the question live at three different depths and
only one of them is per-branch at all:

    prices      on `Product`, which has NO branch_id - the catalogue is
                shop-wide, so every branch of a shop shares one price list and
                a branch cannot be missing prices on its own
    stock       on `StockBatch.branch_id` - genuinely per branch, and the
                shop-wide `Product.quantity_on_hand` is the SUM, so a shop can
                read fully stocked while a branch holds nothing
    repeats     on `PrescriptionItem.repeats_allowed`, which has no branch_id
                either - a repeat belongs to a script, not to a counter

So a branch that has never traded looks identical to a stocked one on any
figure read off the product, and the only honest answer is a count per branch.

IT ALSO ANSWERS WHO IS THERE, which has the same trap in reverse: there is no
`manager_id` on a branch. "Manager" is a USER's `role` plus their `branch_id`,
and the branch's own `responsible_pharmacist` is FREE TEXT - a name typed on
the licence, not a link to a user. The two can disagree, and only one of them
is what the law cares about, so both are printed.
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

from sqlalchemy import func                                  # noqa: E402
from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.tenancy import unscoped                             # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY}\n")

db = SessionLocal()
with unscoped():
    shop = db.query(m.Pharmacy).filter(m.Pharmacy.id == PHARMACY).first()
    print(f"shop: {shop.name if shop else '(no such pharmacy)'}\n")

    branches = (db.query(m.Branch)
                .filter(m.Branch.pharmacy_id == PHARMACY)
                .order_by(m.Branch.id).all())
    if not branches:
        sys.exit("this shop has no branches at all.")

    # ----------------------------------------------------- what is per branch
    def per_branch(model, label):
        """One grouped count, so a branch with nothing still prints a zero."""
        rows = dict(db.query(model.branch_id, func.count(model.id))
                    .filter(model.pharmacy_id == PHARMACY)
                    .group_by(model.branch_id).all())
        return label, rows

    counts = [
        per_branch(m.StockBatch, "stock batches"),
        per_branch(m.Sale, "sales"),
        per_branch(m.StockMovement, "movements"),
        per_branch(m.GoodsReceipt, "deliveries"),
        per_branch(m.PurchaseOrder, "orders"),
        per_branch(m.Shift, "shifts"),
    ]

    wide = max(len(b.code or str(b.id)) for b in branches)
    wide = max(wide, 13)
    head = "  ".join(f"{(b.code or b.id):>{wide}}" for b in branches)
    print(f"{'':16}  {head}")
    for label, rows in counts:
        line = "  ".join(f"{rows.get(b.id, 0):>{wide},}" for b in branches)
        print(f"{label:16}  {line}")

    # Stock on hand per branch, in units, from the batches themselves - the
    # product's own figure is the shop total and cannot answer this.
    held = dict(db.query(m.StockBatch.branch_id,
                         func.sum(m.StockBatch.quantity_remaining))
                .filter(m.StockBatch.pharmacy_id == PHARMACY)
                .group_by(m.StockBatch.branch_id).all())
    line = "  ".join(f"{int(held.get(b.id) or 0):>{wide},}" for b in branches)
    print(f"{'units on shelf':16}  {line}")
    # HELD IS NOT THE SAME AS ON THE SHELF. A quarantined batch is counted,
    # costed and NOT dispensable, so a branch can read stocked and have
    # nothing it may sell.
    free = dict(db.query(m.StockBatch.branch_id,
                         func.sum(m.StockBatch.quantity_remaining))
                .filter(m.StockBatch.pharmacy_id == PHARMACY,
                        m.StockBatch.status != "held")
                .group_by(m.StockBatch.branch_id).all())
    line = "  ".join(f"{int(free.get(b.id) or 0):>{wide},}" for b in branches)
    print(f"{'not quarantined':16}  {line}")

    # ------------------------------------------- and what is NOT per branch
    P = m.Product
    products = db.query(P).filter(P.pharmacy_id == PHARMACY)
    total = products.count()
    priced = products.filter(P.unit_price > 0).count()
    costed = products.filter(P.cost_price > 0).count()
    print(f"\nthe catalogue is shop-wide - every branch above shares it:")
    print(f"  products            {total:>8,}")
    print(f"  priced              {priced:>8,}")
    print(f"  with a cost         {costed:>8,}")

    I = m.PrescriptionItem
    items = db.query(I).filter(I.pharmacy_id == PHARMACY)
    print(f"\nrepeats hang off the script, not the branch:")
    print(f"  prescription lines  {items.count():>8,}")
    print(f"  repeats allowed     "
          f"{items.filter(I.repeats_allowed > 0).count():>8,}")
    print(f"  repeats used        "
          f"{items.filter(I.repeats_used > 0).count():>8,}")
    print(f"  on auto refill      "
          f"{items.filter(I.auto_refill.is_(True)).count():>8,}")
    print(f"  repeat requests     "
          f"{db.query(m.RepeatRequest).filter(m.RepeatRequest.pharmacy_id == PHARMACY).count():>8,}")

    # ----------------------------------------------------- who is where
    print("\nwho is at each branch "
          "(role + branch_id on the user; the branch itself has no manager)")
    for b in branches:
        mark = " [default]" if b.is_default else ""
        froze = " [FROZEN]" if getattr(b, "frozen", False) else ""
        print(f"\n  {b.code or b.id} - {b.name}{mark}{froze}")
        says = (b.responsible_pharmacist or "").strip()
        print(f"    responsible pharmacist on the licence: "
              f"{says if says else 'nothing typed'}")
        staff = (db.query(m.User)
                 .filter(m.User.pharmacy_id == PHARMACY,
                         m.User.branch_id == b.id)
                 .order_by(m.User.role, m.User.full_name).all())
        if not staff:
            print("    nobody is assigned to this branch")
        for u in staff:
            gone = "" if u.active else "  (deactivated)"
            print(f"    {u.role:12} {u.full_name or u.username}{gone}")

    loose = (db.query(m.User)
             .filter(m.User.pharmacy_id == PHARMACY,
                     m.User.branch_id.is_(None))
             .order_by(m.User.role, m.User.full_name).all())
    if loose:
        print(f"\n  assigned to no branch ({len(loose)}) - these reach every "
              f"counter or none, depending on all_branches:")
        for u in loose:
            gone = "" if u.active else "  (deactivated)"
            every = "  all branches" if u.all_branches else ""
            print(f"    {u.role:12} {u.full_name or u.username}{every}{gone}")

db.close()
