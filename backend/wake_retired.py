"""Put back into use the products these transfers actually moved.

A branch does not transfer a product it has stopped selling. Where a line on
a signed inter-branch document names a product the catalogue has marked out
of use, the catalogue is behind the shelf - so the product is woken rather
than the stock being left off.

ONLY THE ONES ON THE PAPER. 359 products are inactive and most of them are
inactive for good reason; this touches only those named on a document that
has been transcribed and reconciled, and says which document named each.

    python -E wake_retired.py
    python -E wake_retired.py --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()
sys.path.insert(0, "ibt_data")

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import Product                                 # noqa: E402

from transfers import TRANSFERS                                # noqa: E402

sys.path.insert(0, ".")
from load_transfers import find                                # noqa: E402


def main() -> int:
    db = job_session()
    tenancy.set_current_pharmacy(5)
    try:
        with branch_scope.every_branch():
            woke: dict[int, tuple] = {}
            for doc in TRANSFERS:
                for code, name, packs, cost, nett in doc["lines"]:
                    product, _how = find(db, code, name, doc["reference"])
                    if product is None:
                        # The matcher only looks at active products for the
                        # name rules, so an inactive one is found by code.
                        rows = (db.query(Product)
                                .filter(Product.stock_code == (code or ""))
                                .all()) if code else []
                        product = rows[0] if len(rows) == 1 else None
                    if product is not None and not product.active:
                        woke[product.id] = (product, doc["reference"], name)

            print(f"\n  {len(woke)} product(s) on a reconciled document are "
                  f"marked out of use:\n")
            for product, ref, said in woke.values():
                print(f"    {product.id:>6} {str(product.stock_code):12s} "
                      f"{product.name[:40]:42s} named on {ref}")

            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0
            for product, _ref, _said in woke.values():
                product.active = True
            db.commit()
            print(f"\n  {len(woke)} put back into use")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
