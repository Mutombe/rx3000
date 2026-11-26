"""The trackers that were asked for by name, and the records behind them.

Five things off one list, which belong together because they are all answers
to "how is the business doing" that this software could not previously give:

    the month's target, split across the shops that have to meet it
    what patients asked for and did not get, and how long they waited
    what was spent, against what was taken
    what the drawers are out by
    the months that happened before this software did

Management, not counter. Every route here reads across the whole group - what
each shop took, what each shop is expected to take, where money went missing -
and a scorecard in front of a cashier is how somebody finds out their till is
the worst in the group from a screen rather than from their manager. The
expense form is the exception in the other direction: recording what was paid
for the taxi is counter work, and it is gated on `expense.record` rather than
on a role.
"""
from datetime import date

from fastapi import (APIRouter, Body, Depends, File, Form, HTTPException,
                     Query, UploadFile)
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import Expense, User
from ..services import (branch_targets, expenses, history_load,
                        patient_requests, permissions)
from ..services.history_load import LoadError
from ..services.expenses import ExpenseError

router = APIRouter(prefix="/api/insight", tags=["insight"])

MANAGEMENT = require_role("admin", "manager", "pharmacist")


# ---------------------------------------------------------------- targets

@router.get("/targets")
def targets(period: str = "", db: Session = Depends(get_db),
            _: User = Depends(MANAGEMENT)):
    """What every shop is promising this month, and what is not set yet."""
    period = period or branch_targets.this_month()
    return {
        "period": period,
        "summary": branch_targets.month_summary(db, period=period),
        "rows": branch_targets.current(db, period=period),
    }


@router.get("/targets/propose")
def propose(key: str, period: str = "", total: float | None = None,
            db: Session = Depends(get_db), _: User = Depends(MANAGEMENT)):
    """A split of one group figure across the shops, to be argued with.

    The month defaults to the NEXT one, because this is a month-end job: at
    the end of November the question is what December is expected to bring.
    """
    try:
        return branch_targets.propose(
            db, period=period or branch_targets.next_month(), key=key,
            total=total)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/targets")
