"""Who is standing at a till, and what is waiting there for them.

WHY THIS EXISTS AS A SERVICE RATHER THAN A SCREEN

A dispensing is billed where the medicine is handed over. The scheme takes its
share there and then, and whatever it leaves is the patient's to pay at the
front — so the moment a dispenser presses Finish, money has been SENT to the
till. The till's part of that was a tab somebody had to go and look at.

The gap is not the list; the list has always been right. The gap is that the
only person who can collect the money is the one person the software never
told. A cashier facing a customer does not refresh another tab, so the patient
walks to the front and queues at a counter that does not know they are coming,
and the cashier finds out when they are asked.

So the till is CALLED. This module answers two questions, and nothing else
reads them differently:

  `at_a_till`   — is this person at a counter at all, which decides who gets
                  called and, just as importantly, who does not; and whether
                  the counter is their post, which decides who is interrupted
                  in the middle of something else.
  `call`        — what is waiting, and what each one is actually owed, which
                  is not the sale's total.

WHAT IS OWED IS NOT WHAT THE SALE CAME TO

Three things come off a pending sale before the till asks for anything: what a
funder has accepted, what has already been tendered against it, and nothing
else. `scheme_share` is the rule for the first and it lives here because three
callers now want it — the settlement in `pos_router`, this call, and the money
owed list — and three copies of an arithmetic that decides what a patient is
charged is three chances to charge them twice.

A HELD CLAIM IS WORTH NOTHING HERE, deliberately, and that is the rule that
cost money before it was written down: a claim the switch could not send has
`patient_liable` left at zero because nothing has been adjudicated, and reading
that zero as cover offers the bag for nothing at all.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from ..models import Claim, Patient, Sale, SaleTender, Shift, User

#: Statuses that still owe something. Two, not one: a sale somebody has part
#: paid is still waiting for the rest, and asking only for `pending` is how a
#: part payment made a bag vanish from the only list that collects it.
STILL_OWED = ("pending", "part_paid")

#: A claim in any of these has promised nothing, so the whole bill is the
#: patient's. `deferred` is the one that is easy to get wrong: it is a claim
#: that has not been SENT, which is not the same as one that was answered
#: with nothing.
NO_COVER = ("rejected", "reversed", "deferred")

#: Whose post is the counter, whether or not they have opened a drawer today.
#:
#: Everybody else is called only when they have a drawer open in their own
#: name, which is the honest test: a pharmacist who takes over a till at
#: lunchtime opens a shift to do it, and a manager who never touches the
#: counter never opens one and is never interrupted by it.
TILL_ROLES = ("cashier",)

#: Nothing older than this is a call. A bag dispensed last Tuesday and never
#: collected is money owed and belongs on the money-owed list; ringing a bell
#: about it at nine the next morning teaches a counter to ignore the bell.
CALLS_FOR_HOURS = 24

#: How many are carried. The prompt deals with one at a time and says how many
#: are behind it, so this is the length of the queue worth counting rather
#: than a page of results.
AT_MOST = 25


def scheme_share(sale: Sale) -> float:
    """What a funder has accepted on this sale, and the till must not ask for.

    Nothing where there is no claim, and nothing where the claim was refused,
    taken back, or never sent: then the whole sale is the patient's.
    """
    claim = getattr(sale, "claim", None)
    if claim is None or claim.status in NO_COVER:
        return 0.0
    return round(max(0.0, float(sale.total or 0.0)
                     - float(claim.patient_liable or 0.0)), 2)


def collected_on(db: Session, sale_ids: list[int]) -> dict[int, float]:
    """What has actually been taken against each sale, from the tenders.

    Summed rather than stored: a second column holding the same fact is a
    second thing to keep right.
    """
    if not sale_ids:
        return {}
    rows = (db.query(SaleTender.sale_id,
                     func.coalesce(func.sum(SaleTender.amount_in_base), 0.0))
              .filter(SaleTender.sale_id.in_(sale_ids))
              .group_by(SaleTender.sale_id).all())
    return {sale_id: round(total or 0.0, 2) for sale_id, total in rows}


def owed_on(sale: Sale, collected: float = 0.0) -> float:
    """What the person at the counter actually hands over.

    The one figure this module exists to get right, and the one the till rings
    up. Never below zero: a scheme that approved more than the sale came to,
    or a tender entered twice, is a reconciliation problem and not a reason to
    hand money back at the counter.

    AND THE ROUNDING THE DISPENSER SETTLED ON, which is the fourth thing and
    the only one that can push the figure UP. A claim leaves 7.37 and no till
    here holds a cent, so the pharmacist asks the counter for 7.40 or for
    7.00; `sale.rounding` carries which. It is added here, in the one place
    that decides what somebody owes, because a rounding the awaiting-payment
    list knew about and the settlement did not would leave three cents owing
    on a bag somebody has paid for and walked out with.
    """
    due = round(float(sale.total or 0.0) - scheme_share(sale)
                + float(getattr(sale, "rounding", 0.0) or 0.0)
                - float(collected or 0.0), 2)
    return max(0.0, due)


#: After this long, an open drawer has stopped being evidence that anybody is
#: standing at a counter. It is longer than any shift and shorter than two of
#: them, so a late cash-up is still "on duty" and last month's is not.
#:
#: WHY THIS EXISTS. A pharmacist at CareXpress had a drawer open from 21
#: September and was still being called to collect cash in late October: by
#: the only test there was she had been at a till for thirty-three days. A
#: shift nobody closed is the normal end of a busy day, not a statement about
#: where somebody is now, and reading it as one put the counter's whole queue
#: in front of a pharmacist in the middle of a script.
STANDING_FOR_HOURS = 18


def _still_standing_there():
    """A drawer open recently enough to mean somebody is at that counter."""
    return Shift.opened_at >= datetime.utcnow() - timedelta(hours=STANDING_FOR_HOURS)


def where_they_stand(db: Session, user: User) -> int | None:
    """The branch this person is working in right now, or None if nothing says.

    An open drawer is the better answer than the branch on their record: a
    pharmacist who covers the second shop twice a week has one branch written
    against them and stands in the other, and it is the till they opened that
    says where they are. The record is the fallback for somebody who has
    signed in and not opened a drawer yet.

    None where neither says, which is every installation that has not put its
    staff into branches. Everything below treats None as "do not filter",
    so a pharmacy with one shop behaves exactly as it did.
    """
    open_shift = (db.query(Shift.branch_id)
                    .filter(Shift.user_id == user.id, Shift.status == "open",
                            _still_standing_there())
                    .first())
    if open_shift and open_shift[0]:
        return int(open_shift[0])
    return int(user.branch_id) if getattr(user, "branch_id", None) else None


def _counter_is_covered(db: Session, user: User) -> bool:
    """Is somebody whose post IS the counter on duty right now?

    Asked so that the pharmacist is not interrupted by work that belongs to
    the person standing at the front - and so that she IS interrupted on the
    morning nobody is. A one-person pharmacy, a cashier off sick, the hour
    before opening: in every one of those the money has nobody else to go to,
    and silence would mean it is never collected.

    IN THIS BRANCH, AND NOT IN THE OTHER ONE. Reported from the counter: a
    pharmacist was still being called to take cash that belonged to a till
    operator in her own shop. This question was being asked of the whole
    company - every open drawer under the pharmacy, wherever it stood - so a
    cashier on duty in the second branch made the first branch look covered
    and a cashier in the first made the second look covered. Both answers were
    about somebody three suburbs away.
    """
    here = where_they_stand(db, user)
    # The same staleness rule as `at_a_till`, and it has to be the same one:
    # a cashier whose drawer has stood open since last week is not covering a
    # counter, and counting them would silence the prompt for everybody.
    rows = (db.query(User.role)
              .join(Shift, Shift.user_id == User.id)
              .filter(Shift.status == "open", Shift.user_id != user.id,
                      _still_standing_there()))
    if here is not None:
        rows = rows.filter(Shift.branch_id == here)
    return any((role or "").strip().lower() in TILL_ROLES
               for (role,) in rows.all())


def at_a_till(db: Session, user: User) -> tuple[bool, str, bool]:
    """Is this person at a counter, how the software knows, and is it theirs.

    WHY THIS IS NOT A SETTING SOMEBODY TICKS

    "Prompt me about payments" would be a checkbox on a profile, which means a
    new cashier is not prompted until somebody remembers to tick it, and the
    day they most need it is their first. The system already knows: a drawer
    open in your name is what being at a till IS, and it is written down
    because the cash-up depends on it.

    The role is the second answer and it is there for the first ten minutes of
    a shift. A cashier who has signed in and not yet opened their float is
    still the person the patient is walking towards.

    AND THE THIRD ANSWER, WHICH IS WHOSE JOB THIS IS.

    Reported from the counter: a pharmacist halfway through a script was being
    prompted to take payment for the very bag she had just dispensed, over the
    buttons she needed for the claim. She had a drawer open - she had covered
    the till earlier - so by the test above she was "at a till", and the
    prompt is written to interrupt wherever its person happens to be. Both
    halves were right and the result was wrong.

    So `post` says whether the counter is where this person actually stands.
    True for somebody whose post it is, and for anybody with a drawer open
    when nobody else is on the counter. False for a pharmacist covering a till
    while a cashier is on duty: still entitled to take money, still shown
    everything the moment they stand at the till, and no longer interrupted in
    the dispensary by a queue that has somebody attending to it.

    The reason is returned in words because it is shown: somebody being
    interrupted by a payment prompt is owed an explanation of why them.
    """
    if (getattr(user, "role", "") or "").strip().lower() in TILL_ROLES:
        return True, "the counter is your post", True
    open_drawer = (db.query(Shift.id)
                     .filter(Shift.user_id == user.id, Shift.status == "open",
                             _still_standing_there())
                     .first())
    if open_drawer:
        if _counter_is_covered(db, user):
            return True, "you have a drawer open", False
        return True, "you have a drawer open and nobody else is on the counter", True
    return False, "", False


def _who(patient: Patient | None) -> str:
    """The name on the bag, or what to say when there is not one.

    Never a dash and never an empty cell. An over-the-counter sale genuinely
    has no patient, and "a customer at the counter" is the true answer.
    """
    if patient is None:
        return "A customer at the counter"
    name = f"{patient.first_name or ''} {patient.last_name or ''}".strip()
    return name or "A customer at the counter"


def call(db: Session, user: User, *, now: datetime | None = None) -> dict:
    """Everything the counter is being called about, for this person.

    Narrow on purpose. The till's own screen fetches the whole sale because it
    draws the lines, the batches and the delivery markers; this is polled from
    whatever screen somebody happens to be on, so it carries the four facts a
    prompt needs and the figure it is going to charge.

    An empty `calls` with `mine` true means the counter is clear, which is a
    different answer from `mine` false, which means this is not your counter.
    The two must not collapse into one empty list or a till operator cannot
    tell a quiet morning from a prompt that is not working.
    """
    mine, why, post = at_a_till(db, user)
    at = now or datetime.utcnow()
    if not mine:
        return {"mine": False, "why": "", "post": False, "calls": [],
                "owed": 0.0, "as_at": at.isoformat()}

    # THE BAGS IN THIS SHOP, NOT IN THE COMPANY. A till operator was being
    # called to collect money for a bag dispensed in another branch, which
    # nobody can hand over and nobody can refuse - the patient is not in the
    # building. Filtered only where the branch is known on both sides, so a
    # single-shop pharmacy, and any installation that has not put its staff
    # into branches yet, sees exactly what it saw before.
    here = where_they_stand(db, user)
    sales = (db.query(Sale)
               # The claim's own scheme, eagerly: `scheme_name` reads it for
               # every row, and left lazy this list is one query a bag.
               .options(joinedload(Sale.claim).joinedload(Claim.medical_aid),
                        joinedload(Sale.patient))
               .filter(Sale.status.in_(STILL_OWED))
               # A DEBT IS NOT AN INTERRUPTION.
               #
               # A sale on an account is still unpaid and still
               # `pending`, so it matches the statuses above - but
               # nobody is standing at the counter with it and
               # nothing is owed today. Left in, every hospital bill
               # of the month would call a cashier to the till for
               # money due in thirty days, and the real calls would
               # be lost among them. It is collected from Money owed
               # and from the statement, which are lists you go to
               # rather than ones that come to you.
               .filter(Sale.transferred_at.is_(None))
               # NEWEST FIRST, and twice the cap, because the two filters
               # below remove rows: a bag covered in full owes nothing and
               # yesterday's uncollected one is not a call. Taking the cap
               # here would answer with fifteen after filtering fifty.
               #
               # A counter busy enough to have more than fifty bags inside a
               # day would have the oldest of them left off this prompt. They
               # are still on the till's own Awaiting-payment list, which is
               # the complete one and has no horizon; this is the thing that
               # interrupts somebody, and it is deliberately about the last
               # day's work rather than the whole ledger.
               .order_by(Sale.created_at.desc()))
    if here is not None:
        sales = sales.filter(Sale.branch_id == here)
    sales = sales.limit(AT_MOST * 2).all()
    taken = collected_on(db, [s.id for s in sales])

    calls: list[dict] = []
    for sale in sales:
        owed = owed_on(sale, taken.get(sale.id, 0.0))
        # Nothing to collect is not a call. A dispensing covered in full by a
        # scheme reaches the till with nothing owing, and ringing a bell to
        # ask for nothing is how a bell stops meaning anything.
        if owed <= 0.005:
            continue
        made = sale.created_at or at
        hours = (at - made).total_seconds() / 3600.0
        if hours > CALLS_FOR_HOURS:
            continue
        claim = getattr(sale, "claim", None)
        covered = scheme_share(sale)
        calls.append({
            "id": sale.id,
            "sale_number": sale.sale_number,
            # The script number where there is one, which is what is printed
            # on the bag the patient is carrying to the counter.
            "rx_number": sale.rx_number or "",
            "who": _who(sale.patient),
            "patient_id": sale.patient_id,
            "owed": owed,
            "total": round(float(sale.total or 0.0), 2),
            "covered": covered,
            "collected": taken.get(sale.id, 0.0),
            # WHAT THE DISPENSER ROUNDED IT BY, so the prompt can say so. A
            # cashier asked for 7.40 against a claim that left 7.37 will be
            # queried on it by the next patient who reads their own paperwork,
            # and the answer has to be on the screen in front of them rather
            # than in a column somebody has to go and find.
            "rounding": round(float(getattr(sale, "rounding", 0.0) or 0.0), 2),
            # Named, because "the scheme paid some of it" is not something a
            # cashier can repeat back to a customer who queries the figure.
            "scheme": claim.scheme_name if claim is not None else "",
            "claim_status": claim.status if claim is not None else "",
            "status": sale.status,
            "since": made.isoformat(),
            "currency_code": sale.currency_code or "",
            # WHAT THE DISPENSER WAS TOLD AT THE COUNTER, so the prompt opens
            # on it. A note from one room to another and advisory in both
            # directions: the patient said card, so have the machine ready,
            # and the cashier may still take something else entirely. Empty on
            # most scripts, because the question only comes up when somebody
            # volunteers it, and then the prompt opens on cash.
            #
            # `medical_aid` never reaches the prompt as a choice: a claim
            # cannot be a till tender, and the scheme's share has already come
            # off the figure above. See CLAIM_IS_NOT_A_TILL_TENDER.
            "agreed_payment": ("" if (sale.agreed_payment or "") == "medical_aid"
                               else (sale.agreed_payment or "")),
        })
        if len(calls) >= AT_MOST:
            break

    # Oldest first. Whoever has been waiting longest is prompted for first,
    # which is the order a queue is actually served in.
    calls.sort(key=lambda row: row["since"])
    return {
        "mine": True,
        "why": why,
        # Whether this person is to be INTERRUPTED wherever they are, or only
        # answered when they come to the counter. See `at_a_till`.
        "post": post,
        "calls": calls,
        "owed": round(sum(row["owed"] for row in calls), 2),
        "as_at": at.isoformat(),
    }
