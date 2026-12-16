"""Credit accounts: the people and institutions a pharmacy bills rather than
charges at the counter.

An account is a PAYER. A sale already records who received the goods, and the
product assumed until now that this was also who owed for them. A hospital
that sends patients is the case where it is not, and the separation is the
whole idea: `Sale.patient_id` is who took it, `Sale.account_id` is who owes.

Two capabilities, deliberately split. `account.open` commits the pharmacy to
credit it may never get back and is done once, at a desk. `account.charge`
happens at a counter many times a day. One question would mean a cashier who
can bill a hospital can also invent one.

The limit WARNS and does not refuse - a refusal at the counter with the
medicine already in a bag gets worked around, and the pharmacy's judgement
about a hospital is better than a number typed in once. `active` and
`closed_at` are the only hard stops.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..helpers import next_number
from ..models import (AccountOpeningBalance, AccountPayment, CreditAccount,
                      Patient, Sale, User)
from . import shifts_router
from ..services import account_collect, permissions, till
from ..services import pharmacy_identity

router = APIRouter(prefix="/api/accounts", tags=["accounts"],
                   dependencies=[Depends(get_current_user)])


def _guard(db: Session, user: User, capability: str) -> None:
    """Refuse in the server's own words, so the screen can relay them."""
    decision = permissions.check(db, user, capability)
    if not decision["allowed"]:
        raise HTTPException(403, decision["why"])


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    holder_patient_id: int | None = None
    credit_limit: float | None = None
    terms_days: int = 30
    contact_name: str = ""
    contact_phone: str = ""
    contact_email: str = ""
    address: str = ""
    notes: str = ""


def _balance_of(db: Session, account_ids: list[int]) -> dict[int, float]:
    """What each account owes right now.

    The same subtraction the till and Money owed make, through `till.owed_on`,
    because a balance computed a second way is a balance that disagrees with
    the screen somebody is standing at.
    """
    if not account_ids:
        return {}
    owed: dict[int, float] = {}
    # WHAT THEY ALREADY OWED WHEN THEY ARRIVED. Added here, in the one place
    # every screen asks, rather than at each of them - a balance worked out a
    # second way is a balance that disagrees with the screen somebody is
    # standing at. It is deliberately NOT a sale: see `AccountOpeningBalance`.
    for brought in (db.query(AccountOpeningBalance)
                      .filter(AccountOpeningBalance.account_id.in_(account_ids))
                      .all()):
        if abs(brought.total) > 0.005:
            owed[brought.account_id] = round(
                owed.get(brought.account_id, 0.0) + brought.total, 2)
    sales = (db.query(Sale)
               .filter(Sale.account_id.in_(account_ids),
                       Sale.status.in_(("pending", "part_paid")))
               .all())
    if not sales:
        return owed
    collected = till.collected_on(db, [s.id for s in sales])
    for sale in sales:
        balance = till.owed_on(sale, collected.get(sale.id, 0.0))
        if balance > 0.005:
            owed[sale.account_id] = round(
                owed.get(sale.account_id, 0.0) + balance, 2)
    return owed


def _oldest_of(db: Session, account_ids: list[int]) -> dict[int, int]:
    """How many days old the oldest money on each account is.

    TWO SOURCES, AND LEAVING EITHER OUT GETS IT WRONG.

    An ordinary account's age is the oldest unpaid bill. But CareXpress came
    across with 91,531.59 on 99 accounts and NO invoice in this system behind
    any of it: 70 of those accounts show a balance and 0 of them have a sale.
    Age taken from sales alone would call every one of them brand new, and
    the colour on the screen - the whole point of which is "this one has been
    outstanding too long" - would be green on the oldest debt in the
    pharmacy.

    So a carried balance is aged by the bucket it was carried in. The old
    system aged those months; the bucket is the age it gave them, and the
    bottom of each bucket is used rather than the middle, because claiming a
    debt is older than it can be shown to be is the one error worth avoiding
    when the figure is used to chase somebody.
    """
    if not account_ids:
        return {}
    oldest: dict[int, int] = {}
    today = datetime.utcnow()
    for account_id, raised in (
            db.query(Sale.account_id, func.min(Sale.created_at))
              .filter(Sale.account_id.in_(account_ids),
                      Sale.status.in_(("pending", "part_paid")))
              .group_by(Sale.account_id).all()):
        if account_id and raised:
            oldest[account_id] = max(0, (today - raised).days)
    for brought in (db.query(AccountOpeningBalance)
                      .filter(AccountOpeningBalance.account_id
                              .in_(account_ids)).all()):
        for days, amount in ((120, brought.days_older), (90, brought.days_90),
                             (60, brought.days_60), (30, brought.days_30),
                             (0, brought.current)):
            if (amount or 0.0) > 0.005:
                oldest[brought.account_id] = max(
                    oldest.get(brought.account_id, 0), days)
                break
    return oldest


