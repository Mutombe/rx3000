"""Short codes for a shared till.

A PIN is not a smaller password. It answers a different question: the password
says *this session belongs to a person*, the PIN says *this person is standing
here now*. On a till that stays signed in all day those are not the same claim,
and the second one is the one an audit trail needs.

The rules exist because four digits is ten thousand combinations:

  - **Never a session.** A PIN unlocks a screen and signs one action. It does not
    log anybody in, so a stolen PIN cannot open a session anywhere.
  - **Rate limited, and locked after a handful of failures.** Without that, ten
    thousand combinations is an afternoon.
  - **Hashed like any other secret**, so a database dump does not hand over the
    codes for every till in the pharmacy.
  - **Refused if it is guessable.** 1234 and 0000 are the first two anybody tries,
    and a repeated digit is the third.

What it is not: a signature. It is deterrence and a record, enough to answer
"who dispensed this" and not enough for a court. Staff sharing PINs defeats it
entirely; the audit trail's job is to make that visible, not impossible.
"""
import hashlib
import hmac
import os
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..auth import verify_password
from ..config import settings
from ..models import User

PIN_LENGTH = 4
MAX_FAILURES = 5
#: How many colleagues a code with no name may be tried against before the
#: screen is asked for a name instead. A comparison is deliberately expensive
#: - about 35 ms - so this is a time budget, not a policy: 60 is a little
#: under two seconds, and past that a till is waiting long enough that tapping
#: a name is quicker than being identified.
MAX_IDENTIFY = 60
LOCKOUT = timedelta(minutes=10)

# ---------------------------------------------------------------- how it is kept
#
# WHY A PIN IS NOT HASHED LIKE A PASSWORD, AND WHY THAT IS NOT A WEAKENING.
#
# A password is hashed slowly because it has entropy worth defending: 200,000
# PBKDF2 rounds multiply an attacker's cost across a search space too large to
# enumerate. That reasoning does not carry to four digits. Ten thousand
# combinations at 200,000 rounds is about twenty minutes of one CPU core per
# user, and PBKDF2-SHA256 is exactly the shape a GPU eats, so it is seconds on
# real hardware. The work factor was buying nothing here. It was being paid in
# full by every dispenser unlocking a till, 150ms at a time, several times a
# day.
#
# What actually defends a four digit code is that it cannot be attacked at all
# without the server's own key. So the code is mixed with the application
# secret before it is stretched: a stolen database is not enough, the attacker
# needs the deployment's secret too, and with it they would already be forging
# sessions. The rounds that remain are there for the case where that secret is
# weak, not as the primary defence.
#
# Online guessing is answered where it always was, by MAX_FAILURES and the
# lockout below, which is the control that was doing the real work all along.
#
# Passwords are untouched and still take the full 200,000. See app/auth.py.
PIN_ROUNDS = 15_000
_PIN_V2 = "pin2"
#: Domain separation, so this use of the application secret cannot interact
#: with the others (session tokens, portal links) that share it.
_PEPPER_LABEL = b"rx5000.pin.v2:"


def _digest(pin: str, salt: bytes) -> bytes:
    keyed = hmac.new(settings.SECRET_KEY.encode(),
                     _PEPPER_LABEL + salt + pin.encode(), hashlib.sha256).digest()
    return hashlib.pbkdf2_hmac("sha256", keyed, salt, PIN_ROUNDS)


def hash_pin(pin: str) -> str:
    salt = os.urandom(16)
    return f"{_PIN_V2}${salt.hex()}${_digest(pin, salt).hex()}"


def verify_pin(pin: str, stored: str) -> tuple[bool, bool]:
    """Check a PIN. Returns (whether it matched, whether it should be rewritten).

    Codes set before this existed are PBKDF2 over the raw digits, in the same
    format a password uses. They still verify, at the old cost, and the second
    flag asks the caller to write the code back in the new form now that it has
    the only thing that cannot be recovered from the database: the PIN itself.
    """
    pin = (pin or "").strip()
    if not stored:
        return False, False
    if stored.startswith(_PIN_V2 + "$"):
        try:
            _, salt_hex, want = stored.split("$")
            # Constant time: a comparison that returns early on the first wrong
            # byte tells an attacker how much of a guess was right.
            return hmac.compare_digest(
                _digest(pin, bytes.fromhex(salt_hex)).hex(), want), False
        except Exception:
            return False, False
    return verify_password(pin, stored), True

