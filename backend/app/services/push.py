"""Telling a handset something, without telling the room it is lying in.

THE CONSTRAINT THAT SHAPES THIS WHOLE MODULE

A push notification is displayed on a LOCKED SCREEN. It is read by whoever is
near the phone: the person on the bus beside them, a relative who picked it
up, an employer looking over a shoulder. It is the least private surface this
product has, and it is the only one that goes off by itself.

"Your Metformin repeat is due at Alpha Pharmacy" discloses a diagnosis of
diabetes to everybody in that room. So does the name of an antiretroviral, an
antipsychotic, or a medicine with one indication. The patient consented to the
pharmacy knowing; they did not consent to the bus knowing.

HOW THAT IS ENFORCED, rather than remembered

`tell` does not take a message. It takes the NAME of one of the notices below,
and there is no way to send free text through this module at all. A caller
who wants to say something new has to add it here, where the rule is written
down and where the guard can read every one of them.

The notices therefore say that something is waiting, and never what. The
medicine is behind the lock screen, in the app, which is where it was always
going to have to be read anyway.

WHY EXPO AND NOT FCM DIRECTLY

The apps are Expo, so the handset already has an Expo push token and Expo
already relays to FCM and APNs. Talking to Expo is one HTTP call with no
service account key on this server, no key rotation, and nothing to expire at
two in the morning. The cost is a dependency on their relay, which is the
same bet the app's build already makes.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import PushToken

log = logging.getLogger("rx5000.push")

ENDPOINT = "https://exp.host/--/api/v2/push/send"
#: Expo takes a hundred at a time. More in one call is refused outright.
BATCH = 100
TIMEOUT = 20

#: EVERY NOTICE THIS SYSTEM CAN SEND, and the whole of what it may say.
#:
#: Read the module note before adding one. The test is not "is this useful",
#: it is "would I be content for this to appear on a locked screen on a
#: crowded kombi". A medicine name never passes that test; neither does a
#: condition, a prescriber's speciality, or an amount owed.
#:
#: `{pharmacy}` is the only substitution any of them take, and a pharmacy's
#: name is on its shopfront.
NOTICES: dict[str, tuple[str, str]] = {
    "repeat_due": (
        "A repeat is due",
        "{pharmacy} has a repeat ready to order for you.",
    ),
    "ready": (
        "Ready to collect",
        "Something is waiting for you at {pharmacy}.",
    ),
    "on_the_way": (
        "On the way",
        "Your delivery from {pharmacy} is out with the driver.",
    ),
    "delivered": (
        "Delivered",
        "Your delivery from {pharmacy} has been signed for. Thank you.",
    ),
    # A reply to something they asked for. Says a reply exists and not what it
    # is: "declined" on a locked screen is a refusal read by the room, and the
    # reason is often the diagnosis.
    "answered": (
        "About your request",
        "{pharmacy} has replied. Open the app to see.",
    ),
    "new_drop": (
        "A new drop",
        "A parcel has been added to your round.",
    ),
}


def register(db: Session, *, kind: str, subject_id: int, token: str,
             platform: str = "") -> PushToken:
    """Remember a handset, or move an existing token to this subject.

    MOVED rather than duplicated. A phone handed down, or an app signed out of
    and into a different account, keeps its Expo token; leaving the old row
    would send one person's notices to another person's handset, which is the
    worst failure this file could have.
    """
    row = db.query(PushToken).filter(PushToken.token == token).first()
    if row is None:
        row = PushToken(kind=kind, subject_id=subject_id, token=token,
                        platform=platform)
        db.add(row)
    else:
        row.kind = kind
        row.subject_id = subject_id
        row.platform = platform or row.platform
        row.failed_at = None
    row.last_used_at = datetime.utcnow()
    db.commit()
    return row


def forget(db: Session, token: str) -> bool:
    """Signing out, or turning notifications off."""
    row = db.query(PushToken).filter(PushToken.token == token).first()
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def handsets(db: Session, *, kind: str, subject_id: int) -> list[PushToken]:
    return (db.query(PushToken)
            .filter(PushToken.kind == kind,
                    PushToken.subject_id == subject_id,
                    PushToken.failed_at.is_(None)).all())


def tell(db: Session, *, kind: str, subject_id: int, notice: str,
         pharmacy: str = "your pharmacy", data: dict | None = None) -> int:
    """Send one of the notices to every handset a subject has.

    There is deliberately no way to pass a message. See the module note: the
    set of things this product may put on a locked screen is a decision taken
    once, in `NOTICES`, and not at each call site by whoever is in a hurry.

    Returns how many handsets were written to. Never raises for a push that
    did not go: a notification is a courtesy, and a dispatch that fails
    because a phone is off would be a delivery that cannot leave the shop.
    """
    if notice not in NOTICES:
        raise KeyError(
            f"{notice!r} is not a notice. Add it to push.NOTICES, where the "
            f"rule about locked screens is written down.")
    rows = handsets(db, kind=kind, subject_id=subject_id)
    if not rows:
        return 0

    title, body = NOTICES[notice]
    messages = [{
        "to": row.token,
        "title": title,
        "body": body.format(pharmacy=pharmacy),
        # What the app opens when it is tapped. Safe to carry: it is read by
        # the app and never displayed.
        "data": {"notice": notice, **(data or {})},
        "sound": "default",
        "channelId": "default",
    } for row in rows]

    sent = 0
    for n in range(0, len(messages), BATCH):
        chunk = messages[n:n + BATCH]
        for ticket, row in zip(_post(chunk), rows[n:n + BATCH]):
            if ticket.get("status") == "ok":
                row.last_used_at = datetime.utcnow()
                sent += 1
            elif _is_gone(ticket):
                # The handset has gone: uninstalled, or the token re-issued.
                # Marked rather than retried forever. A sweep removes it.
                row.failed_at = datetime.utcnow()
    db.commit()
    return sent


def _is_gone(ticket: dict) -> bool:
    details = ticket.get("details") or {}
    return details.get("error") == "DeviceNotRegistered"


def _post(messages: list[dict]) -> list[dict]:
    """One call to Expo. Returns a ticket per message, or blanks on failure.

    A failure here is logged and swallowed. Nothing in this product should
    fail because a notification did not go out, and the caller is given a
    ticket list of the right length either way so it cannot mis-pair them.
    """
    request = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(messages).encode(),
        headers={"Content-Type": "application/json",
                 "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            payload = json.loads(response.read() or b"{}")
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        log.warning("push did not go out: %s", exc)
        return [{} for _ in messages]

    tickets = payload.get("data")
    if not isinstance(tickets, list) or len(tickets) != len(messages):
        log.warning("push answered with %s tickets for %s message(s)",
                    len(tickets) if isinstance(tickets, list) else "no",
                    len(messages))
        return [{} for _ in messages]
    return tickets


def sweep(db: Session, older_than_days: int = 7) -> int:
    """Remove handsets the push service has said are gone.

    Not inline, because one DeviceNotRegistered during an outage should not
    unsubscribe somebody permanently. A row that has been failing for a week
    is a handset that is actually gone.
    """
    from datetime import timedelta

    cutoff = datetime.utcnow() - timedelta(days=older_than_days)
    rows = (db.query(PushToken)
            .filter(PushToken.failed_at.isnot(None),
                    PushToken.failed_at < cutoff).all())
    for row in rows:
        db.delete(row)
    if rows:
        db.commit()
    return len(rows)
