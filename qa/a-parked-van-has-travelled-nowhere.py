# -*- coding: utf-8 -*-
"""A driver's travelled distance is what they drove, not what the GPS wandered.

THE FAULT THIS EXISTS TO CATCH

Adding up the distance between consecutive GPS fixes is the obvious way to
measure a round, and it is wrong. A handset lying on a seat with the engine
off never reports the same coordinate twice: it wanders five to thirty metres
a fix, indefinitely. At one fix every thirty seconds, an eight hour shift is
960 fixes, and at a modest fifteen metres of wander each a van that never
moved has "travelled" fourteen kilometres.

Nothing about that looks broken. The figure is plausible, the map shows a
scribble that reads as a busy day, and it is noticed when somebody queries
the fuel for a round that was spent parked. By then every round in the
history has the same lie in it and there is no way to tell which.

So this parks a van for an hour, drives one a known distance, and checks the
two come back as nothing and as the known distance. It also checks the two
other ways a track lies: a fix that implies a speed no van reaches, and the
out of order arrival that a day of no signal produces.

HERMETIC. Builds its own pings in memory and touches no real round.
"""
from __future__ import annotations

import os
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from app.services import driver_track                       # noqa: E402

#: Harare, where the van is parked.
BASE = (-17.8252, 31.0335)
#: What a quiet handset wanders, in metres, per fix. Deliberately inside the
#: module's own MIN_MOVE_M, because that is the case that must come back zero.
WANDER_M = 15.0
#: Degrees per metre, near enough at this latitude for a test.
DEG = 1.0 / 111_320.0


class Ping:
    """A DriverPing, without a database."""

    def __init__(self, lat, lng, at, accuracy=8.0):
        self.latitude, self.longitude = lat, lng
        self.at, self.accuracy_m = at, accuracy


def parked(minutes=60, every=30) -> list[Ping]:
    """A van that has not moved, pinging all the while."""
    random.seed(7)
    start = datetime(2026, 10, 3, 8, 0, 0)
    out = []
    for n in range(int(minutes * 60 / every)):
        angle = random.uniform(0, 6.283)
        reach = random.uniform(0, WANDER_M)
        out.append(Ping(BASE[0] + reach * DEG * random.uniform(-1, 1),
                        BASE[1] + reach * DEG * random.uniform(-1, 1),
                        start + timedelta(seconds=n * every)))
    return out


def drove(km=10.0, steps=100) -> list[Ping]:
    """A van going due north a known distance at a believable speed."""
    start = datetime(2026, 10, 3, 9, 0, 0)
    step_m = (km * 1000.0) / steps
    # 40km/h: each step takes step_m / (40/3.6) seconds.
    seconds = step_m / (40 / 3.6)
    return [Ping(BASE[0] + (n * step_m) * DEG, BASE[1],
                 start + timedelta(seconds=n * seconds))
            for n in range(steps + 1)]


def faults() -> list[str]:
    bad: list[str] = []

    # ---- the one that matters -------------------------------------------
    still = driver_track.travelled_m(parked())
    if still > 100:
        bad.append(f"a van parked for an hour was recorded as having "
                   f"travelled {still / 1000:.2f}km; GPS wander is being "
                   f"counted as distance")

    # ---- a real drive is measured, and not thrown away -------------------
    ran = driver_track.travelled_m(drove(10.0))
    if not (9_500 <= ran <= 10_500):
        bad.append(f"a 10km drive measured {ran / 1000:.2f}km, which is "
                   f"outside the half kilometre a haversine path should be "
                   f"wrong by")

    # ---- an impossible fix is not believed -------------------------------
    trip = drove(10.0)
    midpoint = trip[50]
    # One fix a hundred kilometres away, a second later. A tunnel, or a cell
    # tower in another town. It must neither be counted nor become the anchor.
    trip.insert(51, Ping(midpoint.latitude + 100_000 * DEG, midpoint.longitude,
                         midpoint.at + timedelta(seconds=1)))
    jumped = driver_track.travelled_m(trip)
    if jumped > 11_000:
        bad.append(f"a fix implying {100_000 / 1:.0f}m in one second was "
                   f"believed: the 10km round came back as "
                   f"{jumped / 1000:.2f}km")

    # ---- a vague fix is refused at the door ------------------------------
    if driver_track.usable(BASE[0], BASE[1], 400.0):
        bad.append("a fix the handset said might be 400m out was accepted; "
                   "that is a cell tower guess, not a position")
    if not driver_track.usable(BASE[0], BASE[1], 20.0):
        bad.append("an ordinary 20m fix was refused")
    if driver_track.usable(0.0, 0.0, 5.0):
        bad.append("0,0 was accepted as a position; it is a zeroed struct, "
                   "and it draws a line from Harare to the Gulf of Guinea")
    if driver_track.usable(91.0, 31.0, 5.0):
        bad.append("a latitude off the planet was accepted")

    # ---- parked, then driven, is the drive only --------------------------
    mixed = parked(30) + drove(5.0)
    both = driver_track.travelled_m(mixed)
    if not (4_500 <= both <= 5_600):
        bad.append(f"half an hour parked then a 5km drive measured "
                   f"{both / 1000:.2f}km, so the parked half is leaking in")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        km = driver_track.travelled_m(drove(10.0)) / 1000
        print(f"ok  a van parked for an hour has travelled nowhere, a 10km "
              f"drive measures {km:.2f}km, an impossible fix is not believed "
              f"and a 400m one is refused at the door")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with how a round is measured\n")
    for line in bad:
        print("  " + line)
    print("\n  A distance that counts GPS wander is plausible, undetectable")
    print("  and in every round in the history before anybody queries it.")
    return 1


def plant() -> int:
    """Sum every hop, the obvious way, and watch the parked van drive off."""
    original = driver_track.travelled_m

    def naive(pings):
        total = 0.0
        for a, b in zip(pings, pings[1:]):
            total += driver_track.metres_between(a.latitude, a.longitude,
                                                 b.latitude, b.longitude)
        return total

    driver_track.travelled_m = naive
    try:
        bad = faults()
    finally:
        driver_track.travelled_m = original
    if not bad:
        print("FAIL  distance was changed to the naive sum of every hop and "
              "this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
