"""Let a product be dispensed in parts of a pack.

WHAT WAS ACTUALLY WRONG. Nothing rounds 0.1 up to 1. Every quantity in the
ledger - prescription_items, dispensings, sale_items, stock_batches - is an
INTEGER, and that is deliberate: a shelf counted in fractions cannot be
reconciled against a physical count, and FEFO cannot hand out two thirds of
a capsule. The fractions a pharmacy needs are already supported, through
`units_per_pack`: the UNIT is the thing dispensed and the PACK is the thing
bought, and `per_unit()` is the pack price over the pack size.

STOCKINETTE PLAIN 4 IN had `units_per_pack = 1`, so the system believed a
roll was indivisible and the smallest thing anybody could dispense was a
whole one at $63.75. Set it to 10 and the counter types 1 for a tenth of a
roll: whole numbers all the way down, and a tenth costs a tenth.

THE STOCK HAS TO BE RE-COUNTED IN THE NEW UNIT IN THE SAME BREATH. The
batches hold "1", meaning one roll. The moment a unit means a tenth, that
same 1 means a tenth of a roll, and the shelf silently falls from two rolls
to a fifth of one. Both are multiplied here, in one transaction with the
change that makes it necessary.

    python -E make_divisible.py 17605 10
    python -E make_divisible.py 17605 10 --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                    # noqa: E402

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import Product, StockBatch                     # noqa: E402


def main() -> int:
    if len(ARGS) != 2:
        raise SystemExit("python -E make_divisible.py <product_id> <per_pack>")
    pid, want = int(ARGS[0]), int(ARGS[1])
    if want < 1:
        raise SystemExit("A pack holds at least one unit.")
    db = job_session()
    tenancy.set_current_pharmacy(5)
    try:
        with branch_scope.every_branch():
            product = db.get(Product, pid)
            if product is None:
                raise SystemExit(f"No product {pid}")
            was = product.per_pack
            if was == want:
                print(f"  {product.name} is already {want} to a pack.")
                return 0
            if was != 1:
                # Re-counting stock only has one honest answer when the old
                # unit was the whole pack. Anything else and somebody has
                # to say what the existing figures mean.
                raise SystemExit(
                    f"{product.name} is already divided {was} ways. Changing "
                    f"it again needs a person to say what the stock figures "
                    f"mean, so this refuses rather than guess.")

            batches = (db.query(StockBatch)
                       .filter(StockBatch.product_id == pid).all())
            print(f"\n  {product.name}  (#{pid})")
            print(f"    a pack is {was} unit -> {want} units")
            print(f"    the pack price is unchanged at {product.unit_price}")
            print(f"    so one unit goes from {product.unit_price:.2f} to "
                  f"{(product.unit_price or 0) / want:.2f}")
            print(f"\n    {len(batches)} batch(es) re-counted in the new unit:")
            for b in batches:
                print(f"      branch {b.branch_id} {b.batch_number!r}: "
                      f"{b.quantity_remaining} -> "
                      f"{int(b.quantity_remaining or 0) * want}")
            total = sum(int(b.quantity_remaining or 0) for b in batches) * want
            print(f"    quantity_on_hand {product.quantity_on_hand} -> {total}")

            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0
            product.units_per_pack = want
            for b in batches:
                b.quantity_received = int(b.quantity_received or 0) * want
                b.quantity_remaining = int(b.quantity_remaining or 0) * want
            product.quantity_on_hand = total
            db.commit()
            print(f"\n  written. One unit is now a {1}/{want} of a pack.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
