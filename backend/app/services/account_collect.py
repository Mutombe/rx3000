"""Taking one payment against an account and clearing whatever it clears.

THE WHOLE IDEA IN ONE LINE: an allocation writes a real `SaleTender`.

A hospital hands over one amount against thirty bills. The obvious shape for
that is a new kind of money record with its own table, its own totals and its
own place in the cash-up — and that shape is wrong, because every balance on
every screen in this product is computed from tenders. `till.collected_on`
reads tenders. `till.owed_on` subtracts what they say. The cash office groups
them by instrument and currency. The day's takings sum their `amount_in_base`.
A separate table would have to be taught to each of those in turn, and the
first one anybody forgot would be a payment that did not reach the drawer.

So the payment is a HEADER — the money as it arrived, one figure, one
currency, one instrument, one drawer — and each slice of it is an ordinary
tender against the sale it clears. Nothing downstream learns a new idea, and
a payment that reached the sales reached the cash office by construction.

OLDEST FIRST, AND CHANGEABLE. The split is proposed oldest-first because that
is what a pharmacy means by paying off an account, and it is shown before the
money is taken because a payer who says "this is for September" must be able
to say so. Books that silently disagree about which month was settled cannot
be reconciled afterwards by anybody.

WHAT IS LEFT OVER STAYS AS CREDIT. More money than bills cannot become a
tender: there is no sale to hang it on. It is held on the payment as
`unallocated` and comes off the account's balance, rather than being forced
onto a bill the payer did not mean to settle.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import (AccountPayment, AccountPaymentAllocation, CreditAccount,
                      Sale, SaleTender)
from . import currency, instruments, till

#: The statuses a bill can be in and still be owed. The same pair `till`
#: uses, because a list of what is outstanding that disagrees with the till
#: about what is outstanding is worse than no list.
OWING = ("pending", "part_paid")


class CollectError(Exception):
    """Refused, in words a counter can act on."""


def open_bills(db: Session, account_id: int) -> list[tuple[Sale, float]]:
    """Every unpaid bill on this account, oldest first, with what it owes.

    Oldest first is the order the money is offered to them in, so it is also
    the order they are shown in. A screen that lists them one way and settles
    them another is a screen nobody can check.
    """
    sales = (db.query(Sale)
               .filter(Sale.account_id == account_id,
                       Sale.status.in_(OWING))
               .order_by(Sale.created_at)
               .all())
    collected = till.collected_on(db, [s.id for s in sales])
    out = []
    for sale in sales:
        owed = round(till.owed_on(sale, collected.get(sale.id, 0.0)), 2)
        if owed > 0.005:
            out.append((sale, owed))
    return out


def propose(db: Session, account_id: int, amount_in_base: float
            ) -> tuple[list[dict], float]:
    """How this money would be split, oldest bill first.

    Returns the proposed slices and what would be left over. Nothing is
    written: this is what the counter is shown before the money is taken.
    """
    left = round(max(0.0, amount_in_base), 2)
    slices = []
    for sale, owed in open_bills(db, account_id):
        if left <= 0.005:
            break
        take = round(min(owed, left), 2)
        slices.append({
            "sale_id": sale.id,
            "sale_number": sale.sale_number,
            "created_at": sale.created_at,
            "owed": owed,
            "amount": take,
            "clears": take >= owed - 0.005,
        })
        left = round(left - take, 2)
    return slices, round(max(0.0, left), 2)


def _check(db: Session, account_id: int, wanted: list[dict],
           amount_in_base: float) -> list[tuple[Sale, float, float]]:
    """Refuse a split that cannot be right, before any of it is written.

    Three ways it can be wrong, and all three are silent if they are allowed
    through: money put against somebody else's bill, more put against a bill
    than it owes, and more put out than came in.
    """
    out = []
    total = 0.0
    seen: set[int] = set()
    owing = {sale.id: (sale, owed) for sale, owed in open_bills(db, account_id)}
    for row in wanted:
        sale_id = int(row.get("sale_id") or 0)
        take = round(float(row.get("amount") or 0.0), 2)
        if take <= 0.005:
            continue
        if sale_id in seen:
            raise CollectError(
                f"The same bill is listed twice. Each bill takes one share of "
                f"a payment.")
        seen.add(sale_id)
        if sale_id not in owing:
            raise CollectError(
                "One of those bills is not outstanding on this account any "
                "more — it may have been paid or voided while this was open. "
                "Open the account again and take the payment from what it "
                "shows now.")
        sale, owed = owing[sale_id]
        if take > owed + 0.005:
            raise CollectError(
                f"{sale.sale_number} owes {owed:,.2f} and {take:,.2f} is "
                f"being put against it. A bill cannot take more than it "
                f"owes; the rest stays on the account as credit.")
        total = round(total + take, 2)
        out.append((sale, owed, take))
    if total > amount_in_base + 0.005:
        raise CollectError(
            f"That splits {total:,.2f} out of a payment of "
            f"{amount_in_base:,.2f}. The shares cannot come to more than the "
            f"money.")
    return out


def take(db: Session, *, account: CreditAccount, amount: float,
         currency_code: str, instrument: str = "", method: str = "",
         reference: str = "", notes: str = "", allocations=None,
         shift_id: int | None = None, taken_by_id: int | None = None,
         reference_no: str = "") -> AccountPayment:
    """Take the money, clear what it clears, and leave the rest as credit.

    The caller has already decided this person may collect and that a drawer
    is open. What happens here is the arithmetic and the records.
    """
    if amount <= 0.005:
        raise CollectError("A payment has to be for something. Enter the "
                           "amount that was handed over.")
    code = (currency_code or currency.base_code()).upper()
    # THE RATE THE REST OF THE TILL WOULD HAVE USED. Asked for by name rather
    # than passed in, so an account payment and a sale taken a minute apart
    # in the same currency cannot be converted two different ways.
    try:
        rate = currency.current_rate(db, code)
    except currency.CurrencyError:
        raise CollectError(
            f"This till has no {code} rate on file, so a {code} payment "
            f"cannot be converted and would not be counted in the {code} "
            f"column at cash-up. Put today's rate on file, or take it in "
            f"{currency.base_code()}.")
    in_base = round(currency.to_base(amount, code, rate), 2)

    chosen = instruments.resolve(db, instrument=instrument, method=method,
                                 currency_code=code, reference=reference)
    row = (db.query(instruments.PaymentInstrument)
             .filter(instruments.PaymentInstrument.code == chosen).first()
           if chosen else None)
    use_method = (row.method if row else (method or "cash"))

    if allocations is None:
        proposed, _left = propose(db, account.id, in_base)
        allocations = [{"sale_id": s["sale_id"], "amount": s["amount"]}
                       for s in proposed]
    wanted = _check(db, account.id, list(allocations), in_base)

    payment = AccountPayment(
        account_id=account.id,
        reference_no=reference_no,
        amount=round(amount, 2),
        currency_code=code,
        rate_used=rate,
        amount_in_base=in_base,
        method=use_method,
        instrument=chosen or "",
        reference=(reference or "").strip(),
        notes=(notes or "").strip(),
        shift_id=shift_id,
        taken_by_id=taken_by_id,
        taken_at=datetime.utcnow(),
    )
    db.add(payment)
    db.flush()

    spent = 0.0
    for sale, owed, take_base in wanted:
        # THE TENDER IS THE POINT. Written against the sale exactly as the
        # till writes one, so the drawer, the cash office, this sale's own
        # balance and the day's takings all see it without being told.
        tender = SaleTender(
            sale_id=sale.id,
            method=use_method,
            currency_code=code,
            # What this slice was worth in the money that arrived, so the
            # cash office's currency column adds up to what was handed over.
            amount=round(currency.from_base(take_base, code, rate), 2),
            rate_used=rate,
            amount_in_base=take_base,
            is_change=False,
            reference=(reference or "")[:60],
            instrument=chosen or "",
            shift_id=shift_id,
        )
        db.add(tender)
        db.flush()
        db.add(AccountPaymentAllocation(
            payment_id=payment.id, sale_id=sale.id,
            amount=take_base, tender_id=tender.id))
        spent = round(spent + take_base, 2)

        # WHAT THE BILL IS NOW. Settled in full, or still owing part of it.
        #
        # `transferred_at` is deliberately left alone on a part payment: the
        # bill is still the account's, and clearing the flag would move the
        # remainder back to being a debt owed at the door by the patient.
        if take_base >= owed - 0.005:
            sale.status = "paid"
        else:
            sale.status = "part_paid"

    payment.unallocated = round(max(0.0, in_base - spent), 2)
    return payment
