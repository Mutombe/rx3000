"""Correcting the INSTRUMENT a settled sale was taken on, and nothing else.

WHY THIS HAD TO EXIST.

INV261100442 at Chinamano was taken on a card and recorded as cash. There was
no way, anywhere in the product, to say so. The sale went on reading
"Cash (USD)" for ever, the takings-by-method report for that day was wrong by
four dollars in two directions at once, and the ledger had the money sitting
in the cash account.

The cash-up sheet absorbs it on the night - the drawer comes up short, the
card row is corrected against the terminal slip, and both carry the counter's
name. That is a good record of a DISCREPANCY. It is not a correction of the
FACT, and the next person to read the sale still sees cash.

WHAT THIS MOVES, AND WHAT IT MUST NEVER MOVE.

Which instrument the money arrived on, and which CURRENCY it arrived in.
`Sale.total`, `subtotal`, `vat_amount`, `rounding`, the claim's own three
figures and - the one that matters here - the payment's value in the base
currency are not touched by any path through this module.

THE CURRENCY, AND WHY IT HAD TO JOIN THE INSTRUMENT.

INV261100738 at Chinamano took the patient's 19.00 balance on the card
machine. That machine is a dual account and charged 665.00 ZWG. The till had
the tender open in the base currency, as every tender opens, so it recorded a
USD swipe. The cash-up sheet is one row per instrument AND currency, so the
shift read `Swipe (card) - USD 19.00` with no USD slip behind it and
`Swipe (card) - ZWG 0.00` against a 665 ZWG slip, and the cash office asked
the cashier for nineteen dollars she had never taken in dollars.

The instrument was right. Only the currency was wrong - and this module, which
exists precisely so that a wrong tender FACT can be corrected rather than
absorbed by a discrepancy, refused to touch it. So the one correction the
pharmacy actually needed was the one correction there was no way to make.

WHAT IS UNTOUCHABLE IS THE BASE VALUE, NOT THE CURRENCY COLUMN. A correction
re-expresses the same money in the currency it really arrived in, at the rate
in force when the sale was taken: 19.00 base at 35 is 665.00 ZWG, which is the
slip to the cent. `amount_in_base` is READ and never written, so the invoice,
the VAT, the claim and every ledger figure that reads this sale are
arithmetically identical before and after. That is the same promise the
paragraph above always made, kept in the place it actually lives.

And therefore no journal entry when only the currency moves: the books are
kept in base, the base figure has not moved, and a balanced pair of lines for
nothing is a record of nothing.

That is the same rule `Sale.rounding` states from the other end - "the invoice
is worth what it is worth and the funder was asked for what it was asked for"
- and `PrescriptionItem.claim_override` states from a third. A correction that
could change what a sale is worth would be a price edit wearing a
reconciliation's name, and the first time somebody used it that way nobody
would be able to prove otherwise.

AND IT CORRECTS THE BOOKS, BECAUSE OTHERWISE IT IS A LIE IN A SECOND PLACE.

`posting.TENDER_ACCOUNT` maps the method to the account the money was debited
to: cash is 1000, a card is 1010. Moving the tender without moving the ledger
would leave the books saying cash, which is the figure a bookkeeper
reconciles against a bank statement. So a balanced correcting entry is posted
- credit where it was, debit where it belongs - carrying the reason and the
name of whoever decided.

A SEPARATE ENTRY RATHER THAN AN AMENDED ONE, deliberately. The original
posting is what happened on the day and is very likely in a period that has
since been closed. A correction dated today, that says what it corrects, is
what an auditor expects to find; a quietly rewritten entry from three weeks
ago is what they are looking for.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from .. import models
from . import ledger, posting

#: What a sale may be corrected to. `medical_aid` is absent on purpose: a
#: scheme's share is not a till tender and never was - see
#: `CLAIM_IS_NOT_A_TILL_TENDER` in pos_router - so offering it here would be a
#: way to turn a patient's payment into a claim without raising one.
MAY_MOVE_TO = ("cash", "card", "mobile_money", "eft", "account")

#: The shortest reason worth storing. A correction to a settled sale with no
#: reason on it is indistinguishable from a mistake, which is the thing this
#: module exists to make distinguishable.
WHY_AT_LEAST = 8


class RetenderError(Exception):
    """Refused, with the sentence to show whoever asked."""


def _account_for(method: str) -> str:
    return posting.TENDER_ACCOUNT.get(method or "cash", "1000")


def _method_of_sale(db: Session, sale: models.Sale) -> str:
    """What the sale is paid by, read off its tenders the way the till does.

    The same rule `create_sale` applies: one method is that method, more than
    one is "split". Read back rather than assumed, because a sale with two
    tenders where only one is corrected is still a split and must not become
    whatever the corrected one happens to be.
    """
    methods = {
        (t.method or "").strip()
        for t in db.query(models.SaleTender)
                   .filter(models.SaleTender.sale_id == sale.id,
                           models.SaleTender.is_change.isnot(True))
                   .all()
        if (t.amount or 0) > 0 and (t.method or "").strip()
    }
    if not methods:
        return sale.payment_method or "cash"
    return methods.pop() if len(methods) == 1 else "split"


def move_instrument(
    db: Session, *, sale: models.Sale, tender: models.SaleTender,
    method: str, instrument: str = "", currency_code: str = "",
    reference: str | None = None,
    why: str, actor_id: int | None = None,
) -> dict:
    """Say that this payment arrived on a different instrument than recorded.

    Returns what changed, so the caller can show it rather than describe it.
    Raises `RetenderError` with the sentence to show on every refusal.
    """
    why = (why or "").strip()
    if len(why) < WHY_AT_LEAST:
        raise RetenderError(
            "Say what happened, in a few words. This changes a settled sale, "
            "and the reason is the only thing that tells the next person "
            "reading it apart from a mistake.")

    method = (method or "").strip().lower()
    if method not in MAY_MOVE_TO:
        raise RetenderError(
            f"A payment cannot be moved to '{method}'. It can be moved to "
            + ", ".join(MAY_MOVE_TO) + ".")

    if tender.sale_id != sale.id:
        raise RetenderError("That payment is not on this sale.")

    # CHANGE IS NOT A WAY ANYBODY PAID. It is held as a negative tender - see
    # `SaleTender.is_change` - and moving it would move money out of the
    # drawer that was handed back out of the drawer.
    if tender.is_change:
        raise RetenderError(
            "That row is change given back, not a payment. Correct the "
            "payment it came out of instead.")

    was_method = (tender.method or "").strip().lower()
    was_instrument = (tender.instrument or "").strip()
    was_currency = (tender.currency_code or "").strip().upper()
    #: Empty means "leave it where it is", so an older client that knows
    #: nothing about this argument keeps its exact previous behaviour.
    to_currency = (currency_code or "").strip().upper() or was_currency

    if (was_method == method
            and (not instrument or was_instrument == instrument)
            and to_currency == was_currency):
        raise RetenderError(
            "That payment is already recorded on that instrument, in that "
            "currency, so there is nothing to correct.")

    moved = round(float(tender.amount_in_base or 0.0), 2)
    if not moved:
        raise RetenderError(
            "That payment is for nothing, so there is no money to move.")

    # ---- the currency, where it is moving ---------------------------------
    #
    # Worked out before anything is written, like the posting below, so every
    # refusal leaves the sale exactly as it was.
    new_amount = new_rate = None
    if to_currency != was_currency:
        from . import currency as currency_svc

        if to_currency not in currency_svc.supported():
            raise RetenderError(
                f"{to_currency} is not a currency this pharmacy trades in.")
        try:
            new_rate = currency_svc.current_rate(
                db, to_currency, at=getattr(sale, "created_at", None))
        except currency_svc.CurrencyError as no_rate:
            # THE RATE OF THE DAY THE MONEY ARRIVED, not today's. A card slip
            # from a fortnight ago was charged at the rate that stood then,
            # and converting it at today's would print a figure that is on no
            # piece of paper anybody holds.
            raise RetenderError(
                f"There is no exchange rate on file for {to_currency} on the "
                "day this sale was taken, so the same money cannot be "
                "re-expressed in it without inventing one.") from no_rate

        # THE INSTRUMENT HAS TO BE ABLE TO TAKE IT. `cash_usd` on a ZiG tender
        # is the same lie as `cash_usd` on a card, and every screen that reads
        # the code would print it. Refused with the answer in it rather than
        # quietly re-resolved to something nobody chose.
        chosen = (instrument or was_instrument).strip()
        holder = (db.query(models.PaymentInstrument)
                    .filter(models.PaymentInstrument.code == chosen).first()
                  if chosen else None)
        if (holder and holder.currency_list
                and to_currency not in holder.currency_list):
            raise RetenderError(
                f"{holder.name} does not take {to_currency}. Move it to the "
                f"instrument the money actually arrived on - a {to_currency} "
                f"payment belongs on a {to_currency} instrument.")

        # THE BASE VALUE DOES NOT MOVE: the amount is recomputed FROM it,
        # never the other way round. That one direction is what keeps the
        # invoice, the VAT, the claim and the books identical across a
        # correction, and it is the whole of this module's promise.
        new_amount = currency_svc.from_base(moved, to_currency, new_rate)

    from_account = _account_for(was_method)
    to_account = _account_for(method)

    # ---- the books first, because it is the half that can refuse ----------
    #
    # Posted BEFORE the row is changed, not after: `ledger.post` refuses an
    # unbalanced entry and refuses a closed period, and either refusal has to
    # leave the sale exactly as it was. A row corrected first and a posting
    # that then failed would be the original bug in a second place.
    entry = None
    if from_account != to_account:
        entry = ledger.post(
            db,
            entry_date=date.today(),
            description=(f"{sale.sale_number}: taken on {method}, "
                         f"recorded as {was_method or 'cash'} - {why}"),
            lines=[
                ledger.Line(account_code=to_account, debit=moved,
                            description=f"{sale.sale_number} moved to {method}"),
                ledger.Line(account_code=from_account, credit=moved,
                            description=(f"{sale.sale_number} out of "
                                         f"{was_method or 'cash'}")),
            ],
            source="retender",
            source_id=sale.id,
            currency_code=getattr(sale, "currency_code", None) or "USD",
            user_id=actor_id,
            branch_id=getattr(sale, "branch_id", None),
        )

    # ---- then the fact ----------------------------------------------------
    tender.method = method
    if instrument:
        tender.instrument = instrument
    elif was_method != method:
        # The old instrument code belonged to the old method - `cash_usd` on a
        # card is worse than nothing, because every screen that reads the code
        # would print it. Cleared rather than guessed at.
        tender.instrument = ""
    if reference is not None:
        tender.reference = reference.strip()
    if to_currency != was_currency:
        tender.currency_code = to_currency
        tender.rate_used = new_rate
        tender.amount = new_amount
        # `amount_in_base` is deliberately NOT assigned. See the docstring:
        # it is the figure everything else reads, and a correction that moved
        # it would be a price edit wearing a reconciliation's name.

    sale.payment_method = _method_of_sale(db, sale)
    db.commit()

    return {
        "sale_number": sale.sale_number,
        "moved": moved,
        "from_method": was_method or "cash",
        "to_method": method,
        "from_currency": was_currency,
        "to_currency": to_currency,
        #: What the slip in somebody's hand shows, now that the row agrees
        #: with it. Equal to `moved` where the currency did not move.
        "amount_now": round(float(tender.amount or 0.0), 2),
        "rate_used": round(float(tender.rate_used or 1.0), 4),
        "from_account": from_account,
        "to_account": to_account,
        "sale_now_reads": sale.payment_method,
        "journal_reference": getattr(entry, "reference", "") if entry else "",
        "why": why,
    }