WEAK = {"0000", "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888",
        "9999", "1234", "4321", "0123", "3210", "1212", "2121"}


class TooManyToIdentify(Exception):
    """A code was not tried, because there were too many people to try it on.

    Deliberately NOT a `PinError`: nothing was refused and no attempt was
    spent. It says the question was not asked.
    """


class PinError(Exception):
    """Refused, with a sentence a person at a till can act on."""


def _sequential(pin: str) -> bool:
    digits = [int(c) for c in pin]
    steps = {b - a for a, b in zip(digits, digits[1:])}
    return steps in ({1}, {-1})


def validate(pin: str) -> str:
    pin = (pin or "").strip()
    if not pin.isdigit() or len(pin) != PIN_LENGTH:
        raise PinError(f"A PIN is {PIN_LENGTH} digits.")
    if pin in WEAK or _sequential(pin) or len(set(pin)) == 1:
        raise PinError(
            "Too easy to guess. Choose digits with no pattern.")
    return pin


def set_pin(db: Session, user: User, pin: str) -> None:
    """Set or replace somebody's PIN. The caller proves who they are first.

    NO TWO PEOPLE SHARE A CODE.

    Nothing enforced this, and two staff on the same four digits breaks the
    one thing the code is for: a record that says who did it. Both would pass
    the same prompt, the grant would name whichever account the screen
    happened to be asking about, and the trail would be confidently wrong -
    which is worse than no trail, because nobody doubts it.

    It also makes the code usable as an IDENTIFIER rather than only a proof,
    which is what a till needs when there is no roster to tap: four digits
    that belong to exactly one person can answer "who is this" as well as
    "is this them".

    Checked by trying the candidate against every active colleague's stored
    hash, because a hash is salted per person - there is no column to put a
    unique index on. It is a few dozen cheap comparisons, once, when a code is
    set.
    """
    pin = validate(pin)
    # THE SAME POPULATION `whose` SEARCHES, AND NOT A WIDER ONE.
    #
    # `is_demo` was missing here and present there, so the two halves of one
    # rule disagreed about who counts. In the demonstration tenant every
    # visitor is issued the same four digits on purpose, which meant a real
    # person setting a code there could be refused on account of a visitor the
    # till would never try the code against. Uniqueness is for identifying
    # staff; a population that cannot be identified cannot make a code
    # ambiguous.
    taken = (db.query(User)
             .filter(User.id != user.id, User.active,
                     User.is_demo.is_(False),
                     User.pin_hash.isnot(None)).all())
    for other in taken:
        ok, _ = verify_pin(pin, other.pin_hash or "")
        if ok:
            # IT DOES NOT SAY THAT SOMEBODY HAS IT.
            #
            # Asked for from the counter: "when people set pins, just tell
            # them 'You cant have this one', if they set one that is already
            # owned by someone in their branch, dont tell them 'someone has
            # this'." Right, and for a reason worth writing down: the old
            # sentence turned the prompt into an oracle. Four digits at a time,
            # anybody could learn which codes are in use among the handful of
            # people they work with - and a code that is in use belongs to
            # somebody whose name is on the roster beside them.
            raise PinError("You can't have this one. Choose another.")
    user.pin_hash = hash_pin(pin)
    user.pin_set_at = datetime.utcnow()
    user.pin_failures = 0
    user.pin_locked_until = None
    db.commit()


