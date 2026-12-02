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

from datetime import date as _today                         # noqa: E402
from sqlalchemy import func, select                          # noqa: E402
from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.tenancy import unscoped                             # noqa: E402
from app import branch_scope as _reach                       # noqa: E402
from app.services.quarantine import HELD as _q_held          # noqa: E402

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
                        m.StockBatch.status != _q_held)
                .group_by(m.StockBatch.branch_id).all())
    line = "  ".join(f"{int(free.get(b.id) or 0):>{wide},}" for b in branches)
    print(f"{'not quarantined':16}  {line}")

    # WHAT A DISPENSER CAN ACTUALLY BE OFFERED, which is a narrower question
    # than "what is here" and is the one the dispensary and inventory screens
    # ask. `branches.on_hand_many(sellable_only=True)` requires a batch to be
    # un-quarantined AND to carry an expiry date that has not passed, because
    # the FEFO walk refuses undated and expired stock by name. So a branch can
    # hold a shelf full of goods and offer zero of it.
    from app.services import quarantine as _q
    rules = {
        "sellable": lambda q: q.filter(
            m.StockBatch.status != _q.HELD,
            m.StockBatch.expiry_date.isnot(None),
            m.StockBatch.expiry_date >= _today.today()),
        "  no expiry date": lambda q: q.filter(
            m.StockBatch.expiry_date.is_(None)),
        "  expired": lambda q: q.filter(
            m.StockBatch.expiry_date.isnot(None),
            m.StockBatch.expiry_date < _today.today()),
        "  quarantined": lambda q: q.filter(m.StockBatch.status == _q.HELD),
    }
    for label, narrow in rules.items():
        got = dict(narrow(db.query(m.StockBatch.branch_id,
                                   func.sum(m.StockBatch.quantity_remaining))
                          .filter(m.StockBatch.pharmacy_id == PHARMACY,
                                  m.StockBatch.quantity_remaining > 0))
                   .group_by(m.StockBatch.branch_id).all())
        line = "  ".join(f"{int(got.get(b.id) or 0):>{wide},}"
                         for b in branches)
        print(f"{label:16}  {line}")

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
            # WHAT THEY CAN ACTUALLY SEE, not where they are filed. These are
            # different questions and the gap between them is the only way a
            # branch leaks on a correctly written query: `branch_scope.for_user`
            # returns None - meaning EVERY shop - for `all_branches`, for a
            # platform admin, and for anybody with no branch, and it widens
            # for every unexpired `UserBranch` cover row.
            reach = _reach.for_user(db, u)
            if reach is None:
                sees = "  <- SEES EVERY BRANCH"
            elif reach == {b.id}:
                sees = ""
            else:
                other = sorted(reach - {b.id})
                sees = f"  <- also sees branch {', '.join(map(str, other))}"
            print(f"    {u.role:12} {u.full_name or u.username}{gone}{sees}")

    # CAN THE DISPENSARY QUEUE BE PLACED AT ALL?
    #
    # A prescription has no branch column, so the only link to a counter is
    # `started_by_id` - the dispenser who captured it - and through them their
    # branch. That makes this the measurement that decides whether the queue
    # can be compartmentalised: a waiting line whose script has no starter, or
    # whose starter is in no branch, cannot be placed, and shows on every
    # console rather than vanishing from all of them.
    print("\nwhere the waiting dispensary work can be placed")
    counted: dict[str, int] = {}
    # ALL THREE CONDITIONS, AS `worklist.pending` APPLIES THEM.
    #
    # This counted only two of them - not draft or cancelled, and not marked
    # `not_dispensed` - and left out the one that does the actual work: the
    # quantity ordered must still exceed the quantity already handed out.
    # Without it this reported 265,897 lines "waiting" at CareXpress, which
    # is their entire dispensing history, and I read that as an import that
    # had never been marked dispensed. It was nothing of the kind: 265,833 of
    # those lines are fully dispensed and the real queue is 64. A count that
    # restates two thirds of a rule answers a different question confidently.
    handed = (select(m.Dispensing.prescription_item_id.label("item_id"),
                     func.coalesce(func.sum(m.Dispensing.quantity), 0)
                     .label("qty"))
              .group_by(m.Dispensing.prescription_item_id).subquery())
    already = func.coalesce(handed.c.qty, 0)
    rows = (db.query(m.Prescription.started_by_id, m.PrescriptionItem.id)
            .join(m.PrescriptionItem,
                  m.PrescriptionItem.prescription_id == m.Prescription.id)
            .outerjoin(handed, handed.c.item_id == m.PrescriptionItem.id)
            .filter(m.Prescription.pharmacy_id == PHARMACY,
                    m.Prescription.status.notin_(("draft", "cancelled")),
                    m.PrescriptionItem.not_dispensed.is_(False),
                    func.coalesce(m.PrescriptionItem.quantity, 0) > already)
            .all())
    homes = {u.id: u.branch_id for u in db.query(m.User)
             .filter(m.User.pharmacy_id == PHARMACY).all()}
    at = {b.id: (b.code or str(b.id)) for b in branches}
    for started_by, _item in rows:
        if started_by is None:
            key = "no starter at all - shows everywhere"
        elif started_by not in homes:
            key = "starter is not a user of this shop"
        elif homes[started_by] is None:
            key = "starter is in no branch - shows everywhere"
        else:
            key = at.get(homes[started_by], f"branch {homes[started_by]}")
        counted[key] = counted.get(key, 0) + 1
    for key, n in sorted(counted.items(), key=lambda kv: -kv[1]):
        print(f"    {key:42} {n:>8,}")
    if not rows:
        print("    nothing is waiting to be dispensed.")

    # HOW OLD THAT WORK IS, which decides whether it is a queue or a history.
    # A dispensary queue is today's and this week's. Six figures of it spread
    # over past years is an import that was never marked dispensed, and
    # scoping it by branch would tidy a list that should not exist.
    from sqlalchemy import extract
    print("\n    the same waiting work, by the year of the script:")
    yr = extract("year", m.Prescription.date_prescribed).label("yr")
    years = (db.query(yr, func.count(m.PrescriptionItem.id))
             .join(m.PrescriptionItem,
                   m.PrescriptionItem.prescription_id == m.Prescription.id)
             .outerjoin(handed, handed.c.item_id == m.PrescriptionItem.id)
             .filter(m.Prescription.pharmacy_id == PHARMACY,
                     m.Prescription.status.notin_(("draft", "cancelled")),
                     m.PrescriptionItem.not_dispensed.is_(False),
                     func.coalesce(m.PrescriptionItem.quantity, 0) > already)
             .group_by(yr).order_by(yr).all())
    for year, n in years:
        label = str(int(year)) if year is not None else "no date"
        print(f"      {label:>8}  {n:>8,}")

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
