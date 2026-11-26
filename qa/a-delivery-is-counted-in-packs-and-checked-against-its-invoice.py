"""A delivery is counted in packs, and its lines must meet its invoice.

WHY THIS EXISTS

Two separate things can go wrong when stock is booked in with no purchase
order behind it, and both are invisible on the screen that caused them.

THE FIRST IS PACKS AGAINST UNITS. `Product.cost_price` and
`Product.unit_price` are PACK figures - `per_unit()` and `unit_cost()` both
divide by `per_pack` - and `helpers.receive_stock_batch` takes a PACK cost
and stores `unit_cost / per_pack` on the batch. So everything crossing
`services/receiving` is per pack and nothing inside it may divide by a pack
size.

This is not a style rule. Central Avenue's shelf was written at 529 times
its real size in November 2026 because one column meaning packs was read as
units, and the only reason it was caught is that seventy million paracetamol
tablets is an absurd number to see. A pack cost divided by a pack size is
wrong by exactly the same factor and looks completely reasonable: a
thirty-dollar box of twenty becomes a dollar fifty, which is a plausible
price for a box of twenty. Nothing on the screen looks wrong, the margin
report looks wonderful, and the shop sells its stock at a twentieth of cost.

THE SECOND IS THE INVOICE. `goods_total` has always been "packs times pack
cost, summed over the lines" and for its whole life had nothing to be
compared against, so a cost keyed per unit, a pack counted twice or a line
missed entirely was found when the bill was paid, weeks after the rep left.
The counter now keys the supplier's own total first and `standing` reports
after every line whether the two have met. A reconciliation that cannot
report a difference is worse than none, because the counter stops looking.

AND A SUPPLIER MADE MID-DELIVERY MUST BE VISIBLE TO THE PHARMACY THAT MADE
IT. `tenancy.stamp` fills `pharmacy_id` in on before_flush, so in a request
this is already right; `receiving.supplier_for` sets it anyway, because the
failure when it is not set is silent. The scoping filter matches on the
column, so an unstamped supplier exists, belongs to nobody, cannot be seen by
the pharmacy that just created it, and the next delivery from the same
wholesaler makes a second one. This was not hypothetical - the first probe
written against this service created supplier 10 and the very next scoped
query listed nine.

WHAT THIS GUARD DOES, AND DOES NOT DO

It CALLS the service. It does not reimplement the arithmetic and compare -
`a-guard-on-a-proxy-is-not-a-guard`: a guard that recomputes the rule it is
checking agrees with itself while the product is broken. Every figure below
comes out of `receiving.add_line`, `receiving.standing` and
`receiving.sign_off`, and out of the `Product` and `StockBatch` rows they
wrote.

It runs against the LOCAL snapshot and rolls back, so it never writes.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

#: A pack size big enough that a packs/units mix-up is unmistakable. Twenty
#: is the smallest that still makes a divided cost look plausible rather than
#: absurd, which is the case worth catching.
PACK = 20
PACKS = 10
PACK_COST = 30.00
MARKUP = 40.0
#: 10 x 30.00 = 300.00 booked. The invoice says more, so there is a
#: difference to find and a direction to report it in.
INVOICE_TOTAL = 500.00


def faults() -> list[str]:
    from fastapi import HTTPException

    import app.tenancy as tenancy
    from app.database import SessionLocal
    from app.models import (GoodsReceiptLine, Product, StockBatch, Supplier,
                            User)
    from app.services import receiving

    bad: list[str] = []
    db = SessionLocal()
    # The tenant stamp, which `get_db` installs per request. Without it every
    # row this guard writes has a null pharmacy and the guard tests nothing.
    tenancy.stamp(db)
    db.expire_on_commit = False
    try:
        with tenancy.unscoped():
            who = (db.query(User.id, User.pharmacy_id)
                   .filter(User.pharmacy_id.isnot(None))
                   .order_by(User.id).first())
        if not who:
            return ["no user with a pharmacy on the snapshot, so nothing "
                    "could be checked"]
        tenancy.set_current_pharmacy(who[1])
        user = db.query(User).filter(User.id == who[0]).first()

        # STAMPED BY THE SERVICE, ON A SESSION WITH NO FLUSH STAMP INSTALLED.
        #
        # Checked on its own session on purpose. `tenancy.stamp` fills
        # pharmacy_id in on before_flush and `get_db` installs it, so asking
        # the question on the stamped session above cannot tell the two
        # apart - it passes whether or not the service sets the column
        # itself, which is a guard that proves nothing.
        #
        # The session that has no stamp is the one this protects: a script,
        # a scheduled job, an importer - anything holding a bare
        # SessionLocal. There, an unstamped supplier belongs to nobody, is
        # invisible to the pharmacy that made it, and the next delivery from
        # the same wholesaler makes a second one.
        bare = SessionLocal()
        try:
            tenancy.set_current_pharmacy(who[1])
            loose = receiving.supplier_for(bare, supplier_id=None,
                                           name="Guard Unstamped Pvt")
            if getattr(loose, "pharmacy_id", None) != who[1]:
                bad.append(f"a supplier made on a session with no flush "
                           f"stamp got pharmacy_id "
                           f"{getattr(loose, 'pharmacy_id', None)!r} and not "
                           f"{who[1]}, so the pharmacy that made it cannot "
                           f"see it and the next delivery makes a second one")
        finally:
            bare.rollback()
            bare.close()


        product = (db.query(Product)
                   .filter(Product.pharmacy_id == who[1],
                           Product.units_per_pack == PACK,
                           Product.category != "airtime")
                   .first())
        if product is None:
            product = (db.query(Product)
                       .filter(Product.pharmacy_id == who[1],
                               Product.category != "airtime")
                       .first())
            if product is None:
                return ["no product on the snapshot, so nothing could be "
                        "checked"]
            product.units_per_pack = PACK
            db.flush()
        was_on_hand = product.quantity_on_hand or 0

        # ---- a supplier nobody has bought from before ------------------
        name = "Guard Wholesale Pvt"
        made = receiving.supplier_for(db, supplier_id=None, name=name)

        if getattr(made, "pharmacy_id", None) != who[1]:
            bad.append(f"a supplier made mid-delivery got pharmacy_id "
                       f"{getattr(made, 'pharmacy_id', None)!r} and not "
                       f"{who[1]}, so the pharmacy that made it cannot see it")
        # THE SAME NAME, SPACED AND CASED DIFFERENTLY, IS THE SAME SUPPLIER.
        again = receiving.supplier_for(db, supplier_id=None,
                                       name="  guard   WHOLESALE pvt ")
        if again.id != made.id:
            bad.append(f"{name!r} keyed twice made two suppliers "
                       f"({made.id} and {again.id}), so a week of deliveries "
                       f"splits across two records")
        seen = {s.id for s in db.query(Supplier).all()}
        if made.id not in seen:
            bad.append("the supplier just created is not in this pharmacy's "
                       "own supplier list")

        # ---- a delivery with no purchase order -------------------------
        receipt = receiving.open_receipt(
            db, user=user, supplier=made, invoice_number="GUARD-1",
            invoice_total=INVOICE_TOTAL, branch_id=None)
        if receipt.order_id is not None:
            bad.append(f"opening a receipt with no order attached order "
                       f"{receipt.order_id}")
        if receipt.invoice_total != INVOICE_TOTAL:
            bad.append(f"the invoice total was keyed as {INVOICE_TOTAL} and "
                       f"stored as {receipt.invoice_total!r}")

        # ---- ONE LINE, AND EVERY FIGURE IT TOUCHED ---------------------
        done = receiving.add_line(db, user=user, receipt=receipt,
                                  product=product, packs=PACKS,
                                  pack_cost=PACK_COST, markup_pct=MARKUP,
                                  batch_number="GRD-1")
        per_pack = product.per_pack

        # The shelf is counted in UNITS, so ten packs of twenty is 200.
        moved = (product.quantity_on_hand or 0) - was_on_hand
        if moved != PACKS * per_pack:
            bad.append(f"{PACKS} pack(s) of {per_pack} moved the shelf by "
                       f"{moved} unit(s) and not {PACKS * per_pack}")

        # The catalogue's cost is a PACK cost, so it is what was invoiced.
        if round(product.cost_price or 0, 2) != PACK_COST:
            bad.append(f"a pack cost of {PACK_COST} was filed on the "
                       f"catalogue as {product.cost_price!r}; cost_price is a "
                       f"pack figure, because unit_cost() divides it by "
                       f"per_pack")

        # The batch's cost is a UNIT cost, because that is what it stores.
        batch = (db.query(StockBatch)
                 .filter(StockBatch.product_id == product.id)
                 .order_by(StockBatch.id.desc()).first())
        if batch is not None and (batch.unit_cost or 0) > 0:
            want = round(PACK_COST / per_pack, 4)
            if abs(round(batch.unit_cost, 4) - want) > 0.0005:
                bad.append(f"the batch's unit cost is {batch.unit_cost!r} and "
                           f"a pack cost of {PACK_COST} over {per_pack} is "
                           f"{want}")

        # A markup prices the PACK, and the two must be consistent.
        want_price = round(PACK_COST * (1 + MARKUP / 100.0), 2)
        if done["pack_price"] != want_price:
            bad.append(f"{MARKUP}% on {PACK_COST} priced the pack at "
                       f"{done['pack_price']!r} and not {want_price}")
        if round(product.unit_price or 0, 2) != want_price:
            bad.append(f"the pack price was set to {done['pack_price']!r} and "
                       f"the catalogue holds {product.unit_price!r}")
        # AND IT MUST BE ABOVE COST, which a divided cost would not be.
        if (product.unit_price or 0) <= (product.cost_price or 0):
            bad.append(f"priced at {product.unit_price!r} against a cost of "
                       f"{product.cost_price!r} - every pack sold loses money")

        # A price given instead derives the markup, the other way round.
        back = receiving.price_from(product, pack_cost=PACK_COST,
                                    markup_pct=None, pack_price=want_price)
        if back[1] is None or abs(back[1] - MARKUP) > 0.01:
            bad.append(f"a pack price of {want_price} on a cost of "
                       f"{PACK_COST} reports a markup of {back[1]!r} and not "
                       f"{MARKUP}")
        # NEITHER GIVEN LEAVES THE PRICE ALONE rather than pricing at cost.
        if receiving.price_from(product, pack_cost=PACK_COST,
                                markup_pct=None, pack_price=None)[0] is not None:
            bad.append("a line that says nothing about price still set one, "
                       "so a delivery silently reprices the shelf")

        # ---- the lines against the invoice -----------------------------
        how = receiving.standing(db, receipt)
        booked = round(PACKS * PACK_COST, 2)
        if how["booked_total"] != booked:
            bad.append(f"{PACKS} pack(s) at {PACK_COST} booked "
                       f"{how['booked_total']!r} and not {booked}")
        if how["invoice_total"] != INVOICE_TOTAL:
            bad.append(f"standing reports the invoice as "
                       f"{how['invoice_total']!r} and not {INVOICE_TOTAL}")
        if how["agrees"] is not False:
            bad.append(f"{booked} booked against an invoice of "
                       f"{INVOICE_TOTAL} reports agrees={how['agrees']!r}")
        if how["difference"] != round(booked - INVOICE_TOTAL, 2):
            bad.append(f"the difference is reported as {how['difference']!r} "
                       f"and not {round(booked - INVOICE_TOTAL, 2)}")
        # AND IT MUST SAY WHICH WAY, because the two have different causes.
        if "still to be booked in" not in how["says"]:
            bad.append(f"booked under the invoice, the counter is told "
                       f"{how['says']!r}, which does not say which way it is "
                       f"short")

        # ---- a mismatch refuses the sign-off ---------------------------
        refused = False
        try:
            receiving.sign_off(db, user=user, receipt=receipt)
        except HTTPException as exc:
            refused = exc.status_code == 409
        if not refused:
            bad.append(f"{receipt.grv_number} signed off while its lines and "
                       f"its invoice differ by "
                       f"{round(booked - INVOICE_TOTAL, 2)}")

        # ---- and the overrule goes through, and is recorded ------------
        how = receiving.sign_off(db, user=user, receipt=receipt, force=True)
        if receipt.status == "open":
            bad.append("an overruled sign-off left the delivery open, so the "
                       "counter has no way past a disputed invoice")
        if "signed off" not in (receipt.notes or ""):
            bad.append("an overruled sign-off recorded nothing, so nobody's "
                       "name is against the difference")

        # ---- a line keyed in error comes back off the shelf ------------
        receipt2 = receiving.open_receipt(
            db, user=user, supplier=made, invoice_number="GUARD-2",
            invoice_total=PACK_COST, branch_id=None)
        before = product.quantity_on_hand or 0
        receiving.add_line(db, user=user, receipt=receipt2, product=product,
                           packs=1, pack_cost=PACK_COST, markup_pct=MARKUP)
        line = (db.query(GoodsReceiptLine)
                .filter(GoodsReceiptLine.receipt_id == receipt2.id)
                .order_by(GoodsReceiptLine.id.desc()).first())
        receiving.remove_line(db, user=user, receipt=receipt2, line=line)
        if (product.quantity_on_hand or 0) != before:
            bad.append(f"a line keyed in error and removed left the shelf at "
                       f"{product.quantity_on_hand!r} instead of {before}")
        if receiving.standing(db, receipt2)["booked_total"] != 0.0:
            bad.append("removing the only line left a total booked against "
                       "the delivery")
    finally:
        db.rollback()
        db.close()
    return bad


PLANTS = {
    "a pack cost divided by the pack size": (
        "backend/app/services/receiving.py",
        "            unit_cost=pack_cost,\n"
        "            reference=receipt.grv_number, in_packs=True,",
        "            unit_cost=pack_cost / product.per_pack,\n"
        "            reference=receipt.grv_number, in_packs=True,",
    ),
    "the catalogue's cost filed per unit": (
        "backend/app/services/receiving.py",
        "    product.cost_price = pack_cost",
        "    product.cost_price = pack_cost / product.per_pack",
    ),
    "packs booked onto the shelf as units": (
        "backend/app/services/receiving.py",
        "            unit_cost=pack_cost,\n"
        "            reference=receipt.grv_number, in_packs=True,",
        "            unit_cost=pack_cost,\n"
        "            reference=receipt.grv_number, in_packs=False,",
    ),
    "a markup applied as a multiplier": (
        "backend/app/services/receiving.py",
        "        return round(pack_cost * (1 + pct / 100.0), 2), round(pct, 2)",
        "        return round(pack_cost * pct, 2), round(pct, 2)",
    ),
    "a line with no price quietly priced at cost": (
        "backend/app/services/receiving.py",
        "    return None, None",
        "    return round(pack_cost, 2), 0.0",
    ),
    "an invoice that is never actually compared": (
        "backend/app/services/receiving.py",
        '    out["agrees"] = abs(gap) <= 0.01',
        '    out["agrees"] = True',
    ),
    "a sign-off that never refuses": (
        "backend/app/services/receiving.py",
        '    if how["agrees"] is False and not force:',
        '    if how["agrees"] is False and not force and False:',
    ),
    "a new supplier left for somebody else to stamp": (
        "backend/app/services/receiving.py",
        "    if getattr(made, \"pharmacy_id\", None) is None:",
        "    if False:",
    ),
    "a removed line left on the shelf": (
        "backend/app/services/receiving.py",
        '        helpers.move_stock(db, product, -int(line.quantity), "receive_undo",',
        '        helpers.move_stock(db, product, 0, "receive_undo",',
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a delivery is mis-counted or goes unchecked against its "
              "invoice")
        for line in bad:
            print(f"  - {line}")
        return 1
    print(f"ok   {PACKS} pack(s) of {PACK} at {PACK_COST:.2f} book "
          f"{PACKS * PACK} unit(s) onto the shelf at {PACK_COST:.2f} a pack "
          f"and {PACK_COST / PACK:.2f} a unit, price at "
          f"{PACK_COST * 1.4:.2f} on {MARKUP:.0f}%, and a "
          f"{INVOICE_TOTAL:.2f} invoice refuses the sign-off until somebody "
          f"overrules it by name")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8")
        # THE ANCHORS ARE WRITTEN WITH \n AND THIS REPOSITORY IS CRLF.
        #
        # A two-line anchor silently matched nothing, and the harness reported
        # it as a stale anchor - which reads as "the source moved on" rather
        # than "the line endings differ", so the honest reading of a real
        # failure was the wrong one. Single-line anchors are no safer here:
        # the twelve-space `unit_cost=pack_cost,` is a substring of the
        # twenty-space one in the call below it, so it matches twice.
        if "\r\n" in text:
            old = old.replace("\n", "\r\n")
            new = new.replace("\n", "\r\n")
        if text.count(old) != 1:
            print(f"  STALE  {name}: anchor appears {text.count(old)} times")
            missed.append(name)
            continue
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        try:
            # A FRESH PROCESS, AND NO BYTECODE. This process has already
            # imported the module being planted, so re-running `faults()`
            # here would test the copy in memory; and a .pyc written from
            # planted source outlives the restore and fails the next honest
            # run.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