def the_one_who_had_it_first(found: list[User]) -> tuple[User, list[User]]:
    """Whose four digits these are, when more than one account answers to them.

    WHY THIS EXISTS AT ALL. `set_pin` refuses digits a colleague already
    holds, and did not always: every code set before that rule arrived was set
    without it. So a live pharmacy can hold a pair that the rule would now
    forbid, and the till met that pair with a refusal - "those four digits
    belong to more than one person here, tap the name instead" - which is the
    one thing a code is for, failing.

    Asked for from the counter: "everyone should have a unique code ... i dont
    ever want to see this error ... if i use vanessa's code while logged in as
    another person, it should work, period."

    THE CODE BELONGS TO WHOEVER HAD IT FIRST. That is not a tie-break pulled
    out of the air, it is the rule `set_pin` would have applied: the first
    person to set those digits was entitled to them, and the second would be
    refused today. So the first keeps it and the duplicate is CLEARED - not
    reassigned, not left to collide again - and that person chooses another
    at their next prompt, through the same `ChooseACode` offer somebody with
    no code has always been given. They can still sign in with a password in
    the meantime, so nobody is shut out of anything.

    It converges: the first time a shared code is typed, the sharing ends.

    NULL `pin_set_at` SORTS LAST rather than first. A row with no timestamp is
    one nothing in this system wrote - seed data, an import, a hand-edited
    row - and "I cannot say when this was set" is not a claim to have been
    first. See `never-a-dash-for-missing-data`: the absence is read as an
    absence rather than silently given a value.

    Returns (the holder, everybody whose code was just cleared). It does NOT
    commit: the caller is in the middle of granting something and one
    transaction should carry both facts or neither.
    """
    ordered = sorted(found, key=lambda u: (u.pin_set_at is None,
                                           u.pin_set_at or datetime.utcnow(),
                                           u.id))
    keeps, loses = ordered[0], ordered[1:]
    for other in loses:
        other.pin_hash = None
        other.pin_set_at = None
        other.pin_failures = 0
        other.pin_locked_until = None
    return keeps, loses


def identify(db: Session, pin: str, *, actor: User | None = None
             ) -> tuple[User | None, list[User]]:
    """Who is standing here, from four digits and nothing else.

    ONE DOOR, BECAUSE THERE ARE THREE PROMPTS. The till lock, the
    authorisation prompt and the period prompt each identify by code, and each
    had grown its own answer to "what if two people hold these digits" - a
    409, a refusal sentence, and silently giving up. So the rule was changed
    in one of them and the counter met the old behaviour in the other two.
    Whatever this returns is what all three do.

    Returns (whoever holds the code or None, anybody whose duplicate was just
    cleared). `None` means nobody here holds these digits, or that there are
    too many people to try it against - what to SAY about that differs by
    prompt and is deliberately not decided here.

    It does NOT commit. The caller is in the middle of granting something, and
    one transaction should carry both facts or neither.
    """
    try:
        found = whose(db, pin)
    except TooManyToIdentify:
        # Nothing was tried and no attempt was spent. See `whose`: past the
        # ceiling the code is not tried against anybody at all.
        return None, []
    if not found:
        return None, []
    if len(found) == 1:
        return found[0], []
    keeps, cleared = the_one_who_had_it_first(found)
    if actor is not None:
        # RECORDED, NOT ANNOUNCED. Clearing somebody's code with no record
        # makes their next prompt an unexplained surprise; a line in the
        # activity log is what makes it answerable afterwards. The screen says
        # nothing, which is what was asked for.
        from .. import audit
        for lost in cleared:
            audit.note(db, actor,
                       f"{lost.full_name or lost.username} had the same till "
                       f"code as {keeps.full_name or keeps.username}, who set "
                       f"it first. The duplicate was cleared and they will be "
                       f"asked to choose another.")
    return keeps, cleared


def locked_for(user: User) -> int:
    """Seconds remaining on a lockout, or 0."""
    if not user.pin_locked_until:
        return 0
    remaining = (user.pin_locked_until - datetime.utcnow()).total_seconds()
    return max(0, int(remaining))


def check(db: Session, user: User, pin: str) -> User:
    """Verify a PIN, counting failures. Raises rather than returning False, so a
    caller cannot forget to look at the answer."""
    if not user or not user.pin_hash:
        raise PinError("No PIN is set for that person yet.")

    waiting = locked_for(user)
    if waiting:
        raise PinError(
            f"Too many wrong PINs. Try again in {max(1, waiting // 60)} minute(s), "
            f"or sign in with a password.")

    matched, stale = verify_pin(pin, user.pin_hash)
    if not matched:
        user.pin_failures = (user.pin_failures or 0) + 1
        if user.pin_failures >= MAX_FAILURES:
            user.pin_locked_until = datetime.utcnow() + LOCKOUT
            user.pin_failures = 0
            db.commit()
            raise PinError(
                "That PIN was wrong too many times, so it is locked for ten "
                "minutes. A password still works.")
        left = MAX_FAILURES - user.pin_failures
        db.commit()
        raise PinError(f"That PIN was not accepted. {left} attempt(s) left.")

    # Only write when there is something to write.
    #
    # This used to commit on every single unlock, resetting a failure count that
    # was already zero and clearing a lockout that was already clear. On SQLite
    # that is a few milliseconds nobody notices. Against the production database,
    # which is in another continent from the pharmacy, it is a network round trip
    # on the one path where somebody is standing at a till waiting for the screen
    # to come back.
    changed = False
    if user.pin_failures:
        user.pin_failures = 0
        changed = True
    if user.pin_locked_until is not None:
        user.pin_locked_until = None
        changed = True
    # A code from before the cheap scheme, rewritten now that the PIN itself is
    # in hand. It costs one write, once, and every unlock after it is fast.
    if stale:
        user.pin_hash = hash_pin(pin.strip())
        changed = True
    if changed:
        db.commit()
    return user


