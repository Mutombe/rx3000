"""Where the round went, and how far it really was.

THE PROBLEM THIS MODULE EXISTS TO SOLVE

Adding up the distance between consecutive GPS fixes gives the wrong answer,
and gives it confidently. A handset lying on a passenger seat with the engine
off does not report the same coordinate twice: it wanders, by five to thirty
metres a fix, forever. Ping every thirty seconds for an eight hour shift and
that is nine hundred and sixty fixes; at a modest fifteen metres of wander
each, a van that never moved has "travelled" fourteen kilometres.

Nothing about that looks broken. The number is plausible, the map is covered
in a scribble that reads as a busy day, and the first time anybody notices is
when a driver is asked about fuel for a round they spent parked.

So distance here is not the sum of the hops. It is the sum of the hops that
survive three tests, each of which throws away a different kind of lie:

  TOO SMALL TO BE REAL. A hop shorter than the fixes' own uncertainty is not
  movement, it is the uncertainty. Below `MIN_MOVE_M` it is dropped.

  TOO FAST TO BE REAL. A hop implying a speed no delivery vehicle reaches is
  a bad fix, usually the first one after a tunnel or a long dark patch. Above
  `MAX_SPEED_KMH` it is dropped rather than believed.

  TOO VAGUE TO BE WORTH IT. A fix the handset itself says might be four
  hundred metres out, which is what a phone reports when it has given up on
  satellites and is guessing from cell towers, is not a position. Above
  `WORST_ACCURACY_M` it is not stored at all.

WHY THE PATH IS ORDERED BY THE DEVICE CLOCK

Half of every round in this country is out of signal. Pings queue on the
handset and arrive in a burst, so arrival order is not travel order, and a
path drawn in arrival order doubles back on itself and doubles its own length.
`DriverPing.at` is the device clock and is what everything here sorts by.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from math import asin, cos, radians, sin, sqrt

from sqlalchemy.orm import Session, joinedload

from ..models import DriverPing, Waybill

#: Metres. Below this, a hop is the handset's own wander and not movement.
#: Twenty five is above the quiet-day noise of a phone with a clear sky and
#: below the shortest hop that means anything on a delivery round.
MIN_MOVE_M = 25.0
#: Kilometres an hour. Above this the fix is wrong, not the vehicle fast.
MAX_SPEED_KMH = 160.0
#: Metres. A fix vaguer than this is a cell tower guess, not a position.
WORST_ACCURACY_M = 250.0
#: How far ahead of the server clock a device clock may be before it is not
#: believed. Phones are wrong; phones are not wrong by days.
CLOCK_SLACK = timedelta(hours=6)

EARTH_M = 6371008.8


def metres_between(a_lat: float, a_lng: float,
                   b_lat: float, b_lng: float) -> float:
    """Great circle distance in metres.

    Haversine rather than a routing service: this measures the line the
    handset actually drew, which is what was driven. Asking a router how far
    it would have been answers a different question, needs the internet, and
    is wrong exactly when the driver took a different road.
    """
    p1, p2 = radians(a_lat), radians(b_lat)
    dp, dl = p2 - p1, radians(b_lng - a_lng)
    h = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * EARTH_M * asin(sqrt(min(1.0, h)))


def usable(lat, lng, accuracy) -> bool:
    """Whether a fix is worth storing at all."""
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return False
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        return False
    # Null island. A phone reporting exactly 0,0 has no fix; it has a zeroed
    # struct, and plotting it draws a line from Harare to the Gulf of Guinea.
    if lat == 0.0 and lng == 0.0:
        return False
    if accuracy is not None and float(accuracy) > WORST_ACCURACY_M:
        return False
    return True


def record(db: Session, driver, points: list[dict]) -> int:
    """Store a batch of fixes from one handset. Returns how many were kept.

    A batch rather than one at a time because the handset is offline for half
    the round and sends what it has when it can. Fixes it cannot vouch for are
    dropped here, at the door, rather than stored and worked around by every
    reader afterwards.
    """
    now = datetime.utcnow()
    kept = 0
    for point in points or []:
        lat = point.get("latitude", point.get("lat"))
        lng = point.get("longitude", point.get("lng"))
        accuracy = point.get("accuracy_m", point.get("accuracy"))
        if not usable(lat, lng, accuracy):
            continue

        at = point.get("at")
        if isinstance(at, str):
            try:
                at = datetime.fromisoformat(at.replace("Z", "+00:00"))
                at = at.replace(tzinfo=None)
            except ValueError:
                at = None
        if not isinstance(at, datetime) or at > now + CLOCK_SLACK:
            # No usable device clock. Stamped with arrival, which is the best
            # that can be said of it and is still in order relative to the
            # rest of the batch.
            at = now

        db.add(DriverPing(
            driver_profile_id=driver.id,
            waybill_id=point.get("waybill_id"),
            latitude=float(lat), longitude=float(lng),
            accuracy_m=float(accuracy) if accuracy is not None else None,
            at=at, received_at=now))
        kept += 1
    if kept:
        db.commit()
    return kept


def path(db: Session, driver, day: date | None = None) -> list[DriverPing]:
    """One driver's fixes for one day, in the order they were taken."""
    day = day or date.today()
    start = datetime.combine(day, datetime.min.time())
    return (db.query(DriverPing)
            .filter(DriverPing.driver_profile_id == driver.id,
                    DriverPing.at >= start,
                    DriverPing.at < start + timedelta(days=1))
            .order_by(DriverPing.at.asc()).all())


