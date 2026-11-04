"""Who is standing at the keyboard, as opposed to who signed in.

A pharmacy till is signed in when the shop opens and used by whoever is free.
That is not a policy failure, it is how a counter works: at a busy shop staff
cover for each other constantly, and software that insists on one identity per
machine gets answered by sharing a password, which destroys the record it was
protecting.

The incumbent these pharmacies are moving off has no login at all. The branch
licence is activated once, the machine is then open, and a short personal code
is asked for at each act that matters. Nobody knows anybody else's code, so
that code is how "who did what" is tracked. It is built around speed, and it
works.

So this splits a claim that was being made by one credential into two:

    the password    this SESSION belongs to this pharmacy, this branch, this
                    machine. Typed once, in the morning.

    the code        this PERSON is standing here NOW. Tapped and typed in two
                    seconds, as often as the keyboard changes hands.

Four decisions shape what follows, and each of them is load-bearing:

**Confirm, don't identify.** The person taps their own name from the roster
first and then enters four digits. A code therefore never has to identify
anybody on its own, so it only has to be unguessable for one person rather
than unique across a branch - and `pins.check` verifies against one named
user, which is why the existing five-failure lockout is exactly the right
control and already applies.

**Reads need nobody.** Looking up a price for the customer in front of you
asks for nothing. Anything that writes asks. `lockGate` on the front end has
always worked this way.

**Until idle, then nothing.** One confirmation serves a queue. Walking away
leaves nobody named, which is the honest resting state for a shared machine.

**Authority comes from the named person, not the session.** A cashier's code
at a pharmacist's terminal gets a cashier's rights. The session says the
machine belongs to the shop and nothing else.

**And a code is worth nothing off the shop floor.** Four digits are only safe
because they cannot be used anywhere but the counter they belong to, and
nothing in a request says where the counter is - so the shop says it, once,
per machine. `services/terminals` holds that claim; this module refuses a code
without it, and a browser, a laptop and a phone therefore ask for a password
exactly as they did before. The rule arms itself when a pharmacy enrols its
first machine, because a release that made it absolute would take the till
lock away from every existing shop on upgrade. See `terminals.required`.

WHY A SIGNED TOKEN AND NOT A NEW BEARER
---------------------------------------
Re-minting the session on a hand-over would mean re-issuing branch scope and a
twelve-hour credential for four digits, and it would touch the one piece of
state the 401 path, the download helpers and `storage.ts` all read. It also
cannot express "nobody is named any more" without minting something else. A
PIN is deliberately not a session - `services/pins` says so in its first
paragraph - and `/api/auth/unlock` already promises the opposite.

WHY NOT A ROW SAYING WHO IS PRESENT
-----------------------------------
A write on every confirmation and a read on the hot write path, against a
database on another continent from the pharmacy. Worse, the idle drop becomes
a server clock problem that only the client can answer, which is a heartbeat;
this repository has reasoned itself out of heartbeat-as-presence twice already
(see `shifts_router` on open shifts, and `scanner_link` on pairing). Two tabs
on one machine would be a race on one row.

So the actor travels as `portal_tokens`: HMAC-signed over its own contents,
self-contained, with the `kind` *inside* the signature so an actor token
cannot be replayed as a patient link and a patient link cannot be presented as
an actor. No new primitive, no new table.

WHAT THIS IS NOT
----------------
It is deterrence and a record, not a signature. Staff sharing codes defeats it
entirely, and the audit trail's job is to make that visible rather than
impossible - which is the whole reason the trail records *how* it knows
(`actor_basis`) and not only *who*.

`portal_tokens` has no revocation, so a confirmation cannot be withdrawn
inside its own lifetime. That is why the lifetime is twenty minutes rather
than a shift, and why `read_actor` re-reads the user row every time and
refuses an account that has been deactivated since - the same guarantee
`auth.get_current_user` gives a bearer.
"""
from sqlalchemy.orm import Session

from .. import branch_scope, tenancy
from ..models import Terminal, User
from . import pins, portal_tokens, terminals

#: The signed kind. Separate from "patient" and "doctor" and inside the
#: signature, so the three cannot be swapped for one another.
KIND = "actor"

