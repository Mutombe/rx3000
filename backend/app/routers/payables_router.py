"""Supplier invoices, the three-way match, payments and creditor ageing."""
from datetime import date, datetime

from fastapi import (APIRouter, Body, Depends, File, Form, HTTPException,
                     Query, UploadFile)
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload, selectinload

from ..auth import get_current_user
from .. import auth
from ..database import get_db
from ..models import (
    PurchaseOrder, Supplier, SupplierInvoice, SupplierInvoiceItem,
    SupplierPayment, User,
)
from ..services import creditor_statement, payables, pharmacy_identity

router = APIRouter(prefix="/api/payables", tags=["payables"],
                   dependencies=[Depends(get_current_user)])


def _loaded(query):
    """The supplier, the order and the lines, rather than three fetches a row.

    `_invoice_json` reached for all three with `db.get`, which is a round trip
    each against a hosted database. Thirteen invoices took nearly five seconds
    to return twelve kilobytes.
    """
    return query.options(
        joinedload(SupplierInvoice.supplier),
        joinedload(SupplierInvoice.order),
        selectinload(SupplierInvoice.items),
    )


def _invoice_json(db: Session, invoice: SupplierInvoice, paid: float = 0.0) -> dict:
    supplier = invoice.supplier
    order = invoice.order
    return {
        "id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "supplier_id": invoice.supplier_id,
        "supplier": supplier.name if supplier else "",
        "order_id": invoice.order_id,
        "order_number": order.order_number if order else "",
        "invoice_date": invoice.invoice_date,
        "due_date": invoice.due_date,
        "total": round(invoice.total or 0.0, 2),
        "vat_total": round(invoice.vat_total or 0.0, 2),
        "currency_code": invoice.currency_code or "USD",
        "status": invoice.status,
        "query_note": invoice.query_note or "",
        "posted_reference": invoice.posted_reference or "",
        "paid": round(paid, 2),
        "outstanding": round((invoice.total or 0.0) - paid, 2),
        "notes": invoice.notes or "",
        # WHETHER THE SUPPLIER'S OWN INVOICE IS ON FILE. An id and not the
        # bytes: a list of invoices must not carry a megabyte of PDF each.
        # The screen offers the document where there is one, and offers to
        # file one where there is not.
        "document_id": invoice.document_id,
        "has_paper": invoice.document_id is not None,
        "items": [{
            "id": i.id, "product_id": i.product_id,
            "description": i.description or "",
            "quantity": i.quantity or 0,
            "unit_cost": round(i.unit_cost or 0.0, 2),
            "line_total": round(i.line_total or 0.0, 2),
        } for i in invoice.items],
    }


@router.get("/invoices")
def list_invoices(status: str = "", supplier_id: int = 0, q: str = "",
                  limit: int = Query(default=100, le=500),
                  db: Session = Depends(get_db)):
    query = _loaded(db.query(SupplierInvoice))
    if status:
        query = query.filter(SupplierInvoice.status == status)
    if supplier_id:
        query = query.filter(SupplierInvoice.supplier_id == supplier_id)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(SupplierInvoice.invoice_number.ilike(like),
                                 SupplierInvoice.notes.ilike(like)))
    rows = query.order_by(SupplierInvoice.invoice_date.desc(),
                          SupplierInvoice.id.desc()).limit(limit).all()
    paid = payables.paid_against(db, [r.id for r in rows])
    return {"items": [_invoice_json(db, r, paid.get(r.id, 0.0)) for r in rows]}


@router.get("/invoices/{invoice_id}")
def one_invoice(invoice_id: int, db: Session = Depends(get_db)):
    invoice = _loaded(db.query(SupplierInvoice)).filter(
        SupplierInvoice.id == invoice_id).first()
    if invoice is None:
        raise HTTPException(404, "No such invoice.")
    paid = payables.paid_against(db, [invoice_id]).get(invoice_id, 0.0)
    out = _invoice_json(db, invoice, paid)
    out["match"] = payables.match(db, invoice)
    return out