def travelled_m(pings: list[DriverPing]) -> float:
    """How far was actually covered, in metres.

    The sum of the hops that survive the three tests in the module note. A
    dropped hop is not a gap: the next hop is measured from the last fix that
    was BELIEVED, so a vehicle that moved during a bad fix still has that
    movement counted once the fixes recover.
    """
    total = 0.0
    anchor: DriverPing | None = None
    for ping in pings:
        if anchor is None:
            anchor = ping
            continue
        gap = metres_between(anchor.latitude, anchor.longitude,
                             ping.latitude, ping.longitude)
        if gap < MIN_MOVE_M:
            # Wander, not travel. The anchor deliberately stays put, so that
            # an hour of parked jitter cannot accumulate one hop at a time.
            continue
        seconds = max(1.0, (ping.at - anchor.at).total_seconds())
        if (gap / seconds) * 3.6 > MAX_SPEED_KMH:
            # A fix that cannot be true. Not counted, and not made the anchor
            # either, or the next hop inherits its error.
            continue
        total += gap
        anchor = ping
    return total


def round_map(db: Session, driver, day: date | None = None) -> dict:
    """A driver's day: the line they drove and the doors they reached.

    WHAT A DRIVER IS SHOWN, AND WHAT THEY ARE NOT

    The drops here are the ones assigned to this driver for this day, and
    nothing else. A driver's own round is a thing they plainly need; a driver
    able to page through where a pharmacy's patients live is a different
    thing, and the difference is this filter rather than a promise.
    """
    day = day or date.today()
    start = datetime.combine(day, datetime.min.time())
    fixes = path(db, driver, day)

    drops = (db.query(Waybill)
             .options(joinedload(Waybill.patient))
             .filter(Waybill.driver_profile_id == driver.id,
                     Waybill.created_at >= start - timedelta(days=1))
             .order_by(Waybill.dispatched_at.asc().nullslast()).all())

    metres = travelled_m(fixes)
    return {
        "day": day.isoformat(),
        "driver": driver.full_name,
        "path": [{"lat": p.latitude, "lng": p.longitude,
                  "at": p.at, "accuracy_m": p.accuracy_m} for p in fixes],
        "fixes": len(fixes),
        "travelled_km": round(metres / 1000.0, 2),
        "last_seen": fixes[-1].at if fixes else None,
        "drops": [{
            "id": w.id,
            "waybill_number": w.waybill_number,
            "recipient": w.recipient or "",
            "address": w.address or "",
            "status": w.status,
            "dispatched_at": w.dispatched_at,
            "delivered_at": w.delivered_at,
            # Where it was actually handed over, where that is known. Absent
            # on a drop still out, and on every delivery made before the
            # handset started saying so.
            "lat": w.delivered_latitude,
            "lng": w.delivered_longitude,
        } for w in drops],
    }


