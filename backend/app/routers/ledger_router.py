"""General ledger: chart, journal, trial balance, subledger reconciliation."""
from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from sqlalchemy import desc
from sqlalchemy.orm import Session, selectinload

from .. import auth
from ..auth import get_current_user, require_role
from ..database import get_db
from ..services import paging, pastel
from ..models import Account, JournalEntry, User
from ..services import (bank_recon, chart_of_accounts, ledger, posting,
                        reporting, statements, writedowns)

router = APIRouter(prefix="/api/ledger", tags=["ledger"],
                   dependencies=[Depends(get_current_user)])


@router.get("/accounts")
def accounts(subledger: str = "", db: Session = Depends(get_db)):
    ledger.ensure_chart(db)
    query = db.query(Account).filter(Account.active)
    if subledger:
        query = query.filter(Account.subledger == subledger)
    # One grouped query for every balance, not one query per account.
    #
    # `ledger.balance` sums the journal for a single code, and calling it in a
    # loop turned a twenty-one row chart of accounts into forty-five queries and
    # nearly five seconds in production — to return under two kilobytes.
    rows = query.order_by(Account.code).all()
    sums = ledger.balances(db, [a.code for a in rows])
    return [{"code": a.code, "name": a.name, "type": a.type,
             "subledger": a.subledger,
             "balance": sums.get(a.code, 0.0)}
            for a in rows]


@router.get("/chart")
def chart(include_inactive: bool = False, db: Session = Depends(get_db)):
    """The chart of accounts, grouped the way a statement groups it."""
    return chart_of_accounts.chart(db, include_inactive=include_inactive)


@router.post("/accounts")
def create_account(code: str = Body(...), name: str = Body(...),
                   type: str = Body(...), section: str = Body(default=""),
                   subledger: str = Body(default=""),
                   parent_code: str = Body(default=""),
                   is_cash: bool = Body(default=False),
                   notes: str = Body(default=""),
                   db: Session = Depends(get_db),
                   _: User = Depends(require_role("admin"))):
    """Add an account.

    Restricted to an administrator: the chart decides where every future figure
    lands, and an account added carelessly is not noticed until a statement is
    read months later.
    """
    try:
        account = chart_of_accounts.create(
            db, code=code, name=name, type=type, section=section,
            subledger=subledger, parent_code=parent_code, is_cash=is_cash,
            notes=notes)
    except chart_of_accounts.ChartError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"code": account.code, "name": account.name, "type": account.type,
            "section": account.section, "subledger": account.subledger,
            "parent_code": account.parent_code, "is_cash": account.is_cash,
            "notes": account.notes, "active": True, "balance": 0.0,
            "protected": False, "posted_to": False,
            "message": f"{account.code} {account.name} added to the chart."}


@router.patch("/accounts/{code}")
def update_account(code: str, changes: dict = Body(...),
                   db: Session = Depends(get_db),
                   _: User = Depends(require_role("admin"))):
    try:
        account = chart_of_accounts.update(db, code, **changes)
    except chart_of_accounts.ChartError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"code": account.code, "name": account.name, "type": account.type,
            "section": account.section, "subledger": account.subledger,
            "is_cash": account.is_cash, "active": account.active,
            "notes": account.notes,
            "external_code": account.external_code or "",
            "message": f"{account.code} updated."}