def _as_row(account: CreditAccount, owed: float,
            oldest_days: int | None = None) -> dict:
    limit = account.credit_limit
    return {
        "id": account.id,
        "name": account.name,
        "account_number": account.account_number,
        "holder_patient_id": account.holder_patient_id,
        "holder": (f"{account.holder.first_name} {account.holder.last_name}".strip()
                   if account.holder else ""),
        "credit_limit": limit,
        "terms_days": account.terms_days,
        "contact_name": account.contact_name or "",
        "contact_phone": account.contact_phone or "",
        "contact_email": account.contact_email or "",
        "address": account.address or "",
        "notes": account.notes or "",
        "active": bool(account.active),
        "closed_at": account.closed_at,
        "usable": account.usable,
        "balance": round(owed, 2),
        # WHETHER THE LIMIT IS PASSED, as a fact and not as a refusal. The
        # screen says so; nothing is stopped. A pharmacy wanting a hard stop
        # closes the account.
        "over_limit": bool(limit is not None and owed > limit + 0.005),
        "headroom": (None if limit is None else round(limit - owed, 2)),
        # HOW OLD THE OLDEST MONEY ON IT IS, so a screen can colour the row.
        # Null means nothing is owed, which is a different answer from nought
        # days and must not be shown as "brand new".
        "oldest_days": oldest_days,
        "past_terms": bool(oldest_days is not None
                           and oldest_days > (account.terms_days or 0)),
    }


@router.get("")
def list_accounts(q: str = "", include_closed: bool = False,
                  patient_id: int = 0, limit: int = 2000,
                  db: Session = Depends(get_db),
                  _: User = Depends(get_current_user)):
    """Every account, with what it owes.

    Readable by anyone signed in: a cashier has to find the account to charge
    it, and the balance is the thing they most need to see before they do.

    `patient_id` answers the dispensary's question - "does the person in front
    of me have an account" - which is asked of every patient chosen and must
    therefore be one request and not a list to search through.
    """
    query = db.query(CreditAccount)
    if not include_closed:
        query = query.filter(CreditAccount.closed_at.is_(None))
    if patient_id:
        query = query.filter(CreditAccount.holder_patient_id == patient_id)
    term = (q or "").strip().lower()
    if term:
        like = f"%{term}%"
        query = query.filter(or_(func.lower(CreditAccount.name).like(like),
                                 func.lower(CreditAccount.account_number).like(like),
                                 func.lower(CreditAccount.contact_name).like(like)))
    # A CAP THAT BIT, SILENTLY, ON AN ALPHABETICAL LIST.
    #
    # This was `.limit(300)`. The pharmacy has 416 open accounts, and the
    # screen takes the whole list and does its own searching and paging over
    # it - so the 116 accounts from roughly "S" onward were not merely off
    # the first page, they were not in the browser at all. Searching for them
    # found nothing either, because the search is client side over this same
    # list. Reported as an account that could not be seen at one branch; the
    # branch had nothing to do with it, and neither did the account.
    #
    # A cap is still wanted - an unbounded list is how a screen dies - but a
    # cap that is reached has to SAY so rather than quietly shorten the
    # world. `total` is the real number and `showing_all` is the honest
    # answer to "is this everything".
    total = query.count()
    accounts = query.order_by(CreditAccount.name).limit(limit).all()
    owed = _balance_of(db, [a.id for a in accounts])
    oldest = _oldest_of(db, [a.id for a in accounts])
    rows = [_as_row(a, owed.get(a.id, 0.0),
                    oldest.get(a.id) if owed.get(a.id, 0.0) > 0.005 else None)
            for a in accounts]
    return {
        "items": rows,
        "total": total,
        "showing_all": len(rows) >= total,
        "total_owed": round(sum(r["balance"] for r in rows), 2),
        "over_limit": sum(1 for r in rows if r["over_limit"]),
        "past_terms": sum(1 for r in rows if r["past_terms"]),
    }


@router.get("/{account_id}")
def read_account(account_id: int, db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)):
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    owed = _balance_of(db, [account.id])
    oldest = _oldest_of(db, [account.id])
    return _as_row(account, owed.get(account.id, 0.0),
                   oldest.get(account.id)
                   if owed.get(account.id, 0.0) > 0.005 else None)


