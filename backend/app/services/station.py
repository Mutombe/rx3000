"""Which till this is, and whether it is licensed to be running.

A product sold to many pharmacies has to answer two questions the incumbent
answers on a panel it never hides: *which machine am I looking at*, and *is this
installation entitled to run*. Both are support questions before they are
commercial ones — "it does not work" is unanswerable without knowing which of
four tills, on what version, against which database.

The licence deliberately **warns rather than locks**. A pharmacy whose licence
lapsed on a Sunday must still be able to dispense on the Monday: refusing to
open a till over a billing matter puts patients between a vendor and its
invoice, which is not a place they belong. It nags, it is visible on every
screen, and it is recorded, but it does not stop medicine.
"""
import os
import platform
from pathlib import Path
import socket
import uuid
from datetime import date, datetime

from ..config import settings, env

#: What the server reports itself as.
#:
#: Read from the environment, because the number is a property of the deploy
#: and not of this file. It was the literal "1.0.0" for eleven releases: nothing
#: updated it, nobody noticed, and This Till confidently reported a version that
#: had not existed for months to whoever was trying to work out what they were
#: running.
#:
#: Render sets RENDER_GIT_COMMIT on every deploy, so the fallback is the commit
#: rather than another number that will go stale the same way. A hash is less
#: readable than a version and it has the one property that matters here: it
#: cannot quietly become wrong.
VERSION = env("APP_VERSION", "").strip() or (
    env("RENDER_GIT_COMMIT", "")[:7] or "unversioned")
BUILD = env("BUILD", "") or env("RENDER_GIT_COMMIT", "")[:7] or "dev"

# Grace after expiry during which the product complains but behaves normally.
GRACE_DAYS = 30


def station_id() -> str:
    """A stable identifier for this machine.

    Derived from the host rather than stored, so restoring a backup onto a new
    machine does not silently inherit the old one's identity, which is exactly
    how two tills end up claiming to be the same station and a support call goes
    round in circles.
    """
    explicit = env("STATION_ID", "").strip()
    if explicit:
        return explicit
    host = socket.gethostname()
    return f"{host}-{uuid.getnode():x}"[:40]