def whose(db: Session, pin: str) -> list[User]:
    """Every active colleague whose code is these four digits.

    THE OTHER HALF OF `set_pin`'S UNIQUENESS RULE.

    `set_pin` refuses digits an active colleague already uses, and says why:
    "it makes the code usable as an IDENTIFIER rather than only a proof, which
    is what a till needs when there is no roster to tap: four digits that
    belong to exactly one person can answer 'who is this' as well as 'is this
    them'." That was written and then never read by anything. This is the read.

    Scoped by the tenancy filter like every other query, so a code typed at
    one pharmacy's till is tried against that pharmacy's staff and nobody
    else's.

    IT COUNTS NO FAILURES AGAINST ANYBODY, and that is deliberate rather than
    an omission. `check` counts against one named account because the caller
    had already said who was being tried. Here nobody has been named, so a
    wrong four digits is not evidence against any particular person - and
    counting it against all of them would let one cashier's fat finger lock
    out the whole shop, five keystrokes at a time. The failure is counted
    against the MACHINE instead, by `terminals.code_refused`, which is what
    that counter was built for and what `at_the_counter.confirm` already
    documents as the control that catches "four tries on Jane, four on Mary
    and four on Tendai".

    Returns a list rather than one person because two people CAN hold the same
    digits in data that `set_pin` did not write - the demonstration tenant
    does, on purpose, for every visitor. The caller decides what to do about
    that; this function does not guess.
    """
    pin = (pin or "").strip()
    if not pin:
        return []
    # THE SAME PEOPLE THE ROSTER WOULD HAVE OFFERED, AND NO OTHERS.
    #
    # `/api/auth/roster` is what the screen shows when somebody taps a name,
    # and it excludes demo visitors because they are not staff. Identifying by
    # code has to match it exactly, or a code could name somebody the screen
    # would never have let you choose.
    #
    # It is also what makes this affordable. Measured on production, 18
    # November 2026: 152 accounts hold a code at one pharmacy and 72 at
    # another - and every single one of them is a demonstration visitor. Real
    # staff holding a code are 7, 1 and 1. A comparison costs about 35 ms by
    # design, so scanning the raw list would have been five seconds of CPU per
    # attempt with a patient at the counter, and a free way to burn the
    # server's CPU by typing wrong codes. Excluding visitors makes it a
    # quarter of a second.
    #
    # It removes the ambiguity too: the demonstration tenant issues every
    # visitor the SAME four digits on purpose, so they are the one population
    # where a code genuinely cannot name anybody.
    candidates = (db.query(User)
                  .filter(User.active, User.is_demo.is_(False),
                          User.pin_hash.isnot(None))
                  .order_by(User.id)
                  .limit(MAX_IDENTIFY + 1)
                  .all())
    # AND A CEILING, so this can never become slow again by somebody hiring.
    # Past it the code is not tried at all and the caller falls back to the
    # roster - a wait of seconds at a till is itself a reason people share
    # codes, which is the thing being protected here.
    if len(candidates) > MAX_IDENTIFY:
        raise TooManyToIdentify(
            f"There are more than {MAX_IDENTIFY} people here, so a code is "
            f"not tried against all of them. Tap the name instead.")
    found: list[User] = []
    for other in candidates:
        ok, _ = verify_pin(pin, other.pin_hash or "")
        if ok:
            found.append(other)
    return found