def everyone(db: Session, day: date | None = None) -> dict:
    """Every driver who has been out today, for the shop to look at.

    THE OTHER HALF OF THE ROUND, and the one that was missing. A driver can
    see their own line on their own phone; nobody at the shop could see any of
    it, which is the half that answers a patient ringing to ask where their
    parcel is. That question is the reason the tracking exists.

    Built per driver rather than as one list of fixes, because a map of every
    position in one colour is a scribble: the eye needs to follow ONE van.
    """
    from ..models import Driver

    day = day or date.today()
    start = datetime.combine(day, datetime.min.time())

    #: Who has reported a position today. A driver with no fixes is not on the
    #: map, which is the honest answer: the shop does not know where they are.
    out_today = {
        row[0] for row in
        db.query(DriverPing.driver_profile_id)
        .filter(DriverPing.at >= start,
                DriverPing.at < start + timedelta(days=1)).distinct()
    }
    #: And anybody carrying a parcel, who belongs on the list even with no
    #: fixes, because "out with no signal" and "not out" are different answers
    #: and only one of them is a reason to ring them.
    carrying = {
        row[0] for row in
        db.query(Waybill.driver_profile_id)
        .filter(Waybill.status == "out",
                Waybill.driver_profile_id.isnot(None)).distinct()
    }

    rounds = []
    for driver in (db.query(Driver)
                   .filter(Driver.id.in_(out_today | carrying)).all()):
        said = round_map(db, driver, day)
        last = said["path"][-1] if said["path"] else None
        rounds.append({
            "driver_id": driver.id,
            "driver": driver.full_name,
            "phone": driver.phone or "",
            "vehicle": driver.vehicle_type or "",
            "registration": driver.vehicle_registration or "",
            "travelled_km": said["travelled_km"],
            "fixes": said["fixes"],
            "last_seen": said["last_seen"],
            # How stale the position is, in minutes. The number that decides
            # whether "he is in Epworth" is worth repeating to a patient.
            "minutes_ago": (
                int((datetime.utcnow() - said["last_seen"]).total_seconds() // 60)
                if said["last_seen"] else None),
            "at": last,
            "path": said["path"],
            "drops": said["drops"],
            "still_out": sum(1 for d in said["drops"]
                             if d["status"] not in ("delivered", "failed",
                                                    "cancelled")),
        })
    rounds.sort(key=lambda r: (-r["still_out"], r["driver"].lower()))
    return {
        "day": day.isoformat(),
        "rounds": rounds,
        "on_the_road": len(rounds),
        "parcels_out": sum(r["still_out"] for r in rounds),
    }


def history(db: Session, driver, days: int = 30) -> dict:
    """What this driver has actually done, a day at a time.

    WHY A DAY IS THE UNIT

    A round is a day. Not a shift, which nothing in this system records, and
    not a waybill, which is one parcel out of thirty. "How was Tuesday" is the
    question a manager asks and the one a driver is asked back.

    WHAT IT DOES NOT PRETEND TO KNOW. Distance is only ever the distance that
    was RECORDED: a driver who did not open the app, or whose handset sat in a
    pocket with no signal all afternoon, has fewer fixes and a smaller number.
    That is said in `fixes` beside every figure rather than left for somebody
    to assume the number is the fuel bill.
    """
    from ..models import Driver                            # noqa: F401

    today = date.today()
    since = today - timedelta(days=max(1, days) - 1)
    start = datetime.combine(since, datetime.min.time())

    fixes = (db.query(DriverPing)
             .filter(DriverPing.driver_profile_id == driver.id,
                     DriverPing.at >= start)
             .order_by(DriverPing.at.asc()).all())
    by_day: dict[str, list[DriverPing]] = {}
    for ping in fixes:
        by_day.setdefault(ping.at.date().isoformat(), []).append(ping)

    drops = (db.query(Waybill)
             .filter(Waybill.driver_profile_id == driver.id,
                     Waybill.created_at >= start).all())
    drops_by_day: dict[str, list[Waybill]] = {}
    for drop in drops:
        when = drop.delivered_at or drop.dispatched_at or drop.created_at
        if when:
            drops_by_day.setdefault(when.date().isoformat(), []).append(drop)

    rows = []
    for n in range((today - since).days + 1):
        day = (since + timedelta(days=n)).isoformat()
        pings, parcels = by_day.get(day, []), drops_by_day.get(day, [])
        if not pings and not parcels:
            continue                      # a day off is not a row of zeros
        delivered = [w for w in parcels if w.status == "delivered"]
        rows.append({
            "day": day,
            "travelled_km": round(travelled_m(pings) / 1000.0, 2),
            "fixes": len(pings),
            "drops": len(parcels),
            "delivered": len(delivered),
            "failed": sum(1 for w in parcels if w.status == "failed"),
            "signed": sum(1 for w in delivered if (w.signature or "")),
            "collected": round(sum(w.cod_collected or 0.0 for w in parcels), 2),
            "first": min((p.at for p in pings), default=None),
            "last": max((p.at for p in pings), default=None),
        })
    rows.sort(key=lambda r: r["day"], reverse=True)
    return {
        "driver": driver.full_name,
        "driver_id": driver.id,
        "days": rows,
        "totals": {
            "travelled_km": round(sum(r["travelled_km"] for r in rows), 2),
            "delivered": sum(r["delivered"] for r in rows),
            "failed": sum(r["failed"] for r in rows),
            "days_out": len(rows),
        },
    }
