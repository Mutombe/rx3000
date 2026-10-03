# -*- coding: utf-8 -*-
"""A person with a handset can sign in, find their pharmacy and see their care.

WHAT THIS IS FOR

`an-account-sees-only-what-it-linked.py` proves the dangerous property: that
an account reaches nothing it has not linked. This proves the ordinary one,
which is that the whole path actually works end to end through the real HTTP
stack: a code is texted, the code signs you in, the token is accepted, the
pharmacy holding your number is offered, linking it works, and the record that
comes back is yours.

Run in process against a TestClient rather than a live server, because a dev
server serving code from two minutes ago has cost this project more than one
morning, and a guard that passes against stale code is worse than no guard.

The SMS gateway is not configured in development, so `messaging` logs the code
instead of sending it. This reads the code out of the database the only way
anything can, which is by setting a known one first: nothing can read a code
back out, which is the point of hashing it.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from sqlalchemy import create_engine                        # noqa: E402
from sqlalchemy.orm import sessionmaker                     # noqa: E402
from sqlalchemy.pool import StaticPool                      # noqa: E402

from app import tenancy                                     # noqa: E402
from app.database import Base, get_db                       # noqa: E402
from app.models import Branch, Patient, Pharmacy            # noqa: E402
from app.services import app_otp, pins                      # noqa: E402

PHONE = "0772 123 456"
CODE = "314159"


def a_world():
    """A pharmacy with one branch and one patient, in memory."""
    # One connection, shared. TestClient serves the request on its own
    # thread, and the default for in-memory SQLite is a fresh (empty)
    # database per connection plus a refusal to cross threads at all.
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    tenancy.install(Session)
    db = Session()
    tenancy.stamp(db)
    with tenancy.unscoped():
        shop = Pharmacy(name="Alpha Pharmacy")
        db.add(shop)
        db.commit()
        db.add(Branch(pharmacy_id=shop.id, code="AVN", name="Avondale",
                      address="12 King George Road", city="Harare",
                      latitude=-17.8019, longitude=31.0353))
        db.add(Patient(pharmacy_id=shop.id, first_name="Nomsa",
                       last_name="Khumalo", phone="+263772123456"))
        db.commit()
    return db, Session, shop.id


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app
    from app.models import PatientAccount

    bad: list[str] = []
    db, Session, shop_id = a_world()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        # ---- the directory is public and carries no patient --------------
        r = client.get("/api/app/pharmacies")
        if r.status_code != 200:
            return [f"the pharmacy directory answered {r.status_code}"]
        shops = r.json()["pharmacies"]
        if not shops or shops[0]["name"] != "Alpha Pharmacy":
            bad.append(f"the directory did not list the pharmacy: {shops}")
        if "Khumalo" in r.text:
            bad.append("the PUBLIC pharmacy directory carried a patient name")
        if not shops[0]["branches"] or shops[0]["branches"][0]["latitude"] is None:
            bad.append("the directory gave no branch coordinates, so the app "
                       "cannot offer the nearest branch")

        # ---- asking for a code says nothing about who exists -------------
        known = client.post("/api/app/otp", json={"phone": PHONE})
        unknown = client.post("/api/app/otp", json={"phone": "0771000999"})
        if known.status_code != 200 or unknown.status_code != 200:
            bad.append(f"asking for a code answered {known.status_code} for a "
                       f"known number and {unknown.status_code} for an "
                       f"unknown one; they must be the same")
        if known.json() != unknown.json():
            bad.append("the sign in screen tells a stranger whether a number "
                       "is on a pharmacy's books")

        rubbish = client.post("/api/app/otp", json={"phone": "0242701234"})
        if rubbish.status_code != 400:
            bad.append("a landline was accepted, so the code goes nowhere")

        # ---- a known code signs in ---------------------------------------
        account = (db.query(PatientAccount)
                   .filter(PatientAccount.phone == "+263772123456").first())
        if account is None:
            return bad + ["asking for a code created no account"]
        account.otp_hash = pins.hash_pin(CODE)
        account.otp_expires_at = datetime.utcnow() + __import__(
            "datetime").timedelta(minutes=app_otp.TTL_MINUTES)
        account.otp_failed = 0
        db.commit()

        wrong = client.post("/api/app/session",
                            json={"phone": PHONE, "code": "000000"})
        if wrong.status_code != 400:
            bad.append("a wrong code was accepted")

        account.otp_hash = pins.hash_pin(CODE)
        db.commit()
        r = client.post("/api/app/session", json={"phone": PHONE,
                                                  "code": CODE})
        if r.status_code != 200:
            return bad + [f"the right code answered {r.status_code}: {r.text[:120]}"]
        token = r.json()["token"]
        auth = {"Authorization": f"Bearer {token}"}

        again = client.post("/api/app/session", json={"phone": PHONE,
                                                      "code": CODE})
        if again.status_code == 200:
            bad.append("the same code signed in twice; a one time code that "
                       "still works is a password with a short name")

        # ---- no token, no record -----------------------------------------
        if client.get("/api/app/me").status_code != 401:
            bad.append("the record was served without a session")
        if client.get("/api/app/me",
                      headers={"Authorization": "Bearer rubbish"}
                      ).status_code != 401:
            bad.append("a forged token was accepted")

        # ---- discovery, then linking -------------------------------------
        r = client.get("/api/app/pharmacies/holding", headers=auth)
        held = r.json()["pharmacies"]
        if len(held) != 1 or held[0]["pharmacy_id"] != shop_id:
            bad.append(f"discovery should offer the one pharmacy, gave {held}")

        if client.get("/api/app/me", headers=auth).json()["pharmacies"]:
            bad.append("the record showed a pharmacy before anything was "
                       "linked")

        r = client.post("/api/app/links", json={"pharmacy_id": shop_id},
                        headers=auth)
        if r.status_code != 200 or r.json().get("linked") != 1:
            bad.append(f"linking answered {r.status_code}: {r.text[:120]}")

        nowhere = client.post("/api/app/links", json={"pharmacy_id": 9999},
                              headers=auth)
        if nowhere.status_code != 404:
            bad.append("linking a pharmacy that does not hold this number "
                       f"answered {nowhere.status_code}, not 404")

        # ---- and the record comes back ------------------------------------
        r = client.get("/api/app/me", headers=auth)
        if r.status_code != 200:
            return bad + [f"the record answered {r.status_code}: {r.text[:160]}"]
        shown = r.json()["pharmacies"]
        if len(shown) != 1:
            bad.append(f"the record should show one pharmacy, showed "
                       f"{len(shown)}")
        elif "record" not in shown[0]:
            bad.append(f"the pharmacy came back without a record: "
                       f"{list(shown[0])}")
        else:
            for want in ("scripts", "history", "allergies"):
                if want not in shown[0]["record"]:
                    bad.append(f"the record is missing {want!r}, which the "
                               f"web portal already returns")

        # ---- unlinking takes it away --------------------------------------
        link_id = client.get("/api/app/links",
                             headers=auth).json()["links"][0]["id"]
        if client.delete(f"/api/app/links/{link_id}",
                         headers=auth).status_code != 200:
            bad.append("unlinking failed")
        if client.get("/api/app/me", headers=auth).json()["pharmacies"]:
            bad.append("an unlinked pharmacy still showed its record")
    finally:
        app.dependency_overrides.clear()
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a patient signs in with a texted code, is offered the "
              "pharmacy holding their number, links it and gets their own "
              "scripts, history and allergies back; without a session, a "
              "forged token or a link, they get nothing")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with the patient app sign in\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Let a spent code work again, which is the easy one to get wrong."""
    original = app_otp.check

    def forgiving(db, account, code):
        original(db, account, code)
        # Put the code back, the way a refactor that "tidied up" the clearing
        # of state would. Everything still passes by hand.
        account.otp_hash = pins.hash_pin(code)
        from datetime import timedelta
        account.otp_expires_at = datetime.utcnow() + timedelta(minutes=10)
        db.commit()

    app_otp.check = forgiving
    try:
        bad = faults()
    finally:
        app_otp.check = original
    if not bad:
        print("FAIL  a one time code was made reusable and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
