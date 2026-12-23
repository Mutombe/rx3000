import logging
from datetime import datetime, timezone

from fastapi import (APIRouter, BackgroundTasks, Body, Depends, Header,
                     HTTPException, Request)
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.orm.attributes import set_committed_value

from .. import auth, helpers, schedule_policy, schemas, tenancy
from ..auth import get_current_user
from .. import audit
from ..database import get_db
from .periods_router import require_step_up
from ..models import (AuditLog, BatchAllocation, Claim, CreditAccount, Patient,
                      Prescription,
                      PrescriptionItem, Product, Sale, SaleItem,
                      SaleTender, User, PriceOverride,
)
from ..services import (account_collect, claim_switch, claim_trail, claims_engine,
                        currency, fefo,
                        pack_dates, paging, permissions, posting,
                        reconciliation, rounding, stepup,
                        stock_at_the_till, till)
from . import shifts_router


def _till_branch(db: Session, user: User) -> int:
    """Which shop this till is standing in.

    Delegates, so that the sale, the shift it is rung under, the stock it
    takes off the shelf and the pack dates read off it all answer the same
    way. This used to be the second of two resolutions in this file - placed
    branch or the group default - while the stock path next to it used a
    third, and two answers to "which shop" is the whole of the problem.

    Still ends at the default branch rather than refusing, because a till that
    will not sell is not an acceptable answer to a configuration question; the
    stamp is at least recorded and the log above names what could not be
    resolved.
    """
    from ..services import branches as branch_svc
    # The same three lines stood in five files, and `default_branch` at the
    # end of them is Central Avenue. Asked once, in one place, now.
    return branch_svc.standing_at(db, user)



def _hand_set_price(db: Session, user, override_id, product_id: int):
    """Turn "this line was authorised at another price" into the price itself.

    The same rules the dispensary applies, because it is the same decision: the
    browser quotes a record id and the figure is read off the row that was
    written when somebody's code was accepted. Refuses somebody else's
    authorisation, one given for a different medicine, and one already spent —
    the three ways a single approval becomes a standing discount.
    """
    if not override_id:
        return None, None
    row = db.get(PriceOverride, int(override_id))
    if row is None:
        raise HTTPException(status_code=404,
                            detail="That price authorisation could not be found.")
    if row.requested_by_id != user.id:
        raise HTTPException(status_code=403,
                            detail="That price authorisation was issued to somebody else.")
    if row.product_id != product_id:
        raise HTTPException(status_code=400,
                            detail="That price authorisation was given for a different medicine.")
    if row.sale_item_id or row.used_at:
        raise HTTPException(status_code=409,
                            detail="That price authorisation has already been used.")
    return row, float(row.now)


log = logging.getLogger("rx5000.pos")

router = APIRouter(prefix="/api/pos", tags=["pos"])

LOYALTY_EARN_RATE = 0.01      # 1 point per R100 -> points = total * rate
# 1 point = 1 unit of base currency when redeemed. Imported rather than
# declared, so the till and the drawer cannot disagree about what a point
# is worth.
from ..services.cashup import LOYALTY_POINT_VALUE  # noqa: E402


CARD_FIELDS = ("card_auth_code", "card_reference", "card_last4",
               "card_scheme", "terminal_id", "card_batch")


def _record_card_tender(sale: Sale, body) -> None:
    """Copy the terminal slip detail onto the sale so it can be reconciled."""
    if sale.payment_method != "card":
        return
    for field in CARD_FIELDS:
        value = (getattr(body, field, "") or "").strip()
        if value:
            setattr(sale, field, value[:40])


