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
ap.add_argument("--redo", action="store_true",
                help="take the existing lines off this document's receipt "
                     "and load it again from the paper")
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
from app.models import (Branch, GoodsReceipt,                   # noqa: E402
                        GoodsReceiptLine, Product, User)

from transfers import (MAKE, OVERRIDES, TRANSFERS,             # noqa: E402
                       UNDECIDED)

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


def make_missing(db, ref: str, code: str, cost: float, branch_id: int):
    """Create the product a signed document names and the catalogue lacks.

    A BRANCH DOES NOT TRANSFER A MEDICINE THAT DOES NOT EXIST. Where no row
    in 17,798 answers to the code or the name, the catalogue is short of a
    line, not the delivery. Refusing the stock leaves a shelf holding goods
    the system has no word for - which is how a pharmacist comes to check by
    hand and find a product she received reading zero.

    From the page and nothing else: its code, its description, its pack
    size, its cost. No selling price, because these pages do not print one
    for these lines, and a made-up price is worse than an absent one.
    """
    key = (ref, (code or "").strip())
    if key not in MAKE:
        return None, ""
    name, stock_code, pack, why = MAKE[key]
    row = (db.query(Product)
           .filter(Product.pharmacy_id == PHARMACY,
                   Product.stock_code == stock_code).first())
    if row is not None:
        return row, f"already created: {name}"
    # `Product` HAS NO branch_id - a product belongs to the pharmacy and it
    # is the BATCH that belongs to a shop. Passing one here raised a
    # TypeError after the reversal had already run, which emptied two
    # receipts and took 160 lines off the shelf: a reversal followed by a
    # crash is a reversal with no reload behind it.
    # THE SCHEDULE IS NOT A DEFAULT. This hard-coded `schedule=0`, which
    # filed BISOPROLOL 5MG (BILOCOR), a beta-blocker, and OFLOXACIN
    # OPTHALMIC EYE DROPS, a fluoroquinolone, as GENERAL SALE - sellable at
    # a till with no prescription - when every other bisoprolol and every
    # other fluoroquinolone in the catalogue is schedule 4. A convenience
    # default on this column is a medicine let out of its controls.
    #
    # Taken from the catalogue's own filing of the same molecule where it
    # has one, and otherwise left UNSET. Unclassified is not general sale:
    # the till reports it as "not classified yet, so it cannot be sold here"
    # and a pharmacist decides, which is the right person.
    first = (name.split() or [""])[0]
    kin = (db.query(Product.schedule)
           .filter(Product.pharmacy_id == PHARMACY, Product.active,
                   Product.name.ilike(f"{first}%"),
                   Product.schedule.isnot(None))
           .all()) if len(first) >= 5 else []
    inherited = max((k[0] for k in kin), default=None)
    row = Product(pharmacy_id=PHARMACY, name=name, stock_code=stock_code,
                  pack_size=str(pack), units_per_pack=pack,
                  cost_price=round(cost, 2), unit_price=0.0,
                  quantity_on_hand=0, active=True, schedule=inherited)
    db.add(row)
    db.flush()
    return row, (f"created from the page: {why}"
             + (f" - filed schedule {inherited} like its kin"
                if inherited else " - LEFT UNCLASSIFIED; a "
                "pharmacist must say what it is"))


def find(db, code: str, name: str, ref: str = ""):
    """Settled by hand first, where somebody has settled it."""
    key = (ref, (code or "").strip())
    if key in UNDECIDED:
        return None, UNDECIDED[key]
    if key in OVERRIDES:
        product_id, why = OVERRIDES[key]
        row = db.get(Product, product_id)
        if row is not None:
            return row, f"decided by hand: {why}"
    return _match(db, code, name)


