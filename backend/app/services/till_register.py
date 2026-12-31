# -*- coding: utf-8 -*-
"""The daily cash book a counter actually keeps, one row per shop per day.

WHY THIS EXISTS, IN THE WORDS IT WAS ASKED IN

"They make purchases and their daily expenses like food and transport and
then what happens is that they get variances in their cashup/cash-office,
because they would have used some money for expenses that have not been
recorded."

The recording was never the missing part - `PettyCash` has carried a shift, a
branch, a category and whether a receipt was seen since it was written, and
`cashup.petty_cash_total` already nets it into what the drawer should hold.
What was missing was that `cash.petty` was held by the administrator and the
manager alone, so the person actually spending the money could not write it
down. The money left the drawer either way; only the record was optional.

WHAT A ROW IS

The shape is the pharmacy's own, taken from the sheet they keep by hand:

    Date | Branch | Cash USD | Swipe & Eco USD | Swipe & Eco ZWG |
    Daily Expense | Cash on Hand (Cash - Expense)

Three things about it are decisions rather than transcription:

**Cash on hand is CASH minus EXPENSE, and swipe and eco are not in it.** A
card payment and a wallet transfer never reach the drawer, so subtracting an
expense from them would be subtracting real money from money that is not
there. The sheet they keep already does it this way; this says why.

**"Swipe & Eco" is card AND mobile money together**, because that is the
question being asked - what was taken that was not notes - and the two arrive
on the same bank statement line often enough that splitting them helps
nobody at this level. The cash-up sheet still splits them.

**An expense is money OUT.** `PettyCash.amount` is signed - negative is out,
positive is a top-up - so the expense column is the negative side only, and a
float put back into the tin is not an expense that day.

THE SHOPS ARE THE READER'S OWN. Every query here is branch-filtered through
`branch_scope`, so a counter reads its own book and a group reads the group.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import branch_scope
from ..models import Branch, PettyCash, Sale, SaleTender
from .cashup import what_reached_the_drawer

#: What the sheet calls "Swipe & Eco": everything taken that was not notes
#: and not a claim on a funder.
SWIPE_AND_ECO = ("card", "mobile_money")

#: The money a pharmacy in this jurisdiction actually keeps a book in.
#: Read off the rates rather than hard-coded, with these as the order.
PREFERRED = ("USD", "ZWG")


def _branches(db: Session) -> list[Branch]:
    """The shops this reader may see, in a stable order."""
    allowed = branch_scope.visible_branch_ids()
    q = db.query(Branch).filter(Branch.active.is_(True))
    if allowed is not None:
        q = q.filter(Branch.id.in_(allowed))
    return q.order_by(Branch.id).all()


def book(db: Session, *, since: dt.date, until: dt.date,
         branch_id: int = 0) -> dict:
    """One row per shop per trading day, plus the totals line.

    A day a shop took nothing AND spent nothing is left out rather than
    carried as a row of noughts: the sheet is read to find a day, and forty
    empty rows between the days that happened is how somebody stops reading
    it. A day with an expense and no takings IS kept - that is exactly the
    day worth seeing.
    """
    shops = _branches(db)
    if branch_id:
        shops = [b for b in shops if b.id == branch_id]
    if not shops:
        return {"rows": [], "totals": _empty_totals(), "branches": []}
    ids = [b.id for b in shops]
    named = {b.id: b for b in shops}

    # ---- what came in, per day, per shop, per method, per currency -------
    #
    # Grouped in the database rather than walked in Python: a month of four
    # shops is tens of thousands of tenders, and `takings_by_currency` loads
    # every sale with its tenders to answer the same question.
    taken: dict[tuple[dt.date, int], dict] = {}
    rows = (
        db.query(
            func.date(Sale.created_at).label("day"),
            Sale.branch_id,
            SaleTender.method,
            SaleTender.currency_code,
            func.sum(SaleTender.amount).label("amount"),
        )
        .join(SaleTender, SaleTender.sale_id == Sale.id)
        .filter(Sale.branch_id.in_(ids))
        .filter(func.date(Sale.created_at) >= since)
        .filter(func.date(Sale.created_at) <= until)
        # A VOID OR CREDITED SALE IS NOT TAKINGS. Both words mean cancelled
        # and reading only one of them drops the other silently.
        .filter(~Sale.status.in_(("void", "credited")))
        .group_by("day", Sale.branch_id, SaleTender.method,
                  SaleTender.currency_code)
        .all()
    )
    for day, branch, method, code, amount in rows:
        _put(taken, _as_date(day), branch, method, code, amount)

    # ---- AND THE SALES THAT HAVE NO TENDER ROWS AT ALL -------------------
    #
    # TAKINGS LIVE IN TWO PLACES. A sale settled through the single-amount
    # path - one cash figure or one card swipe, which is most of them -
    # writes no `SaleTender` row and carries the figure on itself. Summing
    # tenders alone therefore reports a fraction of the day: on the
    # development database it is ALL of it, 13,228 sales and not one tender
    # row, and at the live pharmacy it is every sale imported from the system
    # they moved off.
    #
    # `what_reached_the_drawer` is the cash-up's own expression for this and
    # is imported rather than rewritten: it knows that a claimed sale put
    # only the patient's share in the drawer, which is the difference between
    # a correct sheet and accusing a cashier of being 133.00 short.
    untendered = (
        db.query(
            func.date(Sale.created_at).label("day"),
            Sale.branch_id,
            Sale.payment_method,
            func.sum(what_reached_the_drawer()).label("amount"),
        )
        .filter(Sale.branch_id.in_(ids))
        .filter(func.date(Sale.created_at) >= since)
        .filter(func.date(Sale.created_at) <= until)
        .filter(~Sale.status.in_(("void", "credited")))
        .filter(~Sale.tenders.any())
        .group_by("day", Sale.branch_id, Sale.payment_method)
        .all()
    )
    for day, branch, method, amount in untendered:
        # No tender row means no currency was ever recorded against it, and
        # the base currency is the only honest reading of that.
        _put(taken, _as_date(day), branch, method or "cash",
             _base_code(), amount)

    # ---- what went out of the tin ---------------------------------------
    spent = (
        db.query(
            func.date(PettyCash.created_at).label("day"),
            PettyCash.branch_id,
            PettyCash.currency_code,
            func.sum(PettyCash.amount).label("amount"),
        )
        .filter(PettyCash.branch_id.in_(ids))
        .filter(func.date(PettyCash.created_at) >= since)
        .filter(func.date(PettyCash.created_at) <= until)
        # THE NEGATIVE SIDE, AND THE REVERSALS THAT CANCEL IT.
        #
        # `amount < 0` on its own is right about a float top-up - money put
        # back into the tin is not an expense - and wrong about a reversal,
        # which is a payout being taken back. Left out, a payout somebody
        # reversed went on being counted as spent and cash on hand was
        # short by it for ever. `reverses_id` is what tells the two
        # positives apart; a form of words in `reference` could not.
        .filter(or_(PettyCash.amount < 0,
                    PettyCash.reverses_id.isnot(None)))
        .group_by("day", PettyCash.branch_id, PettyCash.currency_code)
        .all()
    )
    for day, branch, code, amount in spent:
        day = _as_date(day)
        cell = taken.setdefault((day, branch), _blank())
        code = (code or "USD").upper()
        cell["expense"][code] = round(
            cell["expense"].get(code, 0.0) + abs(float(amount or 0)), 2)

    out = []
    for (day, branch), cell in sorted(taken.items(),
                                      key=lambda kv: (kv[0][0], kv[0][1])):
        shop = named.get(branch)
        cash_usd = cell["cash"].get("USD", 0.0)
        expense = cell["expense"].get("USD", 0.0)
        out.append({
            "date": day.isoformat(),
            "branch_id": branch,
            "branch": shop.name if shop else "",
            "branch_code": (shop.code if shop else "") or "",
            "cash_usd": cash_usd,
            "cash_zwg": cell["cash"].get("ZWG", 0.0),
            "swipe_eco_usd": cell["swipe"].get("USD", 0.0),
            "swipe_eco_zwg": cell["swipe"].get("ZWG", 0.0),
            "expense_usd": expense,
            # THE SHEET'S OWN ARITHMETIC. Notes in, notes out, what is left.
            "cash_on_hand": round(cash_usd - expense, 2),
        })

    return {"rows": out, "totals": _totals(out),
            "branches": [{"id": b.id, "name": b.name, "code": b.code or ""}
                         for b in shops]}


def _base_code() -> str:
    from . import currency
    return currency.base_code()


def _put(taken: dict, day, branch: int, method: str, code: str, amount) -> None:
    """One figure into the right column of one shop's day."""
    cell = taken.setdefault((day, branch), _blank())
    value = round(float(amount or 0), 2)
    code = (code or "").upper() or "USD"
    if method == "cash":
        # NET OF CHANGE, which is already in the sum: change is stored as a
        # negative tender in the currency it was handed back in, and
        # `what_reached_the_drawer` takes it off the untendered side.
        where = "cash"
    elif method in SWIPE_AND_ECO:
        where = "swipe"
    else:
        where = "other"
    cell[where][code] = round(cell[where].get(code, 0.0) + value, 2)


def _blank() -> dict:
    return {"cash": {}, "swipe": {}, "other": {}, "expense": {}}


def _empty_totals() -> dict:
    return {k: 0.0 for k in ("cash_usd", "cash_zwg", "swipe_eco_usd",
                             "swipe_eco_zwg", "expense_usd", "cash_on_hand")}


def _totals(rows: list[dict]) -> dict:
    out = _empty_totals()
    for row in rows:
        for key in out:
            out[key] = round(out[key] + row.get(key, 0.0), 2)
    return out


def _as_date(value) -> dt.date:
    """SQLite hands back a string where Postgres hands back a date."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value)[:10])
