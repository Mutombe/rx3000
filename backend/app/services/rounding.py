"""What the counter actually asks for, when the arithmetic lands between coins.

WHY A PHARMACY NEEDS THIS AT ALL

A scheme decides the shortfall, and it decides it to the cent. A fee model
steps by price band, a levy is a percentage of a discounted gross, an MMAP cap
is a reference price divided by a pack size — put through each other, three
tablets of something come out at 7.37. Nobody at a counter in Harare can take
7.37. There are no coins in circulation: the smallest thing anybody has is a
note, and the cashier's choice is to ask for 7.40 and be short of change, ask
for 7.00 and lose the rest, or argue with somebody who is unwell.

So the figure that goes to the till is rounded, by the person who can see the
whole transaction — the dispensing pharmacist — and the till asks for the
figure they settled on. That is all this module does.

WHAT IT DELIBERATELY DOES NOT TOUCH

Everything else. `sale.total`, `sale.subtotal`, `sale.vat_amount`, every line
price, `claim.amount_claimed`, `claim.amount_approved` and
`claim.patient_liable` are all left exactly as they were.

This is the rule `PrescriptionItem.claim_override` already states for the other
direction, and it is the same rule read from this end: the scheme is asked for
what the scheme is asked for, the invoice is worth what it is worth, and the
only thing that moves is what the patient hands over. A field that quietly
reduced the price would be a discount nobody approved wearing a rounding's
name, and a field that quietly reduced the claim would be a gift to a funder.

So the adjustment lives on the sale as its own number, with a name and a time
against it, and it reaches the counter through `till.owed_on` — the one
subtraction the awaiting-payment list, the till call and the settlement all
read. One door, because two copies of what somebody owes is two chances to
charge them twice.

AND IT IS BOUNDED, WHICH IS WHAT MAKES IT A ROUNDING

An unbounded "adjust the price" box is a discount with no ceiling and no
second person. `till.rounding_limit` is how far the figure may move, it is the
pharmacy's to set, and anything beyond it is refused in words. A dollar either
way is a rounding; twelve dollars is a decision about money and belongs to
whoever is allowed to make those.

THE LEDGER STILL BALANCES

`posting.post_sale` puts the difference to its own account. Revenue and VAT
are untouched — the invoice did not change — and the few cents that were asked
for or let go are visible as what they are, by month, in one place. A rounding
nobody can total is how a cent a script becomes a question nobody can answer.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Sale, User
from . import config, till

#: How far the figure that goes to the till may be moved, in the base
#: currency, in either direction.
#:
#: One unit, because that is the smallest thing anybody hands over where this
#: runs: rounding down to the whole dollar is the common case and it needs
#: ninety-nine cents of room. A pharmacy that wants it tighter sets it
#: tighter, and zero switches the whole thing off — the till then asks for the
#: figure the arithmetic produced, which is how this worked before.
LIMIT_KEY = "till.rounding_limit"
DEFAULT_LIMIT = 1.00

#: And how far it may be moved UP, which is a different question and was the
#: same number for no reason other than that one number is simpler.
#:
#: THE TWO DIRECTIONS ARE NOT THE SAME RISK. Rounding DOWN is the pharmacy
#: giving money away: nobody in the transaction objects, nothing on the
#: screen is wrong afterwards, and a cent a script taken by the same person
#: is only ever found by reading a list of who did it. That is why the limit
#: exists and why it stays tight.
#:
#: Rounding UP asks the patient for more, in front of the patient, who can
#: and does say no. It cannot be done quietly. Asked for from the counter -
#: "the guys are supposed to round her $25 to 31... we need a good rounding
#: up gap please" - where the shelf price had moved and the figure on the
#: bag no longer matched what the medicine now costs.
#:
#: It is still bounded, and still says so in words beyond the bound, because
#: a box with no ceiling is a price list nobody agreed. A pharmacy that
#: wants it tighter sets it tighter.
LIMIT_UP_KEY = "till.rounding_limit_up"
DEFAULT_UP = 10.00

#: The steps worth offering, largest first. Not settings: these are what money
#: comes in. A pharmacy that deals in fifty-cent pieces is offered fifty cents
#: because it is on the list, not because somebody configured it.
#:
#: FIVE IS ON THE LIST BECAUSE THE FIVE IS THE NOTE PEOPLE CARRY. Asked for:
#: "our rounding modal should allow for $5 rounding up as well, so that
#: sometimes when the product prices has changed they can be able to rounded
#: 2.3 - 4 or five". A shelf price that has moved leaves 2.30 at the counter
#: and the customer is holding a five.
#:
#: It only ever APPEARS where the pharmacy's own `till.rounding_limit` allows
#: it - every figure here is still filtered through that cap, which is what
#: keeps a rounding from being a discount. On the default limit of one unit a
#: five-step is reachable from 4.10 and not from 2.30, so a pharmacy that
#: wants the second must raise the limit. The dialog says when the limit is
#: the only reason a figure is not being offered, rather than quietly
#: dropping it, because a step on the list that never shows up reads as a
#: broken feature.
STEPS = (5.00, 1.00, 0.50, 0.10)


def limit(db: Session) -> float:
    """How far this pharmacy allows the counter's figure to move DOWN."""
    return round(max(0.0, config.number(db, LIMIT_KEY, DEFAULT_LIMIT)), 2)