def _match(db, code: str, name: str):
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

    # NORMALISED, BECAUSE THE TWO SYSTEMS PUNCTUATE DIFFERENTLY AND THE PAGE
    # TRUNCATES. Measured on IBT619, where 26 of 44 lines found nothing:
    #
    #   printed "NIVEA BODY LOTION RADIANT & BEAUTY 400ML"
    #   ours    "NIVEA BODY LOTION RADIANT BEAUTY ADVANCED 400ML"
    #   printed "DR TEALS BODY WASH 710MLS"   ours "... 710ML"
    #   printed "NIVEA Q10 FIRMING -DRY SKIN" ours "NIVEA Q10 FIRMING-DRY SKIN"
    #
    # An ampersand, a hyphen moved by one character and a plural. Comparing
    # letters and digits only, with the spaces taken out, settles all three
    # without loosening anything that matters: it cannot make 5MG match 10MG,
    # and it cannot make two different medicines look alike.
    def plain(text: str) -> str:
        return "".join(c for c in (text or "").upper() if c.isalnum())

    if want:
        flat = plain(want)
        rows = (db.query(Product)
                .filter(Product.active.is_(True),
                        func.upper(Product.name).like(
                            "%" + want.upper().split()[0] + "%"))
                .all())
        same = [r for r in rows if plain(r.name) == flat]
        if len(same) == 1:
            return same[0], "name, punctuation aside"
        # THE PRINTED NAME IS A TRUNCATION of ours, or ours of theirs.
        starts = [r for r in rows
                  if plain(r.name).startswith(flat)
                  or flat.startswith(plain(r.name))]
        if len(starts) == 1:
            return starts[0], "name, truncated on the page"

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
            # THE BRANCH IN FORCE, NOT JUST THE TENANT.
            #
            # `every_branch` lifts the READ filter and says nothing about
            # where a new row belongs. `branch_scope.stamp` takes that from
            # the branch in force and, with none, writes NULL and logs "these
            # belong to no shop, so they will appear in every branch's
            # figures and reconcile against none of them". 197 reversal
            # movements went in that way before the warning was read - the
            # receiving path stamps its batches off `receipt.branch_id`, so
            # the stock was right and the MOVEMENTS behind it were homeless.
            branch_scope.set_visible_branches(frozenset({kwekwe.id}))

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
                    product, how = find(db, code, name, doc["reference"])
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
        refused: list[tuple[str, str, str]] = []
        #: Products this run had to create because the catalogue held no row
        #: for them. Named in the summary: nothing is added to a live
        #: catalogue without the run saying so out loud.
        made: list[tuple[str, str, str]] = []
        from app.services import receiving

        print()
        for doc in todo:
            ref = doc["reference"]
            with tenancy.unscoped():
                # AN EMPTY RECEIPT IS NOT A LOADED ONE. A run that failed
                # part way leaves the header behind with no lines on it, and
                # treating that as "already done" would mean the document
                # could never be loaded again - which is exactly what
                # happened to IBT619 the first time.
                already = db.execute(text(
                    "SELECT g.grv_number FROM goods_receipts g "
                    " WHERE g.pharmacy_id = :p "
                    "   AND (g.invoice_number = :r OR g.delivery_note = :r) "
                    "   AND EXISTS (SELECT 1 FROM goods_receipt_lines l "
                    "               WHERE l.receipt_id = g.id)"),
                    {"p": PHARMACY, "r": ref}).first()
            if already and ARGS.redo:
                # LOADED AGAIN FROM THE PAPER, NOT TOPPED UP.
                #
                # A run that stopped part way leaves some of a document's
                # lines on the receipt and no reliable way to say which -
                # two lines of the same product at the same quantity are
                # indistinguishable, and IBT619 has exactly that. So the
                # lines come OFF through `receiving.remove_line`, which
                # reverses the stock the way it was booked, and the whole
                # document goes on again. Topping up would double whatever
                # it guessed wrong.
                with branch_scope.every_branch():
                    old = (db.query(GoodsReceipt)
                           .filter(GoodsReceipt.grv_number == already[0])
                           .first())
                    rows = (db.query(GoodsReceiptLine)
                            .filter(GoodsReceiptLine.receipt_id == old.id)
                            .all())
                    if old.status != "open":
                        old.status = "open"
                        db.commit()
                    for row in rows:
                        receiving.remove_line(db, user=who, receipt=old,
                                              line=row)
                    db.commit()
                print(f"   {ref:12s} took {len(rows)} line(s) back off "
                      f"{already[0]} to load it again")
                already = None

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
                    product, _how = find(db, code, name, ref)
                    if product is None:
                        # THE CATALOGUE IS SHORT OF A LINE, NOT THE DELIVERY.
                        product, _how = make_missing(
                            db, ref, code, cost, kwekwe.id)
                        if product is not None:
                            made.append((ref, product.name, _how))
                    if product is None:
                        left += 1
                        refused.append((ref, name, "no single product matches"))
                        continue
                    # THE COST COMES OFF THE NETT, NOT THE COST COLUMN.
                    # Their printout rounds the cost to two decimals and
                    # computes the line from more - see `check_transfers`.
                    # nett/packs makes the value on the shelf agree with the
                    # paper to the cent.
                    # ONE REFUSED LINE MUST NOT ABANDON THE DOCUMENT.
                    #
                    # IBT619 stopped dead on "ADULT DIAPERS has been taken
                    # out of use, so it cannot be received" - a correct
                    # refusal - and took the other forty-three lines with
                    # it, leaving an empty receipt. The refusals are
                    # collected and printed at the end instead, so the run
                    # finishes and a person is told exactly which products
                    # need a decision and why.
                    # A SAVEPOINT PER LINE, NOT A ROLLBACK.
                    #
                    # The first version caught the refusal and called
                    # `db.rollback()`, which does not undo the LINE - it
                    # undoes the TRANSACTION, and with it every line added
                    # since the last commit. IBT619 refuses its nineteenth
                    # line, so eighteen good ones were thrown away with it
                    # and the receipt came out holding 24 of 44 while the
                    # run reported only two refusals. 44 - 18 - 2 = 24.
                    #
                    # This is the second time today the same mistake has
                    # been made - `make_demo_tenant` lost every branch
                    # placement to a rollback in a handler. A savepoint is
                    # the tool: `begin_nested` undoes exactly the statement
                    # inside it and leaves the rest of the transaction
                    # standing.
                    try:
                        with db.begin_nested():
                            receiving.add_line(
                                db, user=who, receipt=receipt,
                                product=product, packs=int(packs),
                                pack_cost=round(nett / packs, 4),
                                batch_number="", expiry_date=None,
                                markup_pct=None, pack_price=None,
                                schedule="", condition="good")
                        put += 1
                    except Exception as err:          # noqa: BLE001
                        left += 1
                        why = getattr(err, "detail", None) or str(err)
                        refused.append((ref, product.name, str(why)[:150]))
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

        if made:
            print(f"\n  {len(made)} PRODUCT(S) CREATED - the catalogue held "
                  f"no row for them:\n")
            for ref, nm, why in made:
                print(f"    {ref:12s} {nm[:44]:46s} {why}")

        if refused:
            print(f"\n  {len(refused)} LINE(S) NOT BOOKED IN - each needs a "
                  f"person, and none of them is a guess:\n")
            for ref, name, why in refused:
                print(f"    {ref:12s} {name[:40]:42s} {why}")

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
