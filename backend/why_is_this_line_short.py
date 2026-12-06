"""Say why the dispensary refuses a line the shelf appears to hold.

    python why_is_this_line_short.py --pharmacy 5 ELTROXIN
    python why_is_this_line_short.py --pharmacy 5 --branch 12 "GLYDA DAPAGLIFLOZIN"

"3 lines want more than the shelf holds" over a shelf that visibly holds them
has one cause nearly every time: the medicine is at ANOTHER BRANCH. The check
is scoped to the counter the patient is standing at, and `quantity_on_hand` on
the product row is the whole pharmacy - 870 units of ELTROXIN 50MCG across
three CareXpress shops, 15 of them at Central Ave.

This prints the batches behind a product, branch by branch, with the figure
the console shows and the figure the Finish check allows beside each other, so
the reason is a fact rather than a guess. It was neither packs nor undated
stock; both were investigated and both were wrong.

Read-only. It opens a transaction, counts, and closes without writing.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
from datetime import date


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
parser.add_argument("name", help="any part of the product's name")
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--branch", type=int, default=None, help="only this branch")
parser.add_argument("--local", action="store_true",
                    help="run against backend/rx3000.db instead of the hosted database")
args = parser.parse_args()

if not args.local:
    os.environ["DATABASE_URL"] = _target()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from app.database import SessionLocal                            # noqa: E402
from app import models as m                                      # noqa: E402
from app.services import branches as _branches                   # noqa: E402
from app.tenancy import unscoped                                 # noqa: E402

TODAY = date.today()


def why(batch: m.StockBatch) -> str:
    """The single reason this batch cannot be dispensed, or an empty string.

    UNDATED IS NOT ONE OF THEM. `helpers.may_go_out` admits a null expiry, by
    the pharmacy's own decision - two branches opened from a stock export with
    no expiry column, and refusing that stock closed a shop full of medicine.
    An earlier version of this script called it a refusal and agreed with a
    diagnosis that was wrong.
    """
    if batch.status == "quarantined":
        return "quarantined"
    if batch.expiry_date is not None and batch.expiry_date < TODAY:
        return f"expired {batch.expiry_date:%d %b %Y}"
    return ""


db = SessionLocal()
with unscoped():
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy,
                        m.Product.name.ilike(f"%{args.name}%"))
                .order_by(m.Product.name).all())
    if not products:
        sys.exit(f"No product at pharmacy {args.pharmacy} matches {args.name!r}.")

    names = {b.id: b.name for b in db.query(m.Branch)
             .filter(m.Branch.pharmacy_id == args.pharmacy).all()}

    for product in products:
        print(f"\n{product.name}  (product {product.id}, "
              f"pack of {product.pack_size or 1})")

        batches = (db.query(m.StockBatch)
                   .filter(m.StockBatch.product_id == product.id,
                           m.StockBatch.quantity_remaining > 0)
                   .order_by(m.StockBatch.branch_id, m.StockBatch.id).all())
        if args.branch is not None:
            batches = [b for b in batches if b.branch_id == args.branch]
        if not batches:
            print("  no batch with anything left in it")
            continue

        print(f"  products.quantity_on_hand = {product.quantity_on_hand or 0:,}"
              "   <- the WHOLE pharmacy. Never a shelf, and never what the "
              "console should show.")

        for batch in batches:
            reason = why(batch)
            print(f"    {names.get(batch.branch_id, f'branch {batch.branch_id}'):<26} "
                  f"batch {batch.id:<8} {batch.quantity_remaining:>8,} unit(s)  "
                  + (reason or ("can be dispensed"
                                + (" (no date on it yet)"
                                   if batch.expiry_date is None else ""))))

        # THE TWO SCREENS, BRANCH BY BRANCH, from the one function they both
        # call - so this cannot drift away from the product, and a filter that
        # drops a whole branch is visible rather than averaged away.
        #
        # `branch_id=None` means the GROUP, which is the figure this script
        # exists to tell apart from a shelf, so a branch is always named.
        shelves = sorted({b.branch_id for b in batches})
        print(f"\n  {'branch':<26} {'on the shelf':>13} {'Finish allows':>14}")
        for branch_id in shelves:
            physical = _branches.on_hand_many(
                db, [product.id], branch_id).get(product.id, 0)
            sellable = _branches.on_hand_many(
                db, [product.id], branch_id, sellable_only=True).get(product.id, 0)
            note = "" if physical == sellable else "   <- these must agree"
            print(f"  {names.get(branch_id, f'branch {branch_id}'):<26} "
                  f"{physical:>13,} {sellable:>14,}{note}")
db.close()
