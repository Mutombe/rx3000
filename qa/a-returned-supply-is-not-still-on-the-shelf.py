"""Medicine sent back by a ward goes back on the shelf, and off the worklist.

WHAT WAS ASKED FOR

"A pharmacy very close to the hospital might get a call from the hospital to
deliver certain supplies or medicine and sometimes the hospital might return
them back. They need to be able to reverse that outgoing and when it's
reversed, the stock and other related cogs like accounts should reverse too."

WHY THIS GUARD IS NOT OPTIONAL

There was already a reversal, and it works by DELETING the dispensing row.
Its own comment says why: *"a kept row with a `reversed` flag on it would be
counted by the controlled register, the worklist, the patient's own history
and every stock report, each of which would have to learn about the flag."*

That is a correct warning, and this feature ignores it on purpose, because the
hospital case is the opposite case: the medicine really did leave, a named
pharmacist dispensed it, and on a schedule 5 the register has already said so.
Deleting that would be a lie in a book an inspector reads. So the row is kept
and flagged — and the bill for doing that is exactly the one the comment
names. This guard is that bill, paid.

WHAT IS CHECKED

1. The stock comes back. Not approximately: the shelf holds what it held
   before the supply went out.
2. The money comes back. The sale is cancelled — void where nothing had been
   paid, credited where it had — and the ledger has a reversing entry against
   it, which is the "accounts" half of the ask.
3. The dispensing STANDS, and says it was returned. It is not deleted.
4. The script line stays closed. "Supplied then returned" is two facts; a
   re-opened line would claim the first one never happened.
5. AND IT LEAVES THE WORKLIST. The will-call shelf and the badge on the rail
   must both stop counting it, because there is no bag. This is the one that
   the deletion-based design got for free and this one has to earn.

The plant is the fifth: the shelf forgets about reversal, which is precisely
the mistake the old comment predicted and looks like nothing in a diff.
"""
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
sys.path.insert(0, str(BACKEND))

SCRATCH = Path(tempfile.gettempdir()) / "rx5000-reversal-guard.sqlite"
if "--child" not in sys.argv and SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

from app import database, helpers, models, tenancy  # noqa: E402
from app.services import dispensing_reversal, nav_counts, willcall  # noqa: E402

FAILURES: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'OK ' if ok else ' X '}  {said}")
    if not ok:
        FAILURES.append(said)


def build() -> dict:
    """A ward order: 10 units dispensed against a script, billed, collected."""
    database.Base.metadata.create_all(bind=database.engine)
    with database.job_session() as db:
        ph = models.Pharmacy(name="Hospital Road Pharmacy")
        db.add(ph)
        db.flush()
        tenancy.set_current_pharmacy(ph.id)

        who = models.User(pharmacy_id=ph.id, username="pharm",
                          full_name="N. Chikafu", role="pharmacist",
                          active=True, all_branches=True, password_hash="x")
        patient = models.Patient(pharmacy_id=ph.id, first_name="Ward",
                                 last_name="Order")
        product = models.Product(pharmacy_id=ph.id, name="Ceftriaxone 1g",
                                 unit_price=12.0, cost_price=7.0,
                                 quantity_on_hand=40, vat_rate=0.0,
                                 pack_size=1, schedule=0)
        db.add_all([who, patient, product])
        db.flush()

        rx = models.Prescription(pharmacy_id=ph.id, patient_id=patient.id,
                                 rx_number="RX-WARD-1",
                                 status="dispensed")
        db.add(rx)
        db.flush()
        item = models.PrescriptionItem(pharmacy_id=ph.id, prescription_id=rx.id,
                                       product_id=product.id, quantity=10)
        db.add(item)
        db.flush()

        sale = models.Sale(pharmacy_id=ph.id, sale_number="INV-WARD-1",
                           patient_id=patient.id, cashier_id=who.id,
                           subtotal=120.0, vat_amount=0.0, total=120.0,
                           status="pending")
        db.add(sale)
        db.flush()
        db.add(models.SaleItem(
            pharmacy_id=ph.id, sale_id=sale.id, product_id=product.id,
            description=product.name, quantity=10, unit_price=12.0,
            unit_cost=7.0, vat_rate=0.0, line_total=120.0))

        # Off the shelf, as the dispensing did.
        helpers.move_stock(db, product, -10, "sale", who.id,
                           reference=sale.sale_number)
        dispensing = models.Dispensing(
            pharmacy_id=ph.id, prescription_item_id=item.id, quantity=10,
            dispensed_by_id=who.id, sale_id=sale.id,
            # COLLECTED, which is the whole point: the van took it to the ward.
            # The existing claim-reversal refuses outright at this line.
            collected_at=datetime.utcnow(), collected_name="Ward 4 sister")
        db.add(dispensing)

        # AND A SECOND ONE THAT IS STILL ON THE SHELF.
        #
        # Without this the worklist check was theatre: the first dispensing is
        # collected, so the will-call count was nought before the reversal and
        # nought afterwards, and a check that reads nought either way cannot
        # fail and cannot catch the plant. This bag is uncollected, which is
        # the only shape the shelf actually holds.
        waiting_rx = models.Prescription(
            pharmacy_id=ph.id, patient_id=patient.id, rx_number="RX-WARD-2",
            status="dispensed")
        db.add(waiting_rx)
        db.flush()
        waiting_item = models.PrescriptionItem(
            pharmacy_id=ph.id, prescription_id=waiting_rx.id,
            product_id=product.id, quantity=4)
        db.add(waiting_item)
        db.flush()
        helpers.move_stock(db, product, -4, "sale", who.id,
                           reference="INV-WARD-2")
        waiting = models.Dispensing(
            pharmacy_id=ph.id, prescription_item_id=waiting_item.id,
            quantity=4, dispensed_by_id=who.id, sale_id=None)
        db.add(waiting)

        # AND A LEDGER ENTRY TO REVERSE.
        #
        # The accounts half of the ask — "other related cogs like accounts
        # should reverse too" — was being checked against a ledger with
        # nothing in it, which passes by having nothing to get wrong.
        from app.services import posting
        try:
            posting.post_sale(db, sale, who.id)
        except Exception as exc:                        # pragma: no cover
            print(f"  (the fixture could not post the sale: {exc})")
        db.commit()
        return {"pharmacy_id": ph.id, "dispensing_id": dispensing.id,
                "waiting_id": waiting.id,
                "product_id": product.id, "sale_id": sale.id,
                "item_id": item.id, "user_id": who.id,
                "on_hand_before": 26}


