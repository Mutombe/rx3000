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

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..helpers import next_number
from ..models import CreditAccount, Patient, Sale, User
from ..services import permissions, till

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
    sales = (db.query(Sale)
               .filter(Sale.account_id.in_(account_ids),
                       Sale.status.in_(("pending", "part_paid")))
               .all())
    if not sales:
        return {}
    collected = till.collected_on(db, [s.id for s in sales])
    owed: dict[int, float] = {}
    for sale in sales:
        balance = till.owed_on(sale, collected.get(sale.id, 0.0))
        if balance > 0.005:
            owed[sale.account_id] = round(
                owed.get(sale.account_id, 0.0) + balance, 2)
    return owed


def _as_row(account: CreditAccount, owed: float) -> dict:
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
    }


@router.get("")
def list_accounts(q: str = "", include_closed: bool = False,
                  patient_id: int = 0,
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
    accounts = query.order_by(CreditAccount.name).limit(300).all()
    owed = _balance_of(db, [a.id for a in accounts])
    rows = [_as_row(a, owed.get(a.id, 0.0)) for a in accounts]
    return {
        "items": rows,
        "total_owed": round(sum(r["balance"] for r in rows), 2),
        "over_limit": sum(1 for r in rows if r["over_limit"]),
    }


@router.get("/{account_id}")
def read_account(account_id: int, db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)):
    account = db.get(CreditAccount, account_id)
    if not account:
        raise HTTPException(404, "That account no longer exists.")
    owed = _balance_of(db, [account.id])
    return _as_row(account, owed.get(account.id, 0.0))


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