@router.post("/entries")
def create_entry(description: str = Body(...),
                 lines: list[dict] = Body(...),
                 entry_date: date | None = Body(default=None),
                 source: str = Body(default="manual"),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Post a journal entry. It balances or it does not post."""
    ledger.ensure_chart(db)
    try:
        entry = ledger.post(
            db, entry_date=entry_date or date.today(), description=description,
            lines=[ledger.Line(
                account_code=str(l.get("account_code", "")),
                debit=float(l.get("debit") or 0), credit=float(l.get("credit") or 0),
                description=str(l.get("description", "")),
                party_type=str(l.get("party_type", "")),
                party_id=l.get("party_id"),
            ) for l in lines],
            source=source, user_id=user.id)
    except ledger.LedgerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _entry(entry)


def _entry(entry: JournalEntry) -> dict:
    return {
        "id": entry.id, "reference": entry.reference,
        "period_code": entry.period_code, "entry_date": entry.entry_date,
        "description": entry.description, "source": entry.source,
        "source_id": entry.source_id, "status": entry.status,
        "reverses_id": entry.reverses_id,
        "created_by": entry.created_by.full_name if entry.created_by else "",
        "lines": [{"account_code": l.account_code, "debit": l.debit,
                   "credit": l.credit, "description": l.description,
                   "party_type": l.party_type, "party_id": l.party_id}
                  for l in entry.lines],
        "total": round(sum(l.debit for l in entry.lines), 2),
    }


def _journal(db: Session):
    """The journal, with each entry's lines and its author.

    `_entry` above reads both for every row, and fetching them one entry at a
    time made a page of a hundred into a hundred and five queries. That is
    unnoticeable against a local database and thirty seconds against a hosted
    one, where what costs is the round trip and not the query.
    """
    return (db.query(JournalEntry)
            .options(selectinload(JournalEntry.lines),
                     selectinload(JournalEntry.created_by)))


@router.get("/entries")
def entries(period_code: str = "", source: str = "", limit: int = 100,
            db: Session = Depends(get_db)):
    query = _journal(db)
    if period_code:
        query = query.filter(JournalEntry.period_code == period_code)
    if source:
        query = query.filter(JournalEntry.source == source)
    return [_entry(e) for e in
            query.order_by(desc(JournalEntry.entry_date),
                           desc(JournalEntry.id)).limit(limit).all()]


@router.get("/entries/facets")
def entries_facets(db: Session = Depends(get_db)):
    """Which sources, periods and statuses exist, for the filter selects.

    Asked of the ledger rather than written into the screen, so a source the
    product starts posting tomorrow is filterable tomorrow.
    """
    return ledger.journal_facets(db)


@router.get("/entries/paged")
def entries_paged(period_code: str = "", source: str = "", status: str = "",
                  date_from: str = "", date_to: str = "", q: str = "",
                  page: int = 1, per_page: int = paging.DEFAULT_PER_PAGE,
                  db: Session = Depends(get_db)):
    """The journal, paged and narrowed. 2,129 entries behind a cap of 100.

    A ledger that cannot show its own history is not a ledger anyone can audit,
    and "the most recent hundred" is the wrong hundred whenever the question is
    about last quarter.

    THE FILTERS ARE THE SAME CODE THE EXPORT USES — see
    `ledger.narrow_journal`. The screen could narrow by a period and a source
    and nothing else, which on a real set of books means the only way to find
    one entry was to turn 43 pages; and the file the accountant took away
    ignored even those two.
    """
    result = paging.page(
        ledger.narrow_journal(_journal(db), period_code=period_code,
                              source=source, status=status,
                              date_from=date_from, date_to=date_to, q=q)
        .order_by(desc(JournalEntry.entry_date), desc(JournalEntry.id)),
        page=page, per_page=per_page)
    return result.envelope(_entry)


@router.get("/entries/{entry_id}")
def entry(entry_id: int, db: Session = Depends(get_db)):
    found = db.get(JournalEntry, entry_id)
    if not found:
        raise HTTPException(status_code=404, detail="Journal entry not found")
    return _entry(found)


@router.post("/entries/{entry_id}/reverse")
def reverse(entry_id: int, reason: str = Body(default="", embed=True),
            on: date | None = Body(default=None, embed=True),
            db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Reverse an entry. A posted entry is never edited or deleted."""
    found = db.get(JournalEntry, entry_id)
    if not found:
        raise HTTPException(status_code=404, detail="Journal entry not found")
    try:
        reversal = ledger.reverse(db, found, on=on, reason=reason, user_id=user.id)
    except ledger.LedgerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"reversed": found.reference, "reversal": _entry(reversal)}


@router.get("/trial-balance")
def trial_balance(period_code: str = "", upto: date | None = None,
                  db: Session = Depends(get_db)):
    ledger.ensure_chart(db)
    return ledger.trial_balance(db, period_code=period_code, upto=upto)


