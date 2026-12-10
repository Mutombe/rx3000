"""Posting a sale to the ledger does not put the stock back on the shelf.

WHAT THIS IS ABOUT

`posting.post_sale` re-reads the sale through `populate_existing()`, which
exists to overwrite what is in the session's identity map with what is in
the database. That is right for the sale and wrong for anything the caller
has changed and not yet written: autoflush is off in this application, so a
pending change is not written on the way past. It is overwritten, silently,
with no error and nothing in a log.

The joinedload reaches `SaleItem.product`, so the rows quietly restored
include THE PRODUCTS ON THE SALE. A caller that takes stock off a shelf and
then posts the sale in the same session - the obvious order, and the one a
till would use - writes the stock movement row and loses the balance.

HOW IT WAS FOUND, which is worth writing down

Not from a report. `qa/a-returned-supply-is-not-still-on-the-shelf.py` was
failing with four units more on the shelf than had ever been there, and the
obvious reading was that the reversal was restocking twice. It was not: the
reversal was correct throughout. The fixture dispensed 4 units and posted
the sale in the same session, the post reverted the dispensing, and the
reversal then correctly put back 4 that had never left.

So the symptom was in one service and the cause in another, with a clean
`if/elif/else` in between that looked exactly like the bug. The thing that
settled it was printing the quantity after each step rather than reading
either file again.

AND IT IS THE SECOND TIME. See `an-unflushed-change-is-invisible-and-then-
gone`: the same `populate_existing` over the same unflushed state, where a
claim silently covered all four lines of a script.

THE FIX is one `db.flush()` before the re-read, which costs nothing when
there is nothing pending - and which is precisely the kind of line that gets
deleted as redundant by somebody who has not met this. Hence this guard.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-posting-stock-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import helpers, models, tenancy                     # noqa: E402
from app.database import Base, engine, job_session           # noqa: E402
from app.services import posting                             # noqa: E402

Base.metadata.create_all(engine)

STARTED_WITH = 40
SOLD = 6


def check() -> list[str]:
    wrong: list[str] = []
    db = job_session()

    shop = models.Pharmacy(name="Rushinga Pharmacies")
    db.add(shop)
    db.commit()
    tenancy.set_current_pharmacy(shop.id)

    who = models.User(username="kdeshe", full_name="Kundai Deshe",
                      role="pharmacist", pharmacy_id=shop.id,
                      password_hash="x", active=True)
    product = models.Product(name="AMOXICILLIN 500MG", pharmacy_id=shop.id,
                             quantity_on_hand=STARTED_WITH, unit_price=12.0,
                             cost_price=7.0, vat_rate=0.0,
                             category="medicine")
    db.add_all([who, product])
    db.commit()

    sale = models.Sale(pharmacy_id=shop.id, sale_number="INV-POST-1",
                       cashier_id=who.id, subtotal=72.0, vat_amount=0.0,
                       total=72.0, status="paid",
                       created_at=datetime.utcnow())
    db.add(sale)
    db.flush()
    db.add(models.SaleItem(
        pharmacy_id=shop.id, sale_id=sale.id, product_id=product.id,
        description=product.name, quantity=SOLD, unit_price=12.0,
        unit_cost=7.0, vat_rate=0.0, line_total=72.0))
    db.commit()

    # THE ORDER THAT MATTERS: stock off the shelf, THEN post, THEN commit.
    # Nothing about it is unusual - it is what a till does - and it is the
    # order in which the pending change is still pending when the post
    # re-reads the product.
    helpers.move_stock(db, product, -SOLD, "sale", who.id,
                       reference=sale.sale_number)
    in_hand = product.quantity_on_hand
    posting.post_sale(db, sale, who.id)
    db.commit()

    db.expire_all()
    after = db.get(models.Product, product.id).quantity_on_hand
    want = STARTED_WITH - SOLD

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    say(in_hand == want,
        f"the shelf reads {want} the moment the stock is taken off it "
        f"(got {in_hand})")
    say(after == want,
        f"and still reads {want} after the sale is posted to the ledger "
        f"(got {after}) - posting an invoice must not put stock back")

    # AND THE MOVEMENT ROW AGREES WITH THE SHELF, which is the half that
    # makes the fault so hard to see afterwards: the row is written either
    # way, so the stock report and the movement history tell different
    # stories and neither says which is wrong.
    movement = (db.query(models.StockMovement)
                .filter(models.StockMovement.product_id == product.id,
                        models.StockMovement.movement_type == "sale")
                .order_by(models.StockMovement.id.desc()).first())
    say(movement is not None and movement.balance_after == after,
        f"and the movement row's balance agrees with the shelf "
        f"(row says {getattr(movement, 'balance_after', None)}, "
        f"shelf says {after})")

    db.close()
    return wrong


PLANT = (
    "backend/app/services/posting.py",
    "    db.flush()\n\n    (db.query(Sale)",
    "    (db.query(Sale)",
)


def plant() -> int:
    path, before, after = PLANT
    target = ROOT / path
    # RESTORED BYTE FOR BYTE.
    #
    # `read_text` translates newlines on the way in and `write_text(...,
    # newline="")` writes them back as it found them in memory - so a
    # CRLF repo came back LF and every planted file was left "modified"
    # with no content change at all. A whole-file line-ending diff is a
    # diff nobody can review, and it sits in the tree waiting to be
    # committed by the next `git add -A`. Bytes in, bytes out.
    raw = target.read_bytes()
    was = raw.decode("utf-8")
    flat = was.replace("\r\n", "\n")
    if before not in flat:
        print("PLANT NOT APPLIED - the flush this plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env.pop("DATABASE_URL", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print("PLANT NOT CAUGHT - taking the flush out changed nothing")
        print(run.stdout[-900:])
        return 1
    said = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print("plant caught:")
    print("  " + (said[0].strip() if said else run.stdout[-300:]))
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        return plant()
    wrong = check()
    if wrong:
        print(f"\nFAIL posting a sale moved the stock it sold "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   posting a sale to the ledger leaves the shelf alone")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
