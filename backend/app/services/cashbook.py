# -*- coding: utf-8 -*-
"""Every movement of cash, in order, with the balance after each one.

THE SHEET THIS REPLACES

CareXpress keep a "CASH BOOK SCHEDULE" by hand: a date, what it was, a
reference, what went out, what came in, and the balance after it. The rows
are cash-ups coming in and salaries, purchases and deposits going out. Asked
for as "a cashbook in the accounting module, that tracks all cash".

WHAT COUNTS AS CASH HERE, AND WHAT DELIBERATELY DOES NOT

Only money that was actually in a drawer or a tin. A card payment and a
wallet transfer never touch it - they arrive in the bank - so including them
would produce a "cash balance" nobody can count against the notes in front of
them, which is the one thing this schedule is for. The same rule the day book
follows, and the same reason.

FOUR SOURCES, AND WHY EACH IS A SEPARATE QUERY

  cash-ups        what a till took in notes, per shop per day. Read through
                  `till_register`, so the cashbook and the day book cannot
                  disagree about what a day took - they are the same figures
                  or they are a bug.
  petty cash      money out of the tin, which is `PettyCash` and is already
                  netted into what a drawer should hold.
  expenses        an `Expense` the pharmacy paid in cash: salaries, a
                  purchase, a deposit. Those the sheet shows going out.
  supplier        a `SupplierPayment` whose method is cash.
  payments

A PHARMACY THAT RECORDS A PURCHASE BOTH AS PETTY CASH AND AS AN EXPENSE WILL
SEE IT TWICE, and that is the honest reading: they are two records and the
cashbook's job is to show what is recorded, not to guess which of two entries
somebody meant. The duplicate is visible in the list, which is where it can
be fixed.

THE OPENING BALANCE IS NOT STORED. It is every movement before the window,
summed. That costs one extra query and cannot drift from the rows beneath it,
which a carried-forward figure does the first time somebody backdates an
entry.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import branch_scope
from ..models import (Branch, Expense, PettyCash, Supplier, SupplierPayment)

#: What the sheet calls the money it is kept in.
BASE = "USD"


def _shops(db: Session, branch_id: int) -> list[Branch]:
    allowed = branch_scope.visible_branch_ids()
    q = db.query(Branch).filter(Branch.active.is_(True))
    if allowed is not None:
        q = q.filter(Branch.id.in_(allowed))
    if branch_id:
        q = q.filter(Branch.id == branch_id)
    return q.order_by(Branch.id).all()


def _cash_in(db: Session, *, since: dt.date, until: dt.date,
             branch_id: int) -> list[dict]:
    """What the tills took in notes, per shop per day.

    Through `till_register` rather than its own SQL: two readings of "what
    did this day take in cash" is two answers the first time one of them is
    corrected, and the day book's reading already knows that a sale with no
    tender rows carries its figure on itself.
    """
    from . import till_register

    book = till_register.book(db, since=since, until=until,
                              branch_id=branch_id)
    out = []
    for row in book["rows"]:
        if not row["cash_usd"]:
            continue
        out.append({
            "on": dt.date.fromisoformat(row["date"]),
            "what": f"Cash-up {row['date']}",
            "reference": row["branch_code"] or row["branch"],
            "branch": row["branch"],
            "received": row["cash_usd"],
            "disbursed": 0.0,
            "kind": "cash-up",
        })
    return out


def _cash_out(db: Session, *, since: dt.date, until: dt.date,
              branch_id: int) -> list[dict]:
    shops = _shops(db, branch_id)
    ids = [b.id for b in shops]
    named = {b.id: b for b in shops}
    if not ids:
        return []
    out: list[dict] = []

    # ---- the tin -----------------------------------------------------
    rows = (db.query(PettyCash)
            .filter(PettyCash.branch_id.in_(ids))
            .filter(func.date(PettyCash.created_at) >= since)
            .filter(func.date(PettyCash.created_at) <= until)
            .all())
    for row in rows:
        amount = float(row.amount or 0)
        if not amount:
            continue
        shop = named.get(row.branch_id)
        out.append({
            "on": (row.created_at.date() if row.created_at else since),
            "what": (row.description or row.category or "Petty cash").strip(),
            "reference": (row.reference or row.category or "").strip(),
            "branch": shop.name if shop else "",
            # A FLOAT PUT BACK IS CASH COMING IN, not a negative payment.
            # The sheet has two columns and every row belongs in one.
            "received": amount if amount > 0 else 0.0,
            "disbursed": -amount if amount < 0 else 0.0,
            "kind": "petty cash",
        })

    # ---- expenses settled in cash ------------------------------------
    paid_cash = (db.query(Expense)
                 .filter(Expense.spent_on >= since, Expense.spent_on <= until)
                 .filter(func.lower(func.coalesce(Expense.paid_how, "")) == "cash")
                 .filter(func.lower(func.coalesce(Expense.status, "")) != "void")
                 .all())
    for row in paid_cash:
        if row.branch_id and row.branch_id not in ids:
            continue
        shop = named.get(row.branch_id)
        out.append({
            "on": row.spent_on or since,
            "what": (row.description or row.account_code or "Expense").strip(),
            "reference": (row.reference_number or row.reference or "").strip(),
            "branch": shop.name if shop else "",
            "received": 0.0,
            "disbursed": round(float(row.amount or 0), 2),
            "kind": "expense",
        })

    # ---- suppliers paid over the counter -----------------------------
    supplier_cash = (db.query(SupplierPayment)
                     .filter(SupplierPayment.paid_on >= since,
                             SupplierPayment.paid_on <= until)
                     .filter(func.lower(
                         func.coalesce(SupplierPayment.method, "")) == "cash")
                     .all())
    for row in supplier_cash:
        who = db.get(Supplier, row.supplier_id)
        out.append({
            "on": row.paid_on or since,
            "what": f"Paid {who.name if who else 'a supplier'}",
            "reference": (row.reference or "").strip(),
            "branch": "",
            "received": 0.0,
            "disbursed": round(float(row.amount or 0), 2),
            "kind": "supplier",
        })
    return out


def _net_before(db: Session, *, before: dt.date, branch_id: int) -> float:
    """Every movement before the window, as one figure.

    Summed rather than carried forward. A stored opening balance is right
    until somebody backdates an entry, after which it is wrong and nothing
    on the page says so.
    """
    start = dt.date(2000, 1, 1)
    if before <= start:
        return 0.0
    earlier = (_cash_in(db, since=start, until=before - dt.timedelta(days=1),
                        branch_id=branch_id)
               + _cash_out(db, since=start, until=before - dt.timedelta(days=1),
                           branch_id=branch_id))
    return round(sum(r["received"] - r["disbursed"] for r in earlier), 2)


def schedule(db: Session, *, since: dt.date, until: dt.date,
             branch_id: int = 0, opening: bool = True) -> dict:
    """The cash book for a window: an opening balance, then every movement."""
    rows = (_cash_in(db, since=since, until=until, branch_id=branch_id)
            + _cash_out(db, since=since, until=until, branch_id=branch_id))
    # Date first, then money in before money out on the same day: a sheet
    # read down the balance column should not dip below nought because the
    # afternoon's payment was listed above the morning's takings.
    rows.sort(key=lambda r: (r["on"], 0 if r["received"] else 1, r["what"]))

    balance = _net_before(db, before=since, branch_id=branch_id) if opening else 0.0
    out = [{
        "on": since.isoformat(),
        "what": "Opening balance",
        "reference": "",
        "branch": "",
        "received": 0.0,
        "disbursed": 0.0,
        "balance": balance,
        "kind": "opening",
    }]
    received = disbursed = 0.0
    for row in rows:
        balance = round(balance + row["received"] - row["disbursed"], 2)
        received = round(received + row["received"], 2)
        disbursed = round(disbursed + row["disbursed"], 2)
        out.append({**row, "on": row["on"].isoformat(), "balance": balance})
    return {
        "rows": out,
        "currency": BASE,
        "since": since.isoformat(),
        "until": until.isoformat(),
        "opening": out[0]["balance"],
        "received": received,
        "disbursed": disbursed,
        "closing": balance,
    }
