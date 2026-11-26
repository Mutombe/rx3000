"""Quotations: build one, price it, and hand it over as a PDF or a Word file.

GATED ON `stock.price`, which is the question a quotation asks: who may decide
what something sells for. Its own note says the person who marks up the shelf
in a small shop is the person standing on it, and it is granted to cashiers
and pharmacists as well as managers - which is the right shape here too. A
quotation that only a manager can draft is one the counter writes in Word.

READING is open to anybody signed in. A dispenser asked "what did we quote the
clinic" needs the answer, and nothing on a quotation is a secret from the
people who will dispense it.
"""
from __future__ import annotations

import io
from datetime import date, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from ..auth import get_current_user
from ..database import get_db
from ..models import Company, Product, Quotation, QuotationItem, User
from ..services import permissions, quotation as quotes, quotation_doc

router = APIRouter(prefix="/api/quotations", tags=["quotations"])

STATUSES = ("draft", "sent", "accepted", "declined", "expired")


def _may_price(db: Session, user: User) -> None:
    if not permissions.check(db, user, "stock.price"):
        raise HTTPException(
            403, "Quoting a price needs permission to set prices.")


def _get(db: Session, quotation_id: int) -> Quotation:
    row = (db.query(Quotation)
           .options(selectinload(Quotation.items))
           .filter(Quotation.id == quotation_id).first())
    if row is None:
        raise HTTPException(404, "That quotation is not on file.")
    return row


def _row(row: Quotation) -> dict:
    """A quotation as a LIST reads it. Deliberately not `facts`: a list of
    forty does not need forty letterheads worked out."""
    return {
        "id": row.id,
        "number": row.number,
        "customer_name": row.customer_name or "",
        "company_id": row.company_id,
        "quoted_on": row.quoted_on.isoformat() if row.quoted_on else "",
        "valid_until": (row.valid_until.isoformat()
                        if row.valid_until else None),
        "status": row.status,
        "currency": row.currency_code or "USD",
        "total": round(sum(i.line_total or 0.0 for i in row.items), 2),
        "lines": sum(1 for i in row.items if not i.is_heading),
        "their_reference": row.their_reference or "",
        "subject": row.subject or "",
        "tax_percent": row.tax_percent,
    }