#: How long a confirmation can possibly last, as a BACKSTOP and not as the
#: idle rule.
#:
#: The drop that matters is the front end's: `TillLock` watches for activity
#: and `lockGate.lock()` clears the actor, because the browser is the only
#: clock that can see whether anybody is still there. This is deliberately
#: LONGER than that idle gap, so that a long dispensing capture - which is
#: every GET until one final POST, and so looks idle to a server - cannot lose
#: its actor halfway through a basket.
#:
#: It is short all the same, because it is the only thing standing in for the
#: revocation a signed token cannot have.
BACKSTOP_SECONDS = 20 * 60


class NotConfirmed(Exception):
    """The code was refused, with a sentence for the person at the counter."""


def confirm(db: Session, *, who: User, pin: str,
            terminal: Terminal | None = None) -> str:
    """Check a named person's code and return a token naming them.

    The caller has already resolved `who` from a tapped name, which is what
    makes a four-digit code sufficient here: there is one account to check
    against, so `pins.check`'s five-failure lockout counts failures against
    the person being tried rather than against the whole staff grid.

    `terminal` is the machine this was typed on, where the shop has vouched
    for it. Two controls hang off it, and they catch different things:

    * **Where codes are honoured at all.** Refused outright on a machine the
      shop has not vouched for, once the shop has vouched for any. This is the
      whole reason four digits are defensible - they are worth nothing away
      from the counter they belong to.
    * **Guessing across names.** `pins.check` locks one ACCOUNT out after five
      failures, which does not see four tries on Jane, four on Mary and four
      on Tendai. The machine counts too, and pauses itself rather than blaming
      whoever happens to be standing there.
    """
    if terminal is None:
        if terminals.required(db):
            raise NotConfirmed(terminals.NOT_ENROLLED)
    else:
        held = terminals.paused(terminal)
        if held:
            raise NotConfirmed(held)
    try:
        pins.check(db, who, pin)
    except pins.PinError as exc:
        if terminal is not None:
            terminals.code_refused(db, terminal)
        raise NotConfirmed(str(exc)) from exc
    if terminal is not None:
        terminals.code_accepted(db, terminal)
    return _mint(who)


def vouched_already(who: User) -> str:
    """A token naming somebody whose own code has JUST been checked elsewhere.

    One caller: the step-up prompt. On a till where nobody has named
    themselves, a protected act used to cost two codes for one person - the
    till's own grid asked who is there, and then the step-up asked the same
    person to prove it again, thirty seconds apart, for a single act. Two
    prompts is how people come to share a code: the second one reads as the
    software not having listened.

    So where a code has been checked at the step-up prompt and nobody was
    named, that check also answers "who is standing here". It is the same
    question with the same evidence.

    It does NOT check anything, which is the whole reason it is named like
    this and lives beside `confirm` rather than inside it. Calling it without
    having just verified that person's own code would hand out an attribution
    nobody proved. `confirm` is the function that asks; this one only writes
    down an answer already given, and `pins.check`'s lockout has already
    counted the failures.

    Not used for an act that forbids self-approval. There the second person
    IS the control, and a prompt that let one person be both would be the
    control removing itself. See `request_step_up`.
    """
    return _mint(who)


def _mint(who: User) -> str:
    """The one place a confirmation token is made.

    Three callers used to each build their own, which is three chances to
    leave the stand-down counter off - and a token issued without it would
    read back as nought and so outlive every stand-down that person had ever
    made. One function instead.
    """
    return portal_tokens.issue(
        kind=KIND, subject_id=who.id, ttl=BACKSTOP_SECONDS,
        extra={"n": int(getattr(who, "actor_epoch", 0) or 0)})


def stand_down(db: Session, who: User) -> int:
    """This person is no longer at any till. Returns the new counter.

    WHAT IT IS FOR

    Signing out is a choice - somebody going home may simply close the lid,
    and a till is meant to keep working for the next person either way. But
    whichever they do, the system has to stop believing they are standing
    there, and it has to stop believing it everywhere rather than only in the
    browser that was told.

    Clearing a header does the browser. This does the fact: every
    confirmation naming this person, on this machine and on every other one,
    stops verifying on its next use. It is the only revocation a signed token
    can have.

    WHAT IT DELIBERATELY DOES NOT TOUCH

    Their password and their code both still work. This says "not standing
    there now", not "no longer works here" - the second is
    `active`, and confusing the two would mean going home disabled an
    account.
    """
    with tenancy.unscoped():
        row = db.get(User, who.id)
        if row is None:
            return 0
        row.actor_epoch = int(getattr(row, "actor_epoch", 0) or 0) + 1
        db.commit()
        return int(row.actor_epoch)


