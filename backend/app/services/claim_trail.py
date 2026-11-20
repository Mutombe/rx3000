"""What happened to a claim, in order, with who says so beside each.

WHY THIS EXISTS AND THE STATUS COLUMN DOES NOT COVER IT

`Claim.status` is where the claim stands now, and `submitted_at`,
`queried_at`, `deferred_at` and `settled_at` are the last of each kind. For the
ordinary life of a claim that is the right shape and this adds nothing.

It fails on the question a funder actually asks. "We submitted on the 24th, you
rejected it on the 26th, we corrected the member number and resubmitted on the
27th" is three events and one `submitted_at` — which by then reads the 27th,
the date that loses the argument. The pharmacy met the deadline and has thrown
away its own proof of it.

WHAT IS RECORDED AND WHAT IS NOT

Things that happened TO the claim from outside: it was sent, something
answered, money arrived, somebody chased it. Not field edits — the audit trail
already holds those, and copying them here would bury the four events that
matter under four hundred that do not.

NOTHING HERE MAY BREAK A DISPENSING

A trail that can refuse a claim is a trail that gets switched off, and then
there is no trail. Every write swallows its own failure and says so in the log,
which is the same bargain `audit.note` makes.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Claim, ClaimEvent

log = logging.getLogger("rx5000.claims")

#: What happened, and what each one means in a sentence. The vocabulary is
#: closed so that two screens cannot invent two words for one event.
EVENTS = {
    "created": "The claim was raised",
    "submitted": "The claim was sent to the funder",
    "acknowledged": "The funder confirmed receiving it",
    "adjudicated": "The funder assessed it",
    # A switch that gives an hour to upload the prescription behind a claim is
    # giving the pharmacy an hour to lose the claim in, so whether the
    # documents arrived is part of what happened to it and not a detail of the
    # upload. The second one is the event a disputed reversal turns on.
    "documents_sent": "The supporting documents reached the funder",
    "documents_late": "The supporting documents did not reach the funder in time",
    # AND THE ONE THEIR SECTION 7 SAYS CANNOT HAPPEN. It says the window shuts
    # after an hour and the claim is reversed. On 20 November 2026, 35
    # documents whose hour had run out - some four days earlier - were offered
    # again and NH263 took every one of them, and not one of the 30 claims
    # they belonged to had been reversed: 15 approved, 15 partial. So a late
    # document is worth offering, and this is the event that says it was.
    "documents_late_accepted":
        "The funder took the supporting documents after the hour had passed",
    "queried": "The pharmacy asked the funder about it",
    "paid": "Money arrived against it",
    "short_paid": "Money arrived, less than was claimed",
    "rejected": "The funder refused it",
    "reversed": "The claim was reversed",
    # AND A SALE TAKEN BACK HERE, WHICH IS NOT THE SAME EVENT.
    #
    # Voiding a sale or crediting it cancels the claim behind it, and until 10
    # November 2026 that was done by writing `reversed` onto the status and
    # nothing else - no time, no reason, no row here. On the captures list,
    # which shows the status word where there is no `reversed_at`, a claim
    # cancelled at the till read exactly like one the funder had taken back.
    # CLM261100025 is the example: Alliance accepted it in part at 10:18,
    # the only reversal we sent them was refused at 10:41, the sale was
    # voided, and every screen here then said the claim had been reversed
    # while Alliance went on holding a part-paid claim for a sale that no
    # longer exists.
    "sale_withdrawn": "The sale behind the claim was taken back here",
    "reconciled": "The payment was matched to this claim",
    # NOT EVERY CLAIM GOES ANYWHERE. A scheme with no NH263 fund code on it,
    # a sale in a currency the fund is not held in, a funder routed to the
    # simulator: the claim is answered in this software and no funder has seen
    # it. `claim_switch.route` has always known which of those it was and said
    # so in a sentence naming the field to fix, and that sentence was computed
    # and dropped - so the screen could only say "settled here" and the
    # pharmacist could only guess at why.
    "settled_here": "The claim was answered in this pharmacy, not by a funder",
    # AND A CLAIM SOMEBODY MEANT TO SEND, WHICH IS NOT THE SAME THING.
    #
    # A scheme with no fund against it was never set up to go to a switch, and
    # answering it here is the arrangement. A scheme that IS pointed at a fund
    # and still would not carry the claim was meant to go: it is held with the
    # reason on it rather than filed as settled, because nothing downstream
    # collects it - the batch list leaves out real-time schemes exactly
    # because they are supposed to have gone already.
    "deferred": "The claim is being held, and has not been sent",
}

#: Who says so. The weight of an event depends on it: "the funder received
#: this" is worth something when the switch said so and nothing when somebody
#: typed it, and a dispute turns on that distinction.
SOURCES = ("us", "switch", "advice", "person")


def record(db: Session, claim_id: int, what: str, *,
           at: datetime | None = None, source: str = "us",
           reference: str = "", amount: float = 0.0, currency: str = "",
           said: str = "", by: str = "") -> ClaimEvent | None:
    """Write one event. Never raises, never breaks what it is recording."""
    if what not in EVENTS:
        log.warning("Unknown claim event %r, not recorded", what)
        return None
    try:
        row = ClaimEvent(
            claim_id=claim_id, what=what,
            # WHEN IT HAPPENED, NOT WHEN IT WAS TYPED. A remittance imported
            # in March for a payment made in January is a January event, and
            # recording it as March is how a pharmacy proves the wrong thing
            # about its own ageing.
            at=at or datetime.utcnow(),
            source=source if source in SOURCES else "us",
            reference=(reference or "")[:60],
            amount=round(float(amount or 0.0), 2),
            currency_code=(currency or "").upper()[:5],
            said=(said or EVENTS[what])[:500],
            by_user=(by or "")[:50])
        db.add(row)
        db.flush()
        return row
    except Exception as exc:                                   # noqa: BLE001
        log.warning("Claim event %r for claim %s not recorded: %s",
                    what, claim_id, exc)
        return None


#: The order these things happen in the world, for when two share a moment.
#:
#: A claim raised and submitted in the same breath can carry a `submitted_at`
#: marginally BEFORE its `created_at` — the engine sets one and the database
#: defaults the other, nine milliseconds apart on real data. Sorted by the
#: clock alone that reads "submitted, then created", which is not what anybody
#: needs to see on a page about what happened. A claim is created before it is
#: submitted; that is a fact about the world, not about which assignment ran
#: first.
LIFECYCLE = {"created": 0, "submitted": 1, "acknowledged": 2, "adjudicated": 3,
             "queried": 4, "rejected": 5, "short_paid": 5, "paid": 5,
             "reversed": 6, "sale_withdrawn": 6, "reconciled": 7,
             # Both belong to the hour after submission, before anybody has
             # assessed anything.
             "documents_sent": 2, "documents_late": 2,
             # Later than both: it is somebody going back to a claim that had
             # already been given up on.
             "documents_late_accepted": 3}

#: How close two events have to be before the clock stops deciding between
#: them. A second: anything further apart really did happen in that order.
SAME_BREATH = 1.0


def trail(db: Session, claim_id: int) -> list[dict]:
    """Everything that happened to one claim, oldest first.

    Oldest first, which is the opposite of most lists here: this is read as a
    story, and a story told backwards is one somebody has to reassemble before
    they can answer the question they opened it with.
    """
    rows = (db.query(ClaimEvent)
            .filter(ClaimEvent.claim_id == claim_id)
            .order_by(ClaimEvent.at.asc(), ClaimEvent.id.asc())
            .all())

    # Sorted by the clock to the second, then by the order things happen in.
    # Rounding to the second rather than comparing neighbours, so the order is
    # the same however the list is sliced.
    rows.sort(key=lambda r: (
        int(r.at.timestamp() // SAME_BREATH) if r.at else 0,
        LIFECYCLE.get(r.what, 9),
        r.id))
    return [{
        "id": r.id,
        "what": r.what,
        "means": EVENTS.get(r.what, r.what),
        "at": r.at.isoformat() if r.at else None,
        "source": r.source,
        "by": (f"the switch" if r.source == "switch"
               else "the funder's advice" if r.source == "advice"
               else r.by_user or "the pharmacy"),
        "reference": r.reference or "",
        "amount": r.amount,
        "currency": r.currency_code or "",
        "said": r.said or "",
    } for r in rows]


def said(db: Session, claim_id: int, what: str) -> str:
    """What the latest event of one kind said, or nothing at all.

    The trail is already the place a claim's story is kept, so a screen that
    needs one sentence out of it should not be given a second column on the
    claim to read instead - two records of one fact disagree eventually, and
    the one that is written at the time is the one worth keeping.
    """
    row = (db.query(ClaimEvent)
           .filter(ClaimEvent.claim_id == claim_id, ClaimEvent.what == what)
           .order_by(ClaimEvent.at.desc(), ClaimEvent.id.desc()).first())
    return (row.said or "").strip() if row is not None else ""


def first_submitted(db: Session, claim_id: int) -> datetime | None:
    """When this claim was FIRST sent, whatever has happened since.

    The whole reason the trail exists. `Claim.submitted_at` holds the last
    submission, so a claim corrected and resent reads as having been sent on
    the day it was corrected — which is the date that loses a deadline
    argument the pharmacy should win.
    """
    row = (db.query(ClaimEvent)
           .filter(ClaimEvent.claim_id == claim_id)
           .filter(ClaimEvent.what == "submitted")
           .order_by(ClaimEvent.at.asc()).first())
    return row.at if row is not None else None


def catch_up(db: Session, claim: Claim) -> int:
    """Write the events a claim's own columns already imply.

    Claims raised before this trail existed carry their dates in columns and
    nothing in here, so a screen reading the trail would show a long-settled
    claim as though nothing had ever happened to it. The columns hold the last
    of each kind, so this recovers an outline rather than the full story — and
    an outline marked as reconstructed is worth more than a blank.
    """
    made = 0
    have = {(e.what, e.at) for e in
            db.query(ClaimEvent).filter(ClaimEvent.claim_id == claim.id).all()}

    known = [("created", claim.created_at),
             ("submitted", getattr(claim, "submitted_at", None)),
             ("queried", getattr(claim, "queried_at", None)),
             ("paid", getattr(claim, "settled_at", None))]
    for what, when in known:
        if when is None or (what, when) in have:
            continue
        if record(db, claim.id, what, at=when, source="us",
                  currency=getattr(claim, "currency_code", "") or "",
                  said=f"{EVENTS[what]}. Reconstructed from the claim's own "
                       f"dates, which hold only the last of each kind."):
            made += 1
    return made
