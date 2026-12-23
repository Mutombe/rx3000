"""Book the transcribed inter-branch transfers into Kwekwe.

NOTHING HERE TRUSTS THE TRANSCRIPTION. `check_transfers` has to pass first,
and a document that does not reconcile to its own printed total is refused
rather than loaded - see the reasoning there.

THE STOCK GOES IN THE WAY A PERSON WOULD PUT IT IN. `receiving.open_receipt`
and `receiving.add_line`, the same two calls the receiving screen makes, so
the batch, the stock movement and the goods receipt line are all written and
the shelf and the ledger agree afterwards. A direct insert would put stock on
a shelf with no movement behind it, which the next stock take cannot explain.

MATCHING A LINE TO A PRODUCT. On the sending branch's stock code first,
because that is what the two shops argue over; on the exact name second; and
where neither finds exactly one product the line is REPORTED, not guessed.
A guess here dispenses the wrong medicine later.

    python -E load_transfers.py                    # say what it would do
    python -E load_transfers.py --write            # do it
    python -E load_transfers.py --write --only IBT624
"""
import argparse
import io
import os
import sys

ap = argparse.ArgumentParser()
ap.add_argument("--write", action="store_true")
ap.add_argument("--only", default="", help="one reference")
ap.add_argument("--skip", default="", help="references to leave alone")
ARGS = ap.parse_args()


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL in backend/.env")


os.environ["DATABASE_URL"] = _target()
sys.path.insert(0, "ibt_data")

from datetime import date                                      # noqa: E402

from sqlalchemy import func, text                              # noqa: E402

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import Branch, Product, User                   # noqa: E402

from transfers import TRANSFERS                                # noqa: E402

PHARMACY = 5
#: Who the receipt is filed under. The pharmacy asked for these to be
#: recorded as done by the administrator or by Ethel Bare; she is the
#: pharmacist placed at Kwekwe, so the stock is hers to answer for.
AS_USER = "ebare"

WATCHED = ("sales", "dispensings", "patients", "products", "users",
           "branches", "stock_batches", "stock_movements", "goods_receipts",
           "goods_receipt_lines", "prescriptions", "suppliers")


def fingerprint(db) -> dict:
    """Rows per pharmacy, before and after. Demonstration data reaching a
    live pharmacy was the lesson from `make_demo_tenant`; this is the same
    control pointed the other way - nothing meant for Kwekwe may land
    anywhere else."""
    out = {}
    with tenancy.unscoped():
        for table in WATCHED:
            try:
                for pid, n in db.execute(text(
                        f"SELECT pharmacy_id, COUNT(*) FROM {table} "
                        f"GROUP BY pharmacy_id")).all():
                    out[(table, pid or 0)] = n
            except Exception:                     # noqa: BLE001
                db.rollback()
    return out


def find(db, code: str, name: str):
    """The one product this line is, or nothing.

    Never the closest. A line whose medicine cannot be identified beyond
    doubt is reported for a person to resolve, because the cost of guessing
    is the wrong strength on a shelf.
    """
    code = (code or "").strip()
    if code:
        hit = (db.query(Product)
               .filter(func.upper(Product.stock_code) == code.upper())
               .all())
        if len(hit) == 1:
            return hit[0], "stock code"
        # THE SCAN CLIPPED THE LEFT EDGE OF THE CODE COLUMN on two of these
        # pages, so a code reads as its own tail: `RA61416` is what is
        # printed of `GRA61416`. Matched on the ending, and only when that
        # finds exactly one product - `61416` would find several and is
        # therefore not an answer.
        if len(code) >= 5:
            hit = (db.query(Product)
                   .filter(func.upper(Product.stock_code).like("%" + code.upper()))
                   .all())
            if len(hit) == 1:
                return hit[0], "stock code, clipped on the page"
    want = (name or "").strip()
    if want:
        hit = (db.query(Product)
               .filter(func.upper(Product.name) == want.upper()).all())
        if len(hit) == 1:
            return hit[0], "exact name"
        # The leading words, which is how these descriptions are truncated
        # on the printout - "CARBOXY METHYL CELLULOSE EYE DR" for a product
        # called "...EYE DROPS". Only when it finds exactly one.
        hit = (db.query(Product)
               .filter(func.upper(Product.name).like(want.upper() + "%")).all())
        if len(hit) == 1:
            return hit[0], "name, truncated on the page"
    return None, "no single match"