# GET /subledgers/{name} was here: the raw party balances. The screen reads
# /subledgers/{name}/reconcile, which returns those same balances plus the
# only thing worth knowing about them: whether they agree with the control
# account. A figure without that check is one nobody can act on.


@router.get("/subledgers/{name}/reconcile")
def reconcile(name: str, period_code: str = "", db: Session = Depends(get_db)):
    """Does the control account agree with the subledger behind it?

    The most useful check in a ledger, because it catches what nothing else can:
    a posting made around the subledger rather than through it.
    """
    try:
        return ledger.reconcile_control(db, name, period_code=period_code)
    except ledger.LedgerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/unposted")
def unposted(limit: int = 200, db: Session = Depends(get_db)):
    """Sales the ledger has not caught up with.

    Posting is deliberately non-fatal — a till must not refuse to sell medicine
    because the bookkeeping is unhappy, so this queue is what stops "briefly
    behind" becoming "quietly wrong". It is the first thing to read when the
    trial balance does not agree with the till.
    """
    rows = posting.unposted_sales(db, limit)
    return {"count": len(rows), "sales": rows,
            "message": "" if not rows else
                       f"{len(rows)} settled sale(s) have not reached the ledger."}


@router.post("/post-sale/{sale_id}")
def post_sale(sale_id: int, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    """Post a sale that did not reach the ledger. Idempotent."""
    from ..models import Sale
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    return posting.post_sale(db, sale, user.id)


@router.get("/accounts/{code}")
def account_detail(code: str, period_code: str = "", limit: int = 200,
                   date_from: str = "", date_to: str = "", source: str = "",
                   db: Session = Depends(get_db)):
    """One account, and every line that moved it.

    The page an accountant reaches from a trial-balance figure that looks
    wrong. The arithmetic is `ledger.account_movements`, because the export of
    these same rows calls it too - see the dataset `account-ledger`. A running
    balance computed twice is a running balance that disagrees with itself.
    """
    try:
        return ledger.account_movements(
            db, code, period_code=period_code, limit=limit,
            date_from=date_from, date_to=date_to, source=source)
    except ledger.LedgerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/unposted-receipts")
def unposted_receipts(limit: int = 200, db: Session = Depends(get_db)):
    """Received orders the ledger has not caught up with.

    The purchase-side twin of /unposted. Between them they answer "is the ledger
    a complete picture of the business", which is the only question that makes a
    trial balance worth reading.
    """
    rows = posting.unposted_receipts(db, limit)
    return {"count": len(rows), "orders": rows,
            "message": "" if not rows else
                       f"{len(rows)} received order(s) have not reached the ledger."}


@router.post("/post-receipt/{order_id}")
def post_receipt(order_id: int, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    from ..models import PurchaseOrder
    order = db.get(PurchaseOrder, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return posting.post_stock_receipt(db, order, user.id)


# ---------------------------------------------------------------------------
# Financial reports — every figure off the ledger, none off the transactions
# ---------------------------------------------------------------------------

@router.get("/ageing/{subledger}")
def ageing(subledger: str, asof: date | None = None, db: Session = Depends(get_db)):
    """How old the money is, by who owes it. The buckets are the report."""
    try:
        return reporting.ageing(db, subledger, asof=asof)
    except ledger.LedgerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/vat-return/{period_code}")
def vat_return(period_code: str, db: Session = Depends(get_db)):
    try:
        return reporting.vat_return(db, period_code)
    except ledger.LedgerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _year_start(upto: date) -> date:
    """The start of the financial year `upto` falls in.

    Taken from the jurisdiction pack rather than assumed to be January. A
    year-end in the wrong month puts the whole of the current year's profit in
    the wrong period, and the balance sheet still balances while being wrong.
    """
    from ..config import settings

    j = settings.jurisdiction
    month = getattr(j, "tax_year_start_month", 1) or 1
    day = getattr(j, "tax_year_start_day", 1) or 1
    start = date(upto.year, month, day)
    return start if start <= upto else date(upto.year - 1, month, day)


@router.get("/income-statement")
def income_statement(
    start: date | None = None, upto: date | None = None,
    period_code: str = "", hide_zero: bool = False,
    branch_id: int | None = None,
    db: Session = Depends(get_db),
):
    """Revenue through to profit, with cost of sales separated out.

    `period_code` is still accepted so existing callers keep working, but the
    window is what actually drives this: the old report summed all time, which
    quietly folded every previous year's trading into "profit".

    `branch_id` asks for one shop instead of the group. It is a deliberate
    choice rather than the ambient branch scope, because the person who wants
    it is the owner or the area manager, and their scope is every branch: the
    filter that narrows a dispenser's screen cannot narrow theirs, so they have
    to be able to say which shop. A branch user asking for the group still gets
    their own, because the scope narrows the query underneath this.
    """
    upto = upto or date.today()
    return statements.income_statement(
        db, start=start or _year_start(upto), upto=upto, hide_zero=hide_zero,
        branch_id=branch_id)


@router.get("/balance-sheet")
def balance_sheet(
    asof: date | None = None, upto: date | None = None,
    hide_zero: bool = False, db: Session = Depends(get_db),
):
    """Position at a date, split current and non-current.

    `asof` is the original parameter name and still works.
    """
    at = upto or asof or date.today()
    return statements.balance_sheet(
        db, upto=at, year_start=_year_start(at), hide_zero=hide_zero)


@router.post("/backfill")
def backfill(limit: int = Body(default=500, embed=True),
             db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Post the history that predates the posting logic.

    Deliberately explicit and deliberately capped. Backfilling silently on
    startup would mean a pharmacy's opening ledger appeared from nowhere one
    morning; making it an action means somebody chose the moment and can say
    which figures moved.

    Idempotent throughout — every posting checks whether its source already
    posted, so running it twice is safe and running it in batches is the
    expected way to work through a large history.
    """
    from ..models import PurchaseOrder, Sale

    sales = posting.unposted_sales(db, limit)
    receipts = posting.unposted_receipts(db, limit)
    posted_sales = posted_receipts = 0
    refused: list[dict] = []

    for row in sales:
        sale = db.get(Sale, row["sale_id"])
        result = posting.post_sale(db, sale, user.id) if sale else {"posted": False}
        if result.get("posted"):
            posted_sales += 1
        elif result.get("reason"):
            refused.append({"kind": "sale", "ref": row["sale_number"],
                            "reason": result["reason"][:160]})

    for row in receipts:
        order = db.get(PurchaseOrder, row["order_id"])
        result = posting.post_stock_receipt(db, order, user.id) if order else {"posted": False}
        if result.get("posted"):
            posted_receipts += 1
        elif result.get("reason"):
            refused.append({"kind": "receipt", "ref": row["order_number"],
                            "reason": result["reason"][:160]})

    tb = ledger.trial_balance(db)
    return {
        "sales_posted": posted_sales,
        "receipts_posted": posted_receipts,
        "refused": refused[:50],
        "refused_count": len(refused),
        "still_unposted_sales": len(posting.unposted_sales(db, limit)),
        "still_unposted_receipts": len(posting.unposted_receipts(db, limit)),
        "trial_balance_balanced": tb["balanced"],
    }


@router.post("/bank-reconciliation")
def bank_reconciliation(account_code: str = Body(default="1010"),
                        content: str = Body(...),
                        db: Session = Depends(get_db)):
    """Reconcile a bank statement against an account.

    The point is the difference, not the match: a list of specific things to
    chase, rather than a balance that "looks wrong". Nothing is posted — an
    unmatched line is reported with the entry that would fix it proposed, and
    somebody decides.
    """
    try:
        lines = bank_recon.parse_statement(content)
        return bank_recon.reconcile(db, account_code=account_code, lines=lines)
    except bank_recon.ReconError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/cash-flow")
def cash_flow(
    start: date | None = None, upto: date | None = None,
    db: Session = Depends(get_db),
):
    """Where the cash went, and whether that ties back to the bank."""
    upto = upto or date.today()
    return statements.cash_flow(db, start=start or _year_start(upto), upto=upto)


# --------------------------------------------------- short-dated stock provision

@router.get("/expiry-provision")
def expiry_provision(db: Session = Depends(get_db)):
    """What the provision against short-dated stock should be, and what is carried.

    Read-only, and it says what it would post before anybody presses anything. An
    accounting routine whose effect is only visible afterwards is one nobody runs
    a second time.
    """
    return {**writedowns.exposure(db), "history": writedowns.history(db)}


@router.post("/expiry-provision")
def post_expiry_provision(db: Session = Depends(get_db),
                          user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Post the movement in the provision.

    The movement, not the balance: posting the whole requirement each month would
    charge the same loss again and again, and each entry would look correct on
    its own. Running it twice in a day is harmless and says so.
    """
    try:
        return writedowns.post(db, user_id=user.id)
    except ledger.LedgerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------- handing the books to the accountant ----------

@router.get("/pastel-export/preview")
def pastel_preview(start: date, end: date, db: Session = Depends(get_db),
                   _: User = Depends(require_role("admin", "manager",
                                                  "accountant"))):
    """What the file would contain, before anybody sends it anywhere.

    Whether it balances is the point. Pastel refuses an unbalanced import,
    and finding that out in the accountant's office the next day costs both
    of them a day.
    """
    if end < start:
        raise HTTPException(400, "The last day comes before the first.")
    return pastel.summary(db, start, end)


@router.get("/pastel-export")
def pastel_export(start: date, end: date,
                  force: bool = Query(default=False),
                  db: Session = Depends(get_db),
                  _: User = Depends(require_role("admin", "manager",
                                                 "accountant"))):
    """The day's journal, as a file their Pastel can import.

    REFUSED WHERE ACCOUNTS ARE UNMAPPED, AND WHY THAT IS NOT PEDANTRY

    An account here is 1200 STOCK ON HAND; in their books it might be 8400.
    Exporting an unmapped line sends it under OUR number, which imports
    perfectly well into whatever their 1200 happens to be. The result is a
    wrong set of books that balances — the hardest kind of error to find, and
    the easiest to prevent by not writing the file.

    `force` exists because somebody genuinely may want the file anyway, to
    look at it. It is a deliberate answer to a stated problem rather than a
    default.
    """
    if end < start:
        raise HTTPException(400, "The last day comes before the first.")
    missing = pastel.unmapped(db, start, end)
    if missing and not force:
        raise HTTPException(
            409,
            {
                "error_code": "PASTEL_UNMAPPED",
                "message": (
                    f"{len(missing)} account(s) have no Pastel code, so those "
                    "lines would arrive under this system's own numbering and "
                    "land in whatever account holds that number over there. "
                    "Set the codes on the chart of accounts first."),
                "accounts": missing,
            })

    body = pastel.to_csv(db, start, end)
    name = f"pastel-{start:%Y%m%d}-{end:%Y%m%d}.csv"
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/cashbook")
def cashbook_schedule(
    since: str = "",
    until: str = "",
    branch_id: int = 0,
    db: Session = Depends(get_db),
    _user: User = Depends(auth.requires("reports.money")),
):
    """Every movement of cash in order, with the balance after each one.

    The schedule CareXpress keep by hand - cash-ups in, salaries, purchases
    and deposits out, a running balance down the side. See
    `services/cashbook` for what counts as cash and what deliberately does
    not: a card payment never reached a drawer, so a balance including it
    could not be counted against the notes.

    Defaults to the month to date, which is the window the sheet is read in.
    """
    from datetime import date as _date

    from ..services import cashbook

    try:
        end = _date.fromisoformat(until) if until else _date.today()
        start = (_date.fromisoformat(since) if since
                 else end.replace(day=1))
    except ValueError:
        raise HTTPException(400, "Those dates could not be read.")
    if start > end:
        start, end = end, start
    if (end - start).days > 400:
        raise HTTPException(
            400, "That is more than a year. Narrow the dates - the opening "
                 "balance is summed from every movement before the window, "
                 "so a longer run costs more than it tells you.")
    return cashbook.schedule(db, since=start, until=end, branch_id=branch_id)
