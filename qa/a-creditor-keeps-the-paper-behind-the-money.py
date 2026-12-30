"""The invoice as the supplier issued it, and the receipt that settled it.

ASKED FOR: "in the suppliers / Creditors / CAPS HOLDINGS we need to be able
to upload invoices issued and reconcile them with their receipts when we have
done the payments, the trails should be kept."

THE RECONCILING WAS ALREADY THERE. `payables.record_payment` allocates a
payment across invoices through `SupplierPaymentAllocation` and returns a
remittance. What was missing was the paper on either side of it: a creditor's
query weeks later is settled by the document and not by the keying - "your
invoice says 1,240 and we have 1,204" is answered by opening it - and a
supplier chasing an invoice that is already settled is answered by sending
the receipt back.

WHAT THIS GUARD HOLDS

  1. An invoice and a payment can each carry a document, and it comes back
     with the bytes that went in.
  2. THE STORE IS THE SHARED ONE. A second file store beside
     `script_documents` would be a second set of answers to "how big may a
     file be", "what type is this really" and "who uploaded it", and the
     digest and the uploader ARE the trail this was asked for.
  3. Replacing a document does not destroy the one it replaced - the old
     row keeps its digest and its uploader, so what was swapped is still
     answerable for.
  4. The allocation survives it: filing paper must not disturb what the
     payment settled.
  5. An accountant may record an invoice. `create_invoice` was gated on a
     ROLE LIST that left out the one person employed to keep the creditors
     ledger.

    python -E qa/a-creditor-keeps-the-paper-behind-the-money.py [--plant]
"""
import datetime as dt
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
ROUTER = ROOT / "backend/app/routers/payables_router.py"
fails: list[str] = []


def main() -> int:
    db_path = pathlib.Path(tempfile.mkdtemp()) / "creditor.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")
    sys.path.insert(0, str(ROOT / "backend"))

    from app.database import Base, SessionLocal, engine               # noqa: E402
    from app.tenancy import set_current_pharmacy                      # noqa: E402
    from app.models import (Pharmacy, ScriptDocument, Supplier,       # noqa: E402
                            SupplierInvoice, SupplierPayment,
                            SupplierPaymentAllocation, User)
    from app.services import script_documents                         # noqa: E402
    from app.services.permissions import CAPABILITIES                 # noqa: E402

    # ---- 5. who may keep the ledger --------------------------------
    may = dict((k, r) for k, _n, r in CAPABILITIES)
    if "supplier.invoice" not in may:
        fails.append("there is no `supplier.invoice` capability, so "
                     "recording what a supplier billed is gated on a role "
                     "list again")
    elif "accountant" not in may["supplier.invoice"]:
        fails.append("an accountant may not record a supplier invoice, "
                     "which is the one ledger they are employed to keep")

    src = ROUTER.read_text(encoding="utf-8", errors="replace")
    if 'require_role("admin", "manager", "pharmacist")' in src:
        fails.append("the payables router still gates an endpoint on a role "
                     "list rather than a capability")

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        set_current_pharmacy(shop.id)
        who = User(pharmacy_id=shop.id, username="g", full_name="Guard",
                   role="accountant", password_hash="x")
        caps = Supplier(pharmacy_id=shop.id, name="CAPS Holdings")
        db.add_all([who, caps])
        db.flush()
        invoice = SupplierInvoice(
            pharmacy_id=shop.id, supplier_id=caps.id,
            invoice_number="INV-1001", total=1240.00,
            invoice_date=dt.date(2026, 12, 1))
        payment = SupplierPayment(
            pharmacy_id=shop.id, supplier_id=caps.id, amount=1240.00,
            reference="EFT-55", paid_on=dt.date(2026, 12, 20))
        db.add_all([invoice, payment])
        db.flush()
        db.add(SupplierPaymentAllocation(
            pharmacy_id=shop.id, payment_id=payment.id,
            invoice_id=invoice.id, amount=1240.00))
        db.commit()

        # ---- 1 and 2. the paper, in the shared store ----------------
        pdf = b"%PDF-1.4\n% the supplier's own invoice\n"
        doc = script_documents.take(
            db, content=pdf, file_name="caps-inv-1001.pdf",
            mime_type="application/pdf", kind="supplier_invoice",
            note="Invoice INV-1001 from CAPS Holdings", user=who)
        db.flush()
        invoice.document_id = doc.id
        receipt = script_documents.take(
            db, content=b"%PDF-1.4\n% the bank's proof\n",
            file_name="eft-55.pdf", mime_type="application/pdf",
            kind="supplier_receipt", note="Receipt for EFT-55", user=who)
        db.flush()
        payment.document_id = receipt.id
        db.commit()

        back = db.get(ScriptDocument, invoice.document_id)
        if back is None or back.content != pdf:
            fails.append("the invoice document did not come back as the "
                         "bytes that went in")
        if not back or not back.sha256:
            fails.append("the stored invoice has no digest, so nobody can "
                         "say later that it is the file that was uploaded")
        if not back or back.uploaded_by_id != who.id:
            fails.append("the stored invoice does not record who filed it - "
                         "that record IS the trail this was asked for")
        if db.get(ScriptDocument, payment.document_id) is None:
            fails.append("a payment cannot carry its receipt")

        # ---- 3. replacing one keeps the old ------------------------
        first_id = invoice.document_id
        better = script_documents.take(
            db, content=b"%PDF-1.4\n% a clearer scan\n",
            file_name="caps-inv-1001-rescan.pdf", mime_type="application/pdf",
            kind="supplier_invoice", note="Rescan", user=who)
        db.flush()
        invoice.document_id = better.id
        db.commit()
        if db.get(ScriptDocument, first_id) is None:
            fails.append("replacing a filed invoice destroyed the one it "
                         "replaced, so what was swapped cannot be answered "
                         "for")

        # ---- 4. and the reconciliation is untouched -----------------
        allocated = (db.query(SupplierPaymentAllocation)
                     .filter_by(payment_id=payment.id).all())
        if len(allocated) != 1 or round(allocated[0].amount, 2) != 1240.00:
            fails.append("filing paper disturbed what the payment settled")
    finally:
        db.close()

    if fails:
        print("a creditor does not keep the paper behind the money:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok an invoice and a payment each carry their document, in the "
          "shared store,")
    print("   with a digest and an uploader, and the allocation is "
          "untouched")
    return 0


def plant() -> int:
    """Put the role list back on recording an invoice."""
    was = ROUTER.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace('auth.requires("supplier.invoice")',
                          'require_role("admin", "manager", "pharmacist")', 1)
    if broken == text:
        print("plant could not be set", file=sys.stderr)
        return 1
    try:
        ROUTER.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        ROUTER.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: the role list came back and the guard "
              "passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