@router.post("/expiry-needed")
def expiry_needed(lines: list[dict] = Body(..., embed=True),
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Which lines in this basket need the date read off the pack.

    Asked as the basket is built rather than when Complete Sale is pressed, so
    the cashier answers while the box is still in their hand instead of being
    refused with a queue behind them.

    `lines` is [{product_id, quantity}] with the quantity in PACKS, which is what
    a till counts in. The shelf is in dispensable units, so it is converted here.
    The dispensary asks the same question in units and gets the same answer.
    """
    branch_id = _till_branch(db, user)
    wanted: list[tuple[Product, int]] = []
    for line in lines:
        product = db.get(Product, int(line.get("product_id") or 0))
        if product is None:
            continue
        wanted.append((product, helpers.in_units(
            product, int(line.get("quantity") or 0), True)))
    return pack_dates.needed(db, branch_id, wanted)


def _settle_split_tender(db: Session, sale: Sale, body, amount_due: float,
                         drawer_id: int | None = None) -> None:
    """Settle a sale from an explicit list of tenders, possibly across currencies.

    Each tender is converted to base at the rate in force and recorded with that
    rate. Change is written back as a negative tender in whichever currency it
    was handed over, so each drawer can be reconciled independently — paying in
    USD and taking ZiG change moves both.

    `drawer_id` is stamped on every payment and on the change, because the
    change came out of the same drawer the notes went into.
    """
    try:
        collected = 0.0
        for line in body.tenders:
            if line.amount <= 0:
                continue
            tender = currency.record_tender(
                db, sale, method=line.method,
                currency_code=line.currency_code or currency.base_code(),
                amount=line.amount, reference=line.reference,
                # The till has known which wallet since the day the mobile
                # money screen was built. It just had nowhere to put it.
                instrument=getattr(line, "instrument", "") or getattr(line, "wallet", ""),
                shift_id=drawer_id,
            )
            collected += tender.amount_in_base

        collected = round(collected, 2)
        if collected + 0.005 < amount_due:
            short = round(amount_due - collected, 2)
            # Short, and sometimes that is the answer.
            #
            # A patient who can find twenty of fifty-seven today still needs
            # their medicine, and refusing is what makes a counter ring the
            # whole thing up as cash and lose the difference where nobody can
            # find it. So the shortfall is allowed to become a debt, but only
            # deliberately, and only with a pharmacist behind it, because the
            # pharmacy is lending money and somebody has to own that.
            if not getattr(body, "part_payment", False):
                raise HTTPException(
                    status_code=400,
                    detail=f"Tendered {collected} of {amount_due}, short by {short}"
                           f"{currency.base_code()}. Mark it as a part payment to "
                           f"let the patient owe the balance.",
                )
            if not sale.patient_id and not sale.account_id:
                raise HTTPException(
                    status_code=400,
                    detail="A balance has to be owed by somebody. Link the "
                           "patient, or choose an account, before taking a "
                           "part payment.")
            sale.status = "part_paid"
            return

        change_base = round(collected - amount_due, 2)
        if change_base > 0:
            change_code = (body.change_currency or "").upper() or _default_change_currency(body)
            currency.record_tender(db, sale, method="cash", currency_code=change_code,
                                   amount=currency.from_base(change_base,
                                                             change_code,
                                                             currency.current_rate(db, change_code)),
                                   is_change=True, shift_id=drawer_id)
        sale.change_due = change_base
        sale.amount_tendered = collected
    except currency.CurrencyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _default_change_currency(body) -> str:
    """Give change in the currency most of the payment arrived in."""
    cash = [t for t in body.tenders if t.method == "cash" and t.amount > 0]
    if cash:
        return (cash[-1].currency_code or currency.base_code()).upper()
    return currency.base_code()


#: What a till may be told it was paid with. A claim is not on the list.
#:
#: THE TILL DOES NOT CLAIM, AND THIS IS WHERE THAT STOPS BEING OPTIONAL.
#:
#: A claim is an adjudication: it needs the script, the prescriber, the
#: diagnosis and the lines the scheme is being asked to pay for, and all four
#: exist at the dispensary and nowhere else. What reaches the till is the
#: answer - what the funder took, and what is left for the patient. That
#: remainder is ordinary money and is collected in the ordinary way.
#:
#: The tender buttons have said so for a while: both till screens pass
#: `allowAid={false}` and no medical aid button is drawn. The server went on
#: accepting one anyway, from a single `payment_method` and from a line inside
#: a split, and would raise a real claim against a real funder for it. A rule
#: that lives only in the markup is a rule that holds until somebody posts the
#: request themselves, replays an offline queue, or reads the API and does the
#: obvious thing.
#:
#: An over-the-counter medicine a customer wants claimed is not an exception:
#: it is a dispensing, and it goes through the dispensary, which is the screen
#: that can ask the questions a claim is made of.
#:
#: WHAT THE CODE THIS REPLACED HAD LEARNED, kept because the lesson outlives
#: the branch and whoever reopens this door will need it:
#:
#: A medical aid line inside a SPLIT is a claim exactly as it is on its own.
#: The split branch once returned before the single-method one, so a sale
#: settled half by scheme and half by cash recorded the scheme's share as
#: collected and never billed anybody for it. The medicine went out, the books
#: showed the money in, and the funder was never asked - which surfaces months
#: later as an ageing debtor nobody can explain. Any future tender that stands
#: for somebody else's money has to raise the claim or refuse the tender; there
#: is no third option where it quietly counts as paid.
CLAIM_IS_NOT_A_TILL_TENDER = (
    "A claim cannot be raised at the till. The scheme is billed where the "
    "medicine is dispensed, and whatever the scheme does not cover arrives "
    "here as the amount to collect. If this needs to be claimed, dispense it "
    "from the dispensary instead."
)


def _scheme_share(db: Session, sale: Sale) -> float:
    """What a funder has accepted on this sale, and the till must not ask for.

    THE RULE ITSELF NOW LIVES IN `services/till.py`, and this is the name the
    settlement below and two test modules already call it by. It moved because
    a third caller appeared — the prompt that calls a cashier to the counter —
    and an arithmetic that decides what a patient is charged cannot have three
    copies: the figure on the prompt, the figure on the row and the figure the
    server actually collects have to be the same figure or somebody is charged
    twice for a scheme's share.
    """
    return till.scheme_share(sale)


def _settle_payment(db: Session, sale: Sale, payment_method: str,
                    amount_tendered: float, points_redeemed: int, user: User,
                    body_tenders=None, drawer_id: int | None = None,
                    acting: User | None = None,
                    nothing_collected: bool = False) -> None:
    # TWO PEOPLE, AND THEY ARE NOT THE SAME QUESTION.
    #
    # `user` owns the SESSION, which is what says which drawer this money is
    # going into: a drawer belongs to whoever opened it and will count it at
    # the end, for the length of a shift. `acting` is whoever is STANDING
    # there now, which is what `settled_by_id` means. On a shared till those
    # are different people several times an hour.
    #
    # Defaulted to `user` so the two test modules that call this by name, and
    # any path that has not been handed an actor, behave exactly as before.
    patient = db.get(Patient, sale.patient_id) if sale.patient_id else None
    # Whose drawer this money is going into. Taken from the caller where it has
    # already insisted on one, and otherwise from whatever this person has
    # open, so a path that settles without going through that check still
    # records the truth rather than nothing.
    if drawer_id is None:
        standing = shifts_router.current_open_shift(db, user.id)
        drawer_id = standing.id if standing else None

    # Refused before anything is stamped on the sale, so a rejected tender
    # leaves the sale exactly as it was rather than half settled.
    asked = {(payment_method or "").strip().lower()}
    if body_tenders is not None:
        asked |= {(t.method or "").strip().lower()
                  for t in (getattr(body_tenders, "tenders", None) or [])
                  if getattr(t, "amount", 0) > 0}
    if "medical_aid" in asked:
        raise HTTPException(status_code=400, detail=CLAIM_IS_NOT_A_TILL_TENDER)

    # Whoever is taking the money, taking it. Stamped here rather than left to
    # `cashier_id`, which says who rang the sale up: on a dispensary sale that
    # is the dispenser, and crediting them with cash a cashier counted at the
    # front is how one person is asked to answer for another's drawer.
    sale.settled_by_id = (acting or user).id
    sale.settled_at = datetime.utcnow()

    # Loyalty redemption is a tender, not a price reduction: sale.total (and
    # therefore VAT) stays intact; points settle part of the amount due.
    redeem_value = 0.0
    if points_redeemed:
        if not patient:
            raise HTTPException(status_code=400, detail="Loyalty redemption requires a linked patient")
        held = patient.loyalty_points or 0
        if held < points_redeemed:
            raise HTTPException(status_code=400,
                                detail=f"Patient only has {held} points")
        redeem_value = min(points_redeemed * LOYALTY_POINT_VALUE, sale.total)
        points_redeemed = int(redeem_value / LOYALTY_POINT_VALUE)
        patient.loyalty_points = held - points_redeemed
        sale.loyalty_points_redeemed = points_redeemed

    # What is still owed, not what the sale came to.
    #
    # A part-paid sale is settled a second time when the patient comes back
    # with the rest, and asking for the whole total again is asking them to pay
    # twice. Anything already tendered against this sale comes off first.
    #
    # AND WHAT THE SCHEME ALREADY TOOK COMES OFF TOO.
    #
    # A dispensary sale reaches the till adjudicated: the funder has accepted
    # a share and `patient_liable` is the rest. The till is collecting that
    # rest and nothing else.
    #
    # It did not come off here, so the sale still wanted its whole total - and
    # the only way to close that arithmetic was for the till to post the
    # scheme's share as a TENDER called "medical aid", as though a cashier had
    # been handed money by a funder standing at the counter. It balanced the
    # books by writing down something that did not happen, and it is why a
    # till appeared able to pay with a claim at all.
    #
    # Taken off the amount due instead, the scheme's share is simply not the
    # till's to collect, no fictional tender is needed, and the guard above
    # can refuse a claim at a till without breaking the one case that was
    # relying on it.
    #
    # Through `till.owed_on`, the same subtraction the awaiting-payment list,
    # the till and the step-up check above all read. Two copies of it is how
    # a screen offers to collect one figure and the server insists on
    # another.
    # SAID RATHER THAN ASKED WHERE THE SALE IS ONE MILLISECOND OLD.
    # `nothing_collected` is the counter creating the sale it is settling:
    # no tender can exist against a row this request inserted, so the
    # question is a round trip - about 95ms of a cashier's wait on the
    # hosted database - to be told nought. Every other caller asks, because
    # a bag sent over from the dispensary may have been part-paid an hour
    # ago and getting that wrong asks a customer for money twice.
    already = (0.0 if nothing_collected
               else _paid_on(db, [sale.id]).get(sale.id, 0.0)
               if sale.id else 0.0)
    amount_due = till.owed_on(sale, already + redeem_value)
    sale.payment_method = payment_method
    sale.currency_code = sale.currency_code or currency.base_code()

    # ON ACCOUNT, WHICH IS THE ABSENCE OF A PAYMENT AND NOT A WAY OF MAKING ONE.
    #
    # It has to be decided here, ahead of everything below, because every path
    # below ends at `status = "paid"` - and that is exactly wrong for this one.
    # Settling on account would write the debt off in the act of creating it:
    # the goods gone, the sale closed, and nothing anywhere saying anybody owes
    # for it. `HOW_PAID` has said what this means all along - "No tender is
    # ever written for this: the pharmacy is owed, and the money arrives later
    # against the account rather than at the till" - and nothing could produce
    # the state it describes.
    #
    # So: no tender, because there is nothing in the drawer to count. No
    # `paid`, because nobody has paid. `transferred_at` and `account_id`
    # stamped, which is what the aged analysis and Money owed read.
    if payment_method == "account":
        account = db.get(CreditAccount, sale.account_id) if sale.account_id else None
        if account is None:
            raise HTTPException(
                status_code=400,
                detail=("A sale can only go on account if it says whose "
                        "account. Choose the customer's account first."))
        if not account.usable:
            raise HTTPException(
                status_code=400,
                detail=(f"{account.name} is closed, so nothing further can be "
                        f"charged to it. It can still be paid off."))
        sale.transferred_at = sale.transferred_at or datetime.utcnow()
        sale.transferred_by_id = (acting or user).id
        # The stock went out of the door whichever way the bill is settled, and
        # it is not waiting for the money. Billed here exactly as a paid sale
        # bills it, because for the shelf nothing is different.
        stock_at_the_till.bill_the_stock(db, sale, (acting or user).id)
        # MONEY ALREADY PAID IS SPENT ON THIS BILL BEFORE ANYBODY IS
        # ASKED FOR IT AGAIN. An account that overpaid last month has
        # that money sitting on it, and chasing a bill it already
        # covers is how a pharmacy loses trust in its own books. No
        # drawer moves - see `account_collect.apply_credit`.
        #
        # THIS USED TO SIT BELOW THE `return` ON THE NEXT LINE.
        #
        # It was added by "Money already paid is spent on the next bill, and
        # no drawer moves", which is the whole of what that change was for,
        # and the `return` was already there from phase 1 - so the feature
        # shipped unreachable and every account that had overpaid went on
        # being chased for a bill its own credit already covered. Nothing
        # failed and nothing was logged, because dead code does not complain.
        # Guarded now by `a-credit-already-paid-is-spent.py`, which calls the
        # handler rather than reading it.
        account_collect.apply_credit(db, account.id)
        return

    # Split tender takes over when supplied — the single-tender fields below
    # stay for callers that never need more than one payment.
    if getattr(body_tenders, "tenders", None):
        _settle_split_tender(db, sale, body_tenders, amount_due, drawer_id)
        methods = {t.method for t in body_tenders.tenders if t.amount > 0}

        # No medical aid line can be here: the guard at the top of this
        # function refuses one before anything is stamped on the sale. See
        # CLAIM_IS_NOT_A_TILL_TENDER.
        sale.payment_method = methods.pop() if len(methods) == 1 else "split"
        # Points are earned on what has actually been paid, not on what was
        # rung up: a patient owing half the sale has not spent it yet.
        if patient and sale.status != "part_paid":
            earned = int(amount_due * LOYALTY_EARN_RATE)
            sale.loyalty_points_earned = earned
            # A PATIENT WHO HAS NEVER EARNED A POINT HAS NULL, NOT NOUGHT.
            # `default=0` on the column is applied by the ORM on insert, so
            # every patient loaded by an importer carries NULL - and `None +=
            # int` threw a 500 on the one press that takes the money. The
            # cashier could not bill the sale at all. Read it as nought here
            # and everywhere else below, and the stored value stops being
            # NULL the first time anything is added to it.
            patient.loyalty_points = (patient.loyalty_points or 0) + earned
        if sale.status != "part_paid":
            sale.status = "paid"
            stock_at_the_till.bill_the_stock(db, sale, (acting or user).id)
        return

    if payment_method == "cash":
        if amount_tendered + 0.005 < amount_due:
            # Short, and sometimes that is the answer — the same judgement the
            # split-tender path above already makes.
            #
            # It was not made here. `part_payment` was honoured only when the
            # till sent a list of tenders, so the identical request expressed as
            # a single cash amount was refused outright. One intention, two
            # settlement paths, and only one of them had heard of it: a counter
            # taking twenty of fifty-seven got "Amount tendered is less than the
            # amount due" and no way past it, which is how the whole thing gets
            # rung up as cash and the difference lost where nobody can find it.
            if not getattr(body_tenders, "part_payment", False):
                short = round(amount_due - amount_tendered, 2)
                raise HTTPException(
                    status_code=400,
                    detail=f"Tendered {amount_tendered:.2f} of {amount_due:.2f}, "
                           f"short by {short:.2f}. Mark it as a part payment to "
                           f"let the patient owe the balance.")
            if not sale.patient_id and not sale.account_id:
                raise HTTPException(
                    status_code=400,
                    detail="A balance has to be owed by somebody. Link the "
                           "patient, or choose an account, before taking a "
                           "part payment.")
            # Recorded as a tender, like every other way of taking money.
            currency.record_tender(
                db, sale, method="cash",
                currency_code=currency.base_code(), amount=amount_tendered,
                reference="part payment",
                # The drawer that took THIS part of it. The balance will be
                # collected another day, very likely at another till, and each
                # of them should be asked for what it actually holds.
                shift_id=drawer_id)
            sale.amount_tendered = amount_tendered
            sale.change_due = 0.0
            sale.status = "part_paid"
            return
        sale.amount_tendered = amount_tendered
        sale.change_due = round(amount_tendered - amount_due, 2)
        took, change = amount_tendered, sale.change_due
    else:  # card, swipe, a phone — one instrument, settled in full.
        # Not account. That returns above, before anything below can stamp
        # `paid` on a bill nobody has paid.
        sale.amount_tendered = amount_due
        sale.change_due = 0.0
        took, change = amount_due, 0.0

    # AND IT IS RECORDED, NOT MERELY STAMPED ON THE SALE.
    #
    # "A settled sale can get away with `amount_tendered` alone because nothing
    # asks it again" is what stood here, and it was wrong six times over. What
    # asks it again:
    #
    #   `cashup.instrument_totals` / `system_totals`   the cash office sheet
    #   `cashup.taken_with_no_drawer`                  money off a round
    #   `shifts_router._totals`                        the open drawer's screen
    #   `shifts_router.takings`                        takings per currency
    #   `dispensary_performance`                       the takings headline
    #   `supply_facts.how_paid`                        how the patient paid
    #   `branch_scorecard`                             takings per shop
    #
    # Every one of them grew its own fallback, each reading the sale back and
    # guessing from `amount_tendered`, `change_due` and `payment_method` what a
    # row in `sale_tenders` would have said outright. Three of those guesses
    # have been wrong in production and cost real money to find: 254.25 missing
    # from a month's takings headline, every ordinary cash sale reported as "On
    # account", and 814.36 of shortage invented against cashiers at CareXpress
    # because a claimed sale was counted at the whole bill when the patient had
    # handed over the shortfall alone.
    #
    # The shape of that last one says it best. A sale totalling 154.00 where
    # the scheme covered all but 21.00 is settled here with 21.00: the sale
    # says `total` 154.00, `amount_tendered` 21.00, `payment_method` cash, and
    # a reader has no way to tell that apart from a 154.00 bill somebody
    # underpaid. The drawer holds 21.00. Nothing recorded that.
    #
    # So it is recorded. One tender for what was handed over, and, where the
    # customer got money back, change as a negative tender exactly as the
    # split-tender path writes it - because change physically leaves the
    # drawer, and a drawer is counted on what stayed in it.
    #
    # 411 of the 918 settled sales at the live pharmacy came through here and
    # said nothing. Those stay as they are; the fallbacks are what reads them,
    # and they remain for exactly that reason. Nothing settled from today on
    # needs guessing about.
    code = currency.base_code()
    currency.record_tender(
        db, sale, method=payment_method, currency_code=code, amount=took,
        # The drawer that took it. The same fact the split path records, and
        # the reason a balance collected at another till lands in that till.
        shift_id=drawer_id)
    if change > 0.005:
        currency.record_tender(db, sale, method="cash", currency_code=code,
                               amount=change, is_change=True,
                               shift_id=drawer_id)

    if patient:
        earned = int(amount_due * LOYALTY_EARN_RATE)
        sale.loyalty_points_earned = earned
        patient.loyalty_points = (patient.loyalty_points or 0) + earned

    sale.status = "paid"
    # BILLED, SO THE SHELF COMES OFF NOW. Does nothing for an ordinary sale,
    # whose stock went when it was dispensed - which is nearly all of them. It
    # acts only on one whose claim was refused, where the goods were left on
    # the shelf deliberately until somebody paid for them. "Sent to the till"
    # is not "billed", and this is the line that knows the difference. See
    # `services/stock_at_the_till`.
    stock_at_the_till.bill_the_stock(db, sale, (acting or user).id)


def _basket_onto(db: Session, sale: Sale, items, *, user: User,
                 x_step_up: str, pack_expiries, patient_id,
                 acting: User | None = None) -> tuple[float, float]:
    """Put a basket of front-shop lines onto a sale, and move the stock.

    WHY THIS IS A FUNCTION AND NOT A LOOP INSIDE ONE ENDPOINT

    Two endpoints build counter lines now: the ordinary till sale, and adding
    goods to a bag the dispensary has already sent over — a patient who owes a
    shortfall and picks up a toothbrush on the way to the counter, which is one
    receipt and one payment rather than two.

    Everything refused in here is refused for both: a retired code, a schedule
    that may not be sold at a till, a pack with no expiry date on the shelf, a
    price nobody authorised. A second copy of this loop would be a second place
    for a prescription-only medicine to be sold over the counter, and that is
    precisely the hole the schedule check below was written to close.

    Returns what it added, ex-VAT and VAT, so the caller can total a new sale
    or add to an existing one.
    """
    subtotal = vat_total = 0.0
    # EVERY LINE'S LOCK FIRST, THEN ONE READ OF THE BASKET AND ONE OF THE
    # SHELF.
    #
    # `lock_product` did three things per medicine - take the lock, flush,
    # re-read that one row - and `consume_stock_fefo` then read the shelf
    # itself, so a five item basket spent five locks, five flushes, five
    # re-reads and five shelf reads: about twenty round trips, nearly two
    # seconds of a cashier's wait on the hosted database, for work that only
    # has to happen once. `lock_products` already existed for the dispensary,
    # which is where the fix for that was written; the till never called it.
    #
    # And the locks are taken BEFORE the basket is read rather than after, so
    # the read happens once. Locking first is what makes "nothing has changed
    # since I looked" true, and a read made under the lock needs no second
    # look. See `concurrency.lock_product_ids`.
    from .. import concurrency as _concurrency
    from ..services import branches as _branches
    stock_user = (acting or user).id
    shelf_branch = (_branches.branch_of(db, stock_user)
                    or _branches.default_branch(db).id)
    _concurrency.lock_product_ids(db, [l.product_id for l in items])
    # One query for the basket rather than one a line: a ten-item sale was ten
    # round trips before the till could total it.
    basket = {p.id: p for p in db.query(Product)
              .filter(Product.id.in_([l.product_id for l in items]))
              # These rows may already be in the identity map from earlier in
              # the request, in which case the query would hand back the
              # cached copy and the read under the lock would read nothing.
              .populate_existing().all()}
    # The dates the cashier read off the packs, written onto this branch's stock
    # before anything is drawn from it. A shop whose opening count arrived with
    # no expiry dates cannot sell anything at all until this happens, and the
    # person holding the box is the only one who can answer.
    pack_dates.apply(db, _till_branch(db, user), user.id, basket, pack_expiries)
    shelf = helpers.shelf_for(db, [l.product_id for l in items], shelf_branch)
    #: A hand-set price is linked to the line it discounted, which needs the
    #: line's id - the one thing in this loop that a flush has to have
    #: happened for. Collected and linked after the single flush below, so a
    #: basket with no overrides on it (nearly all of them) never flushes here
    #: at all and the commit does the whole basket in one go.
    priced_by_hand: list[tuple] = []
    for line in items:
        product = basket.get(line.product_id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {line.product_id} not found")
        # A retired line is hidden from the search and was still accepted by
        # the endpoint: a stale tab or an old barcode would sell it.
        helpers.refuse_if_retired(product, "sold")
        # A TILL IS NOT A DISPENSARY.
        #
        # This endpoint had no opinion about schedules at all: it did not import
        # `schedule_policy`, and its only guards were empty basket, not found
        # and retired. The till searches the whole catalogue rather than the
        # counter range, so a cashier could find a PP10, basket it and sell it
        # with no prescription, no prescriber, no pharmacist and no refusal
        # anywhere in the stack. Worse, `record_register_entry` below then
        # wrote it into the controlled register with none of that attached, so
        # the register an inspector reads carried a supply nobody could account
        # for.
        #
        # Refused here rather than only in the search, because a search filter
        # is a convenience and this is the rule: an old tab, a stale barcode or
        # a client that simply posts an id must all be refused the same way.
        # The dispensary applies the same policy from the same pack, so the two
        # cannot drift.
        _policy = schedule_policy.policy_for(product.schedule)
        if _policy.route in ("prescription", "controlled", "prohibited"):
            _code = schedule_policy.code_for(product.schedule)
            raise HTTPException(
                status_code=400,
                detail=(f"{product.name} is {_code} and cannot be sold at a "
                        "till. Dispense it in the dispensary, where the script, "
                        "the prescriber and the register entry are recorded."),
            )
        # A price set by hand, if one was authorised for this line. Read off the
        # record the code wrote, never off the request: a till that could name
        # its own price has gone round the password rather than through it.
        authorised, hand_set = _hand_set_price(
            db, user, getattr(line, "price_override_id", None), product.id)
        unit_price = hand_set if hand_set is not None else product.unit_price
        # units ok: the till sells PACKS at the pack price, and consumes
        # stock with in_packs=True below, so both sides are packs.
        line_total = round(unit_price * line.quantity, 2)
        line_ex = round(line_total / (1 + product.vat_rate), 2)
        subtotal += line_ex
        vat_total += line_total - line_ex
        sale_item = SaleItem(
            sale_id=sale.id, product_id=product.id,
            description=f"{product.name} {product.strength}".strip(),
            quantity=line.quantity, unit_price=unit_price,
            unit_cost=product.cost_price or 0.0,
            vat_rate=product.vat_rate, line_total=line_total,
        )
        db.add(sale_item)
        # ON THE SALE'S OWN COLLECTION TOO, where it is already loaded.
        #
        # `sale_id` alone leaves `sale.items` unloaded, so the ledger posting
        # downstream read the lines back out of the database - lines this
        # request had just written. Appending keeps the collection true as it
        # grows. Guarded, because `_basket_onto` also serves a sale read from
        # the database, whose collection may legitimately not be loaded; in
        # that case the `sale_id` above is what attaches it, exactly as
        # before.
        if "items" in sale.__dict__:
            sale.items.append(sale_item)
        if authorised is not None:
            # The authorisation follows the money, so "who discounted this sale"
            # is one join rather than a search.
            priced_by_hand.append((authorised, sale_item))
        if product.category != "airtime":
            # FEFO batch consumption — expired stock is never sold
            # A counter sale is a box: `line.quantity` counts packs, which is
            # also why POS still prices at the pack price. The shelf is in
            # tablets, so the box has to be converted on the way out.
            # Settled before the shelf is touched. The front lot passes
            # without ceremony; any other needs a reason and a password.
            from ..services import branches as _br
            prefer, why_taken = fefo.authorise(
                db, product=product, batch_id=line.batch_id,
                # The BRANCH is the session's: it is where this machine
                # stands, which does not change with who is at it.
                branch_id=_br.branch_of(db, user.id),
                reason=line.batch_reason, note=line.batch_note,
                user=user, acting=(acting or user), token=x_step_up)
            helpers.consume_stock_fefo(
                db, product, line.quantity, "sale", stock_user,
                reference=sale.sale_number, sale_item=sale_item,
                in_packs=True, branch_id=shelf_branch,
                already_locked=True, shelf=shelf,
                prefer_batch_id=prefer, override_note=why_taken,
            )
            helpers.record_register_entry(
                db, product, -line.quantity, "dispense", user.id,
                patient_id=patient_id, reference=sale.sale_number,
            )
    if priced_by_hand:
        db.flush()
        for authorised, sale_item in priced_by_hand:
            authorised.sale_item_id = sale_item.id
            authorised.used_at = datetime.utcnow()
    return round(subtotal, 2), round(vat_total, 2)


def _billed_to(db: Session, account_id: int | None) -> int | None:
    """The account this sale is billed to, or a refusal naming why not.

    Checked here and not taken on trust. The id arrives in a request body, and
    a body naming an account this pharmacy does not have - or one somebody has
    closed since the screen was drawn - would put a debt on nobody, which is
    exactly the unattributed balance the aged analysis keeps reporting and
    cannot chase.

    Closed is refused as well as missing. A closed account can still be paid
    off, which is usually why it was closed; it cannot take anything new.
    """
    if not account_id:
        return None
    account = db.get(CreditAccount, account_id)
    if account is None:
        raise HTTPException(
            status_code=400,
            detail="That account is not on file, so this sale has nobody to "
                   "bill. Choose the account again.")
    if not account.usable:
        raise HTTPException(
            status_code=400,
            detail=f"{account.name} is closed, so nothing further can be "
                   f"charged to it. What is already owed can still be "
                   f"collected.")
    return account.id


def _customer_is_paying(body) -> bool:
    """Is the counter taking money from the person standing in front of it.

    A bag the funder settles in full takes nothing at the till: it is handed
    over, the scheme is billed, and no drawer is involved — so a dispenser
    handing one over must not be sent to open one. Everything else, cash or a
    swipe or EcoCash or a voucher or a split of them, is money arriving at a
    counter, and money arriving at a counter belongs to a drawer somebody
    opened in their own name.

    AND NEITHER IS A SALE THAT GOES ON AN ACCOUNT. Nothing is handed over: the
    pharmacy is owed, and the money arrives later by some means nobody has
    chosen yet. Requiring a drawer for it would stop a dispenser putting a
    hospital's script on the hospital's account at seven in the morning,
    before any till has been opened — and would then record the debt against a
    drawer that had nothing to do with it.
    """
    methods = {(t.method or "").strip().lower() for t in (getattr(body, "tenders", None) or [])}
    if not methods:
        methods = {(getattr(body, "payment_method", "") or "").strip().lower()}
    return bool(methods - {"medical_aid", "account", ""})


def _who_rang_it_up(db: Session, body, user: User, acting: User) -> User:
    """The acting person, or the one a replayed sale names, which is weaker.

    A sale taken while the line was down could not have its code checked, so
    the till carries the name in the body instead of in a signed header. See
    `schemas.SaleCreate.named_by_id` for the whole argument; the short version
    is that refusing to trade offline is worse than recording an unverified
    name as unverified.

    Three conditions, all of them necessary:

    * **Only a replayed sale.** An online till has a signed header available.
    * **Only within this pharmacy, and only somebody still here.** Scoped, so
      the body cannot reach another customer's staff.
    * **Only as attribution.** This function returns somebody to STAMP on a
      row. It is never handed to `permissions.check`, and the dependency that
      authorises this endpoint has already run on the session.
    """
    if not (body.taken_offline_at and body.named_by_id
            and body.named_by_id != acting.id):
        return acting
    named = (db.query(User)
             .filter(User.id == body.named_by_id, User.active)
             .first())
    if named is None:
        # Not refused. The sale is already in the drawer and the money is
        # already in the shop; what is in doubt is only whose name goes on it,
        # and the session is the honest fallback for that.
        return acting
    audit.note(db, user,
               f"A sale taken while the line was down names "
               f"{named.full_name or named.username}, who could not be asked "
               f"for a code at the time.",
               path="/api/pos/sales")
    return named


@router.post("/sales", response_model=schemas.SaleOut)
def create_sale(body: schemas.SaleCreate, background: BackgroundTasks,
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                acting: User = Depends(auth.acting_user),
                x_step_up: str = Header(default="")):
    """Direct POS sale: builds the basket, moves stock, settles payment."""
    if not body.items:
        raise HTTPException(
            status_code=400,
            detail="There is nothing on this sale. Add a line before taking "
                   "payment.")

    # A till replaying a sale it took while the line was down sends the same
    # reference every time. If this one has been seen, the sale is already on
    # the books and the right answer is the sale we already have — not a second
    # one, and not an error either, because from the till's point of view the
    # request succeeded and it needs the result to clear its queue.
    if body.client_ref:
        seen = db.query(Sale).filter(Sale.client_ref == body.client_ref).first()
        if seen:
            return seen

    # Which drawer this money goes into.
    #
    # A sale taken while the line was down went into the drawer that was open
    # when the customer paid, which may well have been counted and closed by
    # the time the till could send it. It is looked up by the moment it was
    # taken, and it is never refused for want of an open drawer: the money is
    # already in the shop and the till is only now able to say so.
    if body.taken_offline_at:
        shift = shifts_router.shift_at(db, user.id, body.taken_offline_at)
    elif _customer_is_paying(body):
        shift = shifts_router.require_drawer(db, user)
    else:
        shift = shifts_router.current_open_shift(db, user.id)
    # Resolved once, because it has to be the same person on both columns: a
    # sale whose cashier and settler disagree reads as two people where there
    # was one.
    rang = _who_rang_it_up(db, body, user, acting)
    sale = Sale(
        client_ref=body.client_ref or None,
        taken_offline_at=body.taken_offline_at,
        sale_number=helpers.next_number(db, Sale, "INV", "sale_number"),
        patient_id=body.patient_id,
        # WHO IS BILLED, where that is not the patient. Validated
        # below rather than trusted: an id from a body that names no
        # real account of this pharmacy would be a debt owed by
        # nobody, which is the one thing an account must never be.
        account_id=_billed_to(db, body.account_id),
        # WHO RANG IT UP, which is this column's own stated meaning and was
        # the session user only because that was the one person the server
        # knew about. The drawer above stays the session's: the money goes
        # where it was opened, and whoever is standing here rang it.
        cashier_id=rang.id,
        shift_id=shift.id if shift else None,
        # WHICH SHOP SOLD IT. The column has always been here and its own
        # comment says it drives the branch takings and the branch VAT return;
        # the one place that writes a counter sale never filled it, so every
        # front-shop sale was swept to the default branch on the next boot and
        # the shop that sold it could not be told from the shop that did not.
        branch_id=_till_branch(db, user),
    )
    db.add(sale)
    db.flush()

    # WHAT A SALE ONE MILLISECOND OLD CANNOT HAVE, said rather than asked.
    #
    # `sale.claim` and `sale.items` are relationships, and the session does
    # not know this row was created on the line above - so the first thing to
    # touch either of them sends a SELECT, and gets back what we already know.
    # On a cash settle that was three round trips: `till.scheme_share` and
    # `posting.post_sale` each lazy-loading a claim that no row can yet point
    # at, and `posting.post_sale` loading the lines.
    #
    # `set_committed_value` is the documented way to say "this is already
    # loaded, and it is this" without a query. It is sound here and nowhere
    # else on this path: the INSERT is two lines up, so nothing can reference
    # the sale yet. The lines are then appended to the collection below, which
    # keeps it primed as they are added.
    #
    # The reply re-reads all of it properly in one statement at the end -
    # `sale_reading.one_sale_fully`, with `populate_existing` - so nothing
    # downstream is relying on these primed values.
    set_committed_value(sale, "items", [])
    set_committed_value(sale, "claim", None)

    # WHAT THE FILING BELOW NEEDS, WHILE IT IS STILL FREE.
    #
    # The commit below expires every object in the session, so even
    # `sale.id` reloads the whole row afterwards - a journey to the database
    # to be told a number this request chose itself.
    settled_id = sale.id
    settled_branch = sale.branch_id
    settled_pharmacy = tenancy.current_pharmacy_id()
    #: And who is signed in, for the same reason again: `user` is expired by
    #: the commit too, so naming them for the background task re-read the
    #: whole user row.
    settled_by = user.id

    subtotal, vat_total = _basket_onto(
        db, sale, body.items, user=user, x_step_up=x_step_up,
        pack_expiries=body.pack_expiries, patient_id=body.patient_id,
        acting=rang)

    sale.subtotal = round(subtotal, 2)
    sale.vat_amount = round(vat_total, 2)
    sale.total = round(subtotal + vat_total, 2)

    _settle_payment(db, sale, body.payment_method, body.amount_tendered,
                    body.loyalty_points_redeemed, user, body_tenders=body,
                    drawer_id=shift.id if shift is not None else None,
                    acting=rang,
                    # The sale was inserted by this request a few lines above,
                    # so nothing can have been collected against it.
                    nothing_collected=True)
    _record_card_tender(sale, body)
    # THE REPLY IS DRAWN BEFORE THE COMMIT, NOT AFTER IT.
    #
    # WHY THAT IS A ROUND TRIP. A commit ends the transaction, so reading the
    # sale back afterwards costs a BEGIN as well as the SELECT: three journeys
    # after the last write instead of two. The receipt cannot print until this
    # reply arrives - it carries the invoice number - so that BEGIN is about
    # 95ms of a customer standing at the counter waiting for a slip.
    #
    # It is the SAME READ, moved. Inside this transaction it sees exactly what
    # the commit is about to make permanent, because every row in it was
    # written by this request; there is no other writer to race.
    #
    # FLUSHED FIRST, DELIBERATELY. `autoflush` is off in this product, so a
    # query does not push the pending basket down by itself - and
    # `one_sale_fully` uses `populate_existing`, which would read OVER the
    # lines in memory and hand back a sale with none. See
    # `an-unflushed-change-is-invisible-and-then-gone`. The flush emits the
    # statements the commit was going to emit anyway, so it costs nothing.
    #
    # AND IT IS SERIALISED HERE, into the Pydantic model, rather than returned
    # as an ORM row: the commit two lines down expires every object in the
    # session, so handing FastAPI the row would make it reload the whole graph
    # to render it - which is the journey this is removing.
    db.flush()
    reply = schemas.SaleOut.model_validate(_one_sale_fully(db, settled_id),
                                           from_attributes=True)
    db.commit()

    # PAST THIS LINE THE MONEY IS IN THE DRAWER.
    #
    # Everything below is bookkeeping, filing and paperwork about a payment
    # that has already happened. None of it may tell the counter the payment
    # failed, because the counter's only way to act on "it failed" is to take
    # the money again.
    #
    # That is not hypothetical. Care Xpress's first live billing - a $7.90
    # shortfall - was taken, tendered and settled, and the cashier
    # was shown "Something went wrong at our end. The pharmacy's support log
    # has the detail." She had no way to know she was holding a paid bag.
    #
    # Two of these steps already said in their own comments that they were
    # non-fatal, and one of them genuinely was. Saying it is not the same as
    # being it, so it is enforced here rather than described.
    # Post to the ledger. Deliberately after the sale is committed and
    # deliberately non-fatal: the medicine has gone out, and the bookkeeping
    # must not be able to undo that. A refusal lands on the unposted queue.
    # THE LEDGER, AFTER THE COUNTER HAS ITS REPLY.
    #
    # Posting a sale costs about twenty round trips - the chart, the period,
    # the reference, the entry, five journal lines and the balance check - and
    # at 95ms each that is nearly two seconds of somebody standing at a till
    # waiting for bookkeeping that was never going to change what they pay.
    #
    # Nothing about the accounting changes except when it happens. It was
    # already run after the money, committed on its own, and left logged on
    # failure. If this task never runs, `/api/ledger/unposted` lists the sale
    # and `/api/ledger/backfill` posts it - the existing feature for the
    # existing failure. See `posting.post_in_background`.
    background.add_task(posting.post_in_background, settled_id,
                        settled_pharmacy, settled_branch, settled_by)
    # HOW IT WAS PAID, RECORDED WHERE IT WAS PAID.
    #
    # This writes the payment method onto every dispensing behind the sale, so
    # it follows the medicine onto the patient's record, the reports and the
    # printed documents. It used to be called by the counter sale alone, which
    # settled itself in the dispensary — so a script sent to the till, which is
    # most of them, was settled here and the fact was never written. Now that
    # nothing settles anywhere else, this is the only place that knows.
    #
    # Non-fatal and after the commit, for the same reason as the posting
    # above: the money is in the drawer and a bookkeeping detail must not undo
    # that. AND NOW IN THE SAME BACKGROUND TASK as the posting, which is the
    # same argument carried one step further: it reads every dispensing behind
    # the sale and writes the payment method onto them, which no part of the
    # counter's reply shows and nobody at the till can act on. It cost a round
    # trip on every counter sale to be told a front-shop sale has no
    # dispensings. See `posting.post_in_background`.
    # Drawn above, before the commit. See the note there.
    return reply


def _would_leave_a_balance(db: Session, sale: Sale, body) -> bool:
    """Would this payment actually create a debt, or does it close the sale?

    THE AUTHORISATION IS FOR THE DEBT, NOT FOR THE DIALOG.

    The till marks every payment made through "Take part of it" as a part
    payment, because that is the screen the cashier opened. It is the wrong
    thing to read. A patient owing $375.00 who hands over $200 in notes and
    $175 on EcoCash has paid in full; the fact that they did it on the
    part-payment dialog, in two pieces, is an accident of which button was
    nearest. Asking for a pharmacist's password there asks somebody to
    authorise a loan that is not being made, under a heading — "Let a patient
    owe the balance" — that contradicts the sentence the same screen has just
    printed in green: "That settles it in full. Nothing will be owed."

    So the flag is treated as permission to go short rather than a declaration
    that this payment IS short, and the question is asked of the arithmetic.
    The same arithmetic `_settle_payment` uses, through the same `owed_on`, so
    the two cannot answer differently: what the scheme is carrying and what has
    already been collected both come off before anything is compared.
    """
    return _offered_in_base(db, body) + 0.005 < _amount_due(db, sale, body)


def _amount_due(db: Session, sale: Sale, body) -> float:
    """What is left to collect on this sale, in base currency.

    One subtraction, in one place, because three things take it off: the
    funder's accepted share, whatever has already been tendered, and any
    loyalty points being redeemed. Points are passed to `owed_on` as money
    already collected, which is what they are — a tender the patient paid for
    in advance by shopping here.
    """
    already = _paid_on(db, [sale.id]).get(sale.id, 0.0) if sale.id else 0.0
    return till.owed_on(sale, already + _redeemed_value(sale, body))


def _redeemed_value(sale: Sale, body) -> float:
    """What loyalty points would settle of this sale, in base currency.

    Clamped to the sale exactly as `_settle_payment` clamps it, because a
    patient with more points than the bill does not get change in cash.
    """
    points = int(getattr(body, "loyalty_points_redeemed", 0) or 0)
    if not points:
        return 0.0
    return min(points * LOYALTY_POINT_VALUE, float(sale.total))


def _offered_in_base(db: Session, body) -> float:
    """What this request is actually handing over, in base currency.

    Converted here rather than trusted as typed: a till taking 5,000 ZiG is
    offering a few dollars, and comparing the raw figure to a dollar total
    would read a shortfall as a settlement or the reverse. The rate used is
    today's, which is the rate `currency.record_tender` will stamp on the
    tenders a moment later.

    A card or mobile payment sent without a tender list carries no amount at
    all — the single-tender path settles whatever is due by definition — so
    it is read as covering the lot. Only cash can be short that way, and it
    says how short in `amount_tendered`.
    """
    lines = getattr(body, "tenders", None) or []
    if lines:
        total = 0.0
        for line in lines:
            if line.amount <= 0:
                continue
            code = (line.currency_code or currency.base_code()).upper()
            total += currency.to_base(line.amount, code,
                                      currency.current_rate(db, code))
        return round(total, 2)
    if (getattr(body, "payment_method", "") or "").strip().lower() == "cash":
        return round(float(getattr(body, "amount_tendered", 0.0) or 0.0), 2)
    return float("inf")


def _require_part_payment_approval(db: Session, user: User, token: str,
                                   acting: User | None = None) -> None:
    """A debt needs a pharmacist's name against it.

    Not because a cashier is untrusted, but because "she will bring it on
    Friday" is a decision about the pharmacy's money made under the eye of
    somebody who cannot pay, and the person who made it should be recorded.
    """
    if not token:
        # 428, in the shape the rest of the application already speaks.
        #
        # Not 403: the till's `guarded` helper watches for 428 and raises the
        # authorisation prompt, and a 403 would simply have shown the cashier
        # an error with no way past it. Matching `require_step_up` means the
        # prompt that already exists works here without a second one.
        detail = {"error_code": "STEP_UP_REQUIRED",
                  **stepup.describe("sale.part_payment")}
        detail["message"] = ("Letting a patient owe the balance needs a "
                             "pharmacist's password.")
        raise HTTPException(status_code=428, detail=detail)
    try:
        # The grant was minted against whoever is standing here, so it has
        # to be redeemed against them: `redeem` refuses a grant issued to
        # somebody else, which is the rule that keeps a 180-second
        # authorisation from being handed round a counter.
        stepup.redeem(db, action_key="sale.part_payment", token=token,
                      actor=(acting or user))
    except stepup.StepUpError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _paid_on(db: Session, sale_ids: list[int]) -> dict[int, float]:
    """What has actually been collected against each sale.

    Summed from the tenders rather than stored on the sale: a second column
    holding the same fact is a second thing to keep right, and this one only
    changes when a tender is written.

    Moved to `services/till.py` with the scheme's share, for the same reason:
    what is still owed is one subtraction and three screens now do it.
    """
    return till.collected_on(db, sale_ids)


def _best_effort(db: Session, part: str, run, missing: list[str]):
    """One part of a combined read, which may not take the others down.

    WHY THIS IS HERE AND NOT A PLAIN CALL.

    The till used to ask for these one request at a time, and every one of
    those asks had its own `.catch` on the browser side with its own
    documented fallback: a reprint button that cannot be offered says so, a
    delivery marker that cannot be read still lets the rest of the list be
    settled, a figure that cannot be read falls back to counting the page
    rather than printing a wrong one. Four requests meant three of them could
    still answer while one did not.

    One request would have thrown all of that away: a fault in the driver list
    would empty the list of bags awaiting payment, which on a till reads as
    "nobody owes anything" and the sale sits unsettled all day. So each part
    is read on its own and a part that refuses is NAMED in `unavailable`
    rather than returned as an empty answer - which is what lets the screen go
    on saying "this could not be read" instead of "there is none".
    """
    try:
        return run()
    except Exception:                                      # noqa: BLE001
        log.exception("The till's combined read could not answer %s", part)
        missing.append(part)
        # AND THE SESSION IS HANDED BACK USABLE. Catching is not releasing: a
        # statement that failed leaves SQLAlchemy refusing every further
        # instruction until somebody rolls back, so without this the first
        # part to refuse would take every part after it down with it - and
        # each of those would be reported as unavailable, which looks like
        # four faults rather than one.
        try:
            db.rollback()
        except Exception:                                  # noqa: BLE001
            pass
        return None


@router.get("/opening")
def till_opening(db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """What this till IS, in one request instead of three.

    WHY A COMBINED READ AT ALL, WHEN NONE OF THE PARTS IS SLOW.

    The till opened with eleven requests. Not one of them was slow; what they
    cost was eleven of everything AROUND them - a TLS leg each, six middleware
    layers each, a signed-in user read each, a transaction each - with the
    first customer of the morning already standing at the counter. Measured on
    9 December 2026: these three parts cost fifteen round trips as three
    requests and nine as one, because two thirds of them were the asking
    rather than the answering.

    THIS AND `/counter` BELOW ARE SPLIT ALONG THE ONLY LINE THAT MATTERS,
    which is how often each thing changes. What a till IS - the pharmacy's
    currencies, whose drawer is open, what an adjustment may be worth - is
    read when a cashier arrives and does not change under them. What is ON the
    counter is re-read every twenty seconds, all day, by every till in the
    shop. One envelope for both would re-read the currency list a hundred and
    eighty times an hour to learn nothing.

    Every part is its own endpoint's function, CALLED rather than copied, so
    there is no second version of any of these answers to keep in step. Those
    endpoints stay: this is an extra door, not a replacement, and the cash
    office and the offline catalogue still use them.
    """
    from .currency_router import currency_state
    from .settings_router import one as one_setting

    missing: list[str] = []

    def drawer():
        shift = shifts_router.get_current(db, user)
        return (schemas.ShiftOut.model_validate(shift, from_attributes=True)
                if shift is not None else None)

    def ceiling():
        return float(one_setting("stock.adjust_threshold", db)["value"] or 0)

    return {
        "currency": _best_effort(db, "currency",
                                 lambda: currency_state(db), missing),
        # None here means NO DRAWER IS OPEN. "We could not find out" is
        # `"drawer" in unavailable`, and the till must treat the two
        # differently: it holds the sale back where it knows there is no
        # drawer, and sends it to be judged where it does not know.
        "drawer": _best_effort(db, "drawer", drawer, missing),
        "adjust_threshold": _best_effort(db, "adjust_threshold", ceiling, missing),
        "unavailable": missing,
    }


@router.get("/counter")
def whats_on_the_counter(limit: int = 6, q: str = "", offset: int = 0,
                         db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """What is ON the counter right now, in one request instead of four.

    THE ONE THAT IS ASKED ALL DAY. `loadPending` on the till runs when the
    page opens, whenever a sale is settled, AND ON A TWENTY-SECOND BEAT - so
    four requests became four every twenty seconds, per till, for as long as
    the shop is open. Three tills is thirty-six requests a minute to draw one
    list. Measured: twenty-four round trips as four requests, fifteen as one.

    The four are one picture - the page of bags awaiting payment, the shape of
    the whole list behind that page, which of them a driver is out collecting
    for, and whatever was settled last for the reprint button - and they go
    stale together.

    `limit`, `offset` and `q` are the pending list's own, passed straight
    through, so "show all", the page controls and the search box behave
    exactly as they did.

    `waiting` IS NEVER PAGED, and that is the point of it being separate: it
    answers for the whole list - 194 bags and what they come to - while the
    rows are a page of it. A total that moved with the page would be the
    figure that was wrong and claimed to be complete, which is the fault
    `what_is_waiting` was written to end.
    """
    from .dispensing_extras_router import sales_out_with_a_driver

    missing: list[str] = []
    out = schemas.SaleOut.model_validate

    def bags():
        rows = list_sales(status="pending,part_paid", q=q, limit=limit,
                          offset=offset, db=db, _=user)
        return [out(s, from_attributes=True) for s in rows]

    def last():
        rows = list_sales(status="paid", limit=1, db=db, _=user)
        return out(rows[0], from_attributes=True) if rows else None

    return {
        "pending": _best_effort(db, "pending", bags, missing),
        "last_paid": _best_effort(db, "last_paid", last, missing),
        "waiting": _best_effort(db, "waiting",
                                lambda: what_is_waiting(db=db, _=user), missing),
        "out_with": _best_effort(db, "out_with",
                                 lambda: sales_out_with_a_driver(db), missing),
        "unavailable": missing,
    }


@router.get("/owed")
def money_owed(patient_id: int = 0, db: Session = Depends(get_db),
               _: User = Depends(get_current_user)):
    """Sales that went out without being paid for in full.

    A work list, not a report. Every row is medicine the pharmacy has already
    handed over and money it has not been given, and it stays here until
    somebody collects it, which is exactly why it has to be visible.

    TWO WAYS A SALE GETS HERE, and for a long time this read only one of them.

    A part payment leaves `part_paid` and was the only case asked for. A sale
    put on an account stays `pending` - deliberately, because it IS still
    awaiting payment - so it matched nothing here and appeared on no
    collection list at all. The one screen whose job is to say who to chase
    was silent about the debts the pharmacy had most formally agreed to carry,
    and the only trace was an aged report nobody opens daily.

    That made putting a sale on account worse than leaving it alone, which is
    the opposite of what the button is for.
    """
    query = (db.query(Sale)
               .options(*_sale_graph())
               .filter(or_(Sale.status == "part_paid",
                           and_(Sale.status == "pending",
                                Sale.transferred_at.isnot(None)))))
    if patient_id:
        query = query.filter(Sale.patient_id == patient_id)
    sales = query.order_by(Sale.created_at).limit(500).all()

    paid = _paid_on(db, [s.id for s in sales])
    rows = []
    for sale in sales:
        collected = paid.get(sale.id, 0.0)
        # WHAT THE PATIENT OWES, NOT WHAT THE SALE CAME TO.
        #
        # This was `total - collected`, which on a dispensing counts the
        # funder's accepted share as a debt the patient has not settled. A
        # script of a hundred dollars with ninety on the scheme and ten taken
        # at the counter showed as ninety still owed, on the one screen whose
        # job is to say who to chase — so the pharmacy chases a patient for
        # money a medical aid has already agreed to pay.
        #
        # `till.owed_on` is the same subtraction the till itself makes when it
        # decides what to charge, so this list and that counter now agree.
        balance = till.owed_on(sale, collected)
        if balance <= 0.005:
            continue
        person = sale.patient
        # WHO WILL BE ASKED FOR THIS MONEY. Not always the person who took the
        # goods: an account sale is collected from the account, and a row that
        # named the patient would send somebody to ask a hospital's patient
        # for a hospital's bill.
        account = sale.account
        rows.append({
            "sale_id": sale.id,
            "sale_number": sale.sale_number,
            "created_at": sale.created_at,
            "patient_id": sale.patient_id,
            "patient": (f"{person.first_name} {person.last_name}".strip()
                        if person else "Walk-in"),
            "account_id": sale.account_id,
            "account": account.name if account else "",
            "on_account": sale.transferred_at is not None,
            "phone": (person.phone or "") if person else "",
            "total": round(sale.total or 0.0, 2),
            "paid": collected,
            "covered": till.scheme_share(sale),
            "balance": balance,
            "days": (datetime.utcnow() - sale.created_at).days if sale.created_at else 0,
        })
    return {
        "items": rows,
        "total_owed": round(sum(r["balance"] for r in rows), 2),
        "patients": len({r["patient_id"] for r in rows if r["patient_id"]}),
        "accounts": len({r["account_id"] for r in rows if r["account_id"]}),
        "owed_on_account": round(
            sum(r["balance"] for r in rows if r["on_account"]), 2),
    }


@router.get("/till-call")
def till_call(db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    """What the counter is being called about, for whoever is asking.

    Polled from wherever a cashier happens to be, which is the whole point:
    money is sent to the till by somebody in another room, and the person who
    collects it was the one person the software never told.

    Deliberately narrow and deliberately safe to ask often. It answers three
    things a prompt needs — who is at the counter, what is owed on each bag
    waiting, and what the dispenser said the patient would pay with — and it
    answers "this is not your counter" as a different shape from "your counter
    is clear", because a prompt that cannot tell those apart is one nobody can
    tell is working.

    See `services/till.py` for who counts as being at a till and why it is not
    a setting somebody has to remember to tick.
    """
    return till.call(db, user)


@router.post("/sales/{sale_id}/items", response_model=schemas.SaleOut)
def add_to_sale(sale_id: int, body: schemas.SaleAddItems,
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                x_step_up: str = Header(default="")):
    """Add front-shop goods to a sale that is still waiting to be paid for.

    THE PATIENT WITH A SHORTFALL AND A TOOTHBRUSH.

    The dispensary sends a bag to the till with an amount to collect. On the
    way to the counter the patient picks something off a shelf, and until now
    that was a second sale: a second receipt, a second card payment, a second
    bank charge, and two rows in the day's takings for one person.

    WHAT THIS DELIBERATELY DOES NOT DO

    It does not touch the claim. The funder was asked about the medicine and
    has answered about the medicine; it is not asked about the toothbrush and
    its approved figure does not move. `patient_liable` is re-derived instead,
    because that column means "what this person owes on this sale" and every
    screen in the product reads it that way — leaving it behind would show a
    cashier one figure and charge another, which is the exact fault the
    scheme's share was moved out of the tenders to fix.

    It does not settle anything either. The sale stays where it was in the
    till's list, now worth more, and the money is taken by `pay_sale` as
    before — so a basket that was added and then abandoned leaves a bag
    waiting to be paid for, which is true, rather than a sale marked paid.
    """
    if not body.items:
        raise HTTPException(
            status_code=400,
            detail="Nothing was added. Scan at least one line first.")
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    # Only a bag that is still owed for. A settled sale has been receipted and
    # may have been filed with the revenue authority; adding a line to it would
    # change a document somebody has already been given.
    if sale.status not in till.STILL_OWED:
        raise HTTPException(
            status_code=400,
            detail=(f"{sale.sale_number} has already been settled, so nothing "
                    "can be added to it. Ring the extra goods up as their own "
                    "sale."))

    added_ex, added_vat = _basket_onto(
        db, sale, body.items, user=user, x_step_up=x_step_up,
        pack_expiries=body.pack_expiries, patient_id=sale.patient_id)

    sale.subtotal = round(float(sale.subtotal or 0.0) + added_ex, 2)
    sale.vat_amount = round(float(sale.vat_amount or 0.0) + added_vat, 2)
    sale.total = round(float(sale.subtotal) + float(sale.vat_amount), 2)

    claim = getattr(sale, "claim", None)
    if claim is not None:
        # The funder's figure stands; the rest is the patient's. Clamped, so a
        # claim approved for more than the sale now comes to cannot make the
        # till hand money back.
        #
        # BROUGHT ACROSS FIRST, because the two are not always the same money.
        # A claim to a fund NH263 register in ZiG is asked for and answered in
        # ZiG, while this sale and this till are in the base currency, so the
        # approved figure is converted at the rate the claim went out on before
        # anything is taken off the total. Subtracting it raw charged a patient
        # the difference between a dollar and twenty-six of them.
        code, rate = currency.as_claimed(db, claim)
        theirs = (float(claim.amount_approved or 0.0) if rate == 1.0
                  else currency.to_base(float(claim.amount_approved or 0.0),
                                        code, rate))
        approved = min(theirs, float(sale.total))
        # AND WHAT THE FUNDER SAID THE PATIENT OWES STAYS OWED.
        #
        # Their Patient Pay Amount can be more than the bill less what they
        # allowed, because a levy or a generic surcharge is a charge they
        # expect the counter to take rather than a reduction in what they pay.
        # Re-deriving from the total alone would have written that charge off
        # the moment somebody added a toothbrush to the bag.
        claim.patient_liable = round(
            min(max(round(max(0.0, float(sale.total) - approved), 2),
                    claim_switch.what_they_say_the_patient_owes(db, claim)),
                float(sale.total)), 2)

    db.commit()
    db.refresh(sale)
    log.info("%s items added to %s by user %s; it now comes to %.2f",
             len(body.items), sale.sale_number, user.id, sale.total)
    return sale


@router.get("/sales/{sale_id}/pay", response_model=schemas.SaleOut)
def sale_for_payment(sale_id: int, db: Session = Depends(get_db),
                     _: User = Depends(get_current_user)):
    """One sale, for a till about to take money against it."""
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    return sale


@router.get("/rounding")
def rounding_for(amount: float = 0.0, db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)):
    """The figures this one could honestly be asked for as.

    Worked out on the server, from one rule, for the same reason the coverage
    estimate is: the dispensary's dialog offers these figures and the
    settlement accepts or refuses them, and two arrangements of the same
    arithmetic would eventually disagree about which. The day they disagreed,
    somebody would be offered a figure the till then would not take.

    It answers about a bare amount rather than about a sale, because the
    moment it is asked is BEFORE the sale exists: a pharmacist pressing
    Dispense is looking at a shortfall that has not been written down yet.
    """
    cap = rounding.limit(db)
    # UP IS ITS OWN BOUND. Asking for more happens in front of the patient,
    # who can refuse; asking for less is the pharmacy giving money away
    # quietly. See rounding.DEFAULT_UP.
    up = rounding.limit_up(db)
    amount = round(max(0.0, float(amount or 0.0)), 2)
    return {
        "exact": amount,
        "limit": cap,
        "limit_up": up,
        "nearest": rounding.nearest(amount, cap, up),
        "already_round": rounding.is_round(amount),
        "choices": rounding.choices(amount, cap, up),
        # WHAT THE LIMIT IS THE ONLY THING STOPPING.
        #
        # A step on the list that never appears reads as a broken feature,
        # and the five-unit step is reachable from 4.10 and not from 2.30 on
        # a one-unit limit. So the figures that a bigger limit would allow
        # are named, with the limit stated as the reason - the dialog can
        # then say "5.00 is available if this pharmacy raised its limit"
        # rather than silently offering nothing.
        #
        # It is NOT a way round the limit: these are reported, never
        # selectable, and `rounding.apply` refuses them exactly as before.
        "beyond_limit": [row for row in rounding.choices(amount, max(cap, up, 20.0))
                         if abs(row["move"])
                         > (up if row["way"] == "up" else cap) + 0.005][:2],
    }


@router.post("/sales/{sale_id}/rounding", response_model=schemas.SaleOut)
def round_a_sale(sale_id: int, to: float | None = Body(default=None, embed=True),
                 nearest: bool = Body(default=False, embed=True),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 acting: User = Depends(auth.acting_user)):
    """Ask the counter for a round figure instead of the exact one.

    The same act as the dispensary's dialog and the same bound, from the other
    end of the shop: an over-the-counter sale has no dispenser to have decided
    it, and a bag that arrived exact and is being paid in notes still has to
    be settled by somebody. `to` of null puts the exact figure back.

    `nearest` IS FOR A HANDFUL OF BAGS AT ONCE, and it exists so the figure is
    worked out here rather than there. A cashier who ticks five bags and asks
    for round figures is making one decision, but the figure is a different
    one for each bag, and the only honest answer is the one `rounding.nearest`
    gives for that bag's own shortfall.

    A client could ask `GET /rounding` five times and then post five figures.
    That is two round trips a bag instead of one, and worse, it puts the
    arithmetic in two places - which the note on `rounding_for` above says is
    exactly how somebody comes to be offered a figure the till will not take.
    So the flag says "whatever this one's nearest is", and `to` is ignored
    when it is set.

    It is NOT a way past the limit. The figure still goes through
    `rounding.apply`, which refuses anything beyond the cap, so a bag whose
    nearest round figure is further away than the pharmacy allows is refused
    by name and the rest still go.

    REFUSED HERE RATHER THAN IGNORED, which is the difference between this and
    the dispensary. A cashier who is told the figure is too far away can type
    another one; a pharmacist is told after the medicine has gone, and by then
    there is nothing to do about it.
    """
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    if sale.status not in till.STILL_OWED:
        raise HTTPException(
            status_code=400,
            detail=(f"{sale.sale_number} has already been settled, so the "
                    "figure it was paid at cannot be moved. A sale that was "
                    "rung up wrong is voided and rung up again."))
    if nearest:
        # Worked out from this bag's own shortfall, through the same two
        # functions the dialog uses, so the figure a cashier gets in a batch
        # of five is one the dialog would also have offered.
        #
        # BOUNDED BY THE DOWN CAP IN BOTH DIRECTIONS, AND THAT IS NOT WHAT
        # THE DIALOG DOES. `limit_up` is ten units, deliberately: asking for
        # MORE happens in front of a patient who can refuse, so the dispensary
        # is allowed to offer a much coarser figure and a pharmacist picks it
        # by eye. Nobody picks anything here. The guard found what that costs
        # - a bag owing exactly 12.00 has no rounding inside a one-unit cap,
        # so `nearest` with the dialog's bounds reached ten units up and
        # answered 15.00, and a batch would have moved a round figure three
        # dollars for no reason and told nobody.
        #
        # So the up-bound here is the down-bound: the smallest move that makes
        # a figure a drawer can hand over. A bag with no such move inside that
        # is refused below rather than stretched to find one.
        cap = rounding.limit(db)
        to = rounding.nearest(rounding.owed_before(db, sale), cap, cap)
        if to is None:
            # Already a round figure, or nothing owed to round.
            #
            # REFUSED BY NAME RATHER THAN ANSWERED SILENTLY, and the choice
            # matters for the batch. Returning the sale untouched would count
            # as a success, so a cashier who ticked five and moved four would
            # be told five were rounded - and the one that did not move is
            # the only one they might need to know about. The bulk bar names
            # refusals and leaves them ticked, so "already round" arrives as
            # a sentence rather than as a figure that quietly did not change.
            owed = rounding.owed_before(db, sale)
            raise HTTPException(
                status_code=400,
                detail=(f"{sale.sale_number} asks for {owed:.2f}, and there "
                        f"is no rounder figure within {cap:.2f} of it. "
                        "Nothing was moved."))
    try:
        said = rounding.apply(db, sale, to, acting)
    except rounding.TooFar as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    # ON THE RECORD, NOT ONLY IN THE LOG.
    #
    # Money moves here. It is bounded and it is small, and both of those are
    # reasons it needs a trail rather than reasons it does not: a cent a
    # transaction, taken by the same person, is exactly the shape of thing
    # that is only ever found by reading a list of who did it. The middleware
    # records the route and the status and cannot see the figures, which are
    # the whole of what somebody asks this trail later.
    audit.note(db, user,
               f"Rounded {sale.sale_number} at the till: {said['said']}",
               path=f"/api/pos/sales/{sale.id}/rounding", acting=acting)
    db.commit()
    db.refresh(sale)
    log.info("%s rounded to %.2f by user %s (%s)", sale.sale_number,
             said["owed"], acting.id, said["said"])
    return sale


@router.post("/sales/{sale_id}/funder-said", response_model=schemas.SaleOut)
def funder_said(sale_id: int,
                shortfall: float = Body(..., embed=True),
                note: str = Body(default="", embed=True),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                acting: User = Depends(auth.acting_user)):
    """Record what the funder said on the telephone about an unanswered claim.

    THE CASE THIS EXISTS FOR, which had no answer at all.

    A script goes out, the claim goes to the funder, and the funder does not
    answer. `claims_engine` sets `patient_liable` to the whole bill, so the
    counter is asked for all of it - and that is the RIGHT default, because
    nobody has promised anything and a patient who walks out having paid
    nothing against a claim that is later refused is a debt nobody can
    collect. CLM261100... on RX261100295 is the example: 54.00 claimed, 0.00
    approved, 54.00 at the counter.

    Then somebody rings First Mutual and is told: we are paying 44, the
    shortfall is 10. That decides what the patient hands over, it is known at
    the counter with the patient standing there, and there was nowhere to put
    it. The only lever on the till's figure was `sale.rounding`, which is
    capped at the pharmacy's rounding limit - a dollar - and refuses 44 in
    words, correctly, because a 44 "rounding" is not a rounding.

    SO IT IS RECORDED AS WHAT IT IS: an answer about the claim, not an
    adjustment to the till. `patient_liable` is what the funder said the
    patient owes, `amount_approved` is the rest, and `till.owed_on` - the one
    subtraction the awaiting-payment list, the till call and the settlement
    all read - produces 10 by itself. Nothing here touches the sale's total,
    its lines, or what the funder was asked for.

    AND THE CLAIM STAYS WITH THE FUNDER. A telephone call is not a
    remittance. The money has not arrived, the status does not move, and when
    the advice does come in the usual matching compares what was actually
    paid against what they said - so a funder who says 44 and pays 30 shows
    up as a short payment rather than as a surprise. The trail carries it
    with `source="person"`, which is the distinction a dispute turns on.
    """
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    if sale.status not in till.STILL_OWED:
        raise HTTPException(
            status_code=400,
            detail=(f"{sale.sale_number} has already been settled, so what "
                    "the funder pays on it is no longer what the counter "
                    "collects. A payment taken at the wrong figure is "
                    "corrected on the sale itself."))
    claim = getattr(sale, "claim", None)
    if claim is None:
        raise HTTPException(
            status_code=400,
            detail=(f"There is no claim on {sale.sale_number}, so there is no "
                    "funder to have said anything. The whole bill is the "
                    "patient's."))

    whole = round(float(sale.total or 0.0), 2)
    owed = round(float(shortfall or 0.0), 2)
    if owed < 0:
        raise HTTPException(status_code=400,
                            detail="A shortfall cannot be less than nothing.")
    if owed > whole + 0.005:
        raise HTTPException(
            status_code=400,
            detail=(f"{owed:.2f} is more than the {whole:.2f} this sale came "
                    f"to. A funder cannot leave the patient owing more than "
                    f"the bill; if the bill is wrong it is the bill that is "
                    f"corrected."))

    was = round(float(claim.patient_liable or 0.0), 2)
    claim.patient_liable = owed
    # THE FUNDER'S SIDE, IN THE FUNDER'S MONEY. `amount_approved` is held in
    # the fund's currency and `patient_liable` in the base one - the columns
    # mean two different things and the claim is deliberately in two
    # currencies - so the rest of the bill is converted on the claim's own
    # rate rather than written across raw.
    code, rate = currency.as_claimed(db, claim)
    rest = round(max(0.0, whole - owed), 2)
    claim.amount_approved = (rest if rate == 1.0
                             else currency.from_base(rest, code, rate))

    told = (note or "").strip()
    claim_trail.record(
        db, claim.id, "funder_said", source="person",
        amount=owed, currency=currency.base_code(),
        by=(acting.username or "")[:50],
        said=(f"Told by {claim.medical_aid.name if claim.medical_aid else 'the funder'}"
              f" that the patient owes {owed:.2f} of {whole:.2f}."
              + (f" {told}" if told else "")))
    audit.note(db, user,
               f"Funder's answer taken by hand on {sale.sale_number}: the "
               f"patient owes {owed:.2f} of {whole:.2f} (was {was:.2f})."
               + (f" {told}" if told else ""),
               path=f"/api/pos/sales/{sale.id}/funder-said", acting=acting)
    db.commit()
    db.refresh(sale)
    log.info("%s: funder's answer taken by hand, patient owes %.2f of %.2f "
             "(user %s)", sale.sale_number, owed, whole, acting.id)
    return sale


@router.post("/sales/{sale_id}/hand-over", response_model=schemas.SaleOut)
def hand_over_sale(sale_id: int, background: BackgroundTasks,
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user),
                   acting: User = Depends(auth.acting_user)):
    """Close a bag the counter has nothing left to collect on.

    WHY THIS IS NOT A PAYMENT OF ZERO.

    A script the funder covers in full reaches the till adjudicated, with
    `patient_liable` at nothing. There is no money in this transaction at the
    counter at all: the medicine is handed over, the claim is already with the
    scheme, and what the patient wants is the slip.

    The awaiting-payment list offered Cash, Card, Mobile and Part against
    those bags, every one of which asks a cashier to record a payment that is
    not happening, and every one of which would send them to open a drawer
    first. They sat in the queue instead - mixed in with real money waiting to
    be collected, making the one list a counter must be able to trust say
    something untrue about its own size.

    So this route takes no body and can never take a penny. It refuses if
    anything is owed, which is what makes it safe to put behind a button
    labelled Print: the arithmetic is checked on the server rather than
    trusted from a screen that has its own copy of it.

    No drawer is required, deliberately. Requiring one would mean a dispenser
    handing over a fully covered bag has to open a till they will not put
    anything in - see `_customer_is_paying`, which draws the same line for the
    same reason.
    """
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    if sale.status not in ("pending", "part_paid"):
        raise HTTPException(
            status_code=400,
            detail=f"{sale.sale_number} is {sale.status}, not awaiting payment. "
                   "The slip can be printed again from the sale itself.")

    already = _paid_on(db, [sale.id]).get(sale.id, 0.0)
    owed = till.owed_on(sale, already)
    if owed > 0.005:
        # Said with the figure in it. A cashier who got here has been shown a
        # Print button, so the honest answer names what changed rather than
        # refusing flatly.
        raise HTTPException(
            status_code=400,
            detail=f"{sale.sale_number} still has {owed:.2f} to collect, so it "
                   "cannot be handed over as settled. Take the payment instead.")

    sale.settled_by_id = (acting or user).id
    sale.settled_at = datetime.utcnow()
    # The scheme settled it, and that is what the register should say about
    # how the money came in. No tender row is written, because none was taken:
    # a zero cash tender would put a line in somebody's cash-up for money that
    # never reached a drawer.
    sale.payment_method = "medical_aid"
    sale.currency_code = sale.currency_code or currency.base_code()
    if sale.shift_id is None:
        shift = shifts_router.current_open_shift(db, user.id)
        sale.shift_id = shift.id if shift else None
    sale.status = "paid"
    # THE SCHEME SETTLED IT IN FULL, which is as much a billing as cash is.
    # A sale that reaches here with its stock still on the shelf had a refused
    # claim that was later answered, so the goods are going out now.
    stock_at_the_till.bill_the_stock(db, sale, (acting or user).id)
    #: WHAT THE FILING BELOW NEEDS, WHILE IT IS STILL FREE. The commit expires
    #: both rows, so naming the sale and the signed-in person for the
    #: background task re-read the whole sale and the whole user - two round
    #: trips to be told four numbers this request already has.
    filed = (sale.id, sale.pharmacy_id, sale.branch_id, user.id)
    db.commit()

    # Past this line the bag has been handed over; see `pay_sale` for why none
    # of the filing below may report a failure to the counter.
    # THE LEDGER, AFTER THE COUNTER HAS ITS REPLY.
    #
    # Posting a sale costs about twenty round trips - the chart, the period,
    # the reference, the entry, five journal lines and the balance check - and
    # at 95ms each that is nearly two seconds of somebody standing at a till
    # waiting for bookkeeping that was never going to change what they pay.
    #
    # Nothing about the accounting changes except when it happens. It was
    # already run after the money, committed on its own, and left logged on
    # failure. If this task never runs, `/api/ledger/unposted` lists the sale
    # and `/api/ledger/backfill` posts it - the existing feature for the
    # existing failure. See `posting.post_in_background`.
    # HOW IT WAS PAID goes with it: it is read and written after the money,
    # the counter's reply does not show it, and it cost a round trip here. See
    # `posting.post_in_background`, which now does both.
    background.add_task(posting.post_in_background, *filed)
    # ONE STATEMENT INSTEAD OF A REFRESH AND THE LAZY LOADS BEHIND IT.
    #
    # `db.refresh` refreshes the row and nothing else, so serialisation
    # then fetched the tenders, the lines, each line's allocations, each
    # allocation's batch, the claim, the patient, their scheme and the
    # cashier - one journey each, for a reply already decided. See
    # `services/sale_reading.one_sale_fully`, which the dispensary and
    # `create_sale` both use. The id comes from `filed` and not off the sale,
    # which the commit expired.
    return _one_sale_fully(db, filed[0])


@router.post("/sales/{sale_id}/pay", response_model=schemas.SaleOut)
def pay_sale(sale_id: int, body: schemas.PayRequest, background: BackgroundTasks,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user),
             acting: User = Depends(auth.acting_user),
             step_up: str = Header(default="", alias="X-Step-Up")):
    """Settle a pending sale created by the dispensary."""
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    # A part-paid sale is still collectable: the patient is coming back with
    # the rest of it, which is the entire point of allowing the balance.
    if sale.status not in ("pending", "part_paid"):
        raise HTTPException(status_code=400,
                            detail=f"Sale is {sale.status}, not awaiting payment")
    # ONLY IF IT ACTUALLY LEAVES A BALANCE. The flag says the cashier is on
    # the part-payment dialog; the arithmetic says whether a debt is being
    # created. Taking $200 cash and $175 on EcoCash against $375 owed settles
    # it, and asking a pharmacist to authorise that was asking them to sign
    # for a loan nobody was making. See `_would_leave_a_balance`.
    if getattr(body, "part_payment", False) and _would_leave_a_balance(db, sale, body):
        _require_part_payment_approval(db, user, step_up, acting)
    # WHO IS BILLED, WHERE THE TILL IS THE ONE BEING TOLD. A bag the
    # dispensary already billed keeps its account; this is the
    # front-shop basket and the customer who says it at the counter.
    if body.account_id:
        sale.account_id = _billed_to(db, body.account_id)
    drawer = None
    if _customer_is_paying(body):
        # Settling a bag at the counter is the other half of taking money, and
        # the same rule applies: it belongs to a drawer opened in the name of
        # whoever is taking it. A sale the dispensary created already carries a
        # drawer only if it was settled once already, so this is checked before
        # the figure below rather than instead of it.
        drawer = shifts_router.require_drawer(db, user)
        if sale.shift_id is None:
            sale.shift_id = drawer.id
    elif sale.shift_id is None:
        shift = shifts_router.current_open_shift(db, user.id)
        sale.shift_id = shift.id if shift else None
    _settle_payment(db, sale, body.payment_method, body.amount_tendered,
                    body.loyalty_points_redeemed, user, body_tenders=body,
                    # The drawer taking it, which on a balance collected days
                    # later is not the drawer the sale was rung up on.
                    drawer_id=drawer.id if drawer is not None else None,
                    acting=acting)
    _record_card_tender(sale, body)
    #: WHAT THE FILING BELOW NEEDS, WHILE IT IS STILL FREE. The commit expires
    #: both rows, so naming the sale and the signed-in person for the
    #: background task re-read the whole sale and the whole user - two round
    #: trips to be told four numbers this request already has.
    filed = (sale.id, sale.pharmacy_id, sale.branch_id, user.id)
    db.commit()

    # PAST THIS LINE THE MONEY IS IN THE DRAWER.
    #
    # Everything below is bookkeeping, filing and paperwork about a payment
    # that has already happened. None of it may tell the counter the payment
    # failed, because the counter's only way to act on "it failed" is to take
    # the money again.
    #
    # That is not hypothetical. Care Xpress's first live billing - a $7.90
    # shortfall - was taken, tendered and settled, and the cashier
    # was shown "Something went wrong at our end. The pharmacy's support log
    # has the detail." She had no way to know she was holding a paid bag.
    #
    # Two of these steps already said in their own comments that they were
    # non-fatal, and one of them genuinely was. Saying it is not the same as
    # being it, so it is enforced here rather than described.
    # Post to the ledger. Deliberately after the sale is committed and
    # deliberately non-fatal: the medicine has gone out, and the bookkeeping
    # must not be able to undo that. A refusal lands on the unposted queue.
    # THE LEDGER, AFTER THE COUNTER HAS ITS REPLY.
    #
    # Posting a sale costs about twenty round trips - the chart, the period,
    # the reference, the entry, five journal lines and the balance check - and
    # at 95ms each that is nearly two seconds of somebody standing at a till
    # waiting for bookkeeping that was never going to change what they pay.
    #
    # Nothing about the accounting changes except when it happens. It was
    # already run after the money, committed on its own, and left logged on
    # failure. If this task never runs, `/api/ledger/unposted` lists the sale
    # and `/api/ledger/backfill` posts it - the existing feature for the
    # existing failure. See `posting.post_in_background`.
    # HOW IT WAS PAID goes with it, in the same task: it writes the payment
    # method onto every dispensing behind the sale, which follows the medicine
    # onto the patient's record, the reports and the printed documents - and
    # none of which the counter's reply shows or a cashier can act on. It cost
    # a round trip here, on every bag paid for at the till.
    background.add_task(posting.post_in_background, *filed)
    # ONE STATEMENT INSTEAD OF A REFRESH AND THE LAZY LOADS BEHIND IT.
    #
    # `db.refresh` refreshes the row and nothing else, so serialisation
    # then fetched the tenders, the lines, each line's allocations, each
    # allocation's batch, the claim, the patient, their scheme and the
    # cashier - one journey each, for a reply already decided. See
    # `services/sale_reading.one_sale_fully`, which the dispensary and
    # `create_sale` both use. The id comes from `filed` and not off the sale,
    # which the commit expired.
    return _one_sale_fully(db, filed[0])


@router.post("/reconciliation/card", response_model=schemas.CardReconciliation)
def reconcile_card(body: schemas.CardReconcileRequest, db: Session = Depends(get_db),
                   _: User = Depends(get_current_user)):
    """Match an acquirer settlement file against the card sales on record."""
    if not body.csv_text.strip():
        raise HTTPException(status_code=400, detail="No settlement data supplied")
    return reconciliation.reconcile(db, body.csv_text, body.date_from, body.date_to)


def _one_sale_fully(db: Session, sale_id: int):
    """One sale with everything `SaleOut` renders, in ONE statement.

    MOVED TO `services/sale_reading.py`, because the dispensary needed the
    identical thing and a second copy of the loader list is a second thing to
    forget the day `SaleOut` grows a field. Kept as a name here because this
    module's own comments point at it.
    """
    from ..services.sale_reading import one_sale_fully

    return one_sale_fully(db, sale_id)


def _sale_graph():
    """Everything SaleOut renders, fetched in a fixed number of queries.

    SaleOut carries the tenders, the lines, the claim and the patient. Only the
    patient was eager-loaded, so the other three were fetched per row: fifty
    paid sales cost 266 queries. On SQLite that is invisible. Against a hosted
    Postgres at roughly ninety milliseconds a round trip it is most of half a
    minute, which is why the front shop's billing history appeared to hang.

    `selectinload` rather than `joinedload` for the collections: a join across
    two one-to-many relations multiplies the rows out, so a sale with four
    lines and two tenders would come back eight times and be de-duplicated in
    Python. This issues one extra query per relation regardless of how many
    rows there are.
    """
    return (
        # PatientOut nests the medical aid, so loading the patient alone still
        # left one query per row to find out which scheme they are on.
        joinedload(Sale.patient).joinedload(Patient.medical_aid),
        # SaleItemOut carries the batch allocations, and AllocationOut carries
        # the batch itself, so each line cost two more round trips, which is
        # where the bulk of the 266 actually went. Serialisation walks whatever
        # the schema declares, so the eager load has to reach as deep as the
        # schema does.
        selectinload(Sale.items)
        .selectinload(SaleItem.allocations)
        .joinedload(BatchAllocation.batch),
        # And the script each line came off, for `Sale.rx_number`. Without it
        # that property is two lazy loads per LINE, which on the twenty rows
        # this list returns is exactly the N+1 the rest of this graph exists to
        # avoid — and it would be paid on every render of the till.
        selectinload(Sale.items)
        .joinedload(SaleItem.prescription_item)
        .joinedload(PrescriptionItem.prescription),
        # And the instrument each tender was taken on, for its name. Without
        # it, `TenderOut.instrument_name` is one lazy load per tender, which on
        # a page of twenty-five sales is the N+1 the rest of this graph exists
        # to avoid.
        selectinload(Sale.tenders).selectinload(SaleTender.instrument_row),
        joinedload(Sale.claim),
    )


@router.get("/sales/waiting")
def what_is_waiting(db: Session = Depends(get_db),
                    _: User = Depends(get_current_user)):
    """How many bags are awaiting payment, and what they come to. ALL of them.

    THE FAULT THIS EXISTS FOR

    The till asked `/sales?status=pending,part_paid&limit=20` and said what
    came back: "At least 20 dispensary sales waiting to be settled, 413.60 in
    all". On the live estate the real figures were 194 bags. The twenty-first
    oldest bag was not on the screen, could not be scrolled to, and could only
    be reached by searching for a patient whose name the cashier had no way of
    knowing - which is the dispensary's report that a sale "sometimes does not
    appear in the awaiting payments queue". It had not gone anywhere. It was
    never on the page.

    "IN ALL" WAS THE WORSE HALF. The money was summed over the twenty rows
    that had been fetched, so a counter owed several thousand was told it was
    owed a few hundred, under a sentence ending "in all". A figure that is
    wrong is better than a figure that is wrong and claims to be complete.

    This answers from the whole list rather than a page of it. It is a
    separate request on purpose: the page of rows stays capped, because a till
    that fetches four hundred sales with their tenders and claims to draw
    twenty of them is slow at exactly the moment somebody is waiting to pay.

    SCOPED LIKE EVERYTHING ELSE. `Sale` is branch-filtered, so a counter is
    told what ITS shop is waiting on. A bag with no branch is counted here
    for the same reason it is listed: the filter keeps it, and a figure that
    disagreed with the list under it would be a third number to reconcile.
    """
    from ..services import till

    rows = (db.query(Sale)
            .options(joinedload(Sale.claim),
                     selectinload(Sale.tenders))
            .filter(Sale.status.in_(("pending", "part_paid")),
                    Sale.transferred_at.is_(None))
            .all())
    # ONE QUERY FOR WHAT HAS BEEN COLLECTED, not one per bag. `collected_on`
    # takes the whole list of ids and answers with a map for exactly this
    # reason: a part-paid bag is common, and asking per row would be four
    # hundred round trips behind a figure drawn at the top of a screen.
    taken = till.collected_on(db, [sale.id for sale in rows])
    owed = 0.0
    for sale in rows:
        owed += till.owed_on(sale, taken.get(sale.id, 0.0))
    return {
        "count": len(rows),
        # Rounded once, at the end. Summing figures already rounded to the
        # cent is right here: each is what one counter will actually be
        # handed, and the total is the sum of those, not a re-derivation.
        "owed": round(owed, 2),
    }


def _asked_about(db: Session, query, term: str):
    """Narrow a query of sales to the one thing somebody has in their hand.

    FOUR PIECES OF PAPER, ONE BOX. A person at a counter is holding exactly
    one of these, and which one is not a question they should be made to
    answer before they are allowed to look it up:

        the slip            `sales.sale_number`
        the person          the patient's first or last name
        the bag's label     the script number, which is on the dispensary
                            label and in its barcode
        the claim copy      `claims.claim_number`

    THE CLAIM NUMBER WAS THE MISSING ONE, and it is the one that arrives by
    telephone. A patient rings about CLM261299777, or a funder queries it, or
    a dispenser is holding the claim copy that was sent up: the number on all
    three is the claim's, and the sale's number is a different string. The
    only route from one to the other was to open the claim, read the sale
    number off it and type that instead - three steps for a question that is
    one, performed while somebody waits on the line.

    BOTH OF THE LAST TWO ARE SUBQUERIES RATHER THAN JOINS, and the reason is
    narrower than it looks. Sale to line is one to many and sale to claim is
    too - a reversal and its replacement both point at the same sale - so a
    join matches the bag once per matching row.

    THE LIST WOULD STILL LOOK RIGHT, which is what makes this worth writing
    down. Legacy `Query.all()` returns unique entities, so the rows come back
    deduplicated and a join is invisible on screen. What is NOT deduplicated
    is `paging.page`'s `total`, which is a separate `count()` over the same
    query: the register would state "2 sales" above a list showing one, and
    its last page would be empty. A guard that only compared the rows would
    pass - `qa/a-sale-is-found-by-whatever-is-in-your-hand.py` reads the
    total for exactly this reason.

    AND THERE IS NO NULL CHECK ON THE CLAIM'S SALE, because `claims.sale_id`
    is NOT NULL: a claim in this product cannot exist without the sale it is
    against. A filter for that would read as though it could, which is worse
    than no filter - the next person would preserve it, and eventually
    explain it. If that column is ever made nullable, this becomes a
    `notin_` trap rather than an `in_` one, and the place to say so is there.

    ONE DEFINITION, because this was two: the awaiting-payment list and the
    register each carried their own copy of it, which is how the register
    came to search three of the four and nobody noticed. A box that answers
    about a claim number on one screen and not on the next is worse than one
    that answers nowhere, because the first teaches you to trust it.
    """
    like = f"%{term.strip().lower()}%"
    off_a_script = (
        db.query(SaleItem.sale_id)
        .join(PrescriptionItem,
              SaleItem.prescription_item_id == PrescriptionItem.id)
        .join(Prescription,
              PrescriptionItem.prescription_id == Prescription.id)
        .filter(func.lower(Prescription.rx_number).like(like))
    )
    on_a_claim = (
        db.query(Claim.sale_id)
        .filter(func.lower(Claim.claim_number).like(like))
    )
    return (query.outerjoin(Patient, Sale.patient_id == Patient.id)
            .filter(or_(
                func.lower(Sale.sale_number).like(like),
                func.lower(Patient.first_name).like(like),
                func.lower(Patient.last_name).like(like),
                Sale.id.in_(off_a_script),
                Sale.id.in_(on_a_claim),
            )))


@router.get("/sales", response_model=list[schemas.SaleOut])
def list_sales(status: str = "", q: str = "", limit: int = 100,
               offset: int = 0,
               on_account: str = "",
               db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    """What the till has taken, newest first.

    `q` is `_asked_about` above: the invoice number, the customer's name, the
    script number off the bag's label, or the claim number off the claim copy
    — the four things anybody actually has when they ask, and the box does not
    make them say which kind they are holding.

    `status` takes a comma separated list, because "awaiting payment" is two
    states and not one. A sale somebody has part paid is still owed for, still
    accepted by `pay_sale` below, and was invisible to the only screen that
    collects it: the till asked for `pending` alone, so a part payment made a
    sale vanish from the list it was waiting in.

    The patient is joined rather than lazily loaded — the list renders a name
    per row, and fifty rows was fifty extra queries against a hosted database.
    """
    query = db.query(Sale).options(*_sale_graph())
    # WHETHER TO SHOW SALES THAT ARE SOMEBODY'S ACCOUNT DEBT.
    #
    # An account sale is `pending`, because it genuinely is awaiting
    # payment, so it arrives in this list beside the bags waiting at
    # the counter. Those are two different jobs: one is "who is here now",
    # the other is "who owes us".
    #
    # Unset keeps every caller seeing exactly what it saw, which is
    # why this is a parameter and not a new default. "exclude" is the
    # awaiting-payment list; "only" is the account view.
    if (on_account or "").strip() == "exclude":
        query = query.filter(Sale.transferred_at.is_(None))
    elif (on_account or "").strip() == "only":
        query = query.filter(Sale.transferred_at.isnot(None))
    wanted = [s.strip() for s in (status or "").split(",") if s.strip()]
    if len(wanted) == 1:
        query = query.filter(Sale.status == wanted[0])
    elif wanted:
        query = query.filter(Sale.status.in_(wanted))
    term = (q or "").strip()
    if term:
        query = _asked_about(db, query, term)
    # AND A PAGE INTO IT, so the list is reachable rather than merely capped.
    #
    # The cap was right and on its own it was a wall: the till drew the newest
    # page and the bags behind it could not be got to at all - no scroll, no
    # next, nothing. `what_is_waiting` has been saying "194 bags" over a list
    # showing twenty of them, which tells a cashier the sale they are looking
    # for exists and gives them no way to reach it. Searching only helps
    # somebody who already knows the name.
    #
    # Ordered by `created_at` DESC, which is the order the page is drawn in,
    # so paging walks backwards through time and a row cannot appear on two
    # pages. Negative offsets are nothing rather than an error: a bad bookmark
    # should show the till its sales.
    return (query.order_by(Sale.created_at.desc())
            .offset(max(0, offset))
            .limit(max(1, min(limit, 200))).all())


# THE WINDOWS THE TILL'S OWN HISTORY IS READ THROUGH, and why they are
# instants rather than the words a person would use.
#
# "Today" is a question about the operator's clock, and this server has no
# opinion about where the pharmacy stands: every timestamp in the product is
# `datetime.utcnow()` and nothing anywhere records a timezone. Harare is two
# hours ahead, so a sale rung up at half past midnight is stored on the
# previous UTC date, and a server that worked out "today" for itself would
# drop the first two hours of every trading day out of the day it belongs to
# — silently, and only between midnight and two in the morning, which is
# exactly when nobody is reading release notes.
#
# So the browser says where its day starts and this endpoint believes it. The
# same clock then writes the words in the Taken column, so the filter and the
# column cannot disagree about which sales are "today".
def _instant(text: str) -> datetime | None:
    """An ISO instant from the client, or nothing.

    Unparseable means unfiltered rather than an error: a bad bookmark should
    show the till its sales, not a 422 with a pydantic trace in it.
    """
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        # Python will not read the trailing Z that every browser's
        # `toISOString()` produces, and the stored column is naive UTC, so the
        # offset is dropped once it has been applied.
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        # The stored column is naive UTC, so the offset is applied and then
        # dropped. Keeping it would compare an aware instant against a naive
        # one, which SQLAlchemy passes to sqlite happily and to Postgres as a
        # type error.
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


# HOW THE CUSTOMER PAID, FOR A FILTER THAT MEANS WHAT THE COLUMN SAYS.
#
# The column is `howItWasPaid` in `howPaid.ts`, and it answers from the
# TENDERS where a sale has them and from the stored `Sale.payment_method`
# where it does not. A filter that read only one of those two would silently
# disagree with the column beside it, and the first version of this read only
# the tenders — which in the pharmacy this was written against meant "Cash"
# returned 67 sales out of 46,000, because split tender is recent and almost
# every historical sale has no tender rows at all. A filter that hides 99% of
# the matches is worse than no filter: it answers, and it answers wrongly.
#
# The two vocabularies are also not the same words, which is the other half of
# it. A tender's method is one of five codes; the stored column accumulated
# `ecocash` and `swipe` from the tills that wrote it years ago. So each entry
# names both sides:
#
#   tenders  the `SaleTender.method` values that count as this
#   stored   the `Sale.payment_method` values that count as this, for a sale
#            with no tenders to ask
#
# "Split" is deliberately not offered. It is not a way of paying — it is the
# stored word for a sale that two things paid for — and the column never
# prints it, so a filter for it would narrow a list by a word nobody can see.
HOW_PAID: dict[str, dict[str, tuple[str, ...]]] = {
    "cash": {"tenders": ("cash",), "stored": ("cash",)},
    # A swipe is a card. The word differs because the till that wrote it
    # called it what the merchant slip calls it.
    "card": {"tenders": ("card",), "stored": ("card", "swipe")},
    # Three different businesses, one answer to "was this a phone".
    "mobile_money": {"tenders": ("mobile_money",),
                     "stored": ("mobile_money", "ecocash", "omari", "innbucks")},
    "medical_aid": {"tenders": ("medical_aid",), "stored": ("medical_aid",)},
    # No tender is ever written for this: the pharmacy is owed, and the money
    # arrives later against the account rather than at the till.
    "account": {"tenders": (), "stored": ("account",)},
    "loyalty": {"tenders": ("loyalty",), "stored": ("loyalty",)},
}


def _paid_by(db: Session, chosen: str):
    """The condition for "the customer paid this way".

    Either the sale has a tender of that kind, or it has no tenders at all and
    its stored word says so. The second half has to be exclusive — a sale WITH
    tenders must be judged on them alone — because the stored word on a split
    sale says "split" and on a scheme sale says "medical_aid", neither of which
    describes what the customer handed over.

    Change is a negative tender and is not a way anybody paid, so it is left
    out of both the match and the "has any tenders" test.
    """
    spec = HOW_PAID[chosen]
    real = SaleTender.is_change.is_(False)
    has_any = db.query(SaleTender.sale_id).filter(real)
    ways = []
    if spec["tenders"]:
        ways.append(Sale.id.in_(
            db.query(SaleTender.sale_id)
            .filter(real, SaleTender.method.in_(spec["tenders"]))))
    if spec["stored"]:
        ways.append(and_(
            Sale.id.notin_(has_any),
            func.lower(Sale.payment_method).in_(spec["stored"])))
    return or_(*ways) if len(ways) > 1 else ways[0]


def register_query(db: Session, *, status: str = "paid", q: str = "",
                   method: str = "", since: str = "", until: str = ""):
    """The register's own query: which sales, narrowed exactly as the screen is.

    SEPARATED SO THE EXPORT CANNOT DISAGREE WITH THE SCREEN.

    A register that can be narrowed to yesterday, to cash, to a name, and then
    exported, has two chances to mean two different things - and the person
    exporting it is the last one who would notice. The file and the page run
    this function, so "what is on my screen" and "what is in my spreadsheet"
    are one query asked twice.
    """
    query = db.query(Sale).options(*_sale_graph())

    wanted = [s.strip() for s in (status or "").split(",") if s.strip()]
    if len(wanted) == 1:
        query = query.filter(Sale.status == wanted[0])
    elif wanted:
        query = query.filter(Sale.status.in_(wanted))

    opened = _instant(since)
    closed = _instant(until)
    if opened:
        query = query.filter(Sale.created_at >= opened)
    if closed:
        query = query.filter(Sale.created_at < closed)

    chosen = (method or "").strip().lower()
    if chosen in HOW_PAID:
        query = query.filter(_paid_by(db, chosen))

    term = (q or "").strip()
    if term:
        query = _asked_about(db, query, term)
    return query


@router.get("/sales/history")
def till_history(status: str = "paid", q: str = "", method: str = "",
                 since: str = "", until: str = "",
                 page: int = 1, per_page: int = 25,
                 db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)):
    """What this till has taken, a page at a time, with the total always stated.

    SEPARATE FROM `list_sales` ABOVE, DELIBERATELY.

    That one answers a bare list and is read by the awaiting-payment queue, the
    shift screens and two reports; changing its shape to an envelope would have
    rewritten all of them to fix one screen. This is the register: a thing you
    page through, search, and narrow by day and by how the money came in.

    And it pages for a reason that has already bitten this product once. The
    history was a `limit=50` with nothing saying so, which on a pharmacy taking
    two hundred sales a day meant the screen showed the last two and a half
    hours of trading and looked complete. `services/paging` exists to make that
    impossible: the count is a second query, never `len(rows)`.
    """
    query = register_query(db, status=status, q=q, method=method,
                           since=since, until=until)

    result = paging.page(query.order_by(Sale.created_at.desc()),
                         page=page, per_page=per_page)
    return {
        **result.envelope(
            lambda s: schemas.SaleOut.model_validate(s).model_dump()),
        # What the whole filtered set comes to, not what this page comes to.
        # A till operator reading "25 of 312" wants the 312's worth of money,
        # and summing the page would have given them a figure that changed
        # when they turned to page two.
        "takings": round(
            query.order_by(None).with_entities(
                func.coalesce(func.sum(Sale.total), 0.0)).scalar() or 0.0, 2),
    }


@router.get("/sales/{sale_id}", response_model=schemas.SaleOut)
def get_sale(sale_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    return sale


@router.post("/sales/{sale_id}/void", response_model=schemas.SaleOut)
def void_sale(sale_id: int, request: Request,
              reason: str = Body(default="", embed=True),
              db: Session = Depends(get_db),
              user: User = Depends(get_current_user),
              grant=Depends(require_step_up("sale.void"))):
    """Take back a sale that was never filed with the revenue authority.

    THE AUTHORITY IS THE GRANT, NOT THE ROLE OF WHOEVER IS AT THE TILL

    This asked for two things at once: a step-up, which is a second person
    typing their own password, AND the `sale.void` capability held by the
    person standing at the screen. The second made the first useless for the
    only people who need it. A cashier finds a mistake, a manager walks over
    and authorises it, and the request was refused 403 because the CASHIER
    does not hold the capability, with no way for the pharmacy to proceed
    except to sign the manager in.

    The two gates did not even agree on who counts as senior: the step-up
    names admin and pharmacist as approvers, the capability named admin and
    manager. A pharmacist could approve a void nobody could perform, and a
    manager could perform one they were not allowed to approve.

    The step-up is the stronger control of the two and the right one to keep.
    It is per action, it refuses self approval, so the person who rang the
    sale up cannot reverse it alone, and it records WHO approved rather than
    only what role they hold. Requiring a role on top of a second person's
    password is belt and braces that takes the trousers away.
    """
    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    if sale.status == "void":
        raise HTTPException(
            status_code=400,
            detail="This sale has already been voided, so there is nothing "
                   "left to reverse.")
    # AND WHAT IT WAS WORTH, WEIGHED AGAINST WHOEVER AUTHORISED IT.
    #
    # The paragraphs above are why this is not a capability check: demanding
    # `sale.void` of the person at the till refused the one flow that needs a
    # void, and the step-up's approvers and the capability's roles disagree
    # about who is senior. None of that is revisited here. What is asked is
    # narrower and was never asked at all: a pharmacy can say "this manager
    # may approve voids up to twenty dollars, and no more than a hundred
    # dollars of them in a day", and until now it could set that figure, see
    # it on the permissions screen, and have it apply to nothing.
    #
    # Weighed against the APPROVER, because this sale was voided on their
    # authority and it is their bound that a pharmacy set. `entitled=True`
    # so a pharmacist who may approve a void but holds no `sale.void` grant
    # is unaffected - only a figure set against them binds.
    approver = db.get(User, grant.approved_by_id or grant.requested_by_id)
    if approver is not None:
        permissions.spend(db, request, approver, "sale.void",
                          amount=float(sale.total or 0.0),
                          branch_id=sale.branch_id, entitled=True)

    # Return stock to the exact batches it was drawn from.
    helpers.return_sale_stock(db, sale, user.id, reference=f"VOID {sale.sale_number}")
    # Which statuses count is claims_engine's to say, not this
    # router's: a credit note asks the same question and the two had
    # the same list written out separately, both of them short.
    if claims_engine.may_reverse(sale.claim):
        claims_engine.reverse_claim(db, sale.claim)
    if sale.patient_id:
        patient = db.get(Patient, sale.patient_id)
        patient.loyalty_points = max(0, (patient.loyalty_points or 0)
                                     - (sale.loyalty_points_earned or 0)
                                     + (sale.loyalty_points_redeemed or 0))
    sale.status = "void"
    # WHY, IN THE WORDS OF WHOEVER TOOK IT BACK.
    #
    # A claim reversal has demanded one since the day it existed; a till void
    # asked for a second person's password and then recorded nothing about
    # what had happened, so "why is this invoice void" was answered six
    # months later by asking whoever was on that morning.
    #
    # NOT REQUIRED, deliberately, and that is not the same as not wanted. The
    # dispensary's own reversal makes the reason compulsory because it goes
    # to a funder and is argued about; a till void is this pharmacy's own
    # record and a cashier holding a queue should not be blocked by a text
    # box. The screen offers the six answers people actually give - see
    # `reversal.REVERSAL_REASONS` - which is what makes typing rare rather
    # than what makes it optional.
    sale.void_reason = (reason or "").strip()[:200]
    db.commit()
    # ONE STATEMENT INSTEAD OF A REFRESH AND THE LAZY LOADS BEHIND IT.
    #
    # `db.refresh` refreshes the row and nothing else, so serialisation
    # then fetched the tenders, the lines, each line's allocations, each
    # allocation's batch, the claim, the patient, their scheme and the
    # cashier - one journey each, for a reply already decided. See
    # `services/sale_reading.one_sale_fully`, which the dispensary and
    # `create_sale` both use.
    return _one_sale_fully(db, sale.id)


# A bare list of the newest hundred claims used to be here. The claiming
# screens use /api/claiming/* and /api/claims/*, which page, filter, batch and
# settle — everything this could not do. An unfiltered list of a table that
# grows forever is a wrong answer waiting for the pharmacy to get busy.

@router.post("/sales/{sale_id}/retender")
def retender_sale(sale_id: int,
                  tender_id: int = Body(...),
                  method: str = Body(...),
                  instrument: str = Body(default=""),
                  currency_code: str = Body(default=""),
                  reference: str | None = Body(default=None),
                  why: str = Body(default=""),
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  acting: User = Depends(auth.acting_user),
                  _may=Depends(auth.requires("cash.reconcile"))):
    """Say that a settled sale was taken on a different instrument, or in a
    different currency.

    A card payment rung up as cash is not a discrepancy to be absorbed by a
    cash-up - it is a fact that is wrong, and until now there was nowhere in
    the product to correct it. See `services/retender.py` for exactly what
    this moves and, more importantly, what it refuses to move.

    `currency_code` is empty on every older client, and empty means "leave the
    currency where it is", so nothing that worked before behaves differently.
    A swipe charged in ZiG and recorded in USD is the case it was added for:
    the base value stays exactly as it was and only the column the cash-up
    sheet files it under moves.

    GATED ON `cash.reconcile`, NOT ON `cash.count`. Counting your own drawer
    is the cashier's job and is gated accordingly. Changing what a settled
    sale says it was paid with is authority over a record somebody else may
    already have reconciled against, which is the question `cash.reconcile`
    asks.
    """
    from ..services import retender as retender_svc

    sale = db.query(Sale).filter(Sale.id == sale_id).first()
    if not sale:
        raise HTTPException(status_code=404, detail="That sale no longer exists.")
    tender = (db.query(SaleTender)
              .filter(SaleTender.id == tender_id,
                      SaleTender.sale_id == sale_id).first())
    if not tender:
        raise HTTPException(
            status_code=404,
            detail="That payment is not on this sale any more.")

    try:
        done = retender_svc.move_instrument(
            db, sale=sale, tender=tender, method=method,
            instrument=instrument, currency_code=currency_code,
            reference=reference, why=why,
            actor_id=getattr(acting, "id", None) or getattr(user, "id", None))
    except retender_svc.RetenderError as refused:
        # 422 rather than 400: the request was understood and is refused on
        # its contents, which is what every other refusal on this router says.
        raise HTTPException(status_code=422, detail=str(refused))
    except Exception as wrong:                             # noqa: BLE001
        # A LEDGER THAT REFUSES MUST NOT LOOK LIKE A SAVE THAT WORKED.
        # `ledger.post` refuses a closed period and an unbalanced entry, and
        # either leaves the sale untouched on purpose - so say so, rather
        # than letting a 500 suggest the correction half-happened.
        db.rollback()
        log.exception("Could not move %s to another instrument", sale_id)
        raise HTTPException(
            status_code=422,
            detail=(f"The correction was not made: {wrong}. The sale is "
                    f"exactly as it was."))

    audit.note(
        db, user,
        (f"Corrected {done['sale_number']}: {done['moved']:.2f} moved from "
         f"{done['from_method']} to {done['to_method']}"
         + ("" if done["to_currency"] == done["from_currency"] else
            f", and from {done['from_currency']} to {done['to_currency']} "
            f"({done['amount_now']:.2f} {done['to_currency']} at "
            f"{done['rate_used']:g})")
         + f" - {done['why']}"),
        path=f"/api/pos/sales/{sale_id}/retender", acting=acting)
    return done


@router.post("/sales/{sale_id}/return")
def return_lines(sale_id: int,
                 lines: list[dict] = Body(default_factory=list),
                 apply: bool = Body(default=False),
                 reason: str = Body(default=""),
                 restock: bool = Body(default=True),
                 request: Request = None,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 acting: User = Depends(auth.acting_user),
                 _may=Depends(auth.requires("sale.return"))):
    """Take part of a sale back.

    Preview first. A return moves money and stock at once and both are awkward
    to undo, so nothing is written until somebody has read what would happen.

    Everything coming back is a full reversal and has its own route — void, or
    a credit note where the receipt has been filed. This says so rather than
    quietly doing something subtly different from either.
    """
    from ..services import returns

    sale = db.get(Sale, sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="Sale not found")
    if sale.status in ("void", "credited"):
        raise HTTPException(
            status_code=400,
            detail=f"This sale is already {sale.status}. There is nothing "
                   f"left on it to return.")
    if sale.status == "pending":
        raise HTTPException(
            status_code=400,
            detail="This sale has not been paid for yet. Take the line off the "
                   "sale rather than returning it.")

    if not apply:
        return returns.plan(db, sale, lines)

    preview = returns.plan(db, sale, lines)
    if preview["is_whole_sale"]:
        raise HTTPException(
            status_code=400,
            detail="Every line is coming back, which is a reversal of the "
                   "whole sale. Void it, or issue a credit note if the receipt "
                   "has been filed with ZIMRA. Either keeps the claim and the "
                   "loyalty points right, which a line-by-line return does not.")
    # WHAT IS GOING BACK OVER THE COUNTER, WEIGHED AGAINST WHOEVER IS TAKING IT.
    #
    # Only on `apply`. The preview above is the same figures read and nothing
    # moves, so counting it would spend a person's daily allowance on looking
    # - and a cashier who read a refund twice before taking it would find she
    # could no longer take it.
    #
    # The acting person, not the session: `auth.requires` above already
    # consults them, and a bound that applied to the morning's sign-in while
    # the capability applied to whoever is standing there would be two
    # different people's authority on one act.
    permissions.spend(db, request, acting, "sale.return",
                      amount=float(preview.get("refund") or 0.0),
                      branch_id=sale.branch_id)

    try:
        result = returns.apply(db, sale, lines, user_id=user.id,
                               reason=reason, restock=restock)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return result


@router.put("/sales/{sale_id}/customer", response_model=schemas.SaleOut)
def set_customer(sale_id: int, patient_id: int | None = Body(None, embed=True),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Say who a sale was for, after the fact.

    A walk-in rung up at a busy counter is a sale with nobody attached. Five
    minutes later the customer produces a loyalty card, or asks for the slip to
    go on their account, or the pharmacist realises the person they have just
    served is the patient whose repeat is on the screen behind them. Until now
    the sale stayed anonymous for ever: the money is right, the stock is right,
    and the one fact that connects it to a person is missing from the loyalty
    balance, the history and the statement.

    WHAT IT DOES NOT TOUCH. The money, the lines, the claim, the shift. This
    changes who the sale was FOR, which is a fact about the customer and not a
    fact about the transaction — so nothing is recalculated and nothing moves
    between drawers. Repricing a settled sale against a scheme is a different
    operation with different consequences, and it is not this one.

    A sale already on somebody's ACCOUNT keeps its customer, because the debt
    is theirs and moving it would move the money with it.
    """
    sale = db.get(Sale, sale_id)
    if sale is None:
        raise HTTPException(404, "That sale does not exist.")
    if sale.transferred_at:
        raise HTTPException(
            400, "This sale has been moved onto a customer's account, so it "
                 "belongs to them. Reverse the transfer first if it is on the "
                 "wrong account.")
    if patient_id is not None:
        patient = db.get(Patient, patient_id)
        if patient is None:
            raise HTTPException(404, "That patient does not exist.")

    was = sale.patient_id
    sale.patient_id = patient_id
    if was != patient_id:
        # Who a sale was for decides a loyalty balance and appears on a
        # statement, so a change to it is worth being able to find later.
        audit.note(db, user,
                   f"Sale {sale.id} customer: "
                   f"{was or 'walk in'} -> {patient_id or 'walk in'}",
                   path=f"/api/pos/sales/{sale.id}/customer")
    db.commit()
    # ONE STATEMENT INSTEAD OF A REFRESH AND THE LAZY LOADS BEHIND IT.
    #
    # `db.refresh` refreshes the row and nothing else, so serialisation
    # then fetched the tenders, the lines, each line's allocations, each
    # allocation's batch, the claim, the patient, their scheme and the
    # cashier - one journey each, for a reply already decided. See
    # `services/sale_reading.one_sale_fully`, which the dispensary and
    # `create_sale` both use.
    return _one_sale_fully(db, sale.id)


@router.post("/sales/{sale_id}/transfer-to-account")
def transfer_to_account(
    sale_id: int,
    # Embedded rather than given a model of its own: this file carries no
    # pydantic bodies, and one field does not earn the first. `None` keeps
    # the callers that post `{}` working - they are answered below, where
    # the sale's own account is tried before anything is refused.
    account_id: int | None = Body(None, embed=True),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """Move an unpaid sale onto a customer's account.

    The third thing that can happen to a COD, after being paid and being
    cancelled. The goods have gone, the customer is not paying today, and the
    debt moves from "money expected at the door" to "money owed on an account"
   , which is where it can be aged, chased and eventually provided against.

    IT NEEDS AN ACCOUNT, AND IT USED TO ASK FOR NOTHING BUT A PATIENT.

    This stamped `transferred_at` and stopped. `transferred_at` takes the sale
    OFF the awaiting-payment list - `till.collected_on` filters on exactly
    that - and every account in this product is reached through
    `Sale.account_id`: the statement, the aged analysis, the balance on the
    account row, what a payment may be allocated against. The header of
    `accounts_router` states the division this broke - "`Sale.patient_id` is
    who took it, `Sale.account_id` is who owes".

    So a sale transferred this way left the COD list and arrived nowhere. It
    was owed by nobody, appeared on no statement, aged in no bucket and could
    not be paid off. MEASURED on 21 December 2026: of the 12 transferred sales
    on the live estate, 12 carry an account - every one of them put there by
    the till, which has always chosen the account with the customer. This
    endpoint's own path had never been taken, which is why nothing had found
    it.

    AND THE PATIENT CANNOT ANSWER IT. A patient is not an account: 416
    accounts at Care Xpress and exactly ONE names a patient as its holder, so
    resolving "their account" from the person would fail for essentially
    everybody and, worse, would quietly put a company's bill on whichever
    account happened to match. The account is asked for, and where it cannot
    be had the transfer is refused with the thing to do about it.
    """
    sale = db.query(Sale).get(sale_id)
    if not sale:
        raise HTTPException(status_code=404, detail="That sale no longer exists.")
    if sale.status != "pending":
        raise HTTPException(
            status_code=400,
            detail=(
                "Only a sale still awaiting payment can be transferred. "
                f"This one is {sale.status}."
            ),
        )
    if not sale.patient_id:
        raise HTTPException(
            status_code=400,
            detail=(
                "This sale has no customer on it, so there is no account to "
                "transfer it to. Attach the customer first."
            ),
        )
    if sale.transferred_at:
        return {"ok": True, "already": True,
                "message": "This sale is already on the customer's account."}

    # WHOSE ACCOUNT, in the order the answer is worth most: the one being
    # named now, then the one the sale already carries. A patient is not an
    # account and is deliberately not consulted - see the docstring.
    asked = account_id or sale.account_id
    account = db.get(CreditAccount, asked) if asked else None
    if account is None:
        raise HTTPException(
            status_code=400,
            detail=("This sale does not say whose account to put it on, and "
                    "a balance with nobody owing it cannot be collected or "
                    "chased. Choose the customer's account."))
    if not account.usable:
        raise HTTPException(
            status_code=400,
            detail=(f"{account.name} is closed, so nothing further can be "
                    f"charged to it. It can still be paid off."))

    sale.account_id = account.id
    sale.transferred_at = datetime.utcnow()
    sale.transferred_by_id = user.id
    # Worth finding later: it decides who is chased for the money.
    audit.note(db, user,
               f"Sale {sale.id} put on account {account.id} ({account.name})",
               path=f"/api/pos/sales/{sale.id}/transfer-to-account")
    db.commit()
    return {
        "ok": True,
        "account_id": account.id,
        "message": (
            f"{sale.sale_number} is on {account.name}'s account. It will now "
            "appear in the aged analysis rather than as an outstanding COD."
        ),
    }
