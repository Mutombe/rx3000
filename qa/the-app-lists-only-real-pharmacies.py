# -*- coding: utf-8 -*-
"""The patient app's pharmacy list has no scaffolding in it.

WHY THIS NEEDS GUARDING

The estate is not only shops. It carries demonstration tenants, which get
renamed and deactivated when a demo is abandoned, and it carries pharmacies
left behind by the guards themselves, which create one, prove something and
exit. On this machine there are eleven of those.

None of that is visible from inside the application, because every staff
screen is scoped to one pharmacy and therefore never sees another. The patient
app's directory is the ONLY screen in the product that lists the estate, so it
is the only place the mess shows, and it shows to the only people who are not
paid to understand it. The first version offered a patient:

    RX5000 Demonstration Pharmacy (abandoned 2026-09-20 1704)
    Leak Sweep (test fixture)
    Backup Probe 946810

among the two real ones.

THE RULE, AND WHY IT IS NOT A LIST OF NAMES

A pharmacy appears if it is active and has an active branch WITH AN ADDRESS.
That is the directory's own question rather than a filter bolted on: the
screen exists to tell somebody where to go, and a branch nobody can be sent to
is not an entry. A fixture invented next year is already excluded, because
nobody writes a street address into a test fixture.

A registration number looked like the better test and was not: the client's
own pharmacy has not filled one in, so it would have hidden the one real
customer and kept nothing out. Measured before choosing, not after.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from sqlalchemy import create_engine                        # noqa: E402
from sqlalchemy.orm import sessionmaker                     # noqa: E402
from sqlalchemy.pool import StaticPool                      # noqa: E402

from app import tenancy                                     # noqa: E402
from app.database import Base, get_db                       # noqa: E402
from app.models import Branch, Pharmacy                     # noqa: E402

#: What the estate actually looks like: two shops and the litter around them.
ESTATE = [
    # name,                       active, branch address
    ("Care Xpress Pharmacies",      True,  "Chinamano Corner, Harare"),
    ("Mbare Community Pharmacy",    True,  "1 Chaminuka Road, Mbare"),
    ("RX5000 Demonstration Pharmacy (abandoned 2026-09-20 1704)",
                                    False, ""),
    ("Leak Sweep (test fixture)",   True,  ""),
    ("Backup Probe 946810",         True,  ""),
    ("Probe2 946755",               True,  ""),
    ("Closed Chemists",             True,  "9 Samora Machel"),   # branch shut
]

REAL = {"Care Xpress Pharmacies", "Mbare Community Pharmacy"}


def a_world():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    tenancy.install(Session)
    db = Session()
    tenancy.stamp(db)
    with tenancy.unscoped():
        for n, (name, active, address) in enumerate(ESTATE):
            shop = Pharmacy(name=name, active=active)
            db.add(shop)
            db.commit()
            db.add(Branch(pharmacy_id=shop.id, code=f"B{n}", name="Main",
                          address=address, city="Harare",
                          # The last one is a company still trading whose only
                          # branch has shut. It has an address and must still
                          # not be offered.
                          active=(name != "Closed Chemists")))
            db.commit()
    return db


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app

    bad: list[str] = []
    db = a_world()
    app.dependency_overrides[get_db] = lambda: db
    try:
        shown = {s["name"] for s in
                 TestClient(app).get("/api/app/pharmacies").json()["pharmacies"]}
    finally:
        app.dependency_overrides.clear()

    for name in REAL:
        if name not in shown:
            bad.append(f"{name!r} is a real pharmacy and was not listed")
    for name in shown - REAL:
        bad.append(f"{name!r} was offered to a patient; it has no branch "
                   f"anybody could be sent to")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print(f"ok  the patient app lists the {len(REAL)} pharmacies somebody "
              f"could walk into, and none of the demonstration tenants, test "
              f"fixtures or shut branches around them")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with the pharmacy list\n")
    for line in bad:
        print("  " + line)
    print("\n  This is the only screen in the product that lists the estate,")
    print("  and the only people who see it are the ones outside the shop.")
    return 1


def plant() -> int:
    """Count every branch as a door, which is what it did before."""
    from app.routers import app_router

    original = app_router.a_door
    app_router.a_door = lambda branch: True
    try:
        bad = faults()
    finally:
        app_router.a_door = original
    if not bad:
        print("FAIL  every branch was counted as a door and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
