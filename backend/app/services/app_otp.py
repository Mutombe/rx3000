"""The code texted to a handset, which is how the patient app knows who you are.

WHY A CODE AND NOT A PASSWORD

A patient signs in perhaps once a month, on a cheap phone, to see whether a
repeat is due. A password is a thing they will have forgotten by the second
visit and will reset by email they do not read. The number is already on the
pharmacy's record, it is already how the pharmacy contacts them, and proving
it costs one text.

WHAT IT IS AND IS NOT PROTECTING

It proves possession of a handset. That is all, and it is enough to OPEN an
account, because an account on its own can see nothing: it is a phone number
and an empty list. What it is not enough for, on its own, is to reach a
pharmacy's record of a person, which is what `PatientLink` is for and why
linking is proved separately.

WHY SIX DIGITS AND NOT FOUR

The portals' four digits are shown to one person over a counter or read down a
phone, and the lockout does the work. This one is sent to a handset anybody
can request a code for, so the space wants to be bigger than ten thousand
before the lockout is the only thing standing there.

THE HASHING IS pins.py's, UNCHANGED

Mixed with the application secret before stretching, so a stolen database is
not enough to attack six digits offline. Said once here rather than reasoned
about again: there is one way secrets are stored in this system.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from . import pins

#: How many digits. See the module note.
LENGTH = 6
#: How long a code is good for. Long enough for a text to arrive on a slow
#: network and be typed by somebody who had to go and find their glasses;
#: short enough that a message read over a shoulder is stale by the evening.
TTL_MINUTES = 10
#: Wrong tries before the number stops answering, and for how long.
MAX_TRIES = 5
LOCK_MINUTES = 15
#: The least time between codes for one number, so the app cannot be used as
#: somebody else's alarm clock, nor the gateway as somebody else's expense.
RESEND_SECONDS = 60


class OtpError(RuntimeError):
    """Refused, with the sentence to show the person who was refused."""


def generate() -> str:
    """Six digits, from `secrets` rather than `random`."""
    return f"{secrets.randbelow(10 ** LENGTH):0{LENGTH}d}"


def locked_for(account) -> int:
    """Seconds left on a lockout, or 0."""
    until = account.otp_locked_until
    if not until:
        return 0
    return max(0, int((until - datetime.utcnow()).total_seconds()))


def too_soon(account) -> int:
    """Seconds to wait before another code may be sent, or 0."""
    sent = account.otp_expires_at
    if not sent:
        return 0
    # The code was issued TTL ago, so the moment of sending is derivable
    # without carrying a second timestamp for it.
    issued = sent - timedelta(minutes=TTL_MINUTES)
    waited = (datetime.utcnow() - issued).total_seconds()
    return max(0, int(RESEND_SECONDS - waited))


def issue(db: Session, account) -> str:
    """Set a code on the account and hand it back once, to be texted.

    The returned string is the only moment the plain code exists outside the
    person's handset. Nothing reads it back afterwards, because nothing can.
    """
    if account.disabled_at:
        raise OtpError("This account has been closed. Ring your pharmacy.")
    waiting = locked_for(account)
    if waiting:
        raise OtpError(
            f"Too many tries. Please wait {max(1, waiting // 60)} minute(s) "
            f"and ask for a new code.")
    soon = too_soon(account)
    if soon:
        raise OtpError(f"A code was just sent. Wait {soon} second(s) before "
                       f"asking for another.")

    code = generate()
    account.otp_hash = pins.hash_pin(code)
    account.otp_expires_at = datetime.utcnow() + timedelta(minutes=TTL_MINUTES)
    account.otp_failed = 0
    db.commit()
    return code


def check(db: Session, account, code: str) -> None:
    """Verify a code, counting failures. Raises rather than returning False,
    so a caller cannot forget to look at the answer.

    On success the code is spent: an OTP that still works after it has been
    used is a password with a short name.
    """
    now = datetime.utcnow()

    if account.disabled_at:
        raise OtpError("This account has been closed. Ring your pharmacy.")

    waiting = locked_for(account)
    if waiting:
        raise OtpError(
            f"Too many tries. Please wait {max(1, waiting // 60)} minute(s) "
            f"and ask for a new code.")

    if not account.otp_hash:
        raise OtpError("Ask for a code first.")
    if not account.otp_expires_at or account.otp_expires_at < now:
        raise OtpError("That code has expired. Ask for a new one.")

    matched, stale = pins.verify_pin((code or "").strip(), account.otp_hash)
    if not matched:
        tried = (account.otp_failed or 0) + 1
        account.otp_failed = tried
        if tried >= MAX_TRIES:
            account.otp_locked_until = now + timedelta(minutes=LOCK_MINUTES)
            account.otp_hash = ""
            db.commit()
            raise OtpError(
                f"Too many tries. Please wait {LOCK_MINUTES} minutes and ask "
                f"for a new code.")
        db.commit()
        left = MAX_TRIES - tried
        raise OtpError(f"That code is not right. {left} tr"
                       f"{'y' if left == 1 else 'ies'} left.")

    # Spent, and the account is now proved.
    account.otp_hash = ""
    account.otp_expires_at = None
    account.otp_failed = 0
    account.otp_locked_until = None
    if not account.verified_at:
        account.verified_at = now
    account.last_seen_at = now
    db.commit()
