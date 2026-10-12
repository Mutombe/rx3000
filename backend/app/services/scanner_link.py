"""Lending a phone to a counter, for as long as a shift lasts.

A pharmacy that has not bought a scanner for every station still has a camera
in everybody's pocket. This pairs one of those with one workstation, so a scan
taken in somebody's hand appears on the screen they are standing at.

THE SHAPE OF IT

    desktop asks for a code   ->  draws a QR of a LINK carrying that code
    phone points its camera   ->  opens the link, claims the pairing on arrival
    phone scans a pack        ->  posts the string, is told "sent"
    desktop is watching       ->  the string arrives and it resolves it

The phone never learns what it scanned. It sends a string and gets an
acknowledgement, and the desktop — which is signed in, which knows whether it
is dispensing or receiving, and which has a pharmacist in front of it — is
what turns that string into a patient or a pack. A phone left on a counter can
put a code onto one screen somebody is looking at. It cannot read a record.

WHY THE SYMBOL CARRIES A LINK AND NOT JUST THE CODE

It used to be a Code 128 of the six characters, on the reasoning that this
product could already draw one and the phone's own page could already read
one. Both were true and the conclusion was still wrong, because it left a step
in front of the person that no symbol can remove: they had to find the scanner
page FIRST, and only then point the camera at the counter.

A phone's own camera app is the thing people actually point at a square on a
screen, and it will act on exactly one kind of payload — a URL. Six characters
are not somewhere to go, and a Code 128 is not a symbol a camera app surfaces
at all. So the counter now draws a QR of an address that carries the code, the
phone's camera offers to open it, and the page claims the pairing as it loads.
One action, from a cold phone, with nothing typed and nothing found first.

The six characters and the old behaviour are both kept: the code is printed
under the symbol for somebody whose camera will not focus, and the scanner
page still pairs from a code read through its own viewfinder. All three are
the same code, so none of them is a second path to maintain.

WHAT THAT TRADES AWAY, SAID PLAINLY

Anybody who can see the counter screen can now pair a phone to it by pointing
a camera, where before they would also have had to know about the scanner
page. Three things carry that weight: a code is single use, a paired phone is
a write-only input that can post a string and read nothing, and a code on an
open panel is rotated every few seconds, so a photograph of the screen is
worth nothing by the time anybody walks away with it.

WHY THE QUEUE IS A TABLE

Nothing guarantees the phone's POST and the desktop's stream are served by the
same worker, and a scan delivered into the wrong process is one that silently
never arrives. A row is visible to every worker and survives a restart
mid-shift. It costs a poll of a small indexed table and under half a second,
against a person moving a phone to the next box.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from ..config import settings
from ..models import ScannerLink, ScannerScan, User
from . import config, portal_tokens, rfq

#: How long an unclaimed code is worth offering. It is on a screen in a
#: dispensary, not in an email, so this is minutes rather than hours.
PAIRING_SECONDS = 180

#: How long a claimed pairing lasts without being used. A pairing that lives
#: until somebody remembers to end it outlives the shift, the member of staff
#: and the phone.
IDLE_SECONDS = 4 * 60 * 60

#: How often the counter replaces the code on a panel somebody has open.
#:
#: Thirty seconds is the shortest interval that is not noticeable. The symbol
#: is read in well under a second, so a rotation is never seen mid-scan; what
#: it protects against is the screen being photographed, and a photograph of
#: this is worthless before anybody has walked out of the dispensary.
ROLL_SECONDS = 30

#: How long the code a rotation replaced goes on being claimable.
#:
#: Longer than the rotation itself, and that is the point: at any moment the
#: current code and the one before it both work, so the gap between a camera
#: reading the symbol and a person tapping the banner their phone put up can
#: be as long as it likes without a rotation refusing the scan. It costs one
#: extra live code at a time, both single use, both dying on their own.
GRACE_SECONDS = 45

#: The token kind, so a scanner token cannot be presented as a patient link or
#: the other way round. `portal_tokens` puts this inside the signature.
TOKEN_KIND = "scanner"

#: Unambiguous to read off a screen and to hear read aloud. No O/0, no I/1.
ALPHABET = "ACDEFGHJKLMNPQRTUVWXY2345679"


def _claimable(code: str, now: datetime):
    """Where `code` would be accepted: as a pairing's code, or its last one.

    One expression, used by the lookup in `claim` and by the clash check in
    `_fresh_code`, because those two have to agree. They did not have to
    before rotation existed — there was one column — and a new code colliding
    with a grace-window code that is still good would hand two counters the
    same credential.
    """
    return or_(ScannerLink.code == code,
               and_(ScannerLink.prior_code == code,
                    ScannerLink.prior_until > now))


def _fresh_code(db: Session) -> str:
    now = datetime.utcnow()
    for _ in range(24):
        code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        clash = (db.query(ScannerLink)
                 .filter(_claimable(code, now),
                         ScannerLink.status != "closed").first())
        if clash is None:
            return code
    raise HTTPException(503, "Could not allocate a pairing code. Try again.")


def offer(db: Session, *, user: User, station: str = "",
          branch_id: int | None = None) -> ScannerLink:
    """A code for a desktop to show. Nothing is paired until it is claimed."""
    # One live offer per person per station. Somebody who presses the button
    # twice should see the same code, not collect abandoned pairings.
    now = datetime.utcnow()
    existing = (db.query(ScannerLink)
                .filter(ScannerLink.user_id == user.id,
                        ScannerLink.station == (station or "")[:60],
                        ScannerLink.status == "pending",
                        ScannerLink.expires_at > now)
                .order_by(ScannerLink.id.desc()).first())
    if existing is not None:
        return existing

    link = ScannerLink(
        code=_fresh_code(db),
        status="pending",
        user_id=user.id,
        branch_id=branch_id,
        station=(station or "")[:60],
        created_at=now,
        expires_at=now + timedelta(seconds=PAIRING_SECONDS),
    )
    db.add(link)
    db.flush()
    return link


def roll(db: Session, link: ScannerLink) -> ScannerLink:
    """A new code on the SAME pairing, and a fresh three minutes to use it.

    WHY THE ROW IS REUSED RATHER THAN REPLACED

    The desktop is holding this link's id: its event stream is open on it and
    its own storage remembers it across a reload. Issuing a new row would mean
    tearing that stream down and opening another, and the `paired` event is
    sent once, at the moment a phone claims the code — a stream that
    reconnects a second later never sees it. That exact mistake is written up
    in `ScannerHub`, where the counter sat on "Pair a phone" while the phone
    said it was paired. So the code changes and the pairing does not.

    WHY ROTATE AT ALL

    Two reasons, and the second is the one that mattered.

    An offer is handed back rather than remade — press the button twice and
    you get the same code — which is right, and it means a panel opened an
    hour after the last one shows a code that died 57 minutes ago. The person
    scans it and is told it expired, which reads as the feature being broken.

    And a code that sits still for three minutes is a code that can be
    photographed off a screen and walked away with. One that changes every few
    seconds cannot. Rotating while somebody is looking at the panel is
    therefore not a cost paid for freshness; it is the security of the thing.
    """
    if link.status != "pending":
        raise HTTPException(
            409, "That pairing is already in use, so its code cannot change.")
    now = datetime.utcnow()
    link.prior_code = link.code
    link.prior_until = now + timedelta(seconds=GRACE_SECONDS)
    link.code = _fresh_code(db)
    link.expires_at = now + timedelta(seconds=PAIRING_SECONDS)
    db.flush()
    return link


#: Where to send a phone that reads the symbol, when nobody has said.
#:
#: The same host the patient and supplier links are sent to, which is the one
#: address a pharmacy already keeps correct, plus the scanner's own route.
#: `scanner.base_url` overrides it for the two deployments where it is wrong:
#: the hosted product, whose marketing site serves a far smaller scanner page
#: at rx5000.com/scanner/, and a desktop install on a shop's own network,
#: where the phone has to reach that machine by its address on the LAN.
SCANNER_PATH = "/scanner"

#: Deployments that serve a smaller scanner page from somewhere other than the
#: application, keyed on the public web address of the application itself.
#:
#: WHY THIS IS A TABLE AND NOT A SETTING TO FILL IN
#:
#: It was a setting, and that was wrong, because the product already asserts
#: both halves of this pair in two different files and neither of them asks
#: anybody. `rfq.DEFAULT_PORTAL_BASE` is where the hosted application lives,
#: and `SCANNER_ADDRESS` in `ScannerChip.tsx` is the address the counter reads
#: out loud to somebody holding a phone — rx5000.com/scanner/, which serves one
#: self-contained page instead of the application's whole bundle, because a
#: phone on a Zimbabwean mobile connection should not download the dispensary
#: to show one viewfinder.
#:
#: Asking an administrator to type a fact the software already knows is the
#: thing this product does not do. So the pairing lives here, once, and the
#: hosted deployment needs no configuration at all.
#:
#: A SHOP'S OWN INSTALL IS NOT IN THIS TABLE AND MUST NOT BE
#:
#: rx5000.com/scanner/ talks to the hosted API. A pharmacy running RX5000 on
#: its own server has its own public address, which does not match a key here,
#: so it falls through to its own `/scanner` route — the right answer, because
#: a phone sent to the marketing site would be claiming codes against a
#: database that has never heard of that shop.
FAST_PAGES: dict[str, str] = {
    "https://rx3000-app.onrender.com": "https://rx5000.com/scanner/",
}


def address(db: Session, code: str) -> str:
    """The link a phone's camera should offer to open.

    THREE ANSWERS, NARROWEST FIRST

    1. `scanner.base_url` on this pharmacy, for one shop whose phones have to
       reach one machine — an install on a shop's own network, where the
       counter is on a LAN address nothing outside the building can see.
    2. `SCANNER_BASE_URL` in the deployment's environment, for a deployment
       this file has never heard of that serves the page from somewhere of its
       own. It belongs in the environment rather than the database because
       `Setting` is scoped per pharmacy, so a row would fix one tenant and
       leave every other one, and every future signup, pointing elsewhere.
    3. `FAST_PAGES`, for a deployment this file DOES know, which is how the
       hosted product reaches the small page on the marketing site without
       anybody configuring anything.
    4. The public web address the deployment already keeps correct, plus the
       scanner's own route. This is what makes the feature work with nothing
       configured at all, including for a pharmacy hosting its own.

    DECIDED HERE RATHER THAN IN THE BROWSER

    The obvious alternative is `location.origin` off the desktop that is
    drawing the symbol, and it is wrong in the case that matters: a counter
    reaching the application on `localhost`, or on a hostname that resolves
    only inside the shop's own domain, would hand the phone an address the
    phone cannot reach. The failure is silent — the camera opens something
    that never loads — and it happens on exactly the installs least able to
    debug it. The server already knows the address it is reached on from
    outside, because it sends patient and wholesaler links to it.

    THE TRAILING SLASH IS NOT TOUCHED

    `scanner.base_url` is used exactly as it was typed. rx5000.com/scanner/
    reads its own directory index; rx5000.com/scanner is a 301 that some
    handsets hold a poisoned cache entry for. The reasoning is written out in
    `ScannerChip.tsx`, it cost a day, and normalising the slash here would
    quietly undo it.
    """
    base = config.text(db, "scanner.base_url", "").strip()
    if not base:
        base = (settings.SCANNER_BASE_URL or "").strip()
    if not base:
        public = (config.text(db, "portal.base_url", rfq.DEFAULT_PORTAL_BASE)
                  .rstrip("/"))
        # The small page where this deployment is known to serve one, and the
        # application's own route everywhere else.
        base = FAST_PAGES.get(public) or public + SCANNER_PATH
    joiner = "&" if "?" in base else "?"
    return f"{base}{joiner}pair={code}"


def claim(db: Session, *, code: str, device: str = "") -> tuple[ScannerLink, str]:
    """A phone takes the pairing. Returns the link and the phone's own token.

    Unscoped by the caller, deliberately: the phone is not signed in to
    anything yet, so there is no tenant in force and this is looked up across
    the estate. The code is what proves the claim, it is single use, and it
    dies in three minutes — so the window in which a guess would be worth
    anything is a few minutes against 28^6 possibilities.
    """
    wanted = (code or "").strip().upper()
    if not wanted:
        raise HTTPException(400, "Enter the code shown on the screen.")
    # The code OR the one it replaced a moment ago. See `prior_code` on the
    # model: the delay this covers is a person reading the banner their own
    # camera put up, not a network round trip.
    link = (db.query(ScannerLink)
            .filter(_claimable(wanted, datetime.utcnow())).first())
    if link is None:
        raise HTTPException(
            404, "That code is not one this pharmacy is showing. Check the "
                 "screen and try again.")
    if link.status == "closed":
        raise HTTPException(400, "That pairing has been ended.")
    if link.status == "live":
        raise HTTPException(
            409, "That code has already been used by another phone. Ask the "
                 "counter for a new one.")
    if link.expires_at and link.expires_at < datetime.utcnow():
        raise HTTPException(
            410, "That code has expired. Ask the counter for a new one.")

    now = datetime.utcnow()
    link.status = "live"
    link.claimed_at = now
    link.last_seen_at = now
    link.device = (device or "")[:80]
    db.commit()
    token = portal_tokens.issue(kind=TOKEN_KIND, subject_id=link.id,
                                ttl=IDLE_SECONDS)
    return link, token


def holder(db: Session, token: str) -> ScannerLink:
    """The link a phone's token names, if it is still live.

    The token carries the link id inside its own signature, so it cannot be
    edited to point at somebody else's pairing — which is the property the
    whole design rests on.
    """
    try:
        link_id = portal_tokens.read(token, expect=TOKEN_KIND)
    except Exception:
        raise HTTPException(401, "This scanner is no longer paired.")
    # LOOKED UP UNSCOPED, BECAUSE NOBODY IS SIGNED IN ON THIS SIDE.
    #
    # A phone holding a scanner token has no session and no pharmacy in force,
    # and tenancy narrows a query with no pharmacy to rows that have none — of
    # which there are none. So the ordinary lookup found nothing and every
    # scan a paired phone sent came back "no longer paired", for a pairing
    # that was live.
    #
    # Safe because the id is not taken from the request: it is inside the
    # token's own signature, so this cannot be pointed at another pairing.
    # The caller sets the pharmacy from the link it gets back.
    from ..tenancy import unscoped

    with unscoped():
        link = db.get(ScannerLink, link_id)
    if link is None or link.status != "live":
        raise HTTPException(401, "This scanner is no longer paired.")
    if link.last_seen_at and (datetime.utcnow() - link.last_seen_at
                              > timedelta(seconds=IDLE_SECONDS)):
        link.status = "closed"
        link.closed_at = datetime.utcnow()
        db.commit()
        raise HTTPException(401, "This scanner was idle too long and has been "
                                 "unpaired. Scan the code again.")
    return link


#: How a phone can have read a code.
SOURCES = ("barcode", "ocr")


def _how(source: str | None) -> str:
    """Which reading this was, erring towards asking a person.

    Two different cases, and treating them the same is a hole:

    * Nothing supplied at all is a phone that predates this column, and every
      one of those was a barcode decoder. "barcode".

    * Something supplied that is not a source we know is a client we do not
      understand, and the safe reading of an unknown is the one that gets
      confirmed rather than the one that acts on its own. "ocr".

    The first version had both fall back to "barcode" and a comment calling
    it conservative, which it was not: it meant a typo in a client could
    quietly buy itself past the confirmation step.
    """
    if source is None or source == "":
        return "barcode"
    return source if source in SOURCES else "ocr"


def push(db: Session, link: ScannerLink, code: str,
         source: str | None = None) -> ScannerScan:
    """A phone sends what it read. It is told nothing about what it was."""
    text = (code or "").strip()
    if not text:
        raise HTTPException(400, "Nothing was scanned.")
    how = _how(source)
    row = ScannerScan(link_id=link.id, code=text[:200], source=how,
                      pharmacy_id=link.pharmacy_id)
    db.add(row)
    link.last_seen_at = datetime.utcnow()
    db.commit()
    return row


def waiting(db: Session, link: ScannerLink, after_id: int = 0) -> list[ScannerScan]:
    """Scans this desktop has not been handed yet, oldest first."""
    return (db.query(ScannerScan)
            .filter(ScannerScan.link_id == link.id,
                    ScannerScan.id > after_id)
            .order_by(ScannerScan.id.asc()).limit(20).all())


def close(db: Session, link: ScannerLink) -> ScannerLink:
    """End the pairing. The phone's next scan is refused."""
    link.status = "closed"
    link.closed_at = datetime.utcnow()
    db.commit()
    return link