def run() -> int:
    seed = build()

    with database.job_session() as db:
        tenancy.set_current_pharmacy(seed["pharmacy_id"])
        before_shelf = willcall.waiting_count(db)
        d = db.get(models.Dispensing, seed["dispensing_id"])
        print(f"\nBefore: {before_shelf} bag(s) on the shelf, "
              f"{db.get(models.Product, seed['product_id']).quantity_on_hand} "
              f"in stock")
        # THE PRECONDITION, STATED. A shelf that was empty to begin with makes
        # every statement below it about the shelf true and meaningless.
        check(before_shelf == 1,
              f"the shelf has a bag on it to begin with ({before_shelf})")
        result = dispensing_reversal.apply(
            db, d, quantity=10, reason="Ward 4 over-ordered; sealed boxes back",
            restock=True, user_id=seed["user_id"])
        db.commit()
        print(f"       {result['said']}")

        # The uncollected one as well, which is the row the shelf is holding.
        waiting = db.get(models.Dispensing, seed["waiting_id"])
        dispensing_reversal.apply(
            db, waiting, quantity=4, reason="Not needed; ward cancelled",
            restock=True, user_id=seed["user_id"])
        db.commit()

    with database.job_session() as db:
        tenancy.set_current_pharmacy(seed["pharmacy_id"])
        product = db.get(models.Product, seed["product_id"])
        sale = db.get(models.Sale, seed["sale_id"])
        d = db.get(models.Dispensing, seed["dispensing_id"])
        item = db.get(models.PrescriptionItem, seed["item_id"])

        # 1. the stock
        check(product.quantity_on_hand == 40,
              f"all 14 units are back in stock (holding "
              f"{product.quantity_on_hand}, started at 40)")

        # 2. the money and the ledger
        check((sale.status or "") in ("void", "credited"),
              f"the bill is cancelled (it reads {sale.status!r})")
        posted = db.query(models.JournalEntry).count()
        reversing = (db.query(models.JournalEntry)
                     .filter(models.JournalEntry.reverses_id.isnot(None))
                     .count())
        # NO `or posted == 0` ESCAPE. A ledger with nothing in it used to make
        # this check pass by having nothing to get wrong, which is the same
        # shape of nothing as the shelf that was already empty.
        check(posted > 0, f"the sale reached the ledger at all ({posted} entries)")
        check(reversing > 0,
              f"and the reversal is posted against it ({reversing} reversing)")

        # 3. the record stands
        check(d is not None, "the dispensing is still on file, not deleted")
        check(bool(d and d.reversed_at), "it says when it was returned")
        check(bool(d and d.returned_quantity == 10),
              f"it says how much came back ({d.returned_quantity if d else 0})")
        check(bool(d and d.reversal_reason),
              "it says why, in the words somebody typed")

        # 4. the script line stays closed
        check(not bool(getattr(item, "not_dispensed", False)),
              "the script line is not re-opened — it was supplied, then returned")

        # 5. AND IT IS OFF THE WORKLIST.
        after_shelf = willcall.waiting_count(db)
        check(after_shelf == 0,
              f"the bag is off the will-call shelf ({after_shelf} left)")
        try:
            counts = nav_counts.counts(db) if hasattr(nav_counts, "counts") else {}
            badge = int(counts.get("/will-call", 0) or 0)
            check(badge == 0, f"and off the badge on the rail ({badge})")
        except Exception as exc:                    # pragma: no cover
            check(False, f"the rail's badge could not be read: {exc}")

    print()
    if FAILURES:
        print("A returned supply is not properly reversed:")
        for f in FAILURES:
            print(f"  - {f}")
        print("\na row kept with a flag has to be understood by everything "
              "that reads it, which is the price of not deleting it.")
        return 1
    print("Supplied, returned, and the shelf, the money and the worklist all "
          "agree.")
    return 0


def plant() -> int:
    """The will-call shelf forgets about reversal — the predicted mistake."""
    target = BACKEND / "app" / "services" / "willcall.py"
    original = target.read_text(encoding="utf-8")
    hurt = original.replace(
        "            .filter(Dispensing.reversed_at.is_(None)))",
        "            )", 1)
    if hurt == original:
        print("The line the plant edits is not there any more. Nothing was "
              "proved; this guard needs rewriting against the code as it is.")
        return 1
    target.write_text(hurt, encoding="utf-8")
    try:
        # A FRESH PROCESS, because this one has already imported willcall.
        done = subprocess.run([sys.executable, "-E", str(Path(__file__)),
                               "--child"],
                              cwd=str(HERE.parent), capture_output=True,
                              text=True)
        print(done.stdout[-2500:])
        caught = done.returncode != 0
    finally:
        target.write_text(original, encoding="utf-8")
    if caught:
        print("PLANT CAUGHT: a returned bag left on the shelf fails the guard.")
        return 0
    print("PLANT MISSED: a bag that came back is still being offered for "
          "collection and nothing objected.")
    return 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    raise SystemExit(run())