def slide(token: str) -> str:
    """A fresh backstop for a confirmation that is still in use.

    No database write and no credential: the signature is already proof that
    this deployment issued it, and the subject does not change. It exists so
    that somebody serving a queue for half an hour is not asked again mid-sale
    by a clock rather than by having walked away.
    """
    # The counter is carried through rather than re-read. Sliding is not a
    # fresh confirmation: if this person has stood down since, the token being
    # slid is already dead and `read_actor` is what says so. Re-reading the
    # row here would quietly resurrect it.
    body = portal_tokens.read_body(token, expect=KIND)
    return portal_tokens.issue(kind=KIND, subject_id=int(body["s"]),
                               ttl=BACKSTOP_SECONDS,
                               extra={"n": int(body.get("n", 0) or 0)})


def read_actor(db: Session, token: str, session_user: User) -> User:
    """Resolve a token to the person it names, or refuse and say why.

    Three things are checked beyond the signature, and each one closes a hole
    the signature cannot:

    * **The account is still live.** A signed token outlives a resignation,
      so the row is read every time. This is why there is no cache here.
    * **The same pharmacy.** Tenancy is the boundary between two customers and
      is never crossed by a header somebody can set.
    * **A shop in common.** A code is a claim about standing somewhere. Where
      the session can see exactly one branch and the named person cannot work
      there, the claim is false whoever typed it.
    """
    try:
        body = portal_tokens.read_body(token, expect=KIND)
    except portal_tokens.TokenError:
        # Deliberately not the token module's wording: that sentence is about
        # a link a patient was sent, and this is a till.
        raise NotConfirmed(
            "Whoever was named at this till is no longer confirmed. "
            "Enter a code again.")
    actor_id = int(body["s"])
    stood_down_at = int(body.get("n", 0) or 0)

    def _still_standing(who: User) -> User:
        """Refuse a token this person has since stood down from.

        A signature cannot be withdrawn, so this is the whole of the early
        revocation: the counter was signed in when the code was entered, and
        if the row has moved on since, the person has said they are no longer
        here. Every token naming them dies together, which is what makes
        signing out on one machine mean anything on another.

        A missing counter reads as nought, which is what every token already
        in circulation when this shipped carries. So the upgrade invalidates
        nobody mid-shift.
        """
        if stood_down_at < int(getattr(who, "actor_epoch", 0) or 0):
            raise NotConfirmed(
                f"{who.full_name or who.username} has signed out since that "
                f"code was entered, so nothing more can be recorded against "
                f"them here. Enter a code again.")
        return who

    if actor_id == session_user.id:
        return _still_standing(session_user)

    # Unscoped for the same reason `get_current_user` is: the row is what says
    # which pharmacy it belongs to, so it cannot be found by filtering on one.
    with tenancy.unscoped():
        actor = db.get(User, actor_id)

    if actor is None or not actor.active:
        raise NotConfirmed(
            "That person's account is no longer active, so nothing can be "
            "recorded against them. Sign in with a username and password.")

    if actor.pharmacy_id != session_user.pharmacy_id:
        # Not explained any further. A cross-tenant actor is either a bug or
        # somebody trying one, and neither deserves the detail.
        raise NotConfirmed(
            "Whoever was named at this till is no longer confirmed. "
            "Enter a code again.")

    # Where the session is standing in exactly one shop, the named person has
    # to be able to work there. Where it covers several there is no single
    # answer, so nothing is claimed - the narrower reading is the right way
    # for this to be uncertain, and it is the same judgement `auth.requires`
    # makes about branch-scoped grants.
    visible = branch_scope.visible_branch_ids()
    if visible is not None and len(visible) == 1:
        here = next(iter(visible))
        theirs = branch_scope.for_user(db, actor)
        if theirs is not None and here not in theirs:
            raise NotConfirmed(
                f"{actor.full_name or actor.username} does not work at this "
                f"branch, so nothing can be recorded against them here.")

    return _still_standing(actor)