# ---------------------------------------------------------------- the list
@router.get("")
def list_quotations(q: str = Query("", description="number or customer"),
                    status: str = Query(""),
                    company_id: int | None = Query(None),
                    start: date | None = Query(None),
                    end: date | None = Query(None),
                    mine: bool = Query(False),
                    limit: int = Query(100, le=500),
                    offset: int = Query(0, ge=0),
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Every quotation, narrowed.

    THE FILTERS ARE THE FEATURE on this screen. A quotation is looked for
    weeks after it was written, by a customer who says "you quoted us in
    September" and nothing else, so the search has to take the number, the
    customer's name and THEIR reference - a clinic's procurement office quotes
    its own tender number back and has never seen ours.
    """
    rows = db.query(Quotation).options(selectinload(Quotation.items))

    wanted = (q or "").strip()
    if wanted:
        like = f"%{wanted}%"
        rows = rows.filter(or_(Quotation.number.ilike(like),
                               Quotation.customer_name.ilike(like),
                               Quotation.their_reference.ilike(like)))
    if status:
        rows = rows.filter(Quotation.status == status)
    if company_id:
        rows = rows.filter(Quotation.company_id == company_id)
    if start:
        rows = rows.filter(Quotation.quoted_on >= start)
    if end:
        rows = rows.filter(Quotation.quoted_on <= end)
    if mine:
        rows = rows.filter(Quotation.prepared_by_id == user.id)

    total = rows.count()
    found = (rows.order_by(Quotation.quoted_on.desc(), Quotation.id.desc())
             .offset(offset).limit(limit).all())

    # EXPIRY IS SAID, NOT STORED BY A NIGHTLY JOB. A quotation whose date has
    # passed is expired whether or not anything ran, and a status that depends
    # on a job having run is a status that lies on the morning the job failed.
    today = date.today()
    out = []
    for row in found:
        said = _row(row)
        if (said["status"] in ("draft", "sent") and row.valid_until
                and row.valid_until < today):
            said["status"] = "expired"
            said["expired_on_its_own"] = True
        out.append(said)

    return {"quotations": out, "total": total,
            "statuses": list(STATUSES)}


# -------------------------------------------------------------- one of them
@router.get("/{quotation_id}")
def read_quotation(quotation_id: int, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """The whole thing, as the builder and both documents see it."""
    return quotes.facts(db, _get(db, quotation_id))


@router.post("")
def start_quotation(payload: dict = Body(default={}),
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """A new quotation, already carrying the bank details and a validity date.

    NOTHING IS REQUIRED. "The user comes to just add the products" was the
    ask, so a quotation can be started with an empty body and named later -
    demanding a customer first is a form standing between somebody and the
    thing they came to do.
    """
    _may_price(db, user)
    row = quotes.start(
        db, user=user,
        company_id=payload.get("company_id"),
        customer_name=(payload.get("customer_name") or "").strip(),
        branch_id=payload.get("branch_id"),
        currency_code=(payload.get("currency_code") or "USD"),
        also_currency=(payload.get("also_currency") or ""),
        also_rate=payload.get("also_rate"))
    db.commit()
    return quotes.facts(db, _get(db, row.id))


@router.patch("/{quotation_id}")
def edit_quotation(quotation_id: int, payload: dict = Body(...),
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Change anything on the head of it. "Edits things that she wants."""
    _may_price(db, user)
    row = _get(db, quotation_id)

    if "tax_percent" in payload:
        raw = payload.get("tax_percent")
        if raw in (None, ""):
            row.tax_percent = None
        else:
            try:
                row.tax_percent = max(0.0, min(100.0, float(raw)))
            except (TypeError, ValueError):
                raise HTTPException(
                    400, "The tax rate has to be a number of percent, or "
                         "left empty where no tax applies.")

    for field in ("customer_name", "customer_address", "customer_contact",
                  "their_reference", "subject", "banking", "terms", "notes"):
        if field in payload:
            setattr(row, field, (payload[field] or ""))
    if "company_id" in payload:
        wanted = payload["company_id"]
        if wanted:
            company = (db.query(Company)
                       .filter(Company.id == int(wanted)).first())
            if company is None:
                raise HTTPException(404, "That company is not on file.")
            row.company_id = company.id
            # FILL FROM THE COMPANY ONLY WHERE THE QUOTE IS STILL BLANK.
            # Overwriting an address somebody typed because they then picked
            # the company is the kind of helpfulness that loses work.
            if not (row.customer_name or "").strip():
                row.customer_name = company.name
            if not (row.customer_address or "").strip():
                row.customer_address = company.address or ""
            if not (row.customer_contact or "").strip():
                row.customer_contact = company.phone or company.email or ""
        else:
            row.company_id = None

    for field in ("currency_code", "also_currency"):
        if field in payload:
            setattr(row, field, (payload[field] or "").upper()[:5])
    if "also_rate" in payload:
        rate = payload["also_rate"]
        row.also_rate = float(rate) if rate not in (None, "") else None
    for field in ("quoted_on", "valid_until"):
        if field in payload:
            given = payload[field]
            setattr(row, field,
                    date.fromisoformat(given) if given else None)
    if "status" in payload and payload["status"] in STATUSES:
        row.status = payload["status"]
        if row.status == "sent" and row.sent_at is None:
            row.sent_at = datetime.utcnow()

    db.commit()
    return quotes.facts(db, _get(db, quotation_id))


@router.delete("/{quotation_id}")
def drop_quotation(quotation_id: int, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """A DRAFT can be thrown away. One that has been sent cannot.

    A price that was offered was offered, and deleting the only record of it
    leaves the pharmacy arguing about a document the customer is holding.
    """
    _may_price(db, user)
    row = _get(db, quotation_id)
    if row.status != "draft":
        raise HTTPException(
            400,
            f"{row.number} has already gone out, so it stays on file. Mark it "
            f"declined or let it expire instead.")
    db.delete(row)
    db.commit()
    return {"ok": True, "message": f"{row.number} was thrown away."}


# ------------------------------------------------------------------- lines
@router.post("/{quotation_id}/lines")
def add_line(quotation_id: int, payload: dict = Body(...),
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    """One line. A product, a free-text item, or a heading."""
    _may_price(db, user)
    row = _get(db, quotation_id)

    product_id = payload.get("product_id")
    if product_id:
        product = (db.query(Product)
                   .filter(Product.id == int(product_id)).first())
        if product is None:
            raise HTTPException(404, "That product is not in the catalogue.")
    elif not (payload.get("description") or "").strip():
        raise HTTPException(
            400, "A line needs either a product or something written in it.")

    item = quotes.add_line(
        db, row,
        product_id=int(product_id) if product_id else None,
        description=(payload.get("description") or ""),
        pack=(payload.get("pack") or ""),
        quantity=float(payload.get("quantity") or 1),
        unit_price=(float(payload["unit_price"])
                    if payload.get("unit_price") not in (None, "") else None),
        is_heading=bool(payload.get("is_heading")))
    db.commit()
    return {"line_id": item.id,
            "quotation": quotes.facts(db, _get(db, quotation_id))}


@router.patch("/{quotation_id}/lines/{line_id}")
def edit_line(quotation_id: int, line_id: int, payload: dict = Body(...),
              db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    """Change a quantity, a price or the wording. "Overrides the prices."""
    _may_price(db, user)
    row = _get(db, quotation_id)
    item = (db.query(QuotationItem)
            .filter(QuotationItem.id == line_id,
                    QuotationItem.quotation_id == row.id).first())
    if item is None:
        raise HTTPException(404, "That line is not on this quotation.")

    for field in ("description", "pack"):
        if field in payload:
            setattr(item, field, (payload[field] or ""))
    quotes.reprice(
        item,
        quantity=(float(payload["quantity"])
                  if payload.get("quantity") not in (None, "") else None),
        unit_price=(float(payload["unit_price"])
                    if payload.get("unit_price") not in (None, "") else None))
    if "sort_order" in payload:
        item.sort_order = int(payload["sort_order"])
    db.commit()
    return quotes.facts(db, _get(db, quotation_id))


@router.delete("/{quotation_id}/lines/{line_id}")
def drop_line(quotation_id: int, line_id: int, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    _may_price(db, user)
    row = _get(db, quotation_id)
    item = (db.query(QuotationItem)
            .filter(QuotationItem.id == line_id,
                    QuotationItem.quotation_id == row.id).first())
    if item is None:
        raise HTTPException(404, "That line is not on this quotation.")
    db.delete(item)
    db.commit()
    return quotes.facts(db, _get(db, quotation_id))


@router.post("/{quotation_id}/lines/order")
def reorder(quotation_id: int, payload: dict = Body(...),
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """The order the lines print in, as a list of line ids.

    Headings are what make a long quotation readable and they are only useful
    where they can be moved to sit above the right group.
    """
    _may_price(db, user)
    row = _get(db, quotation_id)
    wanted = [int(n) for n in (payload.get("line_ids") or [])]
    by_id = {i.id: i for i in row.items}
    if set(wanted) != set(by_id):
        raise HTTPException(
            400, "That ordering does not list the same lines as the "
                 "quotation has.")
    for at, line_id in enumerate(wanted):
        by_id[line_id].sort_order = at
    db.commit()
    return quotes.facts(db, _get(db, quotation_id))


# --------------------------------------------------------------- the paper
def _filename(row: Quotation, extension: str) -> str:
    """Quotation QT-00014 Parirenyatwa.pdf — a name somebody can find again.

    The customer's name is in it because this lands in a Downloads folder
    beside thirty other quotations, and `quotation.pdf` is indistinguishable
    from all of them.
    """
    who = "".join(c for c in (row.customer_name or "")
                  if c.isalnum() or c in " -")[:40].strip()
    stem = f"Quotation {row.number}" + (f" {who}" if who else "")
    return f"{stem}.{extension}"


@router.get("/{quotation_id}/pdf")
def quotation_pdf(quotation_id: int, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    row = _get(db, quotation_id)
    data = quotation_doc.as_pdf(quotes.facts(db, row))
    return StreamingResponse(
        io.BytesIO(data), media_type="application/pdf",
        headers={"Content-Disposition":
                 f'inline; filename="{_filename(row, "pdf")}"'})


@router.get("/{quotation_id}/docx")
def quotation_docx(quotation_id: int, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """The Word file. See `quotation_doc`: a missing python-docx is a sentence
    about Word, never a 500 on a download link."""
    row = _get(db, quotation_id)
    try:
        data = quotation_doc.as_docx(quotes.facts(db, row))
    except quotation_doc.WordUnavailable as why:
        raise HTTPException(503, str(why)) from why
    return StreamingResponse(
        io.BytesIO(data),
        media_type=("application/vnd.openxmlformats-officedocument"
                    ".wordprocessingml.document"),
        headers={"Content-Disposition":
                 f'attachment; filename="{_filename(row, "docx")}"'})


@router.post("/{quotation_id}/sent")
def mark_sent(quotation_id: int, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    _may_price(db, user)
    row = _get(db, quotation_id)
    quotes.mark_sent(db, row)
    db.commit()
    return quotes.facts(db, _get(db, quotation_id))


# -------------------------------------------------------------- the wording
@router.get("/settings/wording")
def read_wording(db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """What a new quotation starts with. Edited once, used from then on."""
    return {"banking": quotes.setting(db, "quotation.banking"),
            "terms": quotes.setting(db, "quotation.terms"),
            "holds_for_days": quotes.HOLDS_FOR_DAYS}


@router.put("/settings/wording")
def save_wording(payload: dict = Body(...), db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    _may_price(db, user)
    from ..models import Setting

    for field in ("banking", "terms"):
        if field not in payload:
            continue
        key = f"quotation.{field}"
        row = db.query(Setting).filter(Setting.key == key).first()
        if row is None:
            row = Setting(key=key)
            db.add(row)
        row.value = payload[field] or ""
    db.commit()
    return read_wording(db=db, user=user)
