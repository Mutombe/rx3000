"""Vouching for a machine once, so four digits mean something on it.

`at_the_counter` splits one credential in two: a password says the session
belongs to this shop, and a four-digit code says who is standing at the
keyboard right now. That second half only holds up if the code is worth
nothing away from the counter, and nothing in the request says where the
counter is. This is what says it.

    an admin on This Till asks for a code  ->  six characters, rotating
    the machine being enrolled types it    ->  a token, written to a file
    every request afterwards carries it    ->  X-Terminal
    a code is offered                      ->  refused unless that is live

THE SHAPE OF THE CLAIM
----------------------
A terminal token grants nothing. It is not authority, it is a location: "this
machine is one of ours". The person's own code and their own role still decide
everything that follows, which is why the token can sit in a plain text file
next to the executable. Whoever can read that file is already standing in the
pharmacy, and on its own it opens nothing.

That is also why there is no machine fingerprint here. `services/station`
derives its station id rather than storing one, deliberately, so that a
restored backup cannot inherit another machine's identity; a token issued once
and held in a file keeps that property, because a copied database carries no
machines with it.

WHY THIS MIRRORS `scanner_link` AND WHERE IT DOES NOT
-----------------------------------------------------
Nearly every mechanism here is the phone-pairing one: an unambiguous alphabet,
a short-lived code, a rotation with a grace window, the same three expiries,
single use, and `portal_tokens` with the kind inside the signature. Copying a
mechanism that has already been argued out and corrected in production is
better than inventing a second one that has not.

Two deliberate divergences:

**It does not expire on idle.** A borrowed phone should unpair itself; a
shop's own till should not die overnight and greet the morning shift with an
enrolment screen. Revocation is explicit - `close()`, plus the status check on
every request - and `last_seen_at` is for a human reading a list of machines
rather than for the server deciding anything.

**It counts wrong codes.** `pins.check` locks one account out after five
failures, which is the right control for somebody guessing at one person and
is already in force. It cannot see the other shape: four tries on Jane, four
on Mary, four on Tendai is twelve guesses with nobody locked out. So the
machine counts across every name it was tried on, at a wider threshold, and
pauses itself rather than blaming whoever is standing there.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from ..models import Terminal, User
from . import portal_tokens

#: How long an unclaimed code is worth offering. It is read off one screen and
#: typed into another in the same room, so minutes.
ENROL_SECONDS = 300

#: How often the code on an open panel is replaced, and how long the one it
#: replaced goes on working. Both are `scanner_link`'s numbers, for the reason
#: written there: a rotation has to be invisible to the person reading it.
ROLL_SECONDS = 30
GRACE_SECONDS = 60

#: How long a claimed terminal's token lasts.
#:
#: A year, which is not an idle window - see the module note. It exists only
#: because `portal_tokens` has no revocation and so cannot mint something
#: endless without giving up the ability to ever stop honouring it. A terminal
#: is withdrawn by `close()`, which this file checks on every request; the
#: expiry is the backstop for a machine that was scrapped without anybody
#: saying so.
TOKEN_SECONDS = 365 * 24 * 60 * 60

#: The signed kind, inside the signature, so a terminal token cannot be
#: presented as an actor, a scanner or a patient link, or the other way round.
TOKEN_KIND = "terminal"

#: Unambiguous to read off a screen and to hear read aloud. No O/0, no I/1.
#: The same alphabet as the pairing code, because the same person reads both.
ALPHABET = "ACDEFGHJKLMNPQRTUVWXY2345679"

#: Wrong codes on one machine, across every name, before it pauses.
#:
#: Wider than the five `pins.check` allows one account, because this counts
#: a whole counter's worth of honest mistakes too: a dispenser who mistypes,
#: then a colleague who does, then somebody whose code was changed this
#: morning. Ten is past where any of that stacks up and well short of a
#: meaningful fraction of ten thousand.
MACHINE_FAILURES = 10

#: How long a machine stays paused. Longer than one person's lockout, because
#: it is the slower control of the two, and short enough that a shop is not
#: unable to trade over it.
MACHINE_PAUSE = timedelta(minutes=20)


class NotEnrolled(Exception):
    """This machine is not one codes work on, with a sentence to show."""


#: What a person at a machine with no enrolment is told.
#:
#: It says what to do in both directions, because the person reading it is
#: either at a fresh install that nobody has set up or at a browser, where
#: there is nothing to set up and a password is the answer.
NOT_ENROLLED = ("This machine has not been set up for codes. Sign in with "
                "your username and password, or ask an administrator to "
                "enrol it on the This Till screen.")


def _claimable(code: str, now: datetime):
    """Where `code` is accepted: as a terminal's code, or its last one.

    One expression, shared by the lookup in `claim` and the clash check in
    `_fresh_code`, because those two have to agree - a new code colliding
    with a grace-window code that is still good would hand two machines the
    same credential.
    """
    return or_(Terminal.code == code,
               and_(Terminal.prior_code == code,
                    Terminal.prior_until > now))


def _fresh_code(db: Session) -> str:
    now = datetime.utcnow()
    for _ in range(24):
        code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        clash = (db.query(Terminal)
                 .filter(_claimable(code, now),
                         Terminal.status != "closed").first())
        if clash is None:
            return code
    raise HTTPException(503, "Could not allocate an enrolment code. Try again.")


def offer(db: Session, *, user: User, name: str, branch_id: int,
          till_no: str = "") -> Terminal:
    """A code for one machine to be enrolled with. Nothing is live yet.

    Handed back rather than remade while it is still pending, so an
    administrator who presses the button twice sees one code instead of
    collecting abandoned rows - the same judgement `scanner_link.offer` makes,
    and the reason `roll` exists to keep what is on the screen fresh.
    """
    now = datetime.utcnow()
    existing = (db.query(Terminal)
                .filter(Terminal.enrolled_by_id == user.id,
                        Terminal.name == name[:60],
                        Terminal.branch_id == branch_id,
                        Terminal.status == "pending",
                        Terminal.expires_at > now)
                .order_by(Terminal.id.desc()).first())
    if existing is not None:
        existing.till_no = (till_no or "")[:20]
        db.flush()
        return existing

    row = Terminal(
        name=(name or "")[:60],
        code=_fresh_code(db),
        status="pending",
        branch_id=branch_id,
        till_no=(till_no or "")[:20],
        enrolled_by_id=user.id,
        created_at=now,
        expires_at=now + timedelta(seconds=ENROL_SECONDS),
    )
    db.add(row)
    db.flush()
    return row


def roll(db: Session, row: Terminal) -> Terminal:
    """A new code on the SAME row, and a fresh window to use it.

    The row is reused rather than replaced for `scanner_link.roll`'s reason:
    the screen showing the code is holding this id, and a panel that swapped
    rows underneath itself would be watching one and showing another. What
    rotation buys is that a code photographed off a counter screen is worth
    nothing by the time anybody has walked out of the dispensary.
    """
    if row.status != "pending":
        raise HTTPException(
            409, "That machine is already enrolled, so its code cannot change.")
    now = datetime.utcnow()
    row.prior_code = row.code
    row.prior_until = now + timedelta(seconds=GRACE_SECONDS)
    row.code = _fresh_code(db)
    row.expires_at = now + timedelta(seconds=ENROL_SECONDS)
    db.flush()
    return row


def claim(db: Session, *, code: str, machine: str = "") -> tuple[Terminal, str]:
    """A machine takes the enrolment. Returns the row and its own token.

    Called with no account at all, exactly as `scanner_link.claim` is and for
    the same stated reason: a fresh install has to be enrolled BEFORE anybody
    can sign in on it, or the only machine that can vouch for a new till is
    one that was already vouched for. The code is the credential - single use,
    five minutes, 28 to the sixth - and what it buys is a token that says
    nothing except which shop this machine is in.

    Unscoped by the caller, because there is no tenant in force on this side.
    """
    wanted = (code or "").strip().upper()
    if not wanted:
        raise HTTPException(400, "Enter the code shown on the other screen.")
    row = (db.query(Terminal)
           .filter(_claimable(wanted, datetime.utcnow())).first())
    if row is None:
        raise HTTPException(
            404, "That code is not one this pharmacy is showing. Check the "
                 "screen and try again.")
    if row.status == "closed":
        raise HTTPException(400, "That enrolment has been withdrawn.")
    if row.status == "live":
        raise HTTPException(
            409, "That code has already been used by another machine. Ask for "
                 "a new one.")
    if row.expires_at and row.expires_at < datetime.utcnow():
        raise HTTPException(
            410, "That code has expired. Ask for a new one.")

    now = datetime.utcnow()
    row.status = "live"
    row.claimed_at = now
    row.last_seen_at = now
    row.machine = (machine or "")[:120]
    db.commit()
    token = portal_tokens.issue(kind=TOKEN_KIND, subject_id=row.id,
                                ttl=TOKEN_SECONDS)
    return row, token


def required(db: Session) -> bool:
    """Whether a code has to be entered on an enrolled machine here.

    True once this pharmacy has vouched for at least one machine, and false
    before that. There is no setting, and that is the point.

    WHY NOT SIMPLY ALWAYS TRUE
    --------------------------
    Because every pharmacy already running this product has no terminals, and
    a release that made the rule absolute would take the till lock away from
    all of them on upgrade: a code entered at a counter that worked yesterday
    would be refused this morning, with nothing on the screen but an
    instruction to go and enrol something. A security control delivered that
    way is one an estate turns off.

    WHY NOT A SETTING EITHER
    ------------------------
    A setting is a question the software can already answer. A pharmacy that
    has enrolled a machine has said, by doing it, that this is how its
    counters work; one that has enrolled nothing has said nothing, and the
    behaviour it has is the behaviour it had. The rule therefore becomes true
    at the moment the shop makes it true, and nobody has to find a checkbox.

    WHAT THAT COSTS, SAID PLAINLY
    -----------------------------
    The first enrolment changes how every OTHER machine in that pharmacy
    behaves: codes stop working on them until they are enrolled too. That is
    the intended meaning - a shop that has started vouching for machines has
    not vouched for those - but it is a jump, so the sentence those machines
    show says exactly what happened and what to do about it, and the
    enrolment list on This Till leads with how many machines are live.

    Scoped, so one pharmacy's enrolments never decide anything about another's.
    """
    return db.query(Terminal.id).filter(Terminal.status == "live").first() is not None


def holder(db: Session, token: str) -> Terminal:
    """The terminal a token names, or `NotEnrolled` with a sentence.

    `NotEnrolled` rather than an HTTP error because every caller wants to say
    something different about it: a code being offered refuses outright, while
    a request that merely carries a stale terminal carries on as a browser
    would. The id is inside the token's own signature, so this cannot be
    pointed at another machine by editing a header.

    Looked up unscoped for `scanner_link.holder`'s reason, written out there:
    the row is what says which pharmacy it belongs to, so it cannot be found
    by filtering on one - and on the enrolment path the pharmacy has not been
    set yet, because nobody has signed in.

    WHICH IS WHY THE TENANCY CHECK IS DONE BY HAND HERE.

    Unscoped means the automatic filter is off, so without this a terminal
    token from one pharmacy would be honoured against another pharmacy's
    session: a header somebody can set, naming a machine on somebody else's
    shop floor, and codes would start working on it. A guard caught exactly
    that on its first run.

    Checked only where a pharmacy IS in force, so the two callers that run
    before anybody has signed in - claiming an enrolment, and a machine asking
    what it is - still work. That is safe because neither of them is deciding
    anything about a session: the claim is proved by the code, and `/me`
    answers about the caller's own token and nothing else.
    """
    from ..tenancy import current_pharmacy_id, unscoped

    try:
        row_id = portal_tokens.read(token, expect=TOKEN_KIND)
    except Exception:
        raise NotEnrolled(NOT_ENROLLED)
    with unscoped():
        row = db.get(Terminal, row_id)
    if row is None or row.status != "live":
        raise NotEnrolled(
            "This machine's enrolment has been withdrawn. Sign in with your "
            "username and password, or ask an administrator to enrol it again.")
    here = current_pharmacy_id()
    if here is not None and row.pharmacy_id != here:
        # Not explained any further. A cross-tenant terminal is either a bug
        # or somebody trying one, and neither deserves the detail - the same
        # judgement `at_the_counter.read_actor` makes about a cross-tenant
        # actor.
        raise NotEnrolled(NOT_ENROLLED)
    return row


def seen(db: Session, row: Terminal) -> None:
    """Note that this machine is still in use, cheaply.

    Written at most once an hour. A column updated on every request would be a
    write on the hot read path for a fact nothing decides anything on - it is
    there so somebody reading a list of machines can tell a till that is in
    use from one that was scrapped in March.
    """
    now = datetime.utcnow()
    if row.last_seen_at is None or (now - row.last_seen_at) > timedelta(hours=1):
        row.last_seen_at = now
        db.commit()


def paused(row: Terminal) -> str:
    """Why this machine is not accepting codes right now, or "".

    Phrased about the machine and never about the person standing at it. They
    are usually not whoever caused this, and "you have been locked out" said
    to the wrong person is how a control gets switched off.
    """
    if row.code_locked_until and row.code_locked_until > datetime.utcnow():
        mins = max(1, int((row.code_locked_until - datetime.utcnow())
                          .total_seconds() // 60) + 1)
        return (f"Too many codes have been refused at this machine, so it has "
                f"stopped accepting them for {mins} more minute"
                f"{'s' if mins != 1 else ''}. Sign in with a username and "
                f"password in the meantime.")
    return ""


def code_refused(db: Session, row: Terminal) -> None:
    """Count a wrong code against the machine, and pause it past the threshold."""
    row.code_failures = int(row.code_failures or 0) + 1
    if row.code_failures >= MACHINE_FAILURES:
        row.code_locked_until = datetime.utcnow() + MACHINE_PAUSE
        row.code_failures = 0
    db.commit()


def code_accepted(db: Session, row: Terminal) -> None:
    """A right code clears the count.

    Because the count is there to catch a search through the staff list, and a
    correct code says this is somebody who knows one. It is not a running
    tally of how clumsy a counter is.
    """
    if row.code_failures or row.code_locked_until:
        row.code_failures = 0
        row.code_locked_until = None
        db.commit()


def close(db: Session, row: Terminal) -> Terminal:
    """Withdraw the enrolment. Codes stop working on that machine at once."""
    row.status = "closed"
    row.closed_at = datetime.utcnow()
    db.commit()
    return row


def shape(row: Terminal, *, with_code: bool = False) -> dict:
    """One terminal, as a screen needs to see it.

    The code is omitted unless asked for and is blank once claimed: a dead
    enrolment code left on a screen is a worse thing than none, because
    somebody will type it.
    """
    out = {
        "id": row.id,
        "name": row.name or "",
        "machine": row.machine or "",
        "status": row.status,
        "branch_id": row.branch_id,
        "till_no": row.till_no or "",
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "claimed_at": row.claimed_at.isoformat() if row.claimed_at else "",
        "last_seen_at": (row.last_seen_at.isoformat()
                         if row.last_seen_at else ""),
        "expires_at": row.expires_at.isoformat() if row.expires_at else "",
        "paused": paused(row),
    }
    if with_code:
        out["code"] = row.code if row.status == "pending" else ""
    return out
