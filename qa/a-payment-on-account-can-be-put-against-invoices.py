"""A payment made on account can be matched to invoices afterwards.

ASKED FOR: "we should be able to see all the payments invoices, invoice
numbers, reconsiliations, payments deductions, adding etc, drafting
functionality should be there as well."

WHAT WAS THERE AND WHAT WAS NOT. `record_payment` takes allocations and
writes them once, at the moment the money is recorded. That is the easy
half - a pharmacy paying one invoice it has in front of it. The ordinary
half is a round figure paid on account, a statement arriving a fortnight
later, and somebody sitting down to work out which invoices it covered.
There was no way to say so, so those payments stayed "on account" for ever
and the invoices they had settled stayed outstanding.

THE ONE THAT WOULD HAVE BITTEN. `_restate_status` only ever promoted an
invoice to "paid". That was safe while an allocation could never be taken
away. It can now - moving a payment onto a different invoice is most of what
reconciling IS - and an invoice left reading "paid" with nothing against it
is money owed that the ageing has stopped counting. Wrong in the worst
direction.

  1. A payment with money on account can be allocated later.
  2. Allocating replaces rather than adds, so a second attempt corrects
     the first instead of compounding it.
  3. An invoice that loses its allocation stops reading as paid.
  4. More than the payment, more than the invoice is for, or another
     supplier's invoice: all refused, each with the figure in the sentence.
  5. A DRAFT IS NOT A DEBT - out of the ageing, out of the reconcile list -
     and confirming it makes it both.

    python -E qa/a-payment-on-account-can-be-put-against-invoices.py [--plant]
"""
import datetime as dt
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVICE = ROOT / "backend/app/services/payables.py"
fails: list[str] = []