def limit_up(db: Session) -> float:
    """And up, which the pharmacy may allow more of. See `DEFAULT_UP`.

    Never less than the downward limit: a pharmacy that has deliberately
    widened the one it loses money by has not asked for a tighter bound on
    the one it does not, and a setting that silently undercut the other
    would be a surprise in the direction nobody is watching.

    AND ZERO MEANS OFF, IN BOTH DIRECTIONS. `LIMIT_KEY` says so in as many
    words - "zero switches the whole thing off" - and it did not: this read
    its own setting, which defaults to ten units, so a pharmacy that had
    deliberately switched rounding off still had the counter asking for up to
    ten units more than the arithmetic produced. Only upward, so nothing on
    any screen looked wrong and the money came IN, which is the direction
    nobody audits.

    One switch, not two. A pharmacy that wants to round up and not down sets
    the down limit tight rather than to zero - the dialog already says when
    the limit is the only reason a figure is not offered.
    """
    down = limit(db)
    if down <= 0:
        return 0.0
    return round(max(down,
                     max(0.0, config.number(db, LIMIT_UP_KEY, DEFAULT_UP))), 2)


def _cents(amount: float) -> int:
    """Money as whole cents.

    IN CENTS, NOT IN FLOATING POINT. `7.40 / 0.10` is 73.99999999999999 in
    binary floating point, so flooring it to a step gives 7.30 and a figure
    that was already round is offered a rounding down of ten cents. Every
    comparison in this module is therefore done on integers, which is what
    money is.
    """
    return int(round(amount * 100))