@router.post("")
def open_account(body: AccountIn, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Open an account, which is a decision to carry somebody's credit."""
    _guard(db, user, "account.open")
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "An account needs a name to be found by.")
    if body.holder_patient_id:
        holder = db.get(Patient, body.holder_patient_id)
        if not holder:
            raise HTTPException(
                400, "That patient is not on file, so the account has nobody "
                     "to hold it. Leave the holder empty for an institution.")
    if body.credit_limit is not None and body.credit_limit < 0:
        raise HTTPException(400, "A limit cannot be less than nothing. Leave "
                                 "it empty for an account with no limit.")
    account = CreditAccount(
        name=name,
        account_number=next_number(db, CreditAccount, "ACC", "account_number"),
        holder_patient_id=body.holder_patient_id,
        credit_limit=body.credit_limit,
        terms_days=max(0, int(body.terms_days or 0)),
        contact_name=body.contact_name.strip(),
        contact_phone=body.contact_phone.strip(),
        contact_email=body.contact_email.strip(),
        address=body.address.strip(),
        notes=body.notes.strip(),
        active=True,
        opened_by_id=user.id,
        opened_at=datetime.utcnow(),
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return _as_row(account, 0.0)


@router.put("/{account_id}")
def edit_account(account_id: int, body: AccountIn,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    _guard(db, user, "account.open")
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    # THE SAME CHECK OPENING ONE MAKES. Opening validated the holder and
    # editing did not, so an id that matched nobody reached the column and
    # came back as a foreign-key error with a database's words on it. It
    # matters more now than it did: until this release nothing on the accounts
    # screen could set a holder at all, and 0 of 99 accounts on production
    # carried one - which is why the dispensary's "On account" button had
    # never once appeared.
    if body.holder_patient_id:
        holder = db.get(Patient, body.holder_patient_id)
        if not holder:
            raise HTTPException(
                400, "That patient is not on file, so the account has nobody "
                     "to hold it. Leave the holder empty for an institution.")
    if body.credit_limit is not None and body.credit_limit < 0:
        raise HTTPException(400, "A limit cannot be less than nothing. Leave "
                                 "it empty for an account with no limit.")
    account.name = body.name.strip() or account.name
    account.holder_patient_id = body.holder_patient_id
    account.credit_limit = body.credit_limit
    account.terms_days = max(0, int(body.terms_days or 0))
    account.contact_name = body.contact_name.strip()
    account.contact_phone = body.contact_phone.strip()
    account.contact_email = body.contact_email.strip()
    account.address = body.address.strip()
    account.notes = body.notes.strip()
    db.commit()
    owed = _balance_of(db, [account.id])
    return _as_row(account, owed.get(account.id, 0.0))


@router.post("/{account_id}/close")
def close_account(account_id: int, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Stop anything further being charged. NOT a delete.

    An account with history cannot be removed without taking the history with
    it, and what is already owed on it is usually the reason it is being
    closed. It stays readable and stays collectable.
    """
    _guard(db, user, "account.open")
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    owed = _balance_of(db, [account.id]).get(account.id, 0.0)
    if account.closed_at:
        return {"ok": True, "already": True,
                "message": f"{account.name} is already closed.",
                "balance": round(owed, 2)}
    account.closed_at = datetime.utcnow()
    account.active = False
    db.commit()
    said = f"{account.name} is closed. Nothing further can be charged to it"
    said += (f", and {owed:,.2f} is still owed on it and can still be "
             f"collected." if owed > 0.005 else ", and it owes nothing.")
    return {"ok": True, "message": said, "balance": round(owed, 2)}


@router.post("/{account_id}/reopen")
def reopen_account(account_id: int, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    _guard(db, user, "account.open")
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    account.closed_at = None
    account.active = True
    db.commit()
    return {"ok": True, "message": f"{account.name} is open again."}


@router.get("/{account_id}/sales")
def account_sales(account_id: int, outstanding: bool = True,
                  db: Session = Depends(get_db),
                  _: User = Depends(get_current_user)):
    """What has been charged to this account.

    The beginnings of the statement. Full aged buckets and the payments
    against them belong with collection, which is a later phase; this answers
    the question a counter asks - "what is on this account" - and nothing
    more, rather than pretending to be the statement it is not yet.
    """
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    query = db.query(Sale).filter(Sale.account_id == account_id)
    if outstanding:
        query = query.filter(Sale.status.in_(("pending", "part_paid")))
    sales = query.order_by(Sale.created_at.desc()).limit(500).all()
    collected = till.collected_on(db, [s.id for s in sales])
    rows = []
    for sale in sales:
        paid = collected.get(sale.id, 0.0)
        rows.append({
            "sale_id": sale.id,
            "sale_number": sale.sale_number,
            "created_at": sale.created_at,
            "status": sale.status,
            "total": round(sale.total or 0.0, 2),
            "paid": round(paid, 2),
            "balance": round(till.owed_on(sale, paid), 2),
            "on_account_since": sale.transferred_at,
            "patient_id": sale.patient_id,
            "patient": (f"{sale.patient.first_name} {sale.patient.last_name}".strip()
                        if sale.patient else "Walk-in"),
        })
    return {
        "account": _as_row(account, sum(r["balance"] for r in rows)),
        "items": rows,
    }


class AllocationIn(BaseModel):
    sale_id: int
    amount: float


class PaymentIn(BaseModel):
    amount: float
    currency_code: str = ""
    instrument: str = ""
    method: str = ""
    reference: str = ""
    notes: str = ""
    #: Which bills this clears. Omitted means oldest first, which is what a
    #: pharmacy means by paying off an account - but a payer who says "this is
    #: for September" must be able to say so, so it can be given.
    allocations: list[AllocationIn] | None = None


@router.get("/{account_id}/owing")
def what_is_owing(account_id: int, amount: float = 0.0,
                  db: Session = Depends(get_db),
                  _: User = Depends(get_current_user)):
    """The open bills, and how a payment of `amount` would be split.

    Shown BEFORE the money is taken. A split nobody saw is a split nobody can
    dispute, and the first time a payer disagrees about which month was
    settled the pharmacy has no way to answer them.
    """
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    bills = [{
        "sale_id": sale.id,
        "sale_number": sale.sale_number,
        "created_at": sale.created_at,
        "total": round(sale.total or 0.0, 2),
        "owed": owed,
        "days": (datetime.utcnow() - sale.created_at).days if sale.created_at else 0,
        "patient": (f"{sale.patient.first_name} {sale.patient.last_name}".strip()
                    if sale.patient else "Walk-in"),
    } for sale, owed in account_collect.open_bills(db, account_id)]
    proposed, left_over = (account_collect.propose(db, account_id, amount)
                           if amount > 0 else ([], 0.0))
    return {
        "account": _as_row(account, sum(b["owed"] for b in bills)),
        "items": bills,
        "owed": round(sum(b["owed"] for b in bills), 2),
        "proposed": proposed,
        "unallocated": left_over,
    }


@router.post("/{account_id}/payments")
def take_payment(account_id: int, body: PaymentIn,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Take one payment against the account and clear what it clears.

    MONEY ARRIVING AT A TILL BELONGS TO A DRAWER SOMEBODY OPENED. This is the
    same money as a payment against a sale - counted in the same cash-up, in
    the same currency column - so it is held to the same rule, and for the
    same reason: otherwise it lands on the count of whoever happened to be
    trading at the time.

    A CLOSED ACCOUNT IS STILL COLLECTABLE, deliberately. Nothing further may
    be charged to it; what is already owed is usually why it was closed.
    """
    _guard(db, user, "account.collect")
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    drawer = shifts_router.require_drawer(db, user)
    try:
        payment = account_collect.take(
            db, account=account, amount=body.amount,
            currency_code=body.currency_code, instrument=body.instrument,
            method=body.method, reference=body.reference, notes=body.notes,
            allocations=([a.model_dump() for a in body.allocations]
                         if body.allocations is not None else None),
            shift_id=drawer.id if drawer else None,
            taken_by_id=user.id,
            reference_no=next_number(db, AccountPayment, "RCT", "reference_no"),
        )
    except account_collect.CollectError as refused:
        raise HTTPException(400, str(refused))
    db.commit()
    db.refresh(payment)
    cleared = len(payment.allocations)
    said = (f"{payment.reference_no}: {payment.amount:,.2f} "
            f"{payment.currency_code} taken against {account.name}, clearing "
            f"{cleared} bill{'' if cleared == 1 else 's'}.")
    if payment.unallocated > 0.005:
        said += (f" {payment.unallocated:,.2f} is more than was owed and "
                 f"stays on the account as credit.")
    return {
        "ok": True,
        "message": said,
        "reference_no": payment.reference_no,
        "amount": payment.amount,
        "currency_code": payment.currency_code,
        "amount_in_base": payment.amount_in_base,
        "unallocated": payment.unallocated,
        "cleared": cleared,
    }


@router.get("/{account_id}/statement.pdf")
def statement_pdf(account_id: int, db: Session = Depends(get_db),
                  me: User = Depends(get_current_user)):
    """The same statement, as a file to attach to an email.

    WHY THIS EXISTS BESIDE THE PRINT BUTTON

    Printing is the right answer when somebody is at the counter. It is the
    wrong answer for what a statement is actually for: a hospital's accounts
    office reads it three weeks later in another building, and what the
    pharmacy needs is a file to attach. "Print it and scan it back in" is not
    a workflow, it is what people do when the software has not given them the
    file.

    Built from `statement()` itself rather than from a second query, so the
    document and the screen cannot disagree about what is owed.
    """
    from ..services import account_statement_pdf

    said = statement(account_id, db=db, _=me)
    account = db.get(CreditAccount, account_id)
    pdf = account_statement_pdf.build(
        said,
        # The registered name on the user's row is not the name over the
        # door, and the environment is not this tenant at all.
        pharmacy=pharmacy_identity.name_of(db),
        printed_by=(me.full_name or me.username or ""))
    # A FILENAME SOMEBODY CAN FIND AGAIN. It lands in a downloads folder
    # beside forty other things and is attached to an email an hour later,
    # so it carries the account and the day rather than "statement.pdf".
    safe = "".join(c for c in (account.name if account else "account")
                   if c.isalnum() or c in " -_").strip().replace(" ", "-")
    stamp = datetime.utcnow().strftime("%Y-%m-%d")
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition":
            f'attachment; filename="statement-{safe or "account"}-{stamp}.pdf"',
    })


@router.get("/{account_id}/statement.xlsx")
def statement_xlsx(account_id: int, db: Session = Depends(get_db),
                   me: User = Depends(get_current_user)):
    """The same statement as a spreadsheet, with EVERY row on it.

    WHY THIS EXISTS BESIDE THE PDF

    The PDF is a document: somebody reads it, signs it, files it. It caps
    the carried-over ledger at forty transactions because one of these
    accounts holds 1,850 and nobody is reading 1,850 rows on paper.

    An accounts office settling the account wants exactly those 1,850 rows,
    in a thing they can sort, filter and reconcile against their own
    ledger. That is a spreadsheet, and it is capped at nothing.

    One row per line, with its transaction repeated beside it, because a
    sheet with merged parent rows cannot be filtered - and filtering is the
    entire reason somebody asked for a spreadsheet rather than the PDF.
    """
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    said = statement(account_id, db=db, _=me)
    account = db.get(CreditAccount, account_id)

    book = Workbook()
    sheet = book.active
    sheet.title = "Statement"
    head = ["Date", "Source", "Type", "Reference", "For", "Item code",
            "Item", "Qty", "Unit", "Line total", "Transaction total",
            "Still owed", "Age (days)"]
    sheet.append(head)
    for i in range(1, len(head) + 1):
        cell = sheet.cell(row=1, column=i)
        cell.font = Font(bold=True)
        cell.alignment = Alignment(vertical="center")

    def spill(when, source, kind, ref, who, items, total, owed, age):
        # A TRANSACTION WITH NO ITEMS STILL GETS A ROW. A payment has
        # nothing on it and leaving it out would make the column of amounts
        # stop adding up, which is the one thing a reconciliation sheet
        # must not do.
        if not items:
            sheet.append([when, source, kind, ref, who, "", "", "", "",
                          "", total, owed, age])
            return
        for line in items:
            sheet.append([when, source, kind, ref, who,
                          line.get("code", ""), line.get("what", ""),
                          line.get("quantity", ""),
                          line.get("unit_price", ""),
                          line.get("line_total", ""),
                          total, owed, age])

    for one in (said.get("before") or []):
        spill(one.get("happened_at"), "Previous system",
              {"PMT": "Payment", "CRN": "Credit note"}.get(
                  str(one.get("kind")), "Invoice"),
              one.get("reference", ""), "", one.get("items") or [],
              one.get("amount"), "", "")
    for bill in (said.get("items") or []):
        spill(bill.get("created_at"), "This system", "Invoice",
              bill.get("sale_number", ""), bill.get("patient", ""),
              bill.get("items") or [], bill.get("total"),
              bill.get("owed"), bill.get("days"))

    sheet.freeze_panes = "A2"
    for i, name in enumerate(head, start=1):
        sheet.column_dimensions[get_column_letter(i)].width = min(
            44, max(11, len(name) + 3))
    sheet.column_dimensions["G"].width = 44

    # WHAT IT ADDS UP TO, ON ITS OWN SHEET. A total typed into a corner of
    # the grid is a cell somebody's filter hides and then a figure nobody
    # can find; on its own sheet it is still there after any sort.
    summary = book.create_sheet("What is owed")
    for label, value in [
            ("Account", account.name if account else ""),
            ("Account number", (account.account_number if account else "")),
            ("As at", datetime.utcnow().strftime("%d %b %Y")),
            ("", ""),
            ("Owed now", said.get("owed")),
            # `brought_forward` is what the debt actually is; `before_total`
            # is what the imported ledger adds up to. Both, because they can
            # differ - the old system is still raising invoices against this
            # account - and one figure would hide that.
            # `brought_forward` is the whole imported record - the day it
            # came across, its own ageing and a note - not a figure. Taking
            # it as one put a dict in a cell.
            ("Carried over (the balance)",
             (said.get("brought_forward") or {}).get("total")),
            ("Carried over (the ledger adds up to)",
             said.get("before_total")),
            ("Transactions carried over", len(said.get("before") or [])),
            ("Bills raised in this system", len(said.get("items") or [])),
            ("", ""),
            ("Under 30 days", (said.get("buckets") or {}).get("current")),
            ("30 to 59", (said.get("buckets") or {}).get("30")),
            ("60 to 89", (said.get("buckets") or {}).get("60")),
            ("90 to 119", (said.get("buckets") or {}).get("90")),
            ("120 and over", (said.get("buckets") or {}).get("older"))]:
        summary.append([label, value])
    summary.column_dimensions["A"].width = 40
    summary.column_dimensions["B"].width = 22

    out = BytesIO()
    book.save(out)
    safe = "".join(c for c in (account.name if account else "account")
                   if c.isalnum() or c in " -_").strip().replace(" ", "-")
    stamp = datetime.utcnow().strftime("%Y-%m-%d")
    return Response(
        content=out.getvalue(),
        media_type=("application/vnd.openxmlformats-officedocument"
                    ".spreadsheetml.sheet"),
        headers={"Content-Disposition":
                 f'attachment; filename="statement-{safe or "account"}'
                 f'-{stamp}.xlsx"'})


@router.get("/{account_id}/statement")
def statement(account_id: int, db: Session = Depends(get_db),
              _: User = Depends(get_current_user)):
    """What this account owes, how old it is, and what has been paid.

    The aged buckets are measured from the day the bill was raised, against
    the account's own terms. A pharmacy chasing a hospital has to be able to
    say "this is ninety days old" and be right about it.
    """
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    now = datetime.utcnow()
    buckets = {"current": 0.0, "30": 0.0, "60": 0.0, "90": 0.0, "older": 0.0}
    # WHAT CAME ACROSS, IN THE AGE THE OLD SYSTEM GAVE IT. Its ageing is not
    # recomputed from a date here: those months were aged by the software
    # that raised the bills, and re-ageing them from the day of the import
    # would call a two-year-old debt current.
    brought = (db.query(AccountOpeningBalance)
                 .filter(AccountOpeningBalance.account_id == account_id)
                 .one_or_none())
    if brought is not None:
        for key, amount in (("current", brought.current),
                            ("30", brought.days_30), ("60", brought.days_60),
                            ("90", brought.days_90),
                            ("older", brought.days_older)):
            buckets[key] = round(buckets[key] + (amount or 0.0), 2)
    bills = list(account_collect.open_bills(db, account_id))

    # WHAT WAS ACTUALLY TAKEN, LINE BY LINE.
    #
    # A statement of invoice totals answers "how much" and not "for what",
    # and the person it is handed to is an accounts office that has to agree
    # it before paying. "RX-1183, 412.50" is not something anybody can check
    # against their own records; three named medicines with quantities is.
    #
    # ONE QUERY FOR EVERY BILL ON THE STATEMENT, not one per invoice: this
    # is forty invoices on a hospital account and forty round trips is the
    # difference between a document and a wait.
    from ..models import SaleItem
    by_sale: dict[int, list[dict]] = {}
    sale_ids = [sale.id for sale, _ in bills]
    if sale_ids:
        for item in (db.query(SaleItem)
                     .filter(SaleItem.sale_id.in_(sale_ids))
                     .order_by(SaleItem.id)):
            took = float(item.quantity or 0) - float(item.quantity_returned or 0)
            # A LINE RETURNED IN FULL IS NOT ON THE BILL. Showing it with a
            # nought beside it invites the question the statement exists to
            # avoid.
            if took <= 0:
                continue
            by_sale.setdefault(item.sale_id, []).append({
                "what": (item.description or "").strip() or "Item",
                "quantity": int(took) if float(took).is_integer() else took,
                "unit_price": round(float(item.unit_price or 0), 2),
                "line_total": round(float(item.line_total or 0), 2),
                # Said only where it happened, because "0 returned" on every
                # line is noise on a document somebody has to read.
                "returned": (int(item.quantity_returned or 0)
                             if (item.quantity_returned or 0) else 0),
            })

    rows = []
    for sale, owed in bills:
        days = (now - sale.created_at).days if sale.created_at else 0
        key = ("current" if days < 30 else "30" if days < 60
               else "60" if days < 90 else "90" if days < 120 else "older")
        buckets[key] = round(buckets[key] + owed, 2)
        rows.append({
            "sale_id": sale.id,
            "sale_number": sale.sale_number,
            "created_at": sale.created_at,
            "total": round(sale.total or 0.0, 2),
            "owed": owed,
            "days": days,
            "overdue": days > (account.terms_days or 0),
            "patient": (f"{sale.patient.first_name} {sale.patient.last_name}".strip()
                        if sale.patient else "Walk-in"),
            #: WHAT WAS TAKEN, so the office receiving this can agree
            #: it against their own records rather than take a total
            #: on trust.
            "items": by_sale.get(sale.id, []),
        })
    # THE PREVIOUS SYSTEM'S OWN LEDGER, where it has been imported.
    #
    # Until this existed a statement could account for the part this system
    # had billed and nothing else: the rest sat in a paragraph saying it had
    # been carried over, which is asking an accounts office to pay a number
    # on trust. These are that system's transactions as it wrote them -
    # invoices, payments and credit notes, each with the items on it.
    #
    # THEY DO NOT CHANGE WHAT IS OWED. `AccountOpeningBalance` stays the
    # authority for the figure and its ageing; these explain it. Adding them
    # to it would count the same debt twice.
    from ..models import LegacyTransaction, LegacyTransactionLine
    old_rows = (db.query(LegacyTransaction)
                .filter(LegacyTransaction.account_id == account_id)
                .order_by(LegacyTransaction.happened_at.asc(),
                          LegacyTransaction.id.asc())
                .all())
    old_lines: dict[int, list[dict]] = {}
    if old_rows:
        for line in (db.query(LegacyTransactionLine)
                     .filter(LegacyTransactionLine.transaction_id.in_(
                         [t.id for t in old_rows]))
                     .order_by(LegacyTransactionLine.id)):
            old_lines.setdefault(line.transaction_id, []).append({
                "what": line.description or line.item_code or "Item",
                "code": line.item_code or "",
                "quantity": (int(line.quantity)
                             if float(line.quantity or 0).is_integer()
                             else line.quantity),
                "unit_price": round(float(line.gross or 0), 2),
                "line_total": round(float(line.net or 0), 2),
                "returned": 0,
            })
    before = [{
        "kind": t.kind or "INV",
        "reference": t.reference or "",
        "happened_at": t.happened_at,
        "amount": round(float(t.net or 0), 2),
        "running": (round(float(t.running), 2)
                    if t.running is not None else None),
        "items": old_lines.get(t.id, []),
    } for t in old_rows]

    payments = (db.query(AccountPayment)
                  .filter(AccountPayment.account_id == account_id)
                  .order_by(AccountPayment.taken_at.desc())
                  .limit(100).all())
    # ASKED OF EVERY PAYMENT, NOT THE HUNDRED SHOWN. The list below is
    # capped so the statement stays readable; a balance computed from a
    # capped list is simply wrong, and wrong in the direction that tells an
    # account it has no money on it when it has.
    credit = round(float(db.query(func.coalesce(
        func.sum(AccountPayment.unallocated), 0.0))
        .filter(AccountPayment.account_id == account_id).scalar() or 0.0), 2)
    carried = brought.total if brought is not None else 0.0
    owed_total = round(sum(r["owed"] for r in rows) + carried, 2)
    return {
        "account": _as_row(account, owed_total),
        "items": rows,
        #: Oldest first, which is the order a ledger is read in and the
        #: order the bills below are already in, so the two read as one
        #: history rather than two documents stapled together.
        "before": before,
        "before_total": round(sum(t["amount"] for t in before), 2),
        "owed": owed_total,
        # SAID OUT LOUD, not folded into the bills above. Somebody reading
        # this statement has to be able to see which part of what they owe
        # was carried in from the old system and never had an invoice here.
        "brought_forward": (None if brought is None else {
            "as_at": brought.as_at,
            "total": carried,
            "current": round(brought.current or 0.0, 2),
            "30": round(brought.days_30 or 0.0, 2),
            "60": round(brought.days_60 or 0.0, 2),
            "90": round(brought.days_90 or 0.0, 2),
            "older": round(brought.days_older or 0.0, 2),
            "source": brought.source or "",
            "note": brought.note or "",
        }),
        # Money paid that no bill needed. Stated rather than quietly netted:
        # a payer is entitled to see that the pharmacy is holding it.
        "credit": credit,
        "net": round(owed_total - credit, 2),
        "buckets": buckets,
        "overdue": round(sum(r["owed"] for r in rows if r["overdue"]), 2),
        "payments": [{
            "reference_no": p.reference_no,
            "taken_at": p.taken_at,
            "amount": p.amount,
            "currency_code": p.currency_code,
            "amount_in_base": p.amount_in_base,
            "instrument": p.instrument,
            "reference": p.reference,
            "unallocated": p.unallocated,
            "cleared": len(p.allocations),
        } for p in payments],
    }


@router.get("/{account_id}/history")
def account_history(account_id: int, limit: int = 300,
                    db: Session = Depends(get_db),
                    _: User = Depends(get_current_user)):
    """Everything that has ever happened on this account, newest first.

    ASKED FOR AS "credit history". The statement answers what is owed right
    now; it says nothing about the bills that were paid, which is most of a
    relationship with a hospital and the only thing that tells somebody
    whether this payer is reliable or merely currently quiet.

    NO RUNNING BALANCE, DELIBERATELY. A balance carried down a column here
    would be a second arithmetic for the same money, and it would disagree
    with the figure at the top of the screen the first time a bill was
    settled at the till rather than against the account - the till's
    collections are not all `AccountPayment` rows. So each event states only
    what can be stated about it on its own: a charge says what it was and how
    much of it is still owed, a payment says what it cleared. The balance is
    asked of `_balance_of`, in one place, as everywhere else.
    """
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")

    sales = (db.query(Sale)
             .filter(Sale.account_id == account_id, Sale.status != "void")
             .order_by(Sale.created_at.desc())
             .limit(max(1, min(limit, 1000))).all())
    collected = till.collected_on(db, [s.id for s in sales])
    events: list[dict] = []
    for sale in sales:
        paid = collected.get(sale.id, 0.0)
        owed = round(till.owed_on(sale, paid), 2)
        events.append({
            "kind": "charged",
            "at": sale.created_at,
            "ref": sale.sale_number,
            "sale_id": sale.id,
            "amount": round(sale.total or 0.0, 2),
            "paid": round(paid, 2),
            "owed": owed,
            "settled": owed <= 0.005,
            "status": sale.status,
            "who": (f"{sale.patient.first_name} {sale.patient.last_name}".strip()
                    if sale.patient else "Walk-in"),
        })

    paid_rows = (db.query(AccountPayment)
                 .filter(AccountPayment.account_id == account_id)
                 .order_by(AccountPayment.taken_at.desc())
                 .limit(max(1, min(limit, 1000))).all())
    for pay in paid_rows:
        events.append({
            "kind": "paid",
            "at": pay.taken_at,
            "ref": pay.reference_no,
            "sale_id": None,
            "amount": round(pay.amount_in_base or pay.amount or 0.0, 2),
            "given": round(pay.amount or 0.0, 2),
            "currency_code": pay.currency_code or "",
            "instrument": pay.instrument or "",
            "reference": pay.reference or "",
            "held": round(pay.unallocated or 0.0, 2),
            "cleared": len(pay.allocations),
            "who": "",
        })

    # WHAT CAME ACROSS FROM THE OLD SYSTEM IS THE FIRST THING THAT HAPPENED.
    # Dated by its own as-at rather than by the day of the import, because
    # that is the day the money is owed from and the day its ageing was
    # measured on. See `statement`, which refuses to re-age it for the same
    # reason.
    brought = (db.query(AccountOpeningBalance)
                 .filter(AccountOpeningBalance.account_id == account_id)
                 .one_or_none())
    if brought is not None and (brought.total or 0.0) > 0.005:
        events.append({
            "kind": "brought",
            "at": brought.as_at,
            "ref": "Brought forward",
            "sale_id": None,
            "amount": round(brought.total or 0.0, 2),
            "source": brought.source or "",
            "note": brought.note or "",
            "who": "",
        })

    # NEWEST FIRST, AND AN EVENT WITH NO DATE IS NOT NEWEST. A null `at`
    # sorted to the top would put an unstamped import above this morning's
    # bill; it goes to the bottom, where an undated thing belongs.
    #
    # SORTED ON THE ISO TEXT, NOT ON THE OBJECTS. A bill and a payment carry
    # a `datetime`; an opening balance carries its own as-at `date`, because
    # that is the day the old system aged it from. Python refuses to compare
    # the two - `'<' not supported between datetime and date` - so the whole
    # panel raised a 500 for every account that had anything brought
    # forward, which on this estate is most of them. ISO-8601 is fixed-width
    # to the day, so the text orders exactly as the instants do, and a
    # date-only event sorts to the start of its day, which is where an
    # opening balance belongs.
    events.sort(key=lambda e: (e["at"] is not None,
                               e["at"].isoformat() if e["at"] else ""),
                reverse=True)
    charged = sum(e["amount"] for e in events if e["kind"] == "charged")
    settled = sum(1 for e in events if e["kind"] == "charged" and e["settled"])
    return {
        "account": _as_row(account,
                           _balance_of(db, [account.id]).get(account.id, 0.0)),
        "events": events,
        # THE RELATIONSHIP IN THREE FIGURES, which is what the history is
        # being read for. Over the bills this answer carries, said so, rather
        # than over all time: a capped list that claims to total everything
        # is the shape of mistake nobody catches.
        "over": len([e for e in events if e["kind"] == "charged"]),
        "charged": round(charged, 2),
        "bills_settled": settled,
        "payments": len(paid_rows),
        "capped": len(sales) >= max(1, min(limit, 1000)),
    }
