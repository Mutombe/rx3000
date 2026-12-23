"""Split GRV261200033, which two documents were loaded onto by mistake.

WHAT HAPPENED. `load_transfers` booked CRN0000245 and then CRN0000246,
both from Lobengula, in one run. `grv.open_for` reuses one OPEN receipt per
supplier per person per day - right at a counter and wrong for a loader - so
the second document's 24 lines went onto the first document's receipt.
Sixty lines, one invoice number, and CRN0000246 named nowhere.

No stock was lost and none was doubled: every line is on the right shelf at
the right cost. What is wrong is the paperwork, and the paperwork is what
the two branches reconcile against.

HOW IT IS PUT RIGHT. The 24 lines that belong to CRN0000246 are taken off
through `receiving.remove_line`, which REVERSES the stock the same way it
was booked rather than deleting the row - so the shelf and the movement log
still agree while the repair is half done. The receipt is then signed off as
CRN0000245 alone, and CRN0000246 is loaded again onto its own.

    python -E repair_merge.py          # say what it would do
    python -E repair_merge.py --write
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
from app.models import GoodsReceipt, GoodsReceiptLine, User    # noqa: E402
from app.services import grv, receiving                        # noqa: E402

from transfers import TRANSFERS                                # noqa: E402

GRV = "GRV261200033"
KEEP = "CRN0000245"
MOVE = "CRN0000246"


def main() -> int:
    db = job_session()
    tenancy.set_current_pharmacy(5)
    try:
        with branch_scope.every_branch():
            receipt = (db.query(GoodsReceipt)
                       .filter(GoodsReceipt.grv_number == GRV).first())
            if receipt is None:
                raise SystemExit(f"No {GRV}.")
            lines = (db.query(GoodsReceiptLine)
                     .filter(GoodsReceiptLine.receipt_id == receipt.id)
                     .order_by(GoodsReceiptLine.id).all())
            keep_doc = next(d for d in TRANSFERS if d["reference"] == KEEP)
            move_doc = next(d for d in TRANSFERS if d["reference"] == MOVE)

            # THE SECOND DOCUMENT'S LINES ARE THE LATER ONES, and they are
            # identified by id order rather than by product: the two
            # documents share products - OMEPRAZOLE and TETRACYCLINE appear
            # on both - so matching by product would take the wrong row.
            keep_n = len(keep_doc["lines"])
            later = lines[keep_n:]
            print(f"\n  {GRV}: {len(lines)} lines")
            print(f"    first {keep_n} belong to {KEEP}")
            print(f"    last  {len(later)} belong to {MOVE} and come off")
            print(f"    value coming off: "
                  f"{sum((l.quantity or 0) * (l.unit_cost or 0) for l in later):,.2f}")

            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0

            who = db.query(User).filter(User.username == "ebare").first()
            for line in later:
                receiving.remove_line(db, user=who, receipt=receipt,
                                      line=line)
            db.commit()
            grv.close(db, receipt, invoice_number=KEEP,
                      delivery_note=keep_doc.get("their_invoice", ""))
            db.commit()
            left = (db.query(GoodsReceiptLine)
                    .filter(GoodsReceiptLine.receipt_id == receipt.id).count())
            print(f"\n  {GRV} now holds {left} line(s), signed off as {KEEP}")
            print(f"  now run:  python -E load_transfers.py --write "
                  f"--only {MOVE}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
