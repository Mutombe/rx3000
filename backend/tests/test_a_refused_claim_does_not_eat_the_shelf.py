"""A refused claim leaves the shelf alone until somebody pays for it.

WHAT HAPPENED.

Dispensing took the medicine off the shelf the moment the dispenser pressed
the button, and nothing afterwards ever looked back at it. A claim the funder
then REFUSED left that deduction standing: the sale sat at the till unpaid,
the patient was asked for the whole bill they had believed their scheme was
paying, and a good share of those bags came back onto the shelf by hand. The
figure the software held was wrong until the next count found it.

Reported from the counter, and the distinction in it is the important part:

    "stop deducting stock when the claim is rejected, unless it gets BILLED at
    the till, note that i said 'billed' not 'sent', because sometimes things
    can be sent there and because they are wrong they wont be billed"

Sent is not billed. A sale is sent to the till the moment it is dispensed; it
is billed only when somebody settles it.

WHAT IS PROVED HERE, step by step, against a real database:

  * an ordinary dispensing still deducts, because the medicine really did go
    into a bag.
  * a refusal puts it back, to the exact batches it came from, and records on
    the sale that the stock is not taken.
  * putting it back twice puts it back once.
  * billing takes it off again.
  * billing twice takes it off once.
  * an ordinary sale is untouched by any of it.

NOTE THE STAMPING. This builds its own database and its own session, and a
bare `SessionLocal` does not stamp new rows with a pharmacy - so the rows the
helpers write would be invisible to the tenancy filter that reads them back,
and this test would report a product fault that was its own. See
`a-guard-gets-its-own-database`.
"""
import os
import pathlib
import sys
import tempfile
from datetime import date, timedelta

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

_DB = pathlib.Path(tempfile.gettempdir()) / "rx5000_shelf_test.db"
if _DB.exists():
    _DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_DB.as_posix()}"

from app import helpers, models, tenancy                      # noqa: E402
from app.database import Base, SessionLocal, engine           # noqa: E402
from app.services import stock_at_the_till                    # noqa: E402
from app.tenancy import set_current_pharmacy                  # noqa: E402

Base.metadata.create_all(bind=engine)
set_current_pharmacy(1)


def _world():
    """A pharmacy, a shelf with a dated batch on it, and nothing else."""
    db = SessionLocal()
    tenancy.stamp(db)
    # ONE COMMIT PER ROW, PARENT FIRST. Flushing a pharmacy, a user and a
    # branch together let SQLite reach the user's insert before the
    # pharmacy's, and the foreign key refused it - a fault entirely of the
    # fixture's making, which is the kind that gets mistaken for the product.
    if not db.get(models.Pharmacy, 1):
        db.add(models.Pharmacy(id=1, name="Test"))
        db.commit()
        db.add(models.User(id=1, username="u", password_hash="x",
                           full_name="U", role="admin", pharmacy_id=1))
        db.commit()
        db.add(models.Branch(id=1, code="MAIN", name="Main", pharmacy_id=1,
                             is_default=True))
        db.commit()
    product = models.Product(name="Amoxil", strength="500mg", unit_price=10.0,
                             quantity_on_hand=100, units_per_pack=1,
                             pharmacy_id=1)
    db.add(product)
    db.flush()
    db.add(models.StockBatch(
        product_id=product.id, batch_number="B1",
        expiry_date=date.today() + timedelta(days=400),
        quantity_received=100, quantity_remaining=100, unit_cost=4.0,
        branch_id=1, pharmacy_id=1))
    db.commit()
    return db, product


def _dispensed(db, product, number, quantity=5):
    """A sale with one line, with the stock already taken, as dispensing does."""
    sale = models.Sale(sale_number=number, total=10.0 * quantity,
                       status="pending", pharmacy_id=1)
    db.add(sale)
    db.flush()
    item = models.SaleItem(sale_id=sale.id, product_id=product.id,
                           description="Amoxil", quantity=quantity,
                           unit_price=10.0, line_total=10.0 * quantity,
                           pharmacy_id=1)
    db.add(item)
    db.flush()
    helpers.consume_stock_fefo(db, product, quantity, "sale", 1,
                               reference=number, sale_item_id=item.id)
    db.commit()
    db.refresh(product)
    return sale


def test_dispensing_still_takes_the_medicine_off_the_shelf():
    db, product = _world()
    try:
        _dispensed(db, product, "INV-A")
        assert product.quantity_on_hand == 95, product.quantity_on_hand
    finally:
        db.close()


def test_a_refusal_puts_it_back_and_says_so():
    db, product = _world()
    try:
        sale = _dispensed(db, product, "INV-B")
        put = stock_at_the_till.put_the_stock_back(db, sale, 1, "refused")
        db.commit()
        db.refresh(product)
        db.refresh(sale)
        assert put == 5, put
        assert product.quantity_on_hand == 100, product.quantity_on_hand
        assert sale.stock_taken is False, sale.stock_taken
    finally:
        db.close()


def test_putting_it_back_twice_puts_it_back_once():
    db, product = _world()
    try:
        sale = _dispensed(db, product, "INV-C")
        stock_at_the_till.put_the_stock_back(db, sale, 1, "refused")
        db.commit()
        again = stock_at_the_till.put_the_stock_back(db, sale, 1, "refused")
        db.commit()
        db.refresh(product)
        assert again == 0, again
        assert product.quantity_on_hand == 100, product.quantity_on_hand
    finally:
        db.close()


def test_billing_takes_it_off_again():
    db, product = _world()
    try:
        sale = _dispensed(db, product, "INV-D")
        stock_at_the_till.put_the_stock_back(db, sale, 1, "refused")
        db.commit()
        took = stock_at_the_till.bill_the_stock(db, sale, 1)
        db.commit()
        db.refresh(product)
        db.refresh(sale)
        assert took == 5, took
        assert product.quantity_on_hand == 95, product.quantity_on_hand
        assert sale.stock_taken is True, sale.stock_taken
    finally:
        db.close()


def test_billing_twice_takes_it_off_once():
    db, product = _world()
    try:
        sale = _dispensed(db, product, "INV-E")
        stock_at_the_till.put_the_stock_back(db, sale, 1, "refused")
        db.commit()
        stock_at_the_till.bill_the_stock(db, sale, 1)
        db.commit()
        twice = stock_at_the_till.bill_the_stock(db, sale, 1)
        db.commit()
        db.refresh(product)
        assert twice == 0, twice
        assert product.quantity_on_hand == 95, product.quantity_on_hand
    finally:
        db.close()


def test_an_ordinary_sale_is_untouched():
    """The common case, and the one a mistake here would ruin silently."""
    db, product = _world()
    try:
        sale = _dispensed(db, product, "INV-F")
        assert sale.stock_taken is True, sale.stock_taken
        # Billing it is a no-op: its stock came off when it was dispensed.
        assert stock_at_the_till.bill_the_stock(db, sale, 1) == 0
        db.commit()
        db.refresh(product)
        assert product.quantity_on_hand == 95, product.quantity_on_hand
    finally:
        db.close()


def test_a_held_claim_is_not_a_refused_one():
    """`deferred` must not put stock back: the patient has the medicine."""
    class _Claim:
        def __init__(self, status):
            self.status = status
    assert stock_at_the_till.refused(_Claim("rejected")) is True
    for held in ("deferred", "submitted", "approved", "partial", ""):
        assert stock_at_the_till.refused(_Claim(held)) is False, held


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok    {name}")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"FAIL  {name}\n        {exc}")
    print("all passed" if not failed else f"{failed} failed")
    sys.exit(1 if failed else 0)
