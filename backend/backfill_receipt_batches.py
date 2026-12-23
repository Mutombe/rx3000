"""Point the existing goods receipt lines back at the batches they created.

WHY THEY ARE NOT POINTING ALREADY. `receiving.add_line` created the batch,
added it to the session and handed it straight to `grv.line`, which records
`batch.id` - and an object that has only been added has no id yet. So the
column was written as NULL. Measured before the fix: 1 of 217 lines across
the whole pharmacy carried a batch_id, and that one was a damaged line,
because the quarantine branch flushes for its own reasons and fixed it on
the way past.

NOTHING ABOUT THE STOCK WAS WRONG. The batch exists, on the right shelf, at
the right cost, with the right movement behind it. What was missing is the
pointer from the delivery's line back to it - which is what the goods
received voucher prints the batch number and expiry from, so every voucher
said "no batch recorded" against lines where somebody had typed one in.

HOW A LINE IS MATCHED TO ITS BATCH. On the four facts that identify it: the
same product, the same branch, the batch's `reference` is the delivery's own
GRV number, and the quantity received equals the line's packs converted to
units. Where that finds exactly one batch the line takes it. Where it finds
none or several the line is LEFT ALONE and reported - a wrong batch number
on a voucher is worse than an honest "no batch recorded", because somebody
would act on it.

    python -E backfill_receipt_batches.py
    python -E backfill_receipt_batches.py --write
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

from sqlalchemy import text                                    # noqa: E402

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402

FIND = text("""
    SELECT l.id              AS line_id,
           g.grv_number      AS reference,
           l.product_id      AS product_id,
           g.branch_id       AS branch_id,
           l.quantity        AS packs,
           COALESCE(NULLIF(p.units_per_pack, 0), 1) AS per_pack,
           l.batch_number    AS said_batch
      FROM goods_receipt_lines l
      JOIN goods_receipts g ON g.id = l.receipt_id
      JOIN products p       ON p.id = l.product_id
     WHERE l.batch_id IS NULL
     ORDER BY l.id""")

MATCH = text("""
    SELECT b.id, b.batch_number, b.expiry_date
      FROM stock_batches b
     WHERE b.product_id = :product
       AND b.reference  = :reference
       AND (:branch IS NULL OR b.branch_id = :branch)
       AND b.quantity_received = :units""")


def main() -> int:
    db = job_session()
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            rows = db.execute(FIND).mappings().all()
            print(f"\n  {len(rows)} line(s) with no batch recorded")

            linked = skipped = 0
            unsure: list[str] = []
            for r in rows:
                hits = db.execute(MATCH, {
                    "product": r["product_id"],
                    "reference": r["reference"],
                    "branch": r["branch_id"],
                    "units": int(r["packs"] or 0) * int(r["per_pack"] or 1),
                }).all()
                if len(hits) != 1:
                    skipped += 1
                    unsure.append(
                        f"line {r['line_id']} on {r['reference']}: "
                        f"{len(hits)} candidate batch(es)")
                    continue
                batch_id, batch_number, expiry = hits[0]
                if WRITE:
                    db.execute(text(
                        "UPDATE goods_receipt_lines SET batch_id = :b, "
                        "  batch_number = CASE WHEN COALESCE(batch_number,'') "
                        "    = '' THEN :n ELSE batch_number END, "
                        "  expiry_date = COALESCE(expiry_date, :e) "
                        "WHERE id = :i"),
                        {"b": batch_id, "n": (batch_number or "")[:50],
                         "e": expiry, "i": r["line_id"]})
                linked += 1
            if WRITE:
                db.commit()

            print(f"  {linked} line(s) matched to exactly one batch")
            print(f"  {skipped} left alone")
            for u in unsure[:12]:
                print(f"     {u}")
            if len(unsure) > 12:
                print(f"     ... and {len(unsure) - 12} more")

            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0

            after = db.execute(text(
                "SELECT COUNT(*), COUNT(batch_id) FROM goods_receipt_lines"
            )).first()
            print(f"\n  now {after[1]:,} of {after[0]:,} lines carry a batch")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