@router.post("/invoices")
def create_invoice(invoice_number: str = Body(...),
                   supplier_id: int = Body(...),
                   total: float = Body(...),
                   order_id: int | None = Body(default=None),
                   invoice_date: date | None = Body(default=None),
                   due_date: date | None = Body(default=None),
                   vat_total: float = Body(default=0.0),
                   items: list[dict] = Body(default=[]),
                   notes: str = Body(default=""),
                   #: Keyed but not yet agreed against the delivery. A draft
                   #: is NOT a debt - it stays out of the creditors ageing
                   #: and cannot be settled until it is confirmed.
                   draft: bool = Body(default=False),
                   db: Session = Depends(get_db),
                   user: User = Depends(auth.requires("supplier.invoice"))):
    """Record what the supplier billed, and match it against the order."""
    if db.get(Supplier, supplier_id) is None:
        raise HTTPException(400, "No such supplier.")
    # The supplier's own number, so uniqueness is per supplier rather than
    # global: two wholesalers will both eventually issue an "INV-1001".
    clash = (db.query(SupplierInvoice)
               .filter(SupplierInvoice.supplier_id == supplier_id,
                       SupplierInvoice.invoice_number == invoice_number.strip())
               .first())
    if clash:
        raise HTTPException(
            409, f"That supplier's invoice {invoice_number} is already recorded.")

    invoice = SupplierInvoice(
        invoice_number=invoice_number.strip(), supplier_id=supplier_id,
        order_id=order_id or None, invoice_date=invoice_date or date.today(),
        due_date=due_date, total=round(float(total or 0.0), 2),
        vat_total=round(float(vat_total or 0.0), 2), notes=notes or "")
    db.add(invoice)
    db.flush()

    for line in items:
        quantity = int(line.get("quantity") or 0)
        unit_cost = round(float(line.get("unit_cost") or 0.0), 2)
        db.add(SupplierInvoiceItem(
            invoice_id=invoice.id,
            product_id=int(line["product_id"]) if line.get("product_id") else None,
            description=str(line.get("description", ""))[:200],
            quantity=quantity, unit_cost=unit_cost,
            line_total=round(float(line.get("line_total") or quantity * unit_cost), 2)))
    db.commit()
    db.refresh(invoice)

    if draft:
        # A DRAFT IS NOT MATCHED AGAINST THE ORDER EITHER. Matching says
        # whether what was billed is what was ordered, which is a statement
        # about an invoice somebody has agreed exists - and the whole point
        # of a draft is that nobody has yet.
        invoice.status = "draft"
        db.commit()
        out = _invoice_json(db, invoice)
        out["match"] = None
        out["said"] = (f"{invoice.invoice_number} saved as a draft. It is "
                       f"not owed to anybody until it is confirmed.")
        return out

    result = payables.match(db, invoice)
    invoice.status = "matched" if result["matched"] else "unmatched"
    db.commit()
    out = _invoice_json(db, invoice)
    out["match"] = result
    return out


@router.post("/invoices/{invoice_id}/query")
def query_invoice(invoice_id: int, note: str = Body(..., embed=True),
                  db: Session = Depends(get_db),
                  user: User = Depends(auth.requires("supplier.invoice"))):
    """Mark an invoice as being disputed with the supplier.

    A queried invoice still appears in the ageing and still counts as owed. It
    is not a way of hiding a bill; it is a note that somebody has telephoned.
    """
    invoice = db.get(SupplierInvoice, invoice_id)
    if invoice is None:
        raise HTTPException(404, "No such invoice.")
    if invoice.status == "paid":
        raise HTTPException(400, "That invoice has already been paid.")
    invoice.status = "queried"
    invoice.query_note = note.strip()
    db.commit()
    return {"message": f"Invoice {invoice.invoice_number} is marked as queried."}


@router.post("/invoices/{invoice_id}/approve")
def approve_invoice(invoice_id: int, db: Session = Depends(get_db),
                    user: User = Depends(auth.requires("supplier.invoice"))):
    """Approve for payment and bring the creditor to what was billed."""
    invoice = db.get(SupplierInvoice, invoice_id)
    if invoice is None:
        raise HTTPException(404, "No such invoice.")
    result = payables.post_invoice(db, invoice, user_id=user.id)
    paid = payables.paid_against(db, [invoice_id]).get(invoice_id, 0.0)
    out = _invoice_json(db, invoice, paid)
    out["posting"] = result
    out["message"] = (
        f"Posted {result.get('reference')}." if result.get("posted")
        else f"Nothing to post: {result.get('reason')}.")
    return out


