"""Set every product's `quantity_on_hand` to what its batches hold.

THE COLUMN IS A CACHE AND THE BATCHES ARE THE RECORD. Where they disagree
the batches win: they are what a dispensing walks, what a count is made
against, and the only one of the two that knows a branch, a date and a
status.

The code that let them drift is fixed - the opening-stock import added
`elsewhere + dated + keep` and an undated non-OPENING batch was in none of
those three terms. This corrects what that left behind.

ONE TENANT AT A TIME, NAMED. Nothing sweeps the estate.

    python -E fix_qoh_drift.py 5
    python -E fix_qoh_drift.py 5 --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv
ASKED = [a for a in sys.argv[1:] if not a.startswith("--")]


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                    # noqa: E402

from app import branch_scope, helpers, tenancy                 # noqa: E402
from app.database import job_session                           # noqa: E402

DRIFT = text("""
  with shelf as (
    select product_id, sum(quantity_remaining) units
      from stock_batches where pharmacy_id = :p and quantity_remaining > 0
     group by product_id)
  select p.id, coalesce(p.quantity_on_hand,0), coalesce(shelf.units,0)
    from products p left join shelf on shelf.product_id = p.id
   where p.pharmacy_id = :p
     and coalesce(p.quantity_on_hand,0) <> coalesce(shelf.units,0)
""")


def main() -> int:
    if not ASKED:
        raise SystemExit("Name the pharmacy id, e.g. 5.")
    pharmacy = int(ASKED[0])
    db = job_session()
    tenancy.set_current_pharmacy(pharmacy)
    try:
        with branch_scope.every_branch():
            rows = db.execute(DRIFT, {"p": pharmacy}).all()
            low = [r for r in rows if r[1] < r[2]]
            high = [r for r in rows if r[1] > r[2]]
            blind = [r for r in rows if r[1] <= 0 < r[2]]
            print(f"\n  pharmacy {pharmacy}: {len(rows):,} product(s) "
                  f"disagree with their batches")
            print(f"    {len(low):,} reading LOW  by {sum(r[2]-r[1] for r in low):,} units")
            print(f"    {len(high):,} reading HIGH by {sum(r[1]-r[2] for r in high):,} units")
            print(f"    {len(blind):,} reading zero or less over real stock")

            # A COLUMN HIGHER THAN THE SHELF IS A DIFFERENT QUESTION, AND IT
            # IS NOT ALWAYS THIS SCRIPT'S TO ANSWER. On a tenant whose
            # products were seeded with a figure and never given batches,
            # zeroing the column empties the shop. Named rather than
            # guessed: the caller sees both counts before deciding.
            if high and not WRITE:
                print(f"\n    NOTE: the {len(high):,} reading high will be "
                      f"brought DOWN to their batches. On a tenant seeded "
                      f"with figures and no batches that empties the shop - "
                      f"check that is what you want.")
            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0
            changed = helpers.recount_from_batches(db, [r[0] for r in rows])
            db.commit()
            left = db.execute(DRIFT, {"p": pharmacy}).all()
            print(f"\n  {changed:,} row(s) recounted; {len(left):,} still "
                  f"disagree")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
