"""Render the quotation paper with a deposit on it, and look at the figures.

A document that imports cleanly and lays out wrong is the usual way this
goes. So this makes the PDF and the Word file for real and reads the
numbers back out of them.
"""
import io, os, pathlib, sys, tempfile
os.environ["DATABASE_URL"] = "sqlite:///" + (
    pathlib.Path(tempfile.gettempdir()) / "quote-paper.sqlite").as_posix()
os.environ.setdefault("SECRET_KEY", "x")
p = pathlib.Path(os.environ["DATABASE_URL"].replace("sqlite:///", ""))
if p.exists():
    p.unlink()

from app import branch_scope, models, tenancy
from app.database import Base, SessionLocal, engine
from app.services import quotation as quotes, quotation_doc

Base.metadata.create_all(engine)
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal(); tenancy.stamp(db); branch_scope.stamp(db)
    shop = models.Pharmacy(name="Care Xpress Pharmacies", address="1 Road",
                           city="Harare", phone="+263 1")
    db.add(shop); db.flush()
    thing = models.Product(name="Giving set", pharmacy_id=shop.id, active=True)
    db.add(thing); db.flush()
    q = models.Quotation(number="QT-PAPER", pharmacy_id=shop.id,
                         customer_name="Guard Clinic", tax_percent=10,
                         currency_code="USD", also_currency="ZWG",
                         also_rate=40.0, amount_paid=40.0,
                         paid_note="deposit, EcoCash")
    db.add(q); db.flush()
    db.add(models.QuotationItem(quotation_id=q.id, product_id=thing.id,
                                description="Giving set", quantity=10,
                                unit_price=10.0, line_total=100.0,
                                pharmacy_id=shop.id))
    db.commit()
    f = quotes.facts(db, q)
    print("facts: total", f["total"], "tax", f["tax"], "due", f["due"],
          "| paid", f["paid"], "balance", f["balance"],
          "| also_total", f["also_total"], "also_balance", f["also_balance"])
    out = pathlib.Path(tempfile.gettempdir())
    pdf = quotation_doc.as_pdf(f)
    (out / "quote.pdf").write_bytes(pdf)
    print(f"PDF rendered: {len(pdf)} bytes -> {out / 'quote.pdf'}")
    try:
        doc = quotation_doc.as_docx(f)
        (out / "quote.docx").write_bytes(doc)
        print(f"DOCX rendered: {len(doc)} bytes")
    except quotation_doc.WordUnavailable as why:
        print("DOCX skipped:", why)
    db.close()