def main() -> int:
    db_path = pathlib.Path(tempfile.mkdtemp()) / "alloc.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")
    sys.path.insert(0, str(ROOT / "backend"))

    from app.database import Base, SessionLocal, engine               # noqa: E402
    from app.tenancy import set_current_pharmacy                      # noqa: E402
    from app.models import (Pharmacy, Supplier, SupplierInvoice,      # noqa: E402
                            SupplierPayment)
    from app.services import payables                                 # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        set_current_pharmacy(shop.id)
        caps = Supplier(pharmacy_id=shop.id, name="CAPS Holdings")
        other = Supplier(pharmacy_id=shop.id, name="Another Wholesaler")
        db.add_all([caps, other])
        db.flush()

        def invoice(who, number, total, status="unmatched"):
            row = SupplierInvoice(pharmacy_id=shop.id, supplier_id=who.id,
                                  invoice_number=number, total=total,
                                  status=status,
                                  invoice_date=dt.date(2026, 12, 1))
            db.add(row)
            db.flush()
            return row

        one = invoice(caps, "INV-1", 400.00)
        two = invoice(caps, "INV-2", 300.00)
        theirs = invoice(other, "OTH-1", 100.00)
        draft = invoice(caps, "INV-DRAFT", 999.00, status="draft")

        pay = SupplierPayment(pharmacy_id=shop.id, supplier_id=caps.id,
                              amount=700.00, method="bank",
                              reference="EFT-1", paid_on=dt.date(2026, 12, 20))
        db.add(pay)
        db.commit()

        # ---- 1. it starts wholly on account -------------------------
        if payables.unallocated(db, pay) != 700.00:
            fails.append(f"a payment with no allocations reads "
                         f"{payables.unallocated(db, pay)} on account of "
                         f"700.00")

        # ---- 5. the draft is nowhere it should not be ---------------
        view = payables.to_reconcile(db, supplier_id=caps.id)
        if any(i["invoice_number"] == "INV-DRAFT" for i in view["invoices"]):
            fails.append("a DRAFT invoice is offered for settling - nobody "
                         "has agreed it exists yet")
        aged = payables.ageing(db)
        if "999" in str(aged):
            fails.append("a draft invoice is being counted as owed in the "
                         "creditors ageing")

        # ---- 4. the three refusals ----------------------------------
        for allocs, why in (
            ([{"invoice_id": one.id, "amount": 800.00}],
             "more than the payment"),
            ([{"invoice_id": one.id, "amount": 500.00}],
             "more than the invoice is for"),
            ([{"invoice_id": theirs.id, "amount": 50.00}],
             "another supplier's invoice"),
        ):
            try:
                payables.allocate(db, payment_id=pay.id, allocations=allocs)
                fails.append(f"allocating {why} was allowed")
            except payables.AllocationError:
                pass

        # ---- 1 and 2. allocate, then correct ------------------------
        payables.allocate(db, payment_id=pay.id, allocations=[
            {"invoice_id": one.id, "amount": 400.00},
            {"invoice_id": two.id, "amount": 300.00}])
        db.expire_all()
        if payables.unallocated(db, db.get(SupplierPayment, pay.id)) != 0.0:
            fails.append("a fully allocated payment still shows money on "
                         "account")
        if db.get(SupplierInvoice, one.id).status != "paid":
            fails.append("a fully settled invoice does not read as paid")

        # Moved onto INV-2 alone: the split is REPLACED, not added to.
        payables.allocate(db, payment_id=pay.id, allocations=[
            {"invoice_id": two.id, "amount": 300.00}])
        db.expire_all()
        left = payables.unallocated(db, db.get(SupplierPayment, pay.id))
        if left != 400.00:
            fails.append(f"after moving the allocation the payment shows "
                         f"{left} on account of an expected 400.00 - the "
                         f"splits are adding up rather than replacing")

        # ---- an invoice a payment covers stays on the list ----------
        #
        # It is what somebody CORRECTS the allocation on. Dropping it the
        # moment it reached nought outstanding meant the money sitting
        # against it could not be seen or reduced: the payment read "500 of
        # 500 placed" with only 300 of that anywhere on the screen.
        payables.allocate(db, payment_id=pay.id, allocations=[
            {"invoice_id": one.id, "amount": 400.00},
            {"invoice_id": two.id, "amount": 300.00}])
        listed = payables.to_reconcile(db, supplier_id=caps.id)["invoices"]
        if not any(i["id"] == one.id for i in listed):
            fails.append("an invoice this payment has settled is not on the "
                         "list, so the money against it cannot be seen or "
                         "reduced")
        covered = next((i for i in listed if i["id"] == one.id), None)
        if covered and covered["outstanding"] > 0.005:
            fails.append("a fully settled invoice is listed as still owing")

        # ---- 3. and the invoice that lost it ------------------------
        payables.allocate(db, payment_id=pay.id, allocations=[
            {"invoice_id": two.id, "amount": 300.00}])
        db.expire_all()
        if db.get(SupplierInvoice, one.id).status == "paid":
            fails.append("an invoice whose payment was moved onto another "
                         "still reads PAID with nothing against it - money "
                         "owed that the ageing has stopped counting")

        # ---- 5. confirming the draft --------------------------------
        draft.status = "unmatched"
        db.commit()
        after = payables.to_reconcile(db, supplier_id=caps.id)
        if not any(i["invoice_number"] == "INV-DRAFT"
                   for i in after["invoices"]):
            fails.append("a confirmed invoice is still not offered for "
                         "settling")
    finally:
        db.close()

    if fails:
        print("a payment on account cannot be put against invoices:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok a payment is matched afterwards, correcting it replaces rather")
    print("   than adds, an unsettled invoice stops reading as paid, and a "
          "draft is not a debt")
    return 0


def plant() -> int:
    """Promote only, never demote - the state this was in before."""
    was = SERVICE.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace(
        '        elif invoice.status == "paid":\n'
        '            invoice.status = "approved" if invoice.posted_reference else "matched"',
        '        elif False:\n'
        '            invoice.status = "approved" if invoice.posted_reference else "matched"', 1)
    if broken == text:
        broken = text.replace(
            '        elif invoice.status == "paid":\r\n'
            '            invoice.status = "approved" if invoice.posted_reference else "matched"',
            '        elif False:\r\n'
            '            invoice.status = "approved" if invoice.posted_reference else "matched"', 1)
    if broken == text:
        print("plant could not be set", file=sys.stderr)
        return 1
    try:
        SERVICE.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        SERVICE.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: an invoice kept reading PAID after its "
              "payment moved, and the guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