def save_targets(payload: dict = Body(...), db: Session = Depends(get_db),
                 user: User = Depends(MANAGEMENT)):
    """Keep what was agreed, shop by shop."""
    try:
        return {"rows": branch_targets.save(
            db,
            period=payload.get("period") or branch_targets.next_month(),
            key=payload.get("key") or "",
            values=payload.get("values") or {},
            group=payload.get("group"),
            basis=payload.get("basis") or "shared",
            user_id=user.id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/targets/carry")
def carry(payload: dict = Body(...), db: Session = Depends(get_db),
          user: User = Depends(MANAGEMENT)):
    """Last month's figures, kept for this one. The commonest month end."""
    try:
        return {"rows": branch_targets.carry_forward(
            db, period=payload.get("period") or branch_targets.next_month(),
            key=payload.get("key") or "", user_id=user.id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ------------------------------------------------------- patient requests

@router.get("/patient-requests")
def requests(days: int = Query(30, ge=1, le=365),
             db: Session = Depends(get_db), _: User = Depends(MANAGEMENT)):
    """What was asked for, what it was worth, and how long people waited."""
    return patient_requests.performance(db, days=days)


# -------------------------------------------------------- expenses v sales

@router.get("/expenses")
def expenses_against_sales(days: int = Query(30, ge=0, le=36500),
                           branch_id: int | None = None,
                           db: Session = Depends(get_db),
                           _: User = Depends(MANAGEMENT)):
    """What was spent, against what was taken, off the journal.

    `days=0` means everything, and the ceiling is a hundred years rather
    than one: a pharmacy's books are older than 365 days, and "all" was not
    expressible at all before. `against_sales` works out the real floor from
    the oldest journal line, so the window it names is a window that exists.
    """
    return expenses.against_sales(db, days=days, branch_id=branch_id)


# ------------------------------------------- the months before this software

@router.get("/history")
def history(branch_id: int | None = None, db: Session = Depends(get_db),
            _: User = Depends(MANAGEMENT)):
    """Every month loaded from an old system, newest first."""
    return {"months": history_load.months(db, branch_id=branch_id)}


@router.post("/history/preview")
async def history_preview(file: UploadFile = File(...), sheet: str = Form(""),
                          db: Session = Depends(get_db),
                          _: User = Depends(MANAGEMENT)):
    """What the file says, understood and not yet written.

    Always a preview first. A month loaded wrongly disagrees with the
    business's own records for ever, and the only moment anybody can catch it
    is before it is written.
    """
    data = await file.read()
    try:
        return history_load.read(data, file.filename or "")
    except LoadError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:                       # noqa: BLE001
        raise HTTPException(status_code=400,
                            detail="That file could not be read: %s" % exc)


@router.post("/history/load")
async def history_write(file: UploadFile = File(...), sheet: str = Form(""),
                        db: Session = Depends(get_db),
                        user: User = Depends(MANAGEMENT)):
    """Write the months in the file. Re-reads rather than trusting a preview
    that may have been edited on its way back."""
    data = await file.read()
    try:
        said = history_load.read(data, file.filename or "", sheet=sheet)
        return history_load.load(db, said, user_id=user.id,
                                 source=file.filename or "")
    except LoadError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/history/{row_id}")
def history_forget(row_id: int, db: Session = Depends(get_db),
                   _: User = Depends(MANAGEMENT)):
    """Drop one loaded month. Nothing measured here can be reached from
    this route at all - it only ever touches `historic_months`."""
    from ..models import HistoricMonth
    row = db.query(HistoricMonth).filter(HistoricMonth.id == row_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="No such loaded month.")
    db.delete(row)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Recording an expense. Counter work, so it is gated on what somebody may do
# rather than on what they are called.
# ---------------------------------------------------------------------------

money = APIRouter(prefix="/api/expenses", tags=["expenses"],
                  dependencies=[Depends(get_current_user)])


@money.get("/kinds")
def kinds(db: Session = Depends(get_db)):
    """What an expense may be recorded against, read off this pharmacy's own
    chart of accounts."""
    return {"kinds": expenses.kinds(db),
            "paid_how": [{"key": k, "label": v[1]}
                         for k, v in expenses.PAID_FROM.items()]}


@money.get("")
def recent(limit: int = Query(100, ge=1, le=500),
           offset: int = Query(0, ge=0),
           branch_id: int | None = None,
           since: str = "", until: str = "", q: str = "",
           paid_how: str = "", account_code: str = "", status: str = "",
           recorded_by_id: int | None = None,
           db: Session = Depends(get_db)):
    """The recorded expenses, narrowed, with the total they came to.

    The total is of everything that matched rather than of the page returned.
    Somebody who narrows to one account for the quarter is asking what that
    came to, and a sum of the rows that happen to be on screen answers
    nothing while looking as though it answers something.
    """
    def when(text: str, field: str):
        """A date, or a refusal that says the format.

        Never silently ignored. Dropping a filter nobody can see dropped
        shows a reader the year when they asked for the month, and tells
        them it is the month.
        """
        if not text:
            return None
        try:
            return date.fromisoformat(text)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"{field} could not be read as a date. "
                       f"Use YYYY-MM-DD.")

    return expenses.listing(
        db, limit=limit, offset=offset, branch_id=branch_id,
        since=when(since, "The date to start from"),
        until=when(until, "The date to stop at"),
        q=q, paid_how=paid_how, account_code=account_code, status=status,
        recorded_by_id=recorded_by_id)


@money.post("")
def record(payload: dict = Body(...), db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    """Write one expense down and post the journal behind it."""
    spent_on = payload.get("spent_on")
    try:
        when = date.fromisoformat(spent_on) if spent_on else date.today()
    except ValueError:
        raise HTTPException(status_code=400,
                            detail="That date could not be read. Use YYYY-MM-DD.")
    try:
        row = expenses.record(
            db,
            account_code=str(payload.get("account_code") or ""),
            amount=payload.get("amount"),
            spent_on=when,
            description=(payload.get("description") or "").strip(),
            branch_id=payload.get("branch_id"),
            paid_how=payload.get("paid_how") or "cash",
            supplier_id=payload.get("supplier_id"),
            reference_number=(payload.get("reference_number") or "").strip(),
            notes=(payload.get("notes") or "").strip(),
            user_id=user.id,
        )
    except ExpenseError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:                       # noqa: BLE001
        # The expense is kept even where the posting is refused - a closed
        # period, an account somebody deactivated - because the record of
        # what was spent must not depend on the books being open. The
        # sentence is the ledger's own.
        raise HTTPException(
            status_code=400,
            detail="The expense was recorded and could not be posted to the "
                   "ledger: %s" % exc)
    return {"id": row.id, "reference": row.reference,
            "journal_reference": row.journal_reference,
            "said": "%s recorded against %s."
                    % (row.reference, row.description)}


@money.post("/{expense_id}/void")
def void(expense_id: int, payload: dict = Body(default={}),
         db: Session = Depends(get_db),
         user: User = Depends(get_current_user)):
    """An expense recorded in error. Reversed in the ledger, never deleted.

    `expenses.void` rather than `require_role("admin", "manager")`, which is
    the same two roles said in a way a pharmacy can change and a screen can
    read. The refusal is the permission service's own sentence, so the page
    can relay a reason rather than inventing one.
    """
    decision = permissions.check(db, user, "expenses.void")
    if not decision["allowed"]:
        raise HTTPException(status_code=403, detail=decision["why"])
    row = db.query(Expense).filter(Expense.id == expense_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="No such expense.")
    reason = (payload.get("reason") or "").strip()
    if not reason:
        raise HTTPException(
            status_code=400,
            detail="Say why it is being voided. A reversal with no reason is "
                   "a second entry nobody can explain a year later.")
    expenses.void(db, row, reason=reason, user_id=user.id)
    return {"ok": True}