@router.get("/ageing")
def creditor_ageing(asof: date | None = None, db: Session = Depends(get_db)):
    return payables.ageing(db, asof=asof)


@router.get("/suppliers/{supplier_id}/statement")
def creditor_statement_for(supplier_id: int,
                           since: date | None = None,
                           upto: date | None = None,
                           db: Session = Depends(get_db)):
    """One creditor account, movement by movement, ready to print.

    The document a pharmacy has to be able to put beside the wholesaler's own
    statement. Everything the letterhead needs comes from the profile in one
    call, so this returns only the account.
    """
    doc = creditor_statement.statement(db, supplier_id, since=since, upto=upto)
    if not doc:
        raise HTTPException(404, "No such creditor.")
    return doc


@router.get("/suppliers/{supplier_id}/statement.pdf")
def creditor_statement_pdf_for(supplier_id: int,
                               since: date | None = None,
                               upto: date | None = None,
                               db: Session = Depends(get_db),
                               me: User = Depends(get_current_user)):
    """The same statement, as a file to attach to an email.

    WHY THIS EXISTS BESIDE THE ONE ABOVE

    Pressing Statement used to open a print dialogue, and a print dialogue is
    the right answer at a counter and the wrong one for what a creditor
    statement is for: it is attached to an email querying a wholesaler's own
    statement, three weeks after the period it covers. Asked for in those
    words -- "when i click the statement button i need it to download the pdf
    no print it".

    It also closes a gap nobody would have found until it mattered: a till
    running the desktop shell has no save-as-PDF printer, so on the machines
    this product actually runs on there was no route to the file at all.

    Built from `creditor_statement.statement` itself rather than from a second
    query, so the document and the screen cannot disagree about what is owed.
    """
    from ..services import creditor_statement_pdf

    doc = creditor_statement.statement(db, supplier_id, since=since, upto=upto)
    if not doc:
        raise HTTPException(404, "No such creditor.")
    pdf = creditor_statement_pdf.build(
        doc,
        # The registered name over the door, not the one on the user's row
        # and not the environment, which is not this tenant at all.
        pharmacy=pharmacy_identity.name_of(db),
        printed_by=(me.full_name or me.username or ""))
    # A FILENAME SOMEBODY CAN FIND AGAIN. It lands in a downloads folder
    # beside forty other things and is attached to an email an hour later,
    # so it carries the creditor and the day rather than "statement.pdf".
    safe = "".join(c for c in str(doc.get("supplier") or "supplier")
                   if c.isalnum() or c in " -_").strip().replace(" ", "-")
    stamp = datetime.utcnow().strftime("%Y-%m-%d")
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition":
            f'attachment; filename="statement-{safe or "supplier"}-{stamp}.pdf"',
    })


@router.get("/payments")
def list_payments(supplier_id: int = 0, limit: int = Query(default=100, le=500),
                  db: Session = Depends(get_db)):
    query = db.query(SupplierPayment)
    if supplier_id:
        query = query.filter(SupplierPayment.supplier_id == supplier_id)
    rows = query.order_by(SupplierPayment.paid_on.desc(),
                          SupplierPayment.id.desc()).limit(limit).all()
    return {"items": [payables.remittance(db, r.id) for r in rows]}


