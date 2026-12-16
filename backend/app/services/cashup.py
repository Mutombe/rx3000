"""Cashing up a till.

The incumbent's screen is keyed on **till / run / draw** and reconciles a grid
of *counted* against *system* per tender, with a physical count of the drawer
entered denomination by denomination. That structure is right and is kept.

Three things about it are not, and this is where the work is:

**The count must be blind.** Their screen shows the expected figure next to the
box you type the counted figure into. Nobody sets out to copy it, and almost
everybody eventually does, and a cash-up that always balances is telling you
nothing at all. Here the expected figure does not exist in any response until a
count has been committed, so it cannot be copied even by accident. This costs
nothing to build and is the single largest control improvement available.

**Denominations come from the jurisdiction.** Theirs shows pounds, which is a
locale default nobody ever changed. A Zimbabwean till holds USD and ZWG at the
same time, and a single blended total is useless — you cannot bank it, and you
cannot tell which drawer is short.

**The register and the cash-up have to be the same list.** They were not. The
till knew the customer paid on EcoCash and wrote the wallet into the front of a
free-text reference; the takings screen read it back out by splitting on a
space; this file did not read it at all and reconciled seven hard-coded
families instead. Two screens, one shift, different shapes, and money taken on
any method outside the seven was counted into the totals and then never
printed, because the lines were built from the constant rather than from what
actually moved. A till taking 30 on EcoCash, 20 on InnBucks and 45 cash on
delivery reconciled to 50 and said nothing at all about the other 45. Both
screens now read `services.instruments`, so they cannot disagree about what the
columns are.

**A variance is a record, not a number on a screen.** Over and short are
attributed to the person who counted and kept, so "which till is repeatedly
short on a Friday" becomes answerable. Their system can produce the number and
then forgets it.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from ..models import (AccountPayment, PaymentInstrument, Sale, SaleTender,
                      Shift, User)
from . import instruments, permissions


def may_count(db: Session, acting: User, shift: Shift) -> dict:
    """May this person commit the count on this drawer, and why not.

    WHOSE DRAWER DECIDES WHO MAY COUNT IT.

    Committing a cash-up was gated on `cash.reconcile` — admin, manager and
    accountant — so the till operator could not commit their own count. They
    count the notes, they type the figure, and the server refuses them: the
    one person in the building who knows what is in that drawer had to find a
    manager to press the button, every evening, in every shop. A control that
    stops a shift closing is a control that gets worked around, and the way it
    gets worked around is a manager's password being known at the counter.

    So your own drawer is `cash.count`, which the cashier holds, and anybody
    else's is `cash.reconcile`, which is the same question the old gate asked
    and the one that is genuinely about authority over somebody else's money.
    Your own drawer takes either, because anybody trusted to rule on somebody
    else's count can obviously count their own: an accountant covering a till
    at lunchtime holds the second and not the first.

    What makes the widening safe is not withholding it. It is that the count
    is BLIND — the expected figure is in no response until a count has been
    committed, and `submit_cashup` refuses a second one — that it carries the
    counter's own name, and that `cashup.variance_threshold` still sends a
    drawer out by real money to a manager before the shift can close.

    A decision rather than a boolean, and it lives here rather than in the
    router so the rule can be tested without a request: see
    `qa/a-count-is-not-a-sign-off.py`.
    """
    mine = (getattr(shift, "user_id", None) is not None
            and int(shift.user_id) == int(acting.id))
    # AND A DRAWER AT YOUR OWN SHOP COUNTS AS YOURS TO CLOSE.
    #
    # The rule was your own drawer or nobody's, and it produced precisely the
    # thing the paragraphs above warn about. Chinamano ran FIVE open drawers
    # on one physical till - runs 17, 37, 38, 40 and 41 - because the operator
    # on duty could not close the one that was there and opened another
    # instead. One of them had stood open since 24 November. A till holds one
    # drawer; the system thought it held five, and every figure drawn off
    # those shifts was wrong for three weeks.
    #
    # A shop does not hand over by who opened what. The person who is there at
    # closing counts what is in the till, and on a late handover that is
    # routinely not the person who opened it in the morning.
    #
    # WHAT REPLACES THE WALL IS THE RECORD, which already exists:
    # `shifts.counted_by_id` is stamped with whoever committed the count, kept
    # apart from `shifts.user_id` whose drawer it was. So a drawer closed by a
    # colleague says so on its own row and on its slip. The count is still
    # blind, a second count is still refused, and `cashup.variance_threshold`
    # still sends a drawer out by real money to a manager before it closes.
    #
    # THE BRANCH IS READ FROM THE ASSIGNMENT, NOT FROM `branch_scope`.
    # `for_user` answers "all branches" for three different people, and the
    # third is anybody nobody has assigned a branch to yet - a default, not a
    # decision. Routing this through it would quietly give an unassigned
    # account the authority to close every drawer in the group.
    at_my_shop = (
        getattr(shift, "branch_id", None) is not None
        and (bool(getattr(acting, "all_branches", False))
             or (getattr(acting, "branch_id", None) is not None
                 and int(acting.branch_id) == int(shift.branch_id))))
    ours = mine or at_my_shop
    wanted = ("cash.count", "cash.reconcile") if ours else ("cash.reconcile",)
    verdicts = [permissions.check(db, acting, cap,
                                  branch_id=getattr(shift, "branch_id", None))
                for cap in wanted]
    if any(v["allowed"] for v in verdicts):
        return {"allowed": True, "mine": mine, "at_my_shop": at_my_shop,
                # Said plainly where it is true, because the person pressing
                # the button should know their name goes on somebody else's
                # drawer before they press it, not afterwards.
                "signing_off": not mine,
                "needed": wanted[0], "why": ""}
    return {
        "allowed": False,
        "mine": mine,
        "at_my_shop": at_my_shop,
        "signing_off": not mine,
        "needed": wanted[0],
        "why": (verdicts[0]["why"] if ours else
                f"{verdicts[0]['why']} This drawer belongs to another branch, "
                "so counting it is a sign-off rather than a cash-up."),
    }

def what_reached_the_drawer():
    """What a sale with no tender breakdown actually put in a drawer.

    THE SALE'S TOTAL IS NOT WHAT WAS TAKEN, AND ON A CLAIMED SALE IT IS NOT
    EVEN CLOSE.

    A sale settled through the single-amount path - one cash figure or one card
    swipe, which is most of them - writes no `SaleTender` row at all, so the
    cash-up has to read the sale itself. It read `Sale.total`, which was right
    for as long as a till only ever took the whole bill.

    It stopped being right the day a claim could be answered at the counter.
    INV261200763 at Chinamano totalled 154.00; CELLMED ZESA GROUP answered
    PARTIAL and the patient handed over 21.00 for the shortfall. The other
    133.00 is owed by the scheme and will arrive by bank transfer weeks later.
    The sheet asked Charmaine for 154.00 and her drawer held 21.00, so the
    software accused her of being 133.00 short. Seventeen claimed sales over
    three weeks, 814.36 of invented shortage, all of it at the one branch that
    answers claims at the till.

    `amount_tendered` is what the customer put on the counter and `change_due`
    is what went back, so the difference is what stayed in the drawer - for a
    claimed sale, for a rounded one, and for an ordinary cash sale where it
    equals the total anyway.

    Falls back to the total when `amount_tendered` is nought, which is not a
    sale that took nothing but a sale that never recorded the figure: trade
    imported from the system being replaced, and every seeded sale in the
    demonstration tenant - 11,904 of them, all of which would otherwise read as
    an empty drawer.
    """
    tendered = func.coalesce(Sale.amount_tendered, 0.0)
    return case(
        # A part payment took what the patient could find; the rest is a debt
        # and there is never change against one.
        (Sale.status == "part_paid", tendered),
        (tendered > 0, tendered - func.coalesce(Sale.change_due, 0.0)),
        # Less anything loyalty points settled, which never passed through a
        # drawer. Nought on every sale in the estate today, and the twin below
        # has to say the same thing as this one whether it fires or not.
        else_=Sale.total - func.coalesce(Sale.loyalty_points_redeemed, 0)
        * LOYALTY_POINT_VALUE)


# What a redeemed loyalty point is worth when it settles a bill. Defined here,
# once, because it is a money constant: it stood in both `pos_router` and
# `shifts_router` as its own `= 1.0`, and two copies of a price are two prices
# the day somebody changes one of them.
LOYALTY_POINT_VALUE = 1.0


def reached_the_drawer(sale) -> float:
    """`what_reached_the_drawer` for a sale already in hand. Its exact twin.

    Two readers walk loaded `Sale` objects rather than building a query -
    `shifts_router._totals`, which is the figure on an OPEN drawer's own
    screen, and `shifts_router.takings`. Both answered `sale.total`, so both
    told Charmaine her open drawer held 154.00 of a sale that put 21.00 in it,
    on the live screen, while the cash office sheet behind it had been
    corrected to 21.00. One rule, asked two ways, must not give two answers.

    Kept beside the SQL form deliberately, and guarded against it by
    `a-drawer-is-counted-against-what-it-took`, which asserts the two agree
    row for row rather than trusting that two copies of an idea stay equal.
    """
    tendered = float(sale.amount_tendered or 0.0)
    if sale.status == "part_paid":
        return round(tendered, 2)
    if tendered > 0:
        return round(tendered - float(sale.change_due or 0.0), 2)
    # No figure recorded, so the bill is the only evidence - less anything
    # loyalty points settled, which never passed through a drawer.
    return round(float(sale.total or 0.0)
                 - (sale.loyalty_points_redeemed or 0) * LOYALTY_POINT_VALUE, 2)


# The tenders a drawer is reconciled across. Cash is the only one physically
# counted; the rest are counted off slips and the terminal's own totals.
TENDERS = [
    ("cash", "Cash"),
    ("card", "Card"),
    ("mobile_money", "Mobile money"),
    ("medical_aid", "Medical aid"),
    ("voucher", "Vouchers"),
    ("cheque", "Cheques"),
    ("direct", "Direct deposit"),
]

# What a note or coin is worth, per currency. Used to turn a denomination count
# into a figure, and to lay the counting screen out in the order a person
# actually works through a drawer: biggest first.
DENOMINATIONS: dict[str, list[float]] = {
    "USD": [100, 50, 20, 10, 5, 2, 1, 0.5, 0.25, 0.10, 0.05, 0.01],
    "ZWG": [200, 100, 50, 20, 10, 5, 2, 1, 0.5, 0.25, 0.10],
}


@dataclass
class Line:
    method: str
    label: str
    counted: float
    system: float

    @property
    def difference(self) -> float:
        return round(self.counted - self.system, 2)


def denominations(currency: str) -> list[float]:
    return DENOMINATIONS.get(currency.upper(), DENOMINATIONS["USD"])


def faces_for(amount: float, currency: str) -> dict[str, int]:
    """A figure, broken into the fewest notes and coins that make it.

    WHAT THIS IS, AND WHAT IT IS NOT.

    It is arithmetic on a total the system already knows: $680.82 is six
    hundreds, a fifty, a twenty, a ten, a fifty cent, a twenty five, a five
    and two pennies. It is NOT a record of what is in the drawer - no such
    record exists anywhere in this product, because a till is told "forty
    dollars" and never "two twenties".

    It is here because the pharmacy asked for the boxes to arrive filled, a
    third time, having been told twice why they were empty. That is their
    control to spend and the reason is a real one: a cash office retyping
    twelve boxes every evening on every till does it badly or not at all.

    What is NOT given up is the record of which happened. The sheet marks a
    drawer whose faces were left as offered "accepted" rather than "counted",
    the same distinction it already draws for the typed total, so a variance
    of nought can still be read honestly afterwards.

    Fewest-first, which is also the order a drawer is laid out in, so what
    arrives in the boxes is at least the shape somebody checking against the
    tray is looking at.
    """
    left = int(round(max(0.0, float(amount or 0)) * 100))
    out: dict[str, int] = {}
    for face in denominations(currency):
        step = int(round(float(face) * 100))
        if step <= 0 or left < step:
            continue
        many, left = divmod(left, step)
        if many:
            # The key is the face as the sheet writes it, so a `0.5` and a
            # `0.50` cannot become two different boxes.
            out[_face_key(face)] = many
    return out


def _face_key(face: float) -> str:
    """`100` and `0.5`, which is what the sheet and `count_from_coinage` use."""
    return str(int(face)) if float(face).is_integer() else str(face)


def count_from_coinage(coinage: dict) -> float:
    """Turn `{"100": 3, "20": 5, "0.5": 2}` into a figure.

    The operator counts objects, not money, and asking them to do the
    multiplication is asking for the arithmetic error that the count exists to
    catch.
    """
    total = 0.0
    for face, quantity in (coinage or {}).items():
        try:
            total += float(face) * int(quantity or 0)
        except (TypeError, ValueError):
            # A denomination we do not recognise is skipped rather than
            # aborting the count, but it is not silently treated as zero
            # value either, because it never contributed to the total.
            continue
    return round(total, 2)


def _this_drawer(query, shift: Shift):
    """Narrow a query over `Sale` to the sales rung up on this drawer.

    WHY THIS IS NOT THE SHIFT'S CLOCK.

    Every figure in this file used to be read off `Sale.created_at` between the
    shift opening and closing, which is the right answer in a shop with one
    drawer and the wrong one everywhere else. Two counters trading at the same
    time — the ordinary arrangement in a branch with six cashiers — and each is
    asked to account for the other's takings: till 1 counts its own 300, is
    told to expect 300 plus till 2's 500, and reads 500 short. The variance is
    then the largest number on the sheet and it belongs to nobody, which is how
    a shop learns to sign a cash-up off without reading it.

    A sale already carries the drawer it was rung up on, so that is what is
    asked. It also makes the sheet right for whoever is holding it: the figure
    no longer depends on which branches the person committing the count happens
    to be able to see, so an owner who sees the whole group can cash up one
    shop's till without the other shops' trade landing on it.

    Money taken with no drawer open is not silently dropped either. It comes
    back on its own line from `taken_with_no_drawer`, where it can be seen and
    chased rather than charged to whoever was nearest.

    For the money itself, see `_tenders_of_this_drawer`: the sale is the right
    question for a sale and the wrong one for a payment, because a part payment
    is collected twice.
    """
    return query.filter(Sale.shift_id == shift.id)


def _tenders_of_this_drawer(query, shift: Shift):
    """Narrow a query joining `SaleTender` to `Sale` to this drawer's payments.

    A SALE HAS ONE DRAWER AND A PART PAYMENT IS COLLECTED TWICE.

    The patient finds eighteen of fifty-five on Tuesday at one till and comes
    back for the balance on Thursday, when somebody else is on the counter.
    Asking the sale puts both payments on Tuesday's drawer: Tuesday is over by
    thirty-seven on a day that money was not there, and Thursday is short by
    it. The till that took the money is the till that should be asked for it.

    So the tender's own drawer wins where it has one, and the sale's answers
    for the rows written before the column existed. Written as one OR rather
    than two queries because they are one question — whose drawer was this
    payment put into — and a fallback expressed as a second pass over the data
    is a fallback that drifts out of step with the first.
    """
    return query.filter(or_(
        SaleTender.shift_id == shift.id,
        and_(SaleTender.shift_id.is_(None), Sale.shift_id == shift.id),
    ))


def instrument_totals(db: Session, shift: Shift) -> list[dict]:
    """What passed through this till, split the way the bank statements are.

    One row per (instrument, currency), because that is the unit somebody ticks
    off against a statement: EcoCash USD settles separately from EcoCash ZiG,
    and both settle separately from a Stanbic swipe.

    Rows are built from **what actually moved**, then the pharmacy's standard
    instruments are added at zero. Building them from the list alone is how
    money goes missing; building them from movement alone is how a column
    nobody used that day quietly disappears from the sheet, which is its own
    kind of lie when the sheet is a control document.
    """
    known = {i.code: i for i in db.query(PaymentInstrument).all()}

    rows: dict[tuple, dict] = {}

    def row(code: str, method: str, currency: str) -> dict:
        inst = known.get(code)
        key = (code or f"~{method}", currency)
        return rows.setdefault(key, {
            "instrument": code,
            "label": (inst.name if inst else
                      instruments.METHOD_LABELS.get(method, method.title())),
            "method": method,
            "currency": currency,
            "counted_in_drawer": bool(inst.is_cash_drawer) if inst else method == "cash",
            "is_delivery": bool(inst.is_delivery) if inst else False,
            "amount": 0.0, "in_base": 0.0, "count": 0,
            # An instrument the till could not name. Shown as its family so the
            # money is visible and reconcilable, and flagged so somebody can
            # fix the till rather than quietly living with an "Other" column.
            "unnamed": not code,
        })

    tenders = (
        _tenders_of_this_drawer(
            db.query(SaleTender).join(Sale, Sale.id == SaleTender.sale_id),
            shift)
        .filter(Sale.status != "void")
        .all()
    )
    for tender in tenders:
        code = tender.instrument or ""
        if code and code not in known:
            code = ""
        r = row(code, tender.method or "cash", (tender.currency_code or "").upper())
        r["amount"] = round(r["amount"] + float(tender.amount or 0), 2)
        r["in_base"] = round(r["in_base"] + float(tender.amount_in_base or 0), 2)
        if not tender.is_change:
            r["count"] += 1

    # MONEY PAID ON ACCOUNT THAT NO BILL NEEDED.
    #
    # An account payment reaches this sheet as ordinary tenders, one per bill
    # it cleared, which is the whole reason it was built that way. What cannot
    # be a tender is the part that cleared nothing: a hospital handing over a
    # round two hundred against a hundred and sixty owed leaves forty with no
    # sale to hang it on.
    #
    # That forty is in the drawer. The cashier is holding it, and a sheet that
    # left it out would send somebody to count a till that is over by forty
    # with nothing on the sheet explaining why - exactly the unexplained
    # variance this document exists to prevent. So it is added here, under the
    # instrument and currency it arrived in, like everything else.
    for payment in (db.query(AccountPayment)
                      .filter(AccountPayment.shift_id == shift.id,
                              AccountPayment.unallocated > 0.005).all()):
        code = payment.instrument or ""
        if code and code not in known:
            code = ""
        r = row(code, payment.method or "cash",
                (payment.currency_code or "").upper())
        # In the currency it was handed over in, at the payment's own rate,
        # exactly as its tenders were.
        r["amount"] = round(r["amount"] + round(
            float(payment.unallocated or 0.0) * float(payment.rate_used or 1.0), 2), 2)
        r["in_base"] = round(r["in_base"] + float(payment.unallocated or 0), 2)
        r["count"] += 1

    # Sales settled without a tender breakdown: a single cash figure or one
    # card swipe, which is most of them, plus older tills and imports. What
    # each of them actually put in the drawer is `what_reached_the_drawer`.
    seen = {t.sale_id for t in tenders}
    base = _base_code()
    simple = (
        _this_drawer(
            db.query(Sale.payment_method,
                     func.sum(what_reached_the_drawer())),
            shift)
        .filter(Sale.status.in_(("paid", "part_paid")))
        .filter(~Sale.id.in_(seen) if seen else True)
        .group_by(Sale.payment_method).all()
    )
    for method, amount in simple:
        method = method or "cash"
        code = "" if method == "split" else instruments.resolve(
            db, method=method, currency_code=base)
        r = row(code, method, base)
        r["amount"] = round(r["amount"] + float(amount or 0), 2)
        r["in_base"] = round(r["in_base"] + float(amount or 0), 2)

    # Every standard instrument, so a column that took nothing today is still
    # on the sheet with a zero against it rather than absent.
    for inst in db.query(PaymentInstrument).filter(
            PaymentInstrument.active.is_(True)).all():
        for code in (inst.currency_list or [base]):
            row(inst.code, inst.method, code)

    return sorted(rows.values(),
                  key=lambda r: (not r["counted_in_drawer"], -r["in_base"],
                                 r["label"], r["currency"]))


def _base_code() -> str:
    from . import currency as _currency
    return _currency.base_code()


def system_totals(db: Session, shift: Shift) -> dict[str, float]:
    """What the system believes passed through this till during the shift.

    Read from tenders where a sale has them, because a split payment is the
    whole reason per-tender reconciliation exists: a sale settled half in cash
    and half on a card is one row on `Sale` and two facts about the drawer.
    Sales with no tender rows fall back to their single payment method.

    The sales are this drawer's, not this hour's — see `_this_drawer` — and the
    payments are this drawer's rather than this sale's, which is a different
    question wherever a balance was collected later. See
    `_tenders_of_this_drawer`.
    """
    totals = {method: 0.0 for method, _ in TENDERS}

    tendered = (
        _tenders_of_this_drawer(
            db.query(SaleTender.method, func.sum(SaleTender.amount_in_base))
            .join(Sale, Sale.id == SaleTender.sale_id),
            shift)
        .filter(Sale.status != "void")
        # Change given is a negative movement on the drawer, and it is already
        # signed, so it is included rather than filtered out.
        .group_by(SaleTender.method)
        .all()
    )
    seen_sale_ids = {
        row[0] for row in
        _tenders_of_this_drawer(
            db.query(SaleTender.sale_id)
            .join(Sale, Sale.id == SaleTender.sale_id),
            shift)
        .distinct()
        .all()
    }
    for method, amount in tendered:
        totals[method] = round(totals.get(method, 0.0) + float(amount or 0), 2)

    # Sales that recorded only a payment method, with no tender breakdown.
    #
    # What was TAKEN, not what was owed. This summed `Sale.total` for anything
    # not void, which counts money that never reached the drawer:
    #
    #   a `pending` sale is a dispensing waiting to be paid for at the till —
    #   nothing was taken, and on a busy morning there are dozens of them;
    #
    #   a `part_paid` sale took what the patient could find and left the rest
    #   owing, so its total is the wrong figure by exactly the balance.
    #
    # A shift with one pending sale of 80 and one part payment of 20 against 60
    # expected 190 in a drawer holding 70, and told the cashier they were 120
    # short. A cash-up that accuses people of what the software got wrong is
    # worse than no cash-up: the real shortfalls get lost in the noise, and
    # staff learn to sign off a variance without reading it.
    #
    # And a `paid` sale is not safe either, which took a claim answered at the
    # counter to show: see `what_reached_the_drawer`, which is now the one
    # expression all three of these sums read the money through.
    simple = (
        _this_drawer(
            db.query(
                Sale.payment_method,
                func.sum(what_reached_the_drawer())),
            shift)
        # Settled or part settled. A pending sale has taken nothing yet, and a
        # credit note is money going the other way against a different shift.
        .filter(Sale.status.in_(("paid", "part_paid")))
        .filter(~Sale.id.in_(seen_sale_ids) if seen_sale_ids else True)
        .group_by(Sale.payment_method)
        .all()
    )
    for method, amount in simple:
        if method == "split":
            # A split with no tender rows cannot be attributed, and guessing
            # would put money in the wrong column. Left out and surfaced.
            totals["_unattributed"] = round(
                totals.get("_unattributed", 0.0) + float(amount or 0), 2)
            continue
        totals[method] = round(totals.get(method, 0.0) + float(amount or 0), 2)

    return totals


def petty_cash_total(db: Session, shift: Shift) -> float:
    """Net petty cash for this drawer. Negative means money left it.

    Counted separately from sales because it is not a sale, and included in what
    the drawer should hold because it is real money that moved. Leave it out and
    the till is short at every cash-up by exactly the amount that was paid out,
    and a cashier is asked to explain a variance that is not theirs.

    Asked of the drawer the payout was recorded against, not of the clock. The
    window read every payout made while this shift happened to be open, so a
    manager paying the window cleaner sixty out of the second till left the
    first till reading sixty short — which is the same fault as the one
    `_this_drawer` describes, in the one figure put there to stop a cashier
    being blamed for money that was not theirs.
    """
    from ..models import PettyCash

    total = (
        db.query(func.coalesce(func.sum(PettyCash.amount), 0.0))
        .filter(PettyCash.shift_id == shift.id)
        .scalar()
    )
    return round(float(total or 0), 2)


def taken_with_no_drawer(db: Session, shift: Shift) -> dict:
    """Money that moved while this drawer was open, on no drawer at all.

    The till now refuses to take money from a customer unless the operator has
    a drawer open in their own name, so this should read zero on anything rung
    up from here on. It is reported anyway, for three cases where it will not:
    trade imported from the system being replaced, a till on an older release
    that has not updated yet, and a drawer closed while a sale that was taken
    offline was still waiting to be sent.

    **Never part of the variance.** It is money nobody's count can be measured
    against, so adding it to what this drawer should hold would re-create the
    fault by a different route. It sits beside the variance as a question for
    somebody to answer, which is what it is.

    Narrowed to the shop where the drawer was, so one branch's loose takings do
    not appear on another branch's sheet.
    """
    from ..models import DrawerOpening, PettyCash

    start = shift.opened_at
    end = shift.closed_at or datetime.utcnow()

    sales = (
        db.query(func.count(Sale.id),
                 func.coalesce(func.sum(what_reached_the_drawer()), 0.0))
        .filter(Sale.shift_id.is_(None))
        .filter(Sale.created_at >= start, Sale.created_at <= end)
        .filter(Sale.status.in_(("paid", "part_paid")))
        .filter(Sale.payment_method == "cash")
    )
    orphan_petty = (
        db.query(func.coalesce(func.sum(PettyCash.amount), 0.0))
        .filter(PettyCash.shift_id.is_(None))
        .filter(PettyCash.created_at >= start, PettyCash.created_at <= end)
    )
    # A drawer opened by somebody who had no drawer of their own open. The
    # till lets this happen on purpose — the float goes in before the shift is
    # keyed, and a supervisor reaching across to open a drawer is exactly the
    # kind of thing worth a line — but the row then belongs to no count, so it
    # would otherwise be written and never read by anybody.
    orphan_openings = (
        db.query(func.count(DrawerOpening.id))
        .filter(DrawerOpening.shift_id.is_(None))
        .filter(DrawerOpening.created_at >= start, DrawerOpening.created_at <= end)
    )
    if shift.branch_id:
        sales = sales.filter(Sale.branch_id == shift.branch_id)
        orphan_petty = orphan_petty.filter(PettyCash.branch_id == shift.branch_id)
        orphan_openings = orphan_openings.filter(
            DrawerOpening.branch_id == shift.branch_id)

    count, cash = sales.one()
    petty = round(float(orphan_petty.scalar() or 0), 2)
    openings = int(orphan_openings.scalar() or 0)
    cash = round(float(cash or 0), 2)
    return {
        "sales": int(count or 0),
        "cash": cash,
        "petty_cash": petty,
        "openings": openings,
        "any": bool(count or cash or petty or openings),
    }


def reconcile(db: Session, shift: Shift, counted: dict[str, float]) -> dict:
    """Compare a committed count to the system, once and for the record.

    Lines come from `instrument_totals` — from what actually moved through the
    till, plus every standard instrument at zero. They used to come from the
    `TENDERS` constant, which meant money taken on anything not in that list
    was added to the totals and then never printed. A till that took 30 on
    EcoCash, 20 on InnBucks and 45 cash on delivery reconciled to 50 and never
    mentioned the missing 45. Nothing can go missing from a list built from the
    movements themselves.

    `counted` may be keyed by instrument code or by method. The screen sends
    instruments; older clients and the QA harness send methods, and a cash-up
    that rejects a count because of a key name is a cash-up nobody completes.
    """
    rows = instrument_totals(db, shift)
    system = system_totals(db, shift)

    # A method-level count is spread over that method's instruments in
    # proportion to what the system saw. Splitting it evenly, or putting it all
    # on the first, would manufacture a variance on both.
    by_method: dict[str, float] = {}
    for row in rows:
        by_method[row["method"]] = round(
            by_method.get(row["method"], 0.0) + row["in_base"], 2)

    def counted_for(row: dict) -> float:
        code = row["instrument"]
        if code and code in counted:
            return round(float(counted.get(code) or 0), 2)
        if code and f"{code}:{row['currency']}" in counted:
            return round(float(counted.get(f"{code}:{row['currency']}") or 0), 2)
        # Fall back to the method, apportioned.
        whole = counted.get(row["method"])
        if whole is None:
            return 0.0
        total = by_method.get(row["method"], 0.0)
        if not total:
            # Nothing was seen on this method, so there is nothing to apportion
            # against. The whole count lands on the first row for the method,
            # where it shows as an over rather than dissolving.
            first = next((r for r in rows if r["method"] == row["method"]), None)
            return round(float(whole or 0), 2) if first is row else 0.0
        return round(float(whole or 0) * row["in_base"] / total, 2)

    lines = [
        Line(row["instrument"] or row["method"], row["label"],
             counted_for(row), round(row["in_base"], 2))
        for row in rows
    ]
    instrument_rows = [
        {**row, "counted": counted_for(row),
         "difference": round(counted_for(row) - row["in_base"], 2)}
        for row in rows
    ]

    # The float is not takings. It was in the drawer before trading started and
    # will be there after, so it is added to what the drawer should hold but
    # never to what the till sold.
    # Nothing is added for a float nobody counted, because there is nothing
    # to add. The arithmetic below is therefore the arithmetic of a drawer that
    # started empty — which is why `float_counted` travels with the answer, so
    # the variance is presented as what it is: the difference between what was
    # counted and what was TAKEN, with no statement about what was there to
    # begin with.
    float_counted = shift.opening_float is not None
    opening_float = round(shift.opening_float or 0, 2)
    petty = petty_cash_total(db, shift)

    # What is physically in the drawer, which is not the same as everything
    # with `method == "cash"`. Cash on delivery is cash, and it is in a
    # driver's pocket somewhere on Samora Machel Avenue — counting it against
    # this drawer tells a cashier they are short by the size of the round.
    drawer = [r for r in instrument_rows if r["counted_in_drawer"]]
    on_the_road = [r for r in instrument_rows
                   if r["is_delivery"] and round(r["in_base"], 2)]
    system_cash = round(sum(r["in_base"] for r in drawer), 2) if drawer         else round(system.get("cash", 0.0), 2)
    expected_cash = round(system_cash + opening_float + petty, 2)
    counted_cash = round(
        float(counted.get("cash") or 0) if "cash" in counted
        else sum(r["counted"] for r in drawer), 2)

    total_counted = round(sum(l.counted for l in lines), 2)
    total_system = round(sum(l.system for l in lines) + opening_float + petty, 2)

    return {
        "shift_id": shift.id,
        "till_no": getattr(shift, "till_no", None),
        "run_number": getattr(shift, "run_number", None),
        "opening_float": opening_float if float_counted else None,
        "float_counted": float_counted,
        "petty_cash": petty,
        "lines": [
            {
                "method": row["method"], "instrument": row["instrument"],
                "label": row["label"], "currency": row["currency"],
                "counted": row["counted"],
                "counted_in_drawer": row["counted_in_drawer"],
                "is_delivery": row["is_delivery"], "unnamed": row["unnamed"],
                # The float and any petty cash sit in the drawer, so they
                # belong to the drawer instruments and nowhere else. On the
                # first of them, once, or two cash columns each claim the float
                # and the till reads as over by twice the opening balance.
                "system": round(row["in_base"] + (
                    opening_float + petty
                    if drawer and row is drawer[0] else 0), 2),
                "difference": round(
                    row["counted"] - row["in_base"] - (
                        opening_float + petty
                        if drawer and row is drawer[0] else 0), 2),
            }
            for row in instrument_rows
        ],
        # Money the shop has taken that is not in this drawer and should not be
        # counted against it. Shown beside the variance because a supervisor
        # reading "short by 140" needs to know a driver is out with 140.
        "on_the_road": [
            {"label": r["label"], "currency": r["currency"],
             "amount": round(r["in_base"], 2), "count": r["count"]}
            for r in on_the_road
        ],
        "on_the_road_total": round(sum(r["in_base"] for r in on_the_road), 2),
        # Payments the till could not name an instrument for. Not an error and
        # not hidden: the money is in the totals, it just cannot be ticked off
        # against a statement until somebody fixes what sent it.
        "unnamed_total": round(
            sum(r["in_base"] for r in instrument_rows if r["unnamed"]), 2),
        "unattributed": round(system.get("_unattributed", 0.0), 2),
        # Money that moved in this window and was rung up on no drawer. Beside
        # the variance, never inside it: see `taken_with_no_drawer`.
        "no_drawer": taken_with_no_drawer(db, shift),
        "expected_cash": expected_cash,
        "counted_cash": counted_cash,
        "cash_variance": round(counted_cash - expected_cash, 2),
        "total_counted": total_counted,
        "total_system": total_system,
        "variance": round(total_counted - total_system, 2),
        # What was cancelled during the run. Not part of the reconciliation —
        # a void takes no money, but it is the figure a supervisor reads next
        # to a variance, because voiding a sale after taking the cash produces a
        # drawer that is over by exactly the voided amount.
        **_cancellations(db, shift),
    }


def _cancellations(db: Session, shift: Shift) -> dict:
    """Voids and credits raised on this drawer, with counts.

    Returned only as part of a reconciliation, which exists only after a count
    has been committed. These are sale totals, and sale totals published before
    the count are the expected figure waiting to be added up.

    This drawer's, for a reason sharper than tidiness. The figure is here
    because voiding a sale after taking the cash leaves a drawer over by
    exactly that amount, so it is the sentence a supervisor reads next to a
    variance. Read off the clock it listed every void in the shop, which hands
    a supervisor somebody else's explanation for this drawer's over.
    """
    rows = (
        _this_drawer(
            db.query(Sale.status, func.count(Sale.id),
                     func.coalesce(func.sum(Sale.total), 0.0)),
            shift)
        .filter(Sale.status.in_(("void", "credited")))
        .group_by(Sale.status)
        .all()
    )
    found = {status: (int(n), round(float(total or 0), 2)) for status, n, total in rows}
    voids, void_total = found.get("void", (0, 0.0))
    credits, credit_total = found.get("credited", (0, 0.0))
    return {
        "void_count": voids, "void_total": void_total,
        "credit_count": credits, "credit_total": credit_total,
        **_openings_with_no_sale(db, shift),
    }


def _openings_with_no_sale(db: Session, shift: Shift) -> dict:
    """How often this drawer came open with no sale behind it, and why.

    BESIDE THE VOIDS BECAUSE IT IS THE SAME QUESTION. A void after the cash
    was taken leaves the drawer over; a drawer opened eleven times for no sale
    leaves it short, and both are read off the same sheet by the same person
    looking at the same variance. The two have always been one investigation
    and only one of them was on the paper.

    Not a figure, a count. Nobody records what came out, and a number here
    would be an invention — the reasons are listed instead, in the words
    whoever opened it used, so a supervisor reads "broke a 50 for a customer"
    and "drawer wouldn't shut" rather than a tally of eleven.

    The reasons are capped. A drawer opened forty times has a problem that
    forty lines on a cash-up sheet will not help anybody see, and the count
    above says forty whatever the list shows.
    """
    from ..models import DrawerOpening

    rows = (db.query(DrawerOpening)
            .filter(DrawerOpening.shift_id == shift.id)
            .order_by(DrawerOpening.created_at.asc()).all())
    return {
        "no_sale_count": len(rows),
        "no_sale_openings": [
            {"at": r.created_at.isoformat() if r.created_at else "",
             "reason": r.reason or "no_sale",
             "note": r.note or "",
             "by": r.user.full_name if r.user else ""}
            for r in rows[:20]
        ],
    }


def _stamp(shift: Shift, result: dict) -> None:
    """The figures that live on the shift row itself.

    Pulled out of `store` so that a correction can restate them without
    rewriting `cashup_json`, which carries the original count and must keep
    carrying it. Two writers of the same five columns would eventually
    disagree about what `variance` means on a drawer nobody counted.
    """
    shift.counted_cash = result["counted_cash"]
    # A DRAWER WHOSE FLOAT NOBODY COUNTED HAS NO VARIANCE, AND NONE IS WRITTEN.
    #
    # The count itself is real and is kept: this many notes were in the drawer.
    # What cannot be said is whether that is right, because the figure it would
    # be compared against was never established. Storing the difference against
    # an assumed float of zero would put a number in the variance column that
    # reads exactly like a shortage, on every drawer in a shop that opens by
    # hand — and the one real shortage would be indistinguishable from the rest.
    checkable = result.get("float_counted", True)
    shift.expected_cash = result["expected_cash"] if checkable else None
    shift.variance = result["cash_variance"] if checkable else None
    shift.card_total = next(
        (l["counted"] for l in result["lines"] if l["method"] == "card"), 0.0)
    shift.medical_aid_total = next(
        (l["counted"] for l in result["lines"] if l["method"] == "medical_aid"), 0.0)


def store(shift: Shift, result: dict, coinage: dict | None, notes: str,
          source: str = "") -> None:
    """Write the count onto the shift, so it survives the screen it was typed on."""
    _stamp(shift, result)
    if hasattr(shift, "cashup_json"):
        # The whole reconciliation, including the denomination count, because
        # "the drawer was 12 short" is not a useful record without knowing
        # whether it was one missing twenty and eight extra singles.
        shift.cashup_json = json.dumps({
            "result": result, "coinage": coinage or {}, "notes": notes,
            # Counted, accepted or typed. Kept beside the figure because the
            # figure alone cannot say it, and a sheet that balanced exactly
            # because nobody changed what was offered is a different document
            # from one that balanced after a count.
            "cash_source": source or "",
            "counted_at": datetime.utcnow().isoformat(),
        })
    if notes:
        shift.notes = ((shift.notes or "") + "\n" + notes).strip()


class CountError(Exception):
    """Refused, with the sentence to show whoever asked."""


def _the_count_follows_the_money(db: Session, shift: Shift, previous: dict,
                                 counted: dict[str, float]) -> list[str]:
    """When a correction moves money between two currencies of ONE
    instrument, the tick the counter made moves with it.

    WHY THIS IS NOT A RECOUNT, WHICH IS THE WHOLE QUESTION.

    Isheanesu ticked 19.00 against **Swipe (card)** - the card machine, off
    the terminal's own batch. The correction does not say she ticked the
    wrong amount. It says that money was in that machine's ZiG batch rather
    than its USD one. It is the same machine, the same tick and the same
    figure; only the column it is filed under was wrong, which is exactly
    what the correction to the tender established.

    Leave the tick behind and the sheet reads -19.00 on the ZiG row and
    +19.00 on the USD row - two variances where there were none, on a run
    that is not out by a cent. That is a worse document than the one it
    replaces, because now it accuses the counter twice.

    WHAT KEEPS IT HONEST, and these are the whole of it:

      it moves only WITHIN one instrument, never between two;
      it moves only where that instrument's total is UNCHANGED, so money
        that genuinely arrived or left is never papered over;
      it moves at most what was counted on the losing row, so no figure can
        grow;
      and the total counted on the sheet is identical before and after, so a
        drawer that was short is still short by exactly as much.

    To reach a friendlier variance through this, somebody would have to move
    a real tender between currencies first - which is `retender`, and carries
    a reason, a name and an audit row of its own.

    Returns the sentences describing what moved, for the record and the sheet.
    """
    now: dict[tuple, float] = {}
    for row in instrument_totals(db, shift):
        if row["instrument"]:
            now[(row["instrument"], row["currency"])] = round(row["in_base"], 2)
    was: dict[tuple, float] = {}
    labels: dict[str, str] = {}
    for row in previous.get("lines") or []:
        code = row.get("instrument") or ""
        if not code:
            continue
        was[(code, row.get("currency") or "")] = round(
            float(row.get("system") or 0.0), 2)
        labels[code] = row.get("label") or code

    said: list[str] = []
    for code in {c for c, _ in set(was) | set(now)}:
        mine = {cur for c, cur in set(was) | set(now) if c == code}
        lost: list[tuple[str, float]] = []
        gained: list[tuple[str, float]] = []
        before = after = 0.0
        for cur in mine:
            a = was.get((code, cur), 0.0)
            b = now.get((code, cur), 0.0)
            before += a
            after += b
            moved = round(b - a, 2)
            if moved < -0.005:
                lost.append((cur, -moved))
            elif moved > 0.005:
                gained.append((cur, moved))
        # MONEY THAT CAME OR WENT IS NOT MONEY THAT MOVED. Only a currency
        # swap inside one instrument carries a count with it; anything that
        # changed the instrument's total is a real difference and must show
        # as one.
        if not lost or not gained or round(before - after, 2) != 0:
            continue
        whole = sum(g for _, g in gained)
        for cur, amount in lost:
            key = f"{code}:{cur}"
            have = round(float(counted.get(key, 0.0)), 2)
            take = round(min(have, amount), 2)
            if take <= 0.005:
                continue
            counted[key] = round(have - take, 2)
            for other, share in gained:
                into = f"{code}:{other}"
                counted[into] = round(
                    float(counted.get(into, 0.0)) + take * share / whole, 2)
            said.append(
                f"{take:,.2f} counted on {labels.get(code, code)} moved from "
                f"{cur} to {', '.join(o for o, _ in gained)}, with the money")
    return said


def recount_against_corrected_system(
    db: Session, shift: Shift, *, why: str, actor_id: int | None = None,
) -> dict:
    """Reconcile a committed count again, against system figures that have
    since been corrected.

    NOT REACHABLE FROM ANY SCREEN, DELIBERATELY. This had a button on the
    shifts list for about a day and it was taken off: a control that restates
    a committed cash-up is one that gets pressed, and the cases that genuinely
    need it are rare enough to be worth a person running a script on purpose.
    `zig_swipe_remote.py` is the only caller, and there is no HTTP route.

    WHY THIS IS NOT A SECOND COUNT, AND WHY THAT DISTINCTION IS THE WHOLE
    POINT.

    `submit_cashup` refuses a second count, and it is right to: counting again
    once the variance is known is exactly what a blind count exists to
    prevent. Its refusal has always said "ask a manager to record a correction
    instead" — and there was no such thing anywhere in the product, so the
    sentence named a door that did not exist.

    The case it was always meant for is not a counter who miscounted. It is a
    drawer where the SYSTEM's figures were wrong. Isheanesu's run on
    28 November: a 665.00 ZWG swipe recorded as a USD swipe of 19.00, so the
    sheet asked her for nineteen dollars nobody had taken in dollars. Nothing
    she counted was wrong. The thing she was counted against was.

    So NOTHING IS RE-ENTERED. The counted figures are read back out of the
    committed reconciliation exactly as she typed them — the same
    denominations, the same per-instrument rows — and only the system side is
    worked out afresh. A manager cannot reach a different variance by putting
    in a different count, because this path has no way to accept one.

    THE ORIGINAL IS KEPT, not replaced. Every correction is appended to the
    record with the figures it changed, who decided and why, and the sheet
    prints the chain. A cash-up that quietly became correct is the document an
    auditor is looking for.
    """
    why = (why or "").strip()
    if len(why) < 8:
        raise CountError(
            "Say what was corrected, in a few words. This restates a "
            "committed cash-up, and the reason is the only thing that tells "
            "the next person reading it apart from a recount.")
    if not getattr(shift, "counted_at", None):
        raise CountError(
            "This till has not been cashed up yet, so there is nothing to "
            "correct. Count the drawer.")

    try:
        kept = json.loads(getattr(shift, "cashup_json", "") or "{}")
    except ValueError:
        kept = {}
    previous = kept.get("result") or {}
    if not previous.get("lines") and not kept.get("coinage"):
        # A run counted before the breakdown was kept. The figures that were
        # committed are all there is, and re-reconciling would compare today's
        # system against a count nobody can reconstruct — which is how a true
        # record gets quietly replaced by a plausible one.
        raise CountError(
            "This run was counted before the system kept the count itself, "
            "so there is nothing to reconcile against. The figures on it are "
            "the ones that were committed and stand as they are.")

    # ---- what she counted, read back rather than asked for again ----------
    counted: dict[str, float] = {}
    for row in previous.get("lines") or []:
        code = row.get("instrument") or ""
        key = f"{code}:{row.get('currency') or ''}" if code else row.get("method")
        if key:
            counted[key] = round(float(row.get("counted") or 0.0), 2)
    coinage = dict(kept.get("coinage") or {})
    if coinage:
        counted["cash"] = count_from_coinage(coinage)
    elif previous.get("counted_cash") is not None:
        counted["cash"] = round(float(previous["counted_cash"]), 2)

    # AN ACCEPTED FIGURE IS NOT A COUNT, SO IT FOLLOWS THE CORRECTION.
    #
    # Everything above exists to stop a counted drawer being re-entered. A
    # drawer whose figure was ACCEPTED was never entered in the first place:
    # the boxes arrived filled from the till's own total and somebody pressed
    # the button. `cash_source` is on the record precisely so the two cannot be
    # confused afterwards — "a variance of zero on a figure that was accepted
    # rather than counted is not the same finding as a variance of zero on a
    # drawer somebody emptied onto a table".
    #
    # So when the system figure is corrected, an accepted figure moves with it,
    # because it was only ever a copy of that figure. Leaving it behind would
    # manufacture the same false variance the correction is undoing, pointing
    # the other way: Chinamano's run 47 accepted 334.00, the claimed sale was
    # found to have put 171.00 in the drawer, and a kept 334.00 would have
    # reported the cashier 163.00 OVER instead of short. Neither figure was
    # ever a count and the sheet should not pretend one of them was.
    #
    # Only the drawer rows, and only on `accepted`. A counted drawer is never
    # touched by this path — that is the whole reason the path exists.
    accepted = (kept.get("cash_source") or "").strip().lower() == "accepted"
    carried_accepted: list[dict] = []
    if accepted:
        for row in instrument_totals(db, shift):
            if not row.get("counted_in_drawer"):
                continue
            code = row.get("instrument") or ""
            key = f"{code}:{row.get('currency') or ''}" if code else row.get("method")
            now = round(float(row.get("in_base") or 0.0), 2)
            if not key:
                continue
            before = counted.get(key)
            counted[key] = now
            if before is None or abs(float(before) - now) > 0.005:
                carried_accepted.append({
                    "instrument": code, "currency": row.get("currency"),
                    "label": row.get("label"),
                    "was": None if before is None else round(float(before), 2),
                    "now": now,
                })
        fresh_cash = round(sum(
            float(r.get("in_base") or 0.0) for r in instrument_totals(db, shift)
            if r.get("counted_in_drawer")), 2)
        counted["cash"] = fresh_cash
        #: The boxes follow too, or the sheet prints faces that do not add up
        #: to the figure above them. Re-derived the same way they were filled
        #: in the first place.
        if coinage:
            coinage = faces_for(fresh_cash, previous.get("currency")
                                or _base_code())

    # The tick follows the money across a currency, inside one instrument.
    # See `_the_count_follows_the_money` for the four things that keep this
    # from being a second count.
    followed = _the_count_follows_the_money(db, shift, previous, counted)

    result = reconcile(db, shift, counted)
    for carried in ("currency", "till_no", "run_number"):
        if previous.get(carried) is not None and result.get(carried) is None:
            result[carried] = previous[carried]

    kept.setdefault("corrections", []).append({
        "why": why,
        "by": actor_id,
        "at": datetime.utcnow().isoformat(),
        #: Any tick that travelled with the money it was made against, said
        #: in words. Nothing was re-entered and no total changed - but a
        #: figure did move column, and a sheet that did that silently would
        #: be the kind of correction this module exists to avoid.
        "followed": followed,
        #: Drawer rows whose ACCEPTED figure moved with the corrected system,
        #: said in words. Empty on a drawer somebody actually counted.
        "accepted_followed": carried_accepted,
        # What it said before, so the sheet can print both and the change is
        # a fact on the page rather than the absence of the old figure.
        "was": {
            "expected_cash": previous.get("expected_cash"),
            "counted_cash": previous.get("counted_cash"),
            "cash_variance": previous.get("cash_variance"),
            "variance": previous.get("variance"),
        },
        "now": {
            "expected_cash": result.get("expected_cash"),
            "counted_cash": result.get("counted_cash"),
            "cash_variance": result.get("cash_variance"),
            "variance": result.get("variance"),
        },
    })
    #: The reconciliation as it now stands. `corrections[0]["was"]` is the one
    #: that was committed on the night; it is never overwritten.
    kept["result"] = result
    if accepted and coinage:
        #: The faces on the record follow the figure they were derived from.
        #: The original is in `corrections[*]["was"]`, which is never rewritten.
        kept["coinage"] = coinage
    kept["corrected_at"] = datetime.utcnow().isoformat()
    shift.cashup_json = json.dumps(kept)
    _stamp(shift, result)
    return result
