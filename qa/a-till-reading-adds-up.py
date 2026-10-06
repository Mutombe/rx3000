"""A till reading accounts for every cent it was handed.

WHAT WENT WRONG

The first version of the X and Z reads summed each sale's total into one
figure and then listed the tenders beside it. Run against a real shift — 104
sales — the sale totals came to USD 5,344.61 and the tenders to 3,981.94. One
thousand three hundred and sixty two dollars and sixty seven cents appeared on
the report under no heading at all.

It was not an error in the arithmetic. It was the schemes' share: money that
was invoiced, never passed through the drawer, and is a receivable. But a
report that loses it holds a cashier to a figure that does not add up, and a
report that counts it as takings asks them to find money that was never there.
Either way somebody is counting a drawer against a lie.

So a reading now carries three separate figures and this checks the only
relationship between them that must always hold:

    tendered + owed == invoiced

per currency, and the per-method breakdown must itself sum to `tendered`,
because a tender that falls out of its own column is a variance nobody can
explain.

Run: python qa/a-till-reading-adds-up.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import create_engine                       # noqa: E402
from sqlalchemy.orm import sessionmaker                    # noqa: E402

from app.models import (Base, Product, Sale, SaleItem,     # noqa: E402
                        SaleTender, Shift, User)
from app.services import till_report                       # noqa: E402

#: The methods a reading counts separately. Mirrors the service rather than
#: importing it, so a method quietly dropped there is caught here.
METHODS = ("cash", "card", "mobile_money", "medical_aid", "account", "other")

#: A cent, which is as close as floating point money gets.
CENT = 0.01


def _shift_with_sales(db, plant: bool):
    """A shift holding the awkward cases, not the easy one.

    A cash sale, a split where a scheme pays most and the patient pays the
    shortfall at the till, a sale recorded with no tender rows at all, a void,
    a refund, and a second currency — because every one of those broke
    something in the first version.
    """
    user = User(username="cashier", password_hash="x", role="cashier",
                full_name="A Cashier")
    db.add(user)
    db.flush()
    shift = Shift(user_id=user.id, till_no="2", opening_float=500.0,
                  opened_at=datetime.utcnow() - timedelta(hours=6),
                  status="open")
    db.add(shift)
    db.flush()
    product = Product(name="Amoxil 500")
    db.add(product)
    db.flush()

    def sale(number, total, currency, status="paid", tenders=(), method="cash"):
        row = Sale(sale_number=number, total=total, subtotal=round(total / 1.15, 2),
                   vat_amount=round(total - total / 1.15, 2),
                   currency_code=currency, status=status, shift_id=shift.id,
                   payment_method=method,
                   created_at=datetime.utcnow() - timedelta(hours=1))
        db.add(row)
        db.flush()
        db.add(SaleItem(sale_id=row.id, product_id=product.id, quantity=1,
                        unit_price=total, line_total=total))
        for how, amount in tenders:
            db.add(SaleTender(sale_id=row.id, method=how, amount=amount,
                              currency_code=currency))
        db.flush()
        return row

    # Plain cash.
    sale("S1", 20.0, "USD", tenders=[("cash", 20.0)])
    # A scheme pays most, the patient pays the shortfall. The scheme's share is
    # NOT a tender: it is a claim, and this is the case that produced the
    # unexplained figure.
    sale("S2", 100.0, "USD", tenders=[("cash", 15.0)])
    # Recorded before tenders existed: the method on the sale is all there is.
    sale("S3", 30.0, "USD", tenders=[], method="card")
    # Voided. Never takings, never hidden.
    sale("S4", 45.0, "USD", status="void", tenders=[("cash", 45.0)])
    # A refund: money out of the drawer.
    sale("S5", -12.0, "USD", tenders=[("cash", -12.0)])
    # The other currency, which must never be added to the first.
    sale("S6", 2650.0, "ZWG", tenders=[("mobile_money", 2650.0)])

    if plant:
        # THE FAULT THAT WAS THERE: a tender recorded under a method the
        # report does not know, dropped instead of landing in "other".
        sale("S7", 60.0, "USD", tenders=[("swipe_machine", 60.0)])

    db.commit()
    return shift


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "till-reading-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    shift = _shift_with_sales(db, plant)

    original = till_report.read
    if plant:
        # THE FAULT, REPRODUCED WHERE IT SHOWED: a reading whose columns and
        # whose total disagree. The first version credited each tender to its
        # method and summed the SALE totals separately, so the two drifted
        # apart by the schemes' share and the difference appeared on the report
        # under no heading. Simulated here by taking the money back out of the
        # running total after the columns are filled, which is precisely the
        # shape of that bug: every column right, the total wrong.
        def lossy(db, shift_id, *, kind="x"):
            out = original(db, shift_id, kind=kind)
            if out:
                for book in out["books"]:
                    if book["cash"]:
                        book["tendered"] = round(book["tendered"] - 15.0, 2)
            return out
        till_report.read = lossy

    faults: list[str] = []
    try:
        for kind in ("x", "z"):
            report = till_report.read(db, shift.id, kind=kind)
            if report is None:
                faults.append(f"the {kind} reading could not be taken at all")
                continue

            for book in report["books"]:
                where = f"{kind} reading, {book['currency']}"

                by_method = round(sum(book.get(m, 0.0) for m in METHODS), 2)
                if abs(by_method - book["tendered"]) > CENT:
                    faults.append(
                        f"{where}: the methods add up to {by_method:,.2f} but "
                        f"{book['tendered']:,.2f} was tendered — "
                        f"{abs(by_method - book['tendered']):,.2f} is on the "
                        f"report under no heading, which is a variance nobody "
                        f"can explain")

                if abs(book["tendered"] + book["owed"] - book["invoiced"]) > CENT:
                    faults.append(
                        f"{where}: {book['invoiced']:,.2f} invoiced against "
                        f"{book['tendered']:,.2f} tendered and "
                        f"{book['owed']:,.2f} owed, which do not meet. A "
                        f"cashier counting a drawer against this is counting "
                        f"against a figure that does not add up")

            currencies = [b["currency"] for b in report["books"]]
            if len(currencies) != len(set(currencies)):
                faults.append(f"{kind} reading: a currency appears twice, so "
                              f"its figures are split across two rows")
    finally:
        till_report.read = original

    if plant:
        if faults:
            print("ok  planted fault caught: a reading whose columns and "
                  "whose total disagree, which is how the schemes' share "
                  "appeared under no heading")
            return 0
        print("FAIL  money left the reading and nothing said so")
        return 1

    if not faults:
        print("ok  every till reading accounts for what it was handed: the "
              "methods sum to the tenders, and tendered plus owed is invoiced, "
              "per currency")
        return 0

    print(f"\nFAIL  {len(faults)} reading(s) that do not add up\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