def main() -> int:
    db = job_session()
    tenancy.set_current_pharmacy(PHARMACY)
    try:
        with branch_scope.every_branch():
            who = db.query(User).filter(User.username == AS_USER).first()
            if who is None:
                raise SystemExit(f"No user {AS_USER!r}.")
            kwekwe = (db.query(Branch)
                      .filter(Branch.pharmacy_id == PHARMACY,
                              Branch.code == "CX-KWE").first())
            if kwekwe is None:
                raise SystemExit("No CX-KWE branch.")

            skip = {s.strip().upper() for s in ARGS.skip.split(",") if s.strip()}
            todo = [d for d in TRANSFERS
                    if (not ARGS.only or d["reference"] == ARGS.only)
                    and d["reference"].upper() not in skip]

            print(f"\n  into {kwekwe.name} (branch {kwekwe.id}), "
                  f"filed under {who.full_name or who.username}")
            print(f"  {len(todo)} document(s), "
                  f"{sum(len(d['lines']) for d in todo)} line(s)\n")

            unmatched = []
            for doc in todo:
                found = 0
                for code, name, packs, cost, nett in doc["lines"]:
                    product, how = find(db, code, name)
                    if product is None:
                        unmatched.append((doc["reference"], code, name,
                                          packs, nett))
                    else:
                        found += 1
                print(f"   {doc['reference']:12s} "
                      f"{found}/{len(doc['lines'])} lines matched to a product")

            if unmatched:
                print(f"\n  {len(unmatched)} line(s) NOT MATCHED - these need "
                      f"a person, and are left out:")
                for ref, code, name, packs, nett in unmatched:
                    print(f"     {ref:12s} {str(code):14s} {name[:40]:42s} "
                          f"{packs:>4} packs  {nett:>8,.2f}")

        if not ARGS.write:
            print("\n  Nothing written. Pass --write to book it in.\n")
            return 0

        before = fingerprint(db)
        from app.services import receiving

        print()
        for doc in todo:
            ref = doc["reference"]
            with tenancy.unscoped():
                already = db.execute(text(
                    "SELECT grv_number FROM goods_receipts "
                    "WHERE pharmacy_id = :p AND (invoice_number = :r "
                    "   OR delivery_note = :r)"),
                    {"p": PHARMACY, "r": ref}).first()
            if already:
                # BOOKED ALREADY IS NOT BOOKED AGAIN. Running this twice is
                # the ordinary way a shelf ends up holding twice the stock,
                # and nobody running it will remember which of eleven
                # documents went in on the attempt that half finished.
                print(f"   {ref:12s} SKIPPED - already on {already[0]}")
                continue

            with branch_scope.every_branch():
                supplier = receiving.supplier_for(
                    db, supplier_id=None, name=doc["from_branch_name"],
                    details={})
                receipt = receiving.open_receipt(
                    db, user=who, supplier=supplier, invoice_number=ref,
                    invoice_total=doc["printed_total"],
                    delivery_note=doc.get("their_invoice", ""),
                    branch_id=kwekwe.id)
                db.commit()

                put = left = 0
                for code, name, packs, cost, nett in doc["lines"]:
                    product, _how = find(db, code, name)
                    if product is None:
                        left += 1
                        continue
                    # THE COST COMES OFF THE NETT, NOT THE COST COLUMN.
                    # Their printout rounds the cost to two decimals and
                    # computes the line from more - see `check_transfers`.
                    # nett/packs makes the value on the shelf agree with the
                    # paper to the cent.
                    receiving.add_line(
                        db, user=who, receipt=receipt, product=product,
                        packs=int(packs), pack_cost=round(nett / packs, 4),
                        batch_number="", expiry_date=None, markup_pct=None,
                        pack_price=None, schedule="", condition="good")
                    put += 1
                # SIGNED OFF BEFORE THE NEXT DOCUMENT IS OPENED, AND THAT
                # IS NOT TIDINESS.
                #
                # `grv.open_for` reuses one OPEN receipt per supplier per
                # person per day - correct at a counter, where a second van
                # from the same wholesaler belongs on the same delivery, and
                # wrong here. Two Lobengula documents loaded in one run both
                # landed on GRV261200033: sixty lines under one invoice
                # number, with the second document's reference nowhere on
                # it. No stock was lost or doubled, and the paperwork was
                # still wrong.
                #
                # Closing is also the truthful state: these are documents
                # the branches have already checked and signed for, which is
                # exactly what "received" means.
                from app.services import grv as _grv
                _grv.close(db, receipt, delivery_note=doc.get(
                    "their_invoice", ""))
                db.commit()
                print(f"   {ref:12s} {receipt.grv_number}  {put} line(s) "
                      f"booked in and signed off"
                      + (f", {left} left out" if left else ""))

        moved = []
        after = fingerprint(db)
        for key in sorted(set(before) | set(after)):
            table, pid = key
            if pid == PHARMACY:
                continue
            if before.get(key, 0) != after.get(key, 0):
                moved.append(f"{table} at pharmacy {pid}: "
                             f"{before.get(key, 0):,} -> {after.get(key, 0):,}")
        print()
        if moved:
            print("  *** SOMETHING CHANGED IN ANOTHER PHARMACY ***")
            for m in moved:
                print("     ", m)
            return 1
        print("  checked: no row changed in any other pharmacy")

        with branch_scope.every_branch():
            rows = db.execute(text("""
                SELECT g.grv_number, g.invoice_number, g.status,
                       COUNT(l.id), COALESCE(SUM(l.quantity * l.unit_cost), 0)
                  FROM goods_receipts g
                  LEFT JOIN goods_receipt_lines l ON l.receipt_id = g.id
                 WHERE g.pharmacy_id = :p AND g.branch_id = :b
                 GROUP BY g.id ORDER BY g.id"""),
                {"p": PHARMACY, "b": kwekwe.id}).all()
        print("\n  KWEKWE NOW HOLDS\n")
        for grv, inv, status, lines, value in rows:
            print(f"    {grv:16s} {str(inv):14s} {status:9s} "
                  f"{lines:>3} lines  {float(value):>10,.2f}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