@router.post("/payments")
def pay(supplier_id: int = Body(...), amount: float = Body(...),
        paid_on: date | None = Body(default=None),
        method: str = Body(default="bank"),
        reference: str = Body(default=""),
        allocations: list[dict] = Body(default=[]),
        notes: str = Body(default=""),
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
        _may=Depends(auth.requires("supplier.pay"))):
    try:
        result = payables.record_payment(
            db, supplier_id=supplier_id, amount=amount, paid_on=paid_on,
            method=method, reference=reference, allocations=allocations,
            notes=notes, user_id=user.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    result["remittance"] = payables.remittance(db, result["payment_id"])
    return result


# GET /payments/{id}/remittance was here. /payments already returns each
# payment's remittance with the row, so the screen has it before it is
# asked for.


@router.get("/uninvoiced")
def uninvoiced(db: Session = Depends(get_db)):
    """Goods received that no invoice has arrived for.

    The other half of the match, and the one a pharmacy never thinks to ask
    for. Stock on the shelf with no bill behind it is a liability that has not
    been recorded, and it is invisible until the supplier's statement arrives.
    """
    invoiced = {i.order_id for i in db.query(SupplierInvoice)
                .filter(SupplierInvoice.order_id.isnot(None)).all()}
    rows = (db.query(PurchaseOrder)
              .filter(PurchaseOrder.status == "received")
              .order_by(PurchaseOrder.received_at.desc().nullslast())
              .limit(300).all())
    out = []
    for order in rows:
        if order.id in invoiced:
            continue
        value = round(sum((i.unit_cost or 0.0) * (i.quantity_received or 0)
                          for i in order.items), 2)
        if value <= 0:
            continue
        supplier = db.get(Supplier, order.supplier_id)
        out.append({
            "order_id": order.id, "order_number": order.order_number,
            "supplier_id": order.supplier_id,
            "supplier": supplier.name if supplier else "",
            "received_at": order.received_at, "value": value,
            "days": (date.today() - order.received_at.date()).days
                    if order.received_at else None,
        })
    return {"items": out, "total": round(sum(o["value"] for o in out), 2)}


# ------------------------------------------------------- the paper behind it
#
# THE INVOICE AS THE SUPPLIER ISSUED IT, AND THE RECEIPT THAT SETTLED IT.
#
# Asked for in these words: "in the suppliers / Creditors / CAPS HOLDINGS we
# need to be able to upload invoices issued and reconcile them with their
# receipts when we have done the payments, the trails should be kept."
#
# The reconciling was already here - `payables.record_payment` allocates a
# payment across invoices and returns a remittance. What was missing was the
# paper on either side of it. A creditor's query weeks later is settled by
# the document and not by the keying: "your invoice says 1,240 and we have
# 1,204" is answered by opening it, and a supplier chasing an invoice that is
# already settled is answered by sending the receipt back.
#
# One store for both, and the same one a prescription and a transfer note's
# photographed sheet use. `script_documents.take` enforces the size ceiling,
# sniffs the real type rather than trusting the name, and records the digest
# and who uploaded it - which is the trail, and is why this does not write
# files of its own.


def _invoice_or_404(db: Session, invoice_id: int) -> SupplierInvoice:
    row = db.get(SupplierInvoice, invoice_id)
    if row is None:
        raise HTTPException(404, "That invoice is not on file.")
    return row


def _payment_or_404(db: Session, payment_id: int) -> SupplierPayment:
    row = db.get(SupplierPayment, payment_id)
    if row is None:
        raise HTTPException(404, "That payment is not on file.")
    return row


async def _attach(db: Session, *, file: UploadFile, note: str, kind: str,
                  user: User):
    from ..services import script_documents

    raw = await file.read()
    try:
        return script_documents.take(
            db, content=raw, file_name=file.filename or kind,
            mime_type=file.content_type or "", kind=kind,
            note=note[:300], user=user)
    except script_documents.DocumentError as exc:
        raise HTTPException(exc.status, exc.said) from None


def _serve(db: Session, document_id: int | None, *, missing: str) -> Response:
    """The bytes back, named so a browser saves it as something readable."""
    from ..models import ScriptDocument

    row = db.get(ScriptDocument, document_id) if document_id else None
    if row is None or row.content is None:
        raise HTTPException(404, missing)
    return Response(
        row.content,
        media_type=row.mime_type or "application/octet-stream",
        headers={"Content-Disposition":
                 f'inline; filename="{(row.file_name or "document")[:80]}"'})


@router.post("/invoices/{invoice_id}/paper")
async def attach_invoice_paper(invoice_id: int, file: UploadFile = File(...),
                               note: str = Form(default=""),
                               db: Session = Depends(get_db),
                               user: User = Depends(
                                   auth.requires("supplier.invoice"))):
    """Hang the supplier's own invoice on the record of it."""
    invoice = _invoice_or_404(db, invoice_id)
    document = await _attach(
        db, file=file, kind="supplier_invoice", user=user,
        note=note or (f"Invoice {invoice.invoice_number} from "
                      f"{invoice.supplier.name if invoice.supplier else 'a supplier'}"))
    # REPLACING ONE IS NORMAL - a better scan, the right page. The old row
    # stays in the store with its digest and its uploader, so what was
    # replaced is still answerable for.
    invoice.document_id = document.id
    db.commit()
    return {"ok": True, "document_id": document.id,
            "file_name": document.file_name,
            "said": f"Filed against invoice {invoice.invoice_number}."}


@router.get("/invoices/{invoice_id}/paper")
def read_invoice_paper(invoice_id: int, db: Session = Depends(get_db)):
    invoice = _invoice_or_404(db, invoice_id)
    return _serve(db, invoice.document_id,
                  missing=(f"No invoice document has been filed against "
                           f"{invoice.invoice_number}."))


@router.post("/payments/{payment_id}/receipt")
async def attach_payment_receipt(payment_id: int, file: UploadFile = File(...),
                                 note: str = Form(default=""),
                                 db: Session = Depends(get_db),
                                 user: User = Depends(
                                     auth.requires("supplier.pay"))):
    """Hang the receipt, or the bank's proof, on the payment."""
    payment = _payment_or_404(db, payment_id)
    document = await _attach(
        db, file=file, kind="supplier_receipt", user=user,
        note=note or (f"Receipt for {payment.reference or 'a payment'} to "
                      f"{payment.supplier.name if payment.supplier else 'a supplier'}"))
    payment.document_id = document.id
    db.commit()
    return {"ok": True, "document_id": document.id,
            "file_name": document.file_name,
            "said": "Filed against the payment."}


@router.get("/payments/{payment_id}/receipt")
def read_payment_receipt(payment_id: int, db: Session = Depends(get_db)):
    payment = _payment_or_404(db, payment_id)
    return _serve(db, payment.document_id,
                  missing="No receipt has been filed against this payment.")


# ------------------------------------------------- putting money to invoices
#
# RECONCILING IS THE HALF THAT WAS MISSING. `record_payment` takes
# allocations and writes them once, at the moment the money is recorded -
# which is the easy case, a pharmacy paying one invoice it has in front of
# it. The ordinary case is a round figure paid on account, a statement
# arriving a fortnight later, and somebody working out which invoices it
# covered. There was no way to say so, so those payments stayed on account
# for ever and the invoices they had settled stayed outstanding.


@router.get("/suppliers/{supplier_id}/reconcile")
def to_reconcile(supplier_id: int, db: Session = Depends(get_db),
                 _user: User = Depends(auth.requires("supplier.view"))):
    """What is unsettled at this supplier, both sides of it."""
    try:
        return payables.to_reconcile(db, supplier_id=supplier_id)
    except payables.AllocationError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/payments/{payment_id}/allocate")
def allocate_payment(payment_id: int, body: dict = Body(...),
                     db: Session = Depends(get_db),
                     user: User = Depends(auth.requires("supplier.pay"))):
    """Put a payment against invoices, or move it onto different ones.

    The WHOLE split is sent and the whole split is written, so what is on
    the screen is what is stored. Reconciling is a thing people get wrong
    twice before getting it right, and an endpoint that only ever added
    would make the second attempt worse than the first.
    """
    try:
        return payables.allocate(
            db, payment_id=payment_id,
            allocations=body.get("allocations") or [], user_id=user.id)
    except payables.AllocationError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/invoices/{invoice_id}/confirm")
def confirm_invoice(invoice_id: int, db: Session = Depends(get_db),
                    user: User = Depends(auth.requires("supplier.invoice"))):
    """Take a drafted invoice off the draft and into the creditors ledger.

    A DRAFT IS NOT YET A DEBT, which is the whole of why drafting exists:
    somebody keys an invoice from the paper while the delivery is still
    being checked, and until the two agree it must not move the creditors
    figure or be payable. Confirming is the moment it becomes both.
    """
    invoice = _invoice_or_404(db, invoice_id)
    if invoice.status != "draft":
        raise HTTPException(
            400, f"Invoice {invoice.invoice_number} is already "
                 f"{invoice.status} - only a draft can be confirmed.")
    invoice.status = "unmatched"
    db.commit()
    # Matched against the order now that it counts, exactly as a non-draft
    # is on the way in.
    try:
        payables.match(db, invoice)
    except Exception:  # noqa: BLE001 - matching is advisory, the invoice stands
        pass
    db.refresh(invoice)
    return _invoice_json(db, invoice)
