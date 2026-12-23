"""Take a goods receipt's lines back off the shelf, by GRV number.

WHY. Three receipts at Kwekwe are partial, overlapping keyings of the same
inter-branch document - GRV261200025 and GRV261200026 both carry invoice
IBT618 and repeat each other line for line. Loading the verified document on
top of them would put the same stock on the shelf twice.

REVERSED, NOT DELETED. `receiving.remove_line` puts the stock back the way
it was booked and leaves the movement behind it, so the shelf and the ledger
agree while the correction is half done and the next stock take has an
explanation for the difference.

    python -E reverse_receipt.py GRV261200025 GRV261200026
    python -E reverse_receipt.py GRV261200025 GRV261200026 --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv
WANTED = [a for a in sys.argv[1:] if not a.startswith("--")]


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import (GoodsReceipt, GoodsReceiptLine,        # noqa: E402
                        User)
from app.services import receiving                             # noqa: E402


def main() -> int:
    if not WANTED:
        raise SystemExit("Name the GRV numbers to reverse.")
    db = job_session()
    tenancy.set_current_pharmacy(5)
    try:
        # THE BRANCH HAS TO BE IN FORCE, NOT JUST THE TENANT.
        #
        # `every_branch` lifts the READ filter; it does not say which
        # shop a new row belongs to. `branch_scope.stamp` fills that in
        # from the branch in force, and with none in force it writes
        # NULL and logs "these belong to no shop, so they will appear
        # in every branch's figures and reconcile against none of
        # them". 197 reversal movements were written that way before
        # the warning was read.
        # THE RECEIPT'S OWN BRANCH, NOT A BRANCH THIS SCRIPT ASSUMES. It
        # hard-coded Kwekwe, and the first receipt that needed reversing
        # outside it - CRN0002393, keyed at Lobengula when its paper says
        # Kwekwe - would have had its reversal movements stamped to the
        # wrong shop while its stock came off the right one.
        here = branch_scope.set_visible_branches(None)
        with branch_scope.every_branch():
            who = db.query(User).filter(User.username == "ebare").first()
            for number in WANTED:
                receipt = (db.query(GoodsReceipt)
                           .filter(GoodsReceipt.grv_number == number).first())
                if receipt is None:
                    print(f"  {number}: not on file")
                    continue
                lines = (db.query(GoodsReceiptLine)
                         .filter(GoodsReceiptLine.receipt_id == receipt.id)
                         .all())
                value = sum((l.quantity or 0) * (l.unit_cost or 0)
                            for l in lines)
                print(f"  {number}: {len(lines)} line(s), {value:,.2f} "
                      f"- invoice {receipt.invoice_number!r}")
                if not WRITE:
                    continue
                if receipt.status != "open":
                    receipt.status = "open"
                    db.commit()
                # Set per receipt, from the receipt.
                mark = branch_scope.set_visible_branches(
                    frozenset({receipt.branch_id})
                    if receipt.branch_id else None)
                try:
                    for line in lines:
                        receiving.remove_line(db, user=who, receipt=receipt,
                                              line=line)
                finally:
                    branch_scope.reset_visible_branches(mark)
                receipt.notes = ((receipt.notes or "") +
                                 " Reversed: a partial keying of a document "
                                 "loaded in full elsewhere.")[:2000]
                db.commit()
                print(f"    reversed, {number} now holds nothing")
        return 0
    finally:
        branch_scope.reset_visible_branches(here)
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
