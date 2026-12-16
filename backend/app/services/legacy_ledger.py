"""Read a Propharm debtors transaction report and keep it as history.

WHAT THE FILE IS

One account per file. A header block naming the account number, the
surname, the balance brought forward and the total due; then a two-line
column header; then the transactions, NEWEST FIRST, each followed by its
item lines.

    Date                 Inv Ref   Trancd  InvGross  InvDisc  InvNett  Cumulative
                         Item Code Item Description  Qty  Item Gross  Disc%  Item Nett

A transaction row carries a date in the first column; an item row does not.
That is the only thing separating them, so it is what this reads.

WHAT IT REFUSES TO DO

It does not touch the balance. `AccountOpeningBalance` stays the authority
for what is owed and how it is aged - those figures were aged by the
software that raised the bills, and recomputing them from an import would
call a two-year-old debt current. These rows explain the figure; they never
restate it.

It does not match item codes into this pharmacy's catalogue. The old
system's codes are its own, and a code that happens to collide would put
the wrong medicine on a document going to a customer.
"""
from __future__ import annotations

from datetime import datetime

#: The report prints these, and they mean different directions.
PAYMENT_KINDS = {"PMT", "CRN", "RCT", "PAY"}


def _number(raw) -> float:
    if raw is None:
        return 0.0
    try:
        return float(str(raw).replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def _when(raw) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw
    said = str(raw).strip()
    # The report writes 16/12/2026 07:35:19, and sometimes the date alone.
    for shape in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
                  "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(said, shape)
        except ValueError:
            continue
    return None


def read(rows: list[tuple]) -> dict:
    """Parse the sheet's rows into an account and its transactions.

    `rows` is every row of the first sheet, as values.
    """
    said = {"account_number": "", "name": "", "brought_forward": 0.0,
            "total_due": 0.0, "transactions": []}
    cells = [["" if c is None else str(c).strip() for c in (r or ())]
             for r in rows]

    def at(row: list[str], i: int) -> str:
        return row[i] if i < len(row) else ""

    body_from = 0
    for i, row in enumerate(cells):
        first = at(row, 0).lower()
        rest = next((c for c in row[1:] if c), "")
        if first == "account no":
            said["account_number"] = rest
        elif first == "surname":
            said["name"] = rest
        elif first.startswith("bal bf"):
            said["brought_forward"] = _number(rest)
        elif first.startswith("total due"):
            said["total_due"] = _number(rest)
        elif first == "date" and at(row, 1).lower().startswith("inv"):
            # The two-line column header. Everything after it is the body.
            body_from = i + 2
            break

    current: dict | None = None
    for row in cells[body_from:]:
        if not any(row):
            continue
        when = _when(at(row, 0))
        if at(row, 0) and when is None:
            # A TOTAL line, or a page header on a long report. Not a
            # transaction, and reading it as one would invent a bill.
            current = None
            continue
        if when is not None:
            kind = (at(row, 2) or "INV").upper()
            net = _number(at(row, 5))
            current = {
                "kind": kind,
                "reference": at(row, 1),
                "happened_at": when,
                "gross": _number(at(row, 3)),
                "discount": _number(at(row, 4)),
                # A PAYMENT REDUCES THE DEBT. The report prints it positive
                # in its own column, and a statement that listed it that way
                # would show money taken off as money owed.
                "net": -abs(net) if kind in PAYMENT_KINDS else net,
                "running": _number(at(row, 6)),
                "lines": [],
            }
            said["transactions"].append(current)
            continue
        if current is None:
            continue
        code, what = at(row, 1), at(row, 2)
        if not code and not what:
            continue
        current["lines"].append({
            "item_code": code[:60],
            "description": what[:240],
            "quantity": _number(at(row, 3)),
            "gross": _number(at(row, 4)),
            "discount_percent": _number(at(row, 5)),
            "net": _number(at(row, 6)),
        })
    return said
