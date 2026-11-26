"""Recording what the pharmacy spent, and reading it against what it took.

FUNGI'S LINE: "Will need to assess expenses versus sales"

The comparison was impossible, and not for the reason it looks like. The
ledger has had a full expense side since the chart of accounts was seeded -
Salaries and wages, Rent, Electricity and water, Telephone and internet,
Licences and subscriptions, Repairs and maintenance, Depreciation, Bank
charges - and `statements.income_statement` has always been able to draw
revenue against expenses properly, with a gross and a net profit under it.

What was missing was a DOOR. The only way into those accounts is a balanced
journal entry through `POST /api/ledger/entries`: two lines, debits equal to
credits, the right code on each side. A manager paying the landlord in cash
does not have that and never will, so nothing was ever posted, so every
expense account read nought, so the income statement said this pharmacy
spends nothing and keeps every cent of its margin.

An empty report is the worst kind of wrong, because it looks like an answer.

WHAT THIS IS

The counter's version of that journal. Somebody records what they know -
what it was for, how much, which shop, how it was paid - and this writes the
double entry behind it:

    debit   the expense account they chose        (6200 Rent)
    credit  wherever the money came from          (1000 Cash on hand)

A credit purchase is the same entry with Trade creditors on the other side,
because an invoice not yet paid is still an expense of the month it belongs
to. That is the whole of accrual accounting that a pharmacy needs and the
only part of it this asks anybody to understand.

THE LEDGER REMAINS THE TRUTH. This table is not a second set of books; every
row that matters has been posted into the journal and carries the reference
to prove it. The income statement reads the journal, exactly as before, and
does not know this module exists.

WHY `paid_how` MATTERS MORE THAN IT LOOKS

Money taken out of the till to pay a courier is the commonest honest reason a
drawer is short, and a cash-up that cannot see it asks a cashier to explain a
variance that is not theirs. `cashup.petty_cash_total` already looks for
exactly this; an expense recorded as paid in cash at a branch is what it has
been looking for.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..models import Account, Expense, JournalLine, Sale, User
from . import ledger
from .ledger import Line

#: Where the money came from, and the account each one credits. Named rather
#: than typed as a code, because "cash" is what a person says and 1000 is
#: what the ledger needs, and only one of those two should ever be asked for.
PAID_FROM = {
    "cash": ("1000", "Cash on hand"),
    "bank": ("1010", "Bank"),
    "card": ("1010", "Bank"),
    "mobile_money": ("1020", "Mobile money float"),
    #: Not paid at all yet. The supplier is owed, which is a liability rather
    #: than money gone, and the expense still belongs to this month.
    "credit": ("2000", "Trade creditors"),
}


class ExpenseError(ValueError):
    """Refused, with a sentence that says what to do about it."""


def kinds(db: Session) -> list[dict]:
    """Every expense account somebody may record against.

    Read off the chart rather than listed here, so a pharmacy that adds
    "Security" or "Cleaning" to their own chart sees it on this form the same
    day, with no release.
    """
    rows = (db.query(Account)
            .filter(Account.type == "expense", Account.active.is_(True))
            .order_by(Account.code).all())
    return [{"code": a.code, "name": a.name,
             "section": a.section or "operating_expense",
             # Cost of sales is not an operating expense and recording the
             # electricity bill against it would quietly destroy the gross
             # margin. Marked, so the form can group it away from the rest.
             "is_cost_of_sales": (a.section or "") == "cogs"}
            for a in rows]


def next_reference(db: Session) -> str:
    today = date.today()
    stem = "EX%s" % today.strftime("%y%m")
    last = (db.query(func.max(Expense.reference))
            .filter(Expense.reference.like(stem + "%")).scalar())
    try:
        n = int(str(last)[len(stem):]) + 1 if last else 1
    except (TypeError, ValueError):
        n = 1
    return "%s%04d" % (stem, n)


def record(db: Session, *, account_code: str, amount: float,
           spent_on: date | None = None, description: str = "",
           branch_id: int | None = None, paid_how: str = "cash",
           supplier_id: int | None = None, reference_number: str = "",
           notes: str = "", user_id: int | None = None,
           currency_code: str = "USD") -> Expense:
    """Write one expense down, and post the journal behind it.

    Posted in the same breath rather than queued for a bookkeeper. An expense
    sitting unposted is an expense the income statement cannot see, which is
    the state this module exists to end - and a queue of them is a job
    somebody has to remember to run.

    If the posting is refused - a closed period, an account somebody has
    deactivated - the expense is still kept, unposted, and the refusal is
    raised with the ledger's own sentence. The record of what was spent must
    not depend on the books being open.
    """
    try:
        value = round(float(amount), 2)
    except (TypeError, ValueError):
        raise ExpenseError("That amount is not a number.")
    if value <= 0:
        raise ExpenseError("An expense of nothing has nothing to record. "
                           "Type what was actually spent.")
    if paid_how not in PAID_FROM:
        raise ExpenseError("Say how it was paid: %s."
                           % ", ".join(sorted(PAID_FROM)))
    account = (db.query(Account)
               .filter(Account.code == str(account_code),
                       Account.active.is_(True)).first())
    if account is None:
        raise ExpenseError("There is no account %r in this pharmacy's chart. "
                           "Pick what it was for from the list." % account_code)
    if account.type != "expense":
        raise ExpenseError("%s %s is not an expense account, so recording a "
                           "cost against it would put it on the wrong half of "
                           "the statement." % (account.code, account.name))

    row = Expense(
        reference=next_reference(db),
        branch_id=branch_id,
        spent_on=spent_on or date.today(),
        account_code=account.code,
        description=(description or account.name)[:200],
        amount=value,
        currency_code=currency_code,
        paid_how=paid_how,
        supplier_id=supplier_id,
        reference_number=(reference_number or "")[:60],
        notes=notes or "",
        created_by_id=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    post(db, row, user_id=user_id)
    return row


def post(db: Session, row: Expense, *, user_id: int | None = None) -> str:
    """The double entry behind one expense. Idempotent: a row already posted
    is left exactly as it is rather than posted a second time."""
    if row.journal_reference:
        return row.journal_reference
    credit_code, credit_name = PAID_FROM.get(row.paid_how or "cash",
                                             PAID_FROM["cash"])
    entry = ledger.post(
        db,
        entry_date=row.spent_on or date.today(),
        description="%s - %s" % (row.reference, row.description),
        lines=[
            Line(account_code=row.account_code, debit=row.amount,
                 description=row.description),
            Line(account_code=credit_code, credit=row.amount,
                 description="%s, paid from %s" % (row.reference, credit_name),
                 party_type="supplier" if row.supplier_id else "",
                 party_id=row.supplier_id),
        ],
        source="expense", source_id=row.id,
        currency_code=row.currency_code or "USD",
        user_id=user_id, branch_id=row.branch_id,
    )
    row.journal_reference = entry.reference
    row.status = "posted"
    db.commit()
    return entry.reference


def void(db: Session, row: Expense, *, reason: str,
         user_id: int | None = None) -> Expense:
    """An expense recorded in error. Reversed in the ledger, never deleted."""
    if row.status == "void":
        return row
    if row.journal_reference:
        from ..models import JournalEntry
        entry = (db.query(JournalEntry)
                 .filter(JournalEntry.reference == row.journal_reference).first())
        if entry is not None:
            ledger.reverse(db, entry, reason=reason, user_id=user_id)
    row.status = "void"
    row.notes = ("%s\nVoided: %s" % (row.notes or "", reason)).strip()
    db.commit()
    return row


# --------------------------------------------------------- expenses vs sales

def _sales_between(db: Session, start: date, end: date,
                   branch_id: int | None = None) -> float:
    query = (db.query(func.coalesce(func.sum(Sale.total), 0.0))
             .filter(func.date(Sale.created_at) >= start,
                     func.date(Sale.created_at) <= end)
             .filter(Sale.status.notin_(("void", "credited"))))
    if branch_id:
        query = query.filter(Sale.branch_id == int(branch_id))
    return round(float(query.scalar() or 0.0), 2)


def against_sales(db: Session, *, days: int = 30,
                  branch_id: int | None = None,
                  start: date | None = None,
                  end: date | None = None) -> dict:
    """What was spent, against what was taken, over a window.

    Read off the JOURNAL rather than off the expense table, deliberately. An
    expense posted by a bookkeeper as an ordinary journal entry - a
    depreciation run, a salary batch, anything that arrived before this form
    existed - is a real expense of this business, and a tracker that only
    counted the rows typed into its own screen would quietly under-report
    every pharmacy that already does its books properly.
    """
    # DAYS=0 MEANS EVERYTHING, which was not expressible before: the ceiling
    # was 365 and a pharmacy's history is longer than a year. The floor for
    # "all" is the oldest thing in the books rather than an invented date, so
    # the window the figures name is a window that exists.
    # AN EXPLICIT WINDOW, FOR A SCREEN THAT HAS ONE.
    #
    # `days` counts back from today, which is right for "the last thirty"
    # and cannot express "September". The dispensary screen has a from and a
    # to on it, and a profit figure drawn over a different window from the
    # takings beside it is worse than no profit figure - the two would
    # disagree and both would look authoritative.
    if start is not None and end is not None:
        if end < start:
            start, end = end, start
        days = max(1, (end - start).days + 1)
    elif not days:
        from ..models import JournalEntry
        # The DATE is on the entry, not the line - the line carries
        # the account and the figure, and the entry carries when it
        # happened. Same join `lines_between` makes below.
        oldest = db.query(func.min(JournalEntry.entry_date)).scalar()
        end = date.today()
        start = oldest or end
        days = max(1, (end - start).days + 1)
    else:
        days = max(1, int(days))
        end = date.today()
        start = end - timedelta(days=days - 1)

    codes = {a.code: a for a in db.query(Account)
             .filter(Account.type == "expense").all()}
    if not codes:
        return _nothing(days, start, end)

    from ..models import JournalEntry
    query = (db.query(JournalLine.account_code,
                      func.coalesce(func.sum(JournalLine.debit), 0.0)
                      - func.coalesce(func.sum(JournalLine.credit), 0.0))
             .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
             .filter(JournalEntry.entry_date >= start,
                     JournalEntry.entry_date <= end,
                     JournalEntry.status == "posted",
                     JournalLine.account_code.in_(list(codes))))
    if branch_id:
        # NULL IS NOT THIS BRANCH. A bank charge belongs to the group and
        # showing it against one shop would make the shops' expenses add up
        # to more than the group's.
        query = query.filter(JournalEntry.branch_id == int(branch_id))
    spent = {code: round(float(value or 0.0), 2)
             for code, value in query.group_by(JournalLine.account_code).all()}

    lines = []
    cost_of_sales = 0.0
    operating = 0.0
    for code, value in sorted(spent.items()):
        account = codes[code]
        if abs(value) < 0.005:
            continue
        section = account.section or "operating_expense"
        if section == "cogs":
            cost_of_sales = round(cost_of_sales + value, 2)
        else:
            operating = round(operating + value, 2)
        lines.append({"code": code, "name": account.name,
                      "section": section, "amount": value})

    took = _sales_between(db, start, end, branch_id)
    lines.sort(key=lambda r: -r["amount"])
    gross = round(took - cost_of_sales, 2)
    net = round(gross - operating, 2)

    return {
        "days": days,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "sales": took,
        "cost_of_sales": cost_of_sales,
        "operating_expenses": operating,
        "gross_profit": gross,
        "net_profit": net,
        # Rates, and NONE where there is nothing to divide by. A pharmacy with
        # no sales in the window has no expense ratio; it has no sales, and
        # "0%" would read as a measurement of thrift.
        "expense_rate": (round(operating / took * 100, 1)
                         if took > 0.005 else None),
        "gross_margin": (round(gross / took * 100, 1)
                         if took > 0.005 else None),
        "net_margin": (round(net / took * 100, 1) if took > 0.005 else None),
        "lines": lines,
        "biggest": lines[0] if lines else None,
        "recorded": bool(lines),
        "said": _said(took, operating, lines),
    }


def _said(took: float, operating: float, lines: list[dict]) -> str:
    if not lines:
        return ("Nothing has been recorded against an expense account in this "
                "window, so this cannot say what the pharmacy spent. It is "
                "almost certainly not nought: rent, wages and electricity are "
                "being paid and have not been written down. Record one from "
                "the button above and this starts answering.")
    if took <= 0.005:
        return ("%s was spent and nothing was taken in this window, so there "
                "is no comparison to draw yet." % _m(operating))
    return ("%s spent against %s taken: %s of every dollar through the till "
            "went on running the business."
            % (_m(operating), _m(took),
               _m(operating / took) if took else "nothing"))


def _m(value: float) -> str:
    return "%.2f" % round(float(value or 0.0), 2)


def _nothing(days: int, start: date, end: date) -> dict:
    return {
        "days": days, "from": start.isoformat(), "to": end.isoformat(),
        "sales": 0.0, "cost_of_sales": 0.0, "operating_expenses": 0.0,
        "gross_profit": 0.0, "net_profit": 0.0, "expense_rate": None,
        "gross_margin": None, "net_margin": None, "lines": [],
        "biggest": None, "recorded": False,
        "said": ("This pharmacy has no chart of accounts yet, so there is "
                 "nowhere to record an expense. Open the ledger once and it "
                 "is seeded."),
    }


def export_rows(db: Session, *, days: int = 30,
                branch_id: int | None = None) -> list[dict]:
    """Expenses against sales, as a sheet an accountant can read."""
    said = against_sales(db, days=days, branch_id=branch_id)
    rows = [{"what": "Taken over the window", "amount": said["sales"],
             "share_of_sales": 100.0 if said["sales"] else None,
             "kind": "Sales"}]
    for line in said["lines"]:
        rows.append({
            "what": line["name"],
            "amount": line["amount"],
            "share_of_sales": (round(line["amount"] / said["sales"] * 100, 1)
                               if said["sales"] > 0.005 else None),
            "kind": ("Cost of sales" if line["section"] == "cogs"
                     else "Operating expense"),
        })
    if not said["lines"]:
        # A SHEET THAT LOOKS LIKE A HUNDRED PER CENT MARGIN. With nothing
        # posted to an expense account, the arithmetic is right and the
        # conclusion a reader draws from it is catastrophically wrong, so
        # the file says why in a row of its own rather than leaving the
        # reader to notice the absence.
        rows.append({"what": said["said"], "amount": None,
                     "share_of_sales": None, "kind": "Nothing recorded"})
    rows.append({"what": "Net profit", "amount": said["net_profit"],
                 "share_of_sales": said["net_margin"], "kind": "Result"})
    return rows


def listing(db: Session, *, limit: int = 100, offset: int = 0,
            branch_id: int | None = None, since: date | None = None,
            until: date | None = None, q: str = "", paid_how: str = "",
            account_code: str = "", status: str = "",
            recorded_by_id: int | None = None) -> dict:
    """What was recorded, narrowed, newest first - with the total it came to.

    THE TOTAL IS OF EVERYTHING THAT MATCHED, not of the page being returned.
    Somebody who narrows to Electricity and water for the quarter wants to
    know what that came to, and a sum of the fifty rows they happen to be
    looking at is a figure that answers nothing and looks like it answers
    something.

    `status` left empty excludes voids, because a voided expense is a
    correction rather than a spend and including it by default would double
    what the pharmacy appears to have spent. "all" asks for them, and they
    arrive marked.
    """
    query = db.query(Expense)
    if branch_id:
        query = query.filter(Expense.branch_id == int(branch_id))
    if since is not None:
        query = query.filter(Expense.spent_on >= since)
    if until is not None:
        query = query.filter(Expense.spent_on <= until)
    if paid_how:
        query = query.filter(Expense.paid_how == paid_how)
    if account_code:
        query = query.filter(Expense.account_code == account_code)
    if recorded_by_id:
        query = query.filter(Expense.created_by_id == int(recorded_by_id))
    if status and status != "all":
        query = query.filter(Expense.status == status)
    elif not status:
        query = query.filter(Expense.status != "void")

    #: EVERY FIELD SOMEBODY WOULD TYPE. A search box that reads the
    #: description only sends people to the ledger to look up a reference
    #: they are holding in their hand, which is the opposite of the point.
    #: `ilike` rather than `like`: nobody types a reference in capitals.
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(
            Expense.reference.ilike(like),
            Expense.description.ilike(like),
            Expense.reference_number.ilike(like),
            Expense.journal_reference.ilike(like),
            Expense.account_code.ilike(like),
            Expense.notes.ilike(like),
        ))

    #: Counted and summed before the page is cut, which is the whole reason
    #: these two are computed here rather than in the browser.
    totals = query.with_entities(func.count(Expense.id),
                                 func.coalesce(func.sum(Expense.amount),
                                               0.0)).one()
    rows = (query.order_by(Expense.spent_on.desc(), Expense.id.desc())
            .offset(max(0, int(offset or 0)))
            .limit(max(1, min(500, limit))).all())

    names = {a.code: a.name for a in db.query(Account).all()}
    who = {u.id: (u.full_name or u.username) for u in db.query(User).all()}
    return {
        "expenses": [_as_row(r, names, who) for r in rows],
        "matched": int(totals[0] or 0),
        "total": round(float(totals[1] or 0.0), 2),
        "offset": max(0, int(offset or 0)),
    }


def recent(db: Session, *, limit: int = 100,
           branch_id: int | None = None) -> list[dict]:
    """What has been recorded lately, newest first.

    Kept because it is the plain answer to the plain question and other
    callers may want it. `listing` is this with somewhere to narrow from.
    """
    rows = (db.query(Expense)
            .order_by(Expense.spent_on.desc(), Expense.id.desc())
            .limit(max(1, min(500, limit))))
    if branch_id:
        rows = rows.filter(Expense.branch_id == int(branch_id))
    names = {a.code: a.name for a in db.query(Account).all()}
    who = {u.id: (u.full_name or u.username) for u in db.query(User).all()}
    return [_as_row(r, names, who) for r in rows.all()]


def _as_row(r, names: dict, who: dict) -> dict:
    """One expense as the screen wants it. One place, so the list and the
    narrowed list can never drift into describing a row differently."""
    return {
        "id": r.id, "reference": r.reference,
        "spent_on": r.spent_on.isoformat() if r.spent_on else None,
        "what": names.get(r.account_code, r.account_code),
        "account_code": r.account_code,
        "description": r.description,
        "amount": round(float(r.amount or 0.0), 2),
        "paid_how": r.paid_how,
        "branch_id": r.branch_id,
        "status": r.status,
        "journal_reference": r.journal_reference,
        "recorded_by": who.get(r.created_by_id),
        "recorded_by_id": r.created_by_id,
        "reference_number": r.reference_number,
        "notes": r.notes or "",
    }