#: A user agent, reduced to the one phrase worth putting on a counter screen.
#:
#: Ordered, because a user agent names several of these at once: every Android
#: browser also claims "Linux", and Chrome on iOS says "CriOS" while still
#: carrying "iPhone". The first match down this list is the answer.
_DEVICES: tuple[tuple[str, str], ...] = (
    ("iPhone", "an iPhone"),
    ("iPad", "an iPad"),
    ("Android", "an Android phone"),
    ("Windows", "a Windows computer"),
    ("Macintosh", "a Mac"),
)


def device_said(agent: str) -> str:
    """What claimed the pairing, in words, or "" where it did not say.

    The counter needs this for one question, asked quietly and rarely: a
    pairing code is on a screen other people can see, so if the wrong phone
    takes it, the pharmacist should be able to tell at a glance and end it.
    "an iPhone" answers that where the person pairing is holding an Android.

    Not the raw user agent, which is 120 characters of version numbers and
    answers nothing. Empty rather than guessed when the string names nothing
    known: "a phone" asserted over something that might be a laptop is worse
    than the screen saying it was not told.
    """
    for needle, said in _DEVICES:
        if needle in (agent or ""):
            return said
    return ""


def shape(link: ScannerLink, url: str = "") -> dict:
    """One pairing, as either end needs to see it.

    `url` is passed in rather than worked out here because it needs a database
    session to read the deployment's address, and three of the four callers
    are showing a pairing that is already claimed, where there is nothing left
    to point a camera at.
    """
    return {
        "id": link.id,
        "code": link.code if link.status == "pending" else "",
        # The link the symbol carries, blank once the code has been used: a
        # QR of a dead code is a worse thing to leave on a screen than none.
        "url": url if link.status == "pending" else "",
        "status": link.status,
        "station": link.station or "",
        "device": link.device or "",
        "device_said": device_said(link.device or ""),
        "expires_at": link.expires_at.isoformat() if link.expires_at else "",
        "claimed_at": link.claimed_at.isoformat() if link.claimed_at else "",
    }
