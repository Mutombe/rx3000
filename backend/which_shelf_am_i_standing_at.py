"""Which shelf the dispensary draws from, and what happens to an unplaced user.

    python -E which_shelf_am_i_standing_at.py --pharmacy 5

`dispensing_router._branch_of` asks `branches.standing_branch`, which answers
"where is this person placed" and returns NOTHING for somebody who covers
several shops without having said which one. `_branch_of` then falls through
to `branches.default_branch` rather than refusing - deliberately, because a
dispensary that will not hand over medicine is not an acceptable answer to a
configuration question.

So an account with no branch on record is silently standing at the DEFAULT
branch, whichever that is. At a three-shop pharmacy where one shop has been
trading since September and two were loaded from a stock export in November,
that is the difference between a full shelf and an almost empty one - and
nothing on screen says which shop the figures belong to.

This prints the default, every branch's shelf size, and how many accounts
would be placed there by that fall-through. NO NAMES: a count is the whole of
what this question needs.

Read-only.
"""
from __future__ import annotations

import argparse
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


parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--local", action="store_true",
                    help="run against backend/rx3000.db instead of the hosted database")
args = parser.parse_args()

if not args.local:
    os.environ["DATABASE_URL"] = _target()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from sqlalchemy import func                                      # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app import models as m                                      # noqa: E402
from app.tenancy import unscoped                                 # noqa: E402

# DELIBERATELY NOT `branches.default_branch`, WHICH WRITES.
#
# It is a resolver with a repair in it: given no default it marks the lowest
# branch as one and COMMITS, and given no branch at all it creates "Main
# branch". That is right for a till booting up and wrong for a script whose
# whole purpose is to report. Called here it would have written to CareXpress,
# which is read-only. The flag is read instead.

db = SessionLocal()
with unscoped():
    rows = (db.query(m.StockBatch.branch_id,
                     func.count(m.StockBatch.id),
                     func.coalesce(func.sum(m.StockBatch.quantity_remaining), 0))
            .join(m.Product, m.Product.id == m.StockBatch.product_id)
            .filter(m.Product.pharmacy_id == args.pharmacy,
                    m.StockBatch.quantity_remaining > 0)
            .group_by(m.StockBatch.branch_id).all())
    shelf = {b: (int(n), int(q or 0)) for b, n, q in rows}

    unplaced = (db.query(func.count(m.User.id))
                .filter(m.User.pharmacy_id == args.pharmacy,
                        m.User.active.is_(True),
                        m.User.branch_id.is_(None)).scalar() or 0)
    placed = (db.query(func.count(m.User.id))
              .filter(m.User.pharmacy_id == args.pharmacy,
                      m.User.active.is_(True),
                      m.User.branch_id.isnot(None)).scalar() or 0)

    # SCOPED TO THIS PHARMACY, because a real request is. `Branch` carries the
    # tenant mixin, so inside a request `db.query(Branch).filter(is_default)`
    # only ever sees this pharmacy's branches - and a probe running unscoped
    # finds ANOTHER TENANT'S default and reports it as the answer. It did, on
    # the first run of this script: "RX5000 Pharmacy Central", which is not a
    # CareXpress shop at all.
    marked = (db.query(m.Branch)
              .filter(m.Branch.is_default.is_(True),
                      m.Branch.pharmacy_id == args.pharmacy)
              .order_by(m.Branch.id).first())
    lowest = (db.query(m.Branch)
              .filter(m.Branch.pharmacy_id == args.pharmacy)
              .order_by(m.Branch.id).first())
    # What `default_branch` WOULD answer, worked out without letting it.
    would = marked or lowest

    print(f"{'branch':<28} {'batches':>9} {'units':>12}   ")
    for branch in (db.query(m.Branch)
                   .filter(m.Branch.pharmacy_id == args.pharmacy)
                   .order_by(m.Branch.id)):
        batches, units = shelf.get(branch.id, (0, 0))
        mark = "  <- THE DEFAULT" if would is not None and branch.id == would.id else ""
        print(f"{branch.name:<28} {batches:>9,} {units:>12,}{mark}")
    if marked is None:
        print("\nNo branch carries the default flag. The first till to ask "
              "would set it on the lowest id and commit.")

    print(f"\n{placed} active account(s) are placed at a branch.")
    if unplaced:
        where = would.name if would is not None else "a branch it would create"
        print(f"{unplaced} are placed NOWHERE, so the dispensary puts them at "
              f"{where}")
        print("   - whatever shop they are actually standing in. Set a branch "
              "on each of those\n     accounts, or every stock figure they "
              "see is another shop's.")
    else:
        print("None are unplaced, so nobody is silently drawing from the "
              "default branch.")
db.close()