def _down(amount: float, step: float) -> float:
    a, s = _cents(amount), _cents(step)
    return round((a // s) * s / 100.0, 2) if s else round(amount, 2)


def _up(amount: float, step: float) -> float:
    a, s = _cents(amount), _cents(step)
    if not s:
        return round(amount, 2)
    return round((a // s + (1 if a % s else 0)) * s / 100.0, 2)


def is_round(amount: float, step: float = 0.10) -> bool:
    """Is this figure already something a counter can take?

    The question the dispensary asks before interrupting anybody. A shortfall
    of 7.40 wants nothing done to it and must not raise a dialog; 7.37 does.
    """
    if step <= 0:
        return True
    return _cents(amount) % _cents(step) == 0


def choices(amount: float, cap: float, up: float | None = None) -> list[dict]:
    """The figures this one could honestly be asked for as, nearest first.

    Offered rather than chosen, because which way to round is a judgement
    about the person standing there — a regular who will be back tomorrow is
    rounded down, a sale that needs to cover its own cost is not — and that
    judgement is not ours to make. Every figure here is within the pharmacy's
    own limit of the real one, so none of them can be a discount in disguise.
    """
    # The upward bound defaults to the downward one, so every caller that
    # knew about a single limit still means what it meant.
    up = cap if up is None else up
    amount = round(max(0.0, amount), 2)
    seen: dict[float, dict] = {}
    for step in STEPS:
        for figure, way in ((_down(amount, step), "down"), (_up(amount, step), "up")):
            if figure < 0 or abs(figure - amount) < 0.005:
                continue
            # NEVER DOWN TO NOTHING. Rounding 2.30 down by a five-unit step
            # gives 0.00, and a counter asking a patient for nothing is not a
            # rounding of what they owe - it is writing the bill off, which
            # is somebody else's decision and a different screen. Only a bill
            # that is already nought may be nought.
            if figure < 0.005 <= amount:
                continue
            if abs(figure - amount) > (up if way == "up" else cap) + 0.005:
                continue
            if figure in seen:
                continue
            seen[figure] = {
                "figure": figure,
                "move": round(figure - amount, 2),
                "way": way,
                "step": step,
            }
    return sorted(seen.values(), key=lambda row: abs(row["move"]))


def nearest(amount: float, cap: float, up: float | None = None) -> float | None:
    """The figure a dispenser would pick if they picked the obvious one.

    What the dialog opens on, so the ordinary case is one key. The nearest of
    the choices, and on a tie the larger step — 7.50 rather than 7.40 for 7.45
    — because the coarser figure is the one that is actually easier to hand
    over.
    """
    offered = choices(amount, cap, up)
    if not offered:
        return None
    best = min(abs(row["move"]) for row in offered)
    close = [row for row in offered if abs(row["move"]) <= best + 0.005]
    return max(close, key=lambda row: row["step"])["figure"]


class TooFar(ValueError):
    """The figure asked for is not a rounding of the figure owed."""


def owed_before(db: Session, sale: Sale) -> float:
    """What the till would ask for with no rounding on it.

    Read through `till.owed_on` with the rounding taken back off, rather than
    recomputed here: the subtraction that decides what somebody owes has one
    home and this is not it.
    """
    taken = till.collected_on(db, [sale.id]).get(sale.id, 0.0) if sale.id else 0.0
    return round(till.owed_on(sale, taken) - float(sale.rounding or 0.0), 2)


def apply(db: Session, sale: Sale, to: float | None, actor: User | None = None,
          *, cap: float | None = None, up: float | None = None) -> dict:
    """Ask the till for `to` instead of what the arithmetic produced.

    `to` of None clears any rounding and puts the exact figure back, which is
    the undo and is why it is not a separate function.

    Raises `TooFar` with a sentence somebody at a counter can act on. The
    caller decides whether that is fatal: at the till it is, because the
    cashier can type another figure; at the moment of dispensing it is not,
    because the medicine has already left the shelf.
    """
    # AND THE UP-BOUND FOLLOWS THE CAP THE CALLER GAVE, not the setting.
    #
    # This read `limit_up(db)` whenever `up` was not passed, which meant an
    # explicit `cap=0.0` was honoured downward and silently overruled upward
    # from the database. A caller that states the cap has stated the bound;
    # going behind it to config makes the argument a half-truth, and the
    # failure is invisible because it only ever loosens.
    #
    # `stated` IS READ BEFORE `cap` IS FILLED IN, and that ordering is the
    # whole of it: written the other way round, `cap` is never None by the
    # time it is tested, so the up-bound collapses to the down-cap for EVERY
    # caller - including the till, whose dialog would silently stop offering
    # the coarser figures the counter asked for.
    stated = cap is not None
    cap = limit(db) if cap is None else cap
    if up is None:
        up = cap if stated else limit_up(db)
    else:
        up = max(cap, up)
    exact = owed_before(db, sale)

    if to is None:
        sale.rounding = 0.0
        sale.rounding_by_id = None
        sale.rounding_at = None
        return {"rounding": 0.0, "owed": exact, "exact": exact,
                "said": f"The till will ask for the exact {exact:.2f}."}

    to = round(float(to), 2)
    if to < 0:
        raise TooFar("The counter cannot be asked for less than nothing.")
    move = round(to - exact, 2)
    if abs(move) < 0.005:
        return apply(db, sale, None, actor, cap=cap)
    # THE BOUND THAT APPLIES IS THE ONE FOR THE DIRECTION BEING MOVED.
    # Asking for more is bounded by `up`; asking for less by `cap`, which is
    # the money the pharmacy is giving away and stays tight. See `DEFAULT_UP`.
    bound = up if move > 0 else cap
    if bound <= 0:
        raise TooFar(
            "This pharmacy does not round what goes to the till "
            f"{'up' if move > 0 else 'down'}. The counter asks for "
            f"{exact:.2f}, which is what the claim left. Somebody with the "
            "settings screen can allow a rounding.")
    if abs(move) > bound + 0.005:
        raise TooFar(
            f"{to:.2f} is {abs(move):.2f} {'above' if move > 0 else 'below'} "
            f"the {exact:.2f} this claim left, and this pharmacy rounds "
            f"{'up' if move > 0 else 'down'} by at most {bound:.2f}. "
            "Anything further is a price change rather than a rounding, and "
            "it is not this dialog's to make.")

    sale.rounding = move
    sale.rounding_by_id = actor.id if actor is not None else None
    sale.rounding_at = datetime.utcnow()
    return {
        "rounding": move,
        "owed": to,
        "exact": exact,
        "said": (f"Rounded {'up' if move > 0 else 'down'} from {exact:.2f}. "
                 f"The till will ask for {to:.2f}."),
    }