def _parse(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except (ValueError, AttributeError):
        return None


def _this_pharmacy(db) -> str:
    """The name of the pharmacy these settings belong to.

    THE CURRENT TENANT, not the installation. `settings.PHARMACY_NAME` is one
    value for a server that may be running several pharmacies, and reading it
    here is what put one company's name on another's screen.
    """
    try:
        from .. import tenancy
        from ..models import Pharmacy
        current = tenancy.current_pharmacy_id()
        if current:
            row = db.get(Pharmacy, current)
            if row and (row.name or "").strip():
                return row.name.strip()
    except Exception:                                       # noqa: BLE001
        pass
    return ""


def licence(db=None) -> dict:
    """What this installation is entitled to, and for how much longer.

    WHOSE NAME GOES ON IT, AND WHY IT WAS THE WRONG ONE.

    `licensed_to` fell back to `settings.PHARMACY_NAME`, which is an
    installation-wide environment variable. On a server running more than one
    pharmacy that is one name for all of them - so CareXpress's own settings
    page announced that it was "Licensed to RX3000 Demonstration Pharmacy",
    which is a different company's name on a different company's screen.

    The name now comes from the pharmacy whose settings are being looked at.
    `LICENSED_TO` still wins where it is set, because a licence genuinely
    issued to a holding company is not the branch's own name - but it is no
    longer invented from an unrelated default.

    AND THE KEY CAN NOW BE ENTERED. It was read from the environment alone, so
    licensing an installation meant a redeploy by whoever owns the server -
    which is why a live pharmacy had been reading "unlicensed. It will run,
    and it will keep saying this" since the day it was installed. A key put in
    on the settings screen is read here too.
    """
    expires = _parse(env("LICENCE_EXPIRES", ""))
    key = env("LICENCE_KEY", "").strip()
    licensed_to = env("LICENSED_TO", "").strip()
    tills = int(env("LICENCE_TILLS", "0") or 0)

    if db is not None:
        from . import config
        try:
            key = key or (config.text(db, "licence.key", "") or "").strip()
            licensed_to = licensed_to or (
                config.text(db, "licence.holder", "") or "").strip()
            said = (config.text(db, "licence.expires", "") or "").strip()
            expires = expires or _parse(said)
            tills = tills or int(config.text(db, "licence.tills", "0") or 0)
        except Exception:                                   # noqa: BLE001
            # A settings table that is not there yet, or a value somebody has
            # typed a word into. The licence panel is not worth a 500 on the
            # one screen somebody opens when something else is already wrong.
            pass
        if not licensed_to:
            licensed_to = _this_pharmacy(db)

    # Said rather than borrowed. See `never-a-dash-for-missing-data`: an empty
    # name invites the next person to fill it with whatever is to hand, which
    # is exactly how another company's name got here.
    licensed_to = licensed_to or "this pharmacy - no holder has been recorded"

    if not key:
        return {
            "state": "unlicensed",
            "licensed_to": licensed_to,
            "expires_on": None,
            "days_remaining": None,
            "tills_licensed": tills or None,
            "blocking": False,
            "message": "No licence key has been entered for this installation. "
                       "Nothing is switched off and nothing will be. Enter one "
                       "under Settings to stop this saying so.",
        }

    today = date.today()
    if expires is None:
        state, remaining = "perpetual", None
        message = ""
    else:
        remaining = (expires - today).days
        if remaining >= 30:
            state, message = "active", ""
        elif remaining >= 0:
            state = "expiring"
            message = (f"The licence expires on {expires:%d %b %Y}, "
                       f"{remaining} day{'s' if remaining != 1 else ''} left.")
        elif remaining >= -GRACE_DAYS:
            state = "grace"
            message = (f"The licence expired on {expires:%d %b %Y}. The product "
                       f"keeps working for {GRACE_DAYS + remaining} more day"
                       f"{'s' if GRACE_DAYS + remaining != 1 else ''}, then keeps "
                       "working and keeps saying so.")
        else:
            state = "expired"
            message = (f"The licence expired on {expires:%d %b %Y}. Nothing has "
                       "been switched off. A lapsed invoice is not a reason to "
                       "stop a pharmacy dispensing, but this needs settling.")

    return {
        "state": state,
        "licensed_to": licensed_to,
        "key_fingerprint": (key[:4] + "…" + key[-4:]) if len(key) > 8 else "set",
        "expires_on": expires,
        "days_remaining": remaining,
        "tills_licensed": tills or None,
        # Never true. Recorded as a field so the answer is explicit rather than
        # merely absent, and so nobody later assumes the opposite by default.
        "blocking": False,
        "message": message,
    }


def _peek(db, model, prefix: str, field: str) -> int:
    """The number the next document WOULD take, without taking it.

    Deliberately not `helpers.next_number`: that one serialises on a lock and
    is meant to be followed by a write. This is a figure on a status panel, and
    a screen refresh must not queue behind somebody finishing a script.
    """
    from sqlalchemy import func

    stamp = f"{prefix}{datetime.utcnow():%y%m}"
    column = getattr(model, field)
    highest = (db.query(func.max(column))
               .filter(column.like(f"{stamp}%")).scalar())
    if not highest:
        return 1
    tail = str(highest)[len(stamp):]
    return int(tail) + 1 if tail.isdigit() else 1


def _which_database() -> str:
    """The engine and the database's name. No host, no user, no password.

    Deliberately not derived by string-splitting the URL: that is what
    printed a live Postgres password on a pharmacy's screen. The URL is
    parsed, and only two fields of it are ever read.
    """
    from urllib.parse import urlsplit

    url = settings.DATABASE_URL or ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "a database this till could not name"
    engine = (parts.scheme or "").split("+")[0]
    name = (parts.path or "").lstrip("/") or ""
    if engine.startswith("sqlite"):
        # A file on this machine. The file's own name is the useful half of
        # the path and says nothing about anybody's credentials.
        return f"SQLite file {Path(name).name}" if name else "SQLite file"
    if not engine:
        return "a database this till could not name"
    pretty = {"postgresql": "PostgreSQL", "postgres": "PostgreSQL",
              "mysql": "MySQL", "mariadb": "MariaDB"}.get(engine, engine)
    return f"{pretty} · {name}" if name else pretty


def info(db=None) -> dict:
    """The panel the incumbent keeps on screen, and the support call it saves."""
    from ..models import Prescription, Sale

    next_rx = next_sale = None
    period = None
    if db is not None:
        from . import periods
        # WHAT THE NEXT NUMBER WOULD BE, NOT HOW MANY THERE ARE.
        #
        # These are shown on the till's status panel as "the next script" and
        # "the next sale", and they were a count of every script and every
        # sale ever made. On a shop in its ninth month that is a number four
        # thousand away from the one the next capture will actually get, shown
        # under a label that says otherwise.
        #
        # Read the same way the issuer reads it, without taking the number: no
        # lock, nothing written, and it is a display rather than an allocation.
        next_rx = _peek(db, Prescription, "RX", "rx_number")
        next_sale = _peek(db, Sale, "INV", "sale_number")
        period = periods.current(db).code

    return {
        "product": "RX5000",
        "version": VERSION,
        "build": BUILD,
        "station_id": station_id(),
        "computer_name": socket.gethostname(),
        "platform": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "environment": settings.ENVIRONMENT,
        "is_production": settings.is_production,
        "jurisdiction": settings.jurisdiction.code,
        "pharmacy": settings.PHARMACY_NAME,
        "registration_no": settings.PHARMACY_REG_NO,
        # WHAT KIND OF DATABASE, NEVER HOW TO REACH IT.
        #
        # This was `DATABASE_URL.split("///")[-1]`, which is harmless on a
        # SQLite file - "./rx5000.db" - and on Postgres splits nothing,
        # because `postgresql://user:password@host/name` has no "///" in it.
        # So the whole connection string, password and all, was sent to every
        # browser that opened the settings screen and printed on it in a
        # monospace row anybody could photograph.
        #
        # The question it was there to answer is "which database is this
        # till on", and the engine plus the database's own name answers it.
        # Where the server is and how to authenticate to it are not facts a
        # till needs and not facts a screen should carry.
        "database": _which_database(),
        "trading_period": period,
        "next_rx_number": next_rx,
        "next_sale_number": next_sale,
        # UTC, like every stored instant here, and said so on the wire by
        # `main`'s encoder. It was `datetime.now()`: a station asking the
        # server what time it is was told Harare time labelled UTC, which is
        # the one answer on this screen that has to be right.
        "server_time": datetime.utcnow(),
        # WITH THE SESSION, so the licence can name the pharmacy whose
        # settings these are rather than an installation-wide default.
        "licence": licence(db),
    }
