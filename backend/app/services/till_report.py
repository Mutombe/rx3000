"""The X read and the Z read: what a till took, and what it owes the safe.

WHAT THESE ARE, AND WHY THEY ARE TWO THINGS

An **X read** is a question. Taken mid-shift, as often as anybody likes, it
says what has gone through this till so far and changes nothing. A supervisor
takes one before relieving a cashier, or when the drawer looks wrong.

A **Z read** is the close. Taken once, at the end of the shift, it is the
figure the cash in the bag is checked against and the number that goes in the
book. In a fiscalised country it is also what the revenue authority expects to
exist for every trading day.

The difference matters because people treat them differently: an X that shows a
shortfall starts a conversation, a Z that shows one starts a disciplinary. So
the X says plainly that it is a read and not a close, and the Z refuses to
pretend it is final while the shift is still open.

WHAT WAS ALREADY HERE

Everything except the report. `Shift` has carried the opening float, the
counted cash, the expected cash, the variance and the per-method totals since
cash-up went in, and `/api/shifts/{id}/takings` already splits the tenders by
currency. What nobody could do was get the one page a pharmacist actually
hands over at the end of a shift.

PER CURRENCY, NEVER SUMMED

A pharmacy here takes USD and ZWG in the same drawer and the two are counted
separately, banked separately and reconciled separately. Adding them produces a
figure that matches nothing anybody can count, so every total here belongs to
one currency and the report carries as many columns as the till took money in.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Sale, SaleItem, SaleTender, Shift, User

#: The tenders a report counts separately, in the order a cashier thinks of
#: them: the cash in the drawer first, because that is the only one that can be
#: miscounted, then the ones the machine or the scheme vouches for.
METHODS = ("cash", "card", "mobile_money", "medical_aid", "account", "other")


def _method_of(raw: str) -> str:
    """Which column a tender belongs in.

    Anything unrecognised lands in "other" rather than being dropped. A tender
    that falls off the report is a variance nobody can explain, which is worse
    than a column called other.
    """
    name = (raw or "").strip().lower()
    if name in METHODS:
        return name
    if name in ("mobile", "ecocash", "onemoney", "innbucks", "mobilemoney"):
        return "mobile_money"
    if name in ("scheme", "aid", "medicalaid"):
        return "medical_aid"
    if name in ("credit", "on_account", "debtor"):
        return "account"
    return "other"


def _blank_book(currency: str) -> dict:
    return {"currency": currency,
            **{m: 0.0 for m in METHODS},
            # INVOICED IS NOT TENDERED, AND THE GAP IS THE POINT.
            #
            # Measured on a real shift: 104 sales invoiced USD 5,344.61 while
            # the tenders came to 3,981.94. The missing 1,362.67 is not an
            # error — it is the schemes' share, which never passed through the
            # drawer and is a receivable. A report that silently loses it holds
            # a cashier to a number that does not add up, and a report that
            # counts it as takings asks them to find money that was never
            # there.
            "invoiced": 0.0, "tendered": 0.0, "owed": 0.0,
            "sales": 0, "items": 0, "ex_vat": 0.0, "vat": 0.0}


def read(db: Session, shift_id: int, *, kind: str = "x") -> dict | None:
    """One till's figures for one shift.

    `kind` is "x" for a mid-shift read or "z" for the close. The arithmetic is
    identical — a Z read is not a different sum, it is the same sum declared
    final — and what differs is what the report says about itself and whether
    the counted cash and the variance are included, because mid-shift there is
    nothing counted to compare against.
    """
    shift = db.get(Shift, shift_id)
    if shift is None:
        return None
    cashier = db.get(User, shift.user_id) if shift.user_id else None

    # The drawer's sales, and nothing about the clock.
    #
    # The shift was asked for AND the window, which looks like belt and braces
    # and is not: a sale the till took while the line was down is recorded when
    # the line comes back, so its `created_at` can be the next morning while
    # the money went into last night's drawer. The cash-up counts it, because
    # that is where the cash is; a window would drop it from the X and Z reads
    # of the very drawer being counted, and two screens disagreeing about one
    # drawer is worse than either of them being wrong on its own.
    sales = (db.query(Sale).filter(Sale.shift_id == shift_id).all())

    books: dict[str, dict] = {}
    voided = {"count": 0, "value": 0.0}
    refunded = {"count": 0, "value": 0.0}

    for sale in sales:
        currency = (sale.currency_code or "USD").upper()

        # A VOID NEVER COUNTS AS TAKINGS, AND IS NEVER HIDDEN EITHER.
        # Leaving voids out of the report entirely is how a cashier voids a
        # sale, pockets the cash and leaves a drawer that balances. They are
        # excluded from the totals and counted on their own line.
        if (sale.status or "").lower() == "void":
            voided["count"] += 1
            voided["value"] = round(voided["value"] + (sale.total or 0.0), 2)
            continue

        # A refund is a negative sale: it reduces the takings, because the
        # money left the drawer, and it is also reported on its own line
        # because a day of heavy refunds is a thing a manager must see.
        refund = (sale.total or 0.0) < 0

        book = books.setdefault(currency, _blank_book(currency))
        book["sales"] += 1
        book["ex_vat"] = round(book["ex_vat"] + (sale.subtotal or 0.0), 2)
        book["vat"] = round(book["vat"] + (sale.vat_amount or 0.0), 2)
        book["invoiced"] = round(book["invoiced"] + (sale.total or 0.0), 2)
        if refund:
            refunded["count"] += 1
            refunded["value"] = round(refunded["value"] + (sale.total or 0.0), 2)

        lines = (db.query(SaleItem).filter(SaleItem.sale_id == sale.id).all())
        book["items"] += sum(int(line.quantity or 0) for line in lines)

        # SPLIT PAYMENTS ARE THE NORMAL CASE HERE, not an edge one: a scheme
        # pays most of a script and the patient pays the shortfall at the till.
        # So the tenders are read where they exist and the sale's own method is
        # only a fallback for the ones recorded before tenders did.
        tenders = (db.query(SaleTender)
                   .filter(SaleTender.sale_id == sale.id).all())
        if tenders:
            for tender in tenders:
                # THE TENDER'S OWN CURRENCY, NOT THE SALE'S.
                #
                # A sale priced in USD is routinely part paid in ZWG at the
                # counter — that is the whole reason both are in the drawer.
                # Filing that tender under the sale's currency puts ZWG notes
                # in the USD column, so the USD drawer counts short by exactly
                # the amount the ZWG drawer counts over, and both cashiers are
                # wrong for a reason neither can find.
                paid_in = (tender.currency_code or currency).upper()
                drawer = books.setdefault(paid_in, _blank_book(paid_in))
                method = _method_of(tender.method)
                drawer[method] = round(drawer[method] + (tender.amount or 0.0), 2)
                drawer["tendered"] = round(
                    drawer["tendered"] + (tender.amount or 0.0), 2)
        else:
            # Recorded before tenders existed, or a sale settled one way. The
            # method on the sale is all there is, and the whole total went
            # through it.
            method = _method_of(sale.payment_method)
            book[method] = round(book[method] + (sale.total or 0.0), 2)
            book["tendered"] = round(book["tendered"] + (sale.total or 0.0), 2)

    for book in books.values():
        # What was invoiced and never reached the drawer. Rounded last, so a
        # hundred small roundings cannot invent a cent of variance.
        book["owed"] = round(book["invoiced"] - book["tendered"], 2)

    ordered = sorted(books.values(), key=lambda b: -abs(b["invoiced"]))

    out = {
        "kind": kind,
        "shift_id": shift.id,
        "till_no": shift.till_no or "",
        "cashier": cashier.username if cashier is not None else "not recorded",
        "opened_at": shift.opened_at.isoformat() if shift.opened_at else None,
        "closed_at": shift.closed_at.isoformat() if shift.closed_at else None,
        "taken_at": datetime.utcnow().isoformat(),
        "status": shift.status or "open",
        "books": ordered,
        "voided": voided,
        "refunded": refunded,
        # NOT `or 0`. This sheet is what goes in the book and what a dispute
        # is argued from, so a float nobody counted is printed as uncounted,
        # not as an empty drawer.
        "opening_float": (round(float(shift.opening_float), 2)
                          if shift.opening_float is not None else None),
        "float_counted": shift.opening_float is not None,
        # SAID, NOT SHOWN AS A GAP. A shift still open has nothing counted to
        # compare against, and printing a variance of zero against an uncounted
        # drawer is a lie the report tells itself.
        "counted": None,
        "expected": None,
        "variance": None,
        "says": "",
    }

    if kind == "z":
        # The count itself is a real observation and is always reported. The
        # other two are a comparison, and there is nothing to compare against
        # where the opening balance was never established.
        if shift.counted_cash is not None:
            out["counted"] = round(float(shift.counted_cash), 2)
        if shift.expected_cash is not None:
            out["expected"] = round(float(shift.expected_cash), 2)
        if shift.variance is not None:
            out["variance"] = round(float(shift.variance), 2)

    out["says"] = _says(out)
    return out


def _says(report: dict) -> str:
    """The report in one sentence, for somebody who reads nothing else."""
    if not report["books"]:
        return ("Nothing went through this till during the shift, so there is "
                "no reading to take.")

    money = "; ".join(
        f"{b['currency']} {b['tendered']:,.2f} taken over {b['sales']} "
        f"sale{'' if b['sales'] == 1 else 's'}"
        + (f", with {b['owed']:,.2f} invoiced and owed" if b["owed"] else "")
        for b in report["books"])

    if report["kind"] == "x":
        tail = ("This is a reading, not a close: the shift is still open and "
                "these figures will move.")
    elif report["status"] != "closed":
        tail = ("This shift has not been closed, so the counted cash and the "
                "variance are not final.")
    elif report["variance"] is None:
        # Said before the figures, because somebody reading only this line has
        # to know the drawer was not checked. The old code let this fall to the
        # branch below and printed "counted to exactly what was expected" on a
        # closed Z read where nobody had established an opening balance.
        counted = report["counted"]
        tail = ("The drawer held "
                f"{counted:,.2f} at the close and that is recorded, but it "
                "cannot be checked: nobody counted the float when this run "
                "began, so there is no opening balance to compare against."
                if counted is not None else
                "This drawer was not counted, so there is nothing to check.")
    elif report["variance"]:
        over = report["variance"] > 0
        tail = (f"The drawer is {'over' if over else 'short'} by "
                f"{abs(report['variance']):,.2f} against what was expected.")
    else:
        tail = "The drawer counted to exactly what was expected."

    extra = ""
    if report["voided"]["count"]:
        extra = (f" {report['voided']['count']} sale"
                 f"{'' if report['voided']['count'] == 1 else 's'} "
                 f"worth {report['voided']['value']:,.2f} were voided and are "
                 f"not in these totals.")
    return f"{money}. {tail}{extra}"
