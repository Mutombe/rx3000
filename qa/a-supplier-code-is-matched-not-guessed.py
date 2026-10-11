"""Learning a supplier's catalogue numbers never guesses which line is which.

    python qa/a-supplier-code-is-matched-not-guessed.py

WHAT THIS IS FOR

Every purchase order this product sends carries OUR stock code; a wholesaler's
system matches on THEIRS. The pairs arrive as the price list the wholesaler
already sends, keyed on their code and carrying a barcode, our code or a
description beside it. Matching those to our catalogue is a judgement, and a
wrong one is not visible: it records their number against the wrong
preparation, and the first anybody knows is an order going out with it.

THE FAULT THIS WAS WRITTEN AFTER

The first version kept one product per key with `setdefault`, on the
reasonable assumption that a stock code identifies a line. It does not. This
estate has four different compounded preparations carrying MIX260900001 —
Calamine & Menthol 4812, 8569, 8878 and 7418 — because a mixture code is
generated per formulation rather than per product and nothing has ever
required it to be unique.

So a price file naming that code matched the first of the four, four times,
and would have recorded a supplier's catalogue number against three
preparations they were never quoting for. The driven run showed four rows all
pointing at Calamine & Menthol 4812, which is the only reason it was caught.

Every key is therefore checked for ambiguity, including the ones that ought
to be unique: `Product.barcode` carries no unique constraint either, and this
does not rely on a convention.
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.database import SessionLocal                    # noqa: E402
from app.models import Product, Supplier, SupplierProduct  # noqa: E402
from app.services import stock_files, supplier_catalogue   # noqa: E402
from app.tenancy import unscoped                         # noqa: E402

passed = 0
failed = 0


def check(condition: bool, message: str) -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"  ok   {message}")
    else:
        failed += 1
        print(f"  FAIL {message}")


MARK = "qa-supplier-code"

db = SessionLocal()
scratch: list[Product] = []
supplier: Supplier | None = None

try:
    with unscoped():
        supplier = db.query(Supplier).first()
        if supplier is None:
            print("cannot run: no supplier on file")
            raise SystemExit(2)

        # Four scratch lines, one per way a file can name a product, plus a
        # pair sharing a stock code — which is the real shape this exists for.
        made = [
            dict(name=f"{MARK} by barcode", barcode="9900000000017",
                 stock_code="QA-CODE-1"),
            dict(name=f"{MARK} by our code", barcode="", stock_code="QA-CODE-2"),
            dict(name=f"{MARK} by name only", barcode="", stock_code=""),
            dict(name=f"{MARK} twin one", barcode="", stock_code="QA-SHARED"),
            dict(name=f"{MARK} twin two", barcode="", stock_code="QA-SHARED"),
        ]
        for fields in made:
            product = Product(active=True, pharmacy_id=supplier.pharmacy_id,
                              **fields)
            db.add(product)
            scratch.append(product)
        db.commit()
        for product in scratch:
            db.refresh(product)

        spec = stock_files.spreadsheet_format()
        spec.fields = [f for f in spec.fields
                       if f.source in ("line.their_code", "line.code",
                                       "line.barcode", "line.name",
                                       "line.unit_cost")]
        for n, field in enumerate(spec.fields):
            field.position = n

        file = "\r\n".join([
            ",".join(f.heading for f in spec.fields),
            'PN-1,,9900000000017,"THEIR NAME FOR IT",11.50',
            'PN-2,QA-CODE-2,,"THEIR OTHER NAME",9.00',
            f'PN-3,,,"{MARK} by name only",4.00',
            'PN-4,QA-SHARED,,"ONE OF THE TWINS",7.00',
            'PN-5,,,"A line we have never stocked",3.00',
        ])
        rows = stock_files.parse(file, spec)
        check(len(rows) == 5, f"the file reads as five lines ({len(rows)})")

        said = supplier_catalogue.read(db, supplier, rows)
        by_code = {r["their_code"]: r for r in said["rows"]}

        print("\n  what each line was matched on\n")
        check(by_code["PN-1"]["matched_on"] == supplier_catalogue.CERTAIN
              and by_code["PN-1"]["product"].endswith("by barcode"),
              f"a barcode matches, and is certain "
              f"({by_code['PN-1']['matched_on']})")
        check(by_code["PN-2"]["matched_on"] == supplier_catalogue.EXACT
              and by_code["PN-2"]["product"].endswith("by our code"),
              f"our own stock code matches ({by_code['PN-2']['matched_on']})")
        check(by_code["PN-3"]["matched_on"] == supplier_catalogue.NAMED
              and by_code["PN-3"]["product"].endswith("by name only"),
              f"a name matches ({by_code['PN-3']['matched_on']})")
        check(by_code["PN-3"]["trusted"] is False,
              "but a name is never trusted enough to take without a look")
        check(by_code["PN-1"]["trusted"] and by_code["PN-2"]["trusted"],
              "a barcode and our own code are")

        print("\n  and a key two of our lines share is refused\n")
        twin = by_code["PN-4"]
        check(twin["product_id"] is None,
              f"a stock code on two of our lines matches neither "
              f"({twin['product'] or 'nothing'})")
        check("share that stock code" in (twin["note"] or ""),
              f"and says why ({twin['note']})")
        check(by_code["PN-5"]["matched_on"] == supplier_catalogue.NOTHING,
              "a line we have never stocked matches nothing")

        print("\n  keeping only what was accepted\n")
        taking = [r for r in said["rows"] if r["trusted"]]
        kept = supplier_catalogue.keep(db, supplier, taking, source="qa")
        check(kept["kept"] == 2, f"two pairs recorded ({kept['kept']})")

        held = {
            pair.product_id: pair for pair in db.query(SupplierProduct)
            .filter(SupplierProduct.supplier_id == supplier.id,
                    SupplierProduct.product_id.in_([p.id for p in scratch]))}
        check(len(held) == 2,
              f"and only those two, not the name match ({len(held)})")
        check(all(pair.their_code in ("PN-1", "PN-2") for pair in held.values()),
              "each carrying the supplier's own number")

        # A PRICE LIST NEVER SETS WHAT THE SHOP CHARGES.
        for product in scratch:
            db.refresh(product)
        check(all((product.unit_price or 0) == 0 for product in scratch),
              "and nothing in the file touched what the shop charges")
        check(any((pair.last_cost or 0) > 0 for pair in held.values()),
              "while what they charge is recorded against the pair")

        again = supplier_catalogue.read(db, supplier, rows)
        knows = [r for r in again["rows"] if r.get("had_code")]
        check(len(knows) == 2,
              f"reading the same file again recognises what is held ({len(knows)})")
        check(not any(r.get("changes_code") for r in again["rows"]),
              "and reports nothing as changing")

finally:
    with unscoped():
        for product in scratch:
            for pair in db.query(SupplierProduct).filter(
                    SupplierProduct.product_id == product.id).all():
                db.delete(pair)
            db.delete(product)
        db.commit()
    left = db.query(Product).filter(Product.name.like(f"{MARK}%")).count()
    check(left == 0, f"the scratch lines are cleared up after ({left} left)")
    db.close()

print(f"\n{passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
