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
    # NOT THE PATIENT WHO TOOK IT AWAY. A claim signed by a sibling's print
    # is still the patient's claim, so nothing on the claim itself says who
    # was actually at the counter - and that is the one fact a "we never
    # received it" turns on. See schemas.DispenseClaim.collected_by.
    "collected_by": "Somebody other than the patient collected this medicine",
    "submitted": "The claim was sent to the funder",
    # AND SENT AGAIN AS AN AMENDMENT, WHICH IS NOT THE SAME EVENT.
    #
    # `claim_capture` has recorded `"amended" if mode == "amend" else
    # "submitted"` since amendments existed, and `amended` was never
    # registered here - so `record` declined it, logged "Unknown claim event",
    # and wrote nothing. Every amendment this pharmacy has ever sent is
    # missing from the one page that answers "what happened to this claim",
    # and the half of that line that says `submitted` worked perfectly, which
    # is why it read as complete. Found by
    # `qa/a-trail-write-never-breaks-what-it-records.py`, which now checks
    # that every call site names an event that exists.
    "amended": "The claim was corrected and sent again",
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
    # THE NAME FITS THE COLUMN, which is not a style point.
    #
    # This was `documents_late_accepted`, 23 characters against
    # `ClaimEvent.what`, which is `String(20)`. SQLite does not enforce a
    # varchar length and Postgres does, so it passed every local run and threw
    # `StringDataRightTruncation` on the live database - on the one code path
    # that writes it, at the only moment it is ever written: a late document
    # the funder had just ACCEPTED. The success end of the retry was the one
    # place with a landmine in it, and `_names_fit_the_column` below now
    # refuses to let any name be registered that cannot be stored.
    "documents_late_ok":
        "The funder took the supporting documents after the hour had passed",
    # A HOLD SOMEBODY OVERRULED, which is a different fact from the send
    # that followed it and has to survive separately. The repeated-dispensing
    # hold predicts how a funder behaves; it does not decide what may be
    # claimed, and a funder that rejected a claim is holding nothing. So the
    # counter can send past it - and when they do, the decision is theirs and
    # belongs on the record under their name, because the alternative is a
    # claim that looks identical to one nothing was ever said about.
    "repeat_overruled": "A repeated-dispensing hold was overruled here",
    # THE CLAIM WAS MADE SOMEWHERE ELSE AND TYPED IN HERE.
    #
    # A "manual claim": raised on the funder's own platform - the switch was
    # down, the scheme is one we do not route - and recorded so the shortfall
    # reaches the till and the month reconciles. This is the only event on
    # such a claim, and it is the whole of its provenance: every figure on
    # the row came from a person reading another screen, and six weeks later
    # "who said the aid paid 525" has exactly one answer, here.
    #
    # NAME LENGTH CHECKED by `_names_fit_the_column` below: 16 characters
    # against String(20), which is the trap `documents_late_ok` was renamed
    # for.
    "recorded_by_hand": "The claim was raised on the funder's own platform "
                        "and recorded here",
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
    # WHAT A FUNDER SAID ON THE TELEPHONE, WHICH IS NOT WHAT THEY HAVE PAID.
    #
    # A claim sits with the funder, nothing is answered, and so the patient
    # is liable for the whole bill and the counter is asked for all of it -
    # which is the right default, because nobody has promised anything. Then
    # somebody rings the funder and is told: we are paying 44 of the 54, the
    # shortfall is 10. That is a real answer, it decides what the patient
    # hands over, and there was nowhere to put it.
    #
    # It is recorded with `source="person"` and never as a settlement. The
    # claim stays with the funder, because a telephone call is not a
    # remittance and the money has not arrived: when it does, the usual
    # matching compares what was paid against this and a difference is a
    # difference somebody can see.
    "funder_said": "The funder told this pharmacy what they would pay",
}


#: The width of `ClaimEvent.what`. Named here because this is the file that
#: has to respect it, and read off the model rather than retyped so the two
#: cannot drift.
def _names_fit_the_column() -> None:
    """Refuse at import to register a name the database cannot store.

    `documents_late_accepted` was 23 characters against a `String(20)` column.
    SQLite ignores a varchar length and Postgres enforces it, so every local
    run and every test passed and the live database threw
    `StringDataRightTruncation` - at the one moment the name was ever written,
    which was a funder ACCEPTING a document somebody had gone back for.

    Checked here rather than left to a guard alone, because the cost of
    getting it wrong is paid on production by a pharmacy and the check is one
    comparison at import. A name too long is a programming mistake and says so
    immediately, in the words of whoever has to fix it.
    """
    from ..models import ClaimEvent

    width = ClaimEvent.__table__.c.what.type.length or 0
    if not width:
        return
    over = sorted((len(k), k) for k in EVENTS if len(k) > width)
    if over:
        raise RuntimeError(
            f"ClaimEvent.what holds {width} characters and these event names "
            f"are longer, so they can be registered and never stored: "
            + ", ".join(f"{name} ({n})" for n, name in over))


_names_fit_the_column()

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
        # SWALLOWING THE EXCEPTION IS NOT ENOUGH ON POSTGRES, and this module
        # promises at the top that nothing here may break a dispensing.
        #
        # A failed `flush` leaves Postgres' transaction ABORTED. Returning None
        # kept that promise to the caller's eye and broke it in fact: the next
        # statement on the session - the caller's own commit, the thing being
        # recorded - died with `PendingRollbackError`, and the real cause was
        # twenty lines back in a log nobody was reading.
        #
        # It stayed invisible because the trail is written one claim per HTTP
        # request, and a poisoned session is thrown away at the end of a
        # request. Offering 32 held documents in ONE session is what showed
        # it: the first document NH263 accepted took the whole run down with
        # it, and the 31 behind it were never sent.
        #
        # So the session is put back into a state the caller can use - but
        # ONLY where the failure actually broke it.
        #
        # `is_active` is false exactly when a flush has left the transaction
        # needing a rollback, which is the Postgres case above. A failure that
        # did not abort anything - something raised before any SQL went out -
        # leaves it true, and rolling back there would throw away the caller's
        # pending work to fix a problem it does not have. That would be this
        # module breaking a dispensing to tidy up after itself, which is the
        # thing it is not allowed to do.
        try:
            if not db.is_active:
                db.rollback()
        except Exception:                                      # noqa: BLE001
            log.exception("Claim trail could not release the session it "
                          "failed inside")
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
             # An amendment is somebody going back to a claim a funder has
             # already answered, so it weighs as late as the query that
             # usually prompts it rather than as the first submission.
             "amended": 4,
             "queried": 4, "rejected": 5, "short_paid": 5, "paid": 5,
             "reversed": 6, "sale_withdrawn": 6, "reconciled": 7,
             # Both belong to the hour after submission, before anybody has
             # assessed anything.
             "documents_sent": 2, "documents_late": 2,
             # Later than both: it is somebody going back to a claim that had
             # already been given up on.
             "documents_late_ok": 3}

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
