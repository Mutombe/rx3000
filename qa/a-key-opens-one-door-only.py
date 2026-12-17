# -*- coding: utf-8 -*-
"""One app, four credentials, and not one of them opens another's door.

WHY THIS GUARD EXISTS

The app grew from one door to four in a single change. A patient proves a
number with four digits; a driver proves a number with four digits; the counter
scanner claims a pairing code; dispensary staff sign in with the username and
password they use on the real screens. Four tokens now travel in the same
`Authorization` header to the same host, and the ONLY thing keeping them apart
is that each route asks for the one it needs.

That is a correct design and an invisible one. Nothing about a route's shape
says which credential it takes, so the mistake this is built to catch is not a
clever attack: it is a dependency swapped for a more convenient one by somebody
adding a feature, which will work perfectly for every caller and quietly hand a
driver a patient's record.

WHAT IT PROVES, EACH WAY ROUND

  A driver's token is refused by the patient's record.
  A patient's token is refused by the driver's round.
  A patient's token is refused by the dispensary's own reports.
  A staff password token is refused by the patient's record.

And the positive half, because a door that refuses everybody is also wrong: the
driver's own number and code open the driver's own round, and the pass minted at
the same moment satisfies the portal's code gate without the driver typing the
same four digits twice.

Run in process against a TestClient for the reason every guard here gives: a
dev server serving code from two minutes ago has cost this project mornings.
"""
from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from sqlalchemy import create_engine                        # noqa: E402
from sqlalchemy.orm import sessionmaker                     # noqa: E402
from sqlalchemy.pool import StaticPool                      # noqa: E402

from app import auth, tenancy                               # noqa: E402
from app.database import Base, get_db                       # noqa: E402
from app.models import (Branch, Driver, Patient,             # noqa: E402
                        Pharmacy, User)
from app.services import at_the_counter, portal_pins        # noqa: E402
from app.services import portal_tokens, terminals           # noqa: E402

PATIENT_PHONE = "0772 123 456"
PATIENT_CODE = "7193"
DRIVER_PHONE = "0771 555 222"
DRIVER_CODE = "4826"
STAFF_USER = "tendai"
STAFF_PASS = "a-password-nobody-guesses-1"


def a_world():
    """A pharmacy with a patient, a driver and a member of staff."""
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
                      address="12 King George Road", city="Harare"))
        patient = Patient(pharmacy_id=shop.id, first_name="Nomsa",
                          last_name="Khumalo", phone="+263772123456")
        driver = Driver(pharmacy_id=shop.id, full_name="Tapiwa Moyo",
                        phone="+263771555222", active=True,
                        licence_expiry=date.today() + timedelta(days=365))
        #: A MANAGER, AND THE ROLE IS NOT ARBITRARY ANY MORE.
        #:
        #: This was a pharmacist, chosen when the guard only needed "some real
        #: staff session". The control at the bottom then asks this token for
        #: /api/reports/command-centre and insists on a 200, which is what
        #: stops every refusal above being true for the boring reason that the
        #: endpoint refuses everybody.
        #:
        #: The Command Centre is now gated on `reports.money` - admin, manager
        #: and accountant - because a cashier signing in was being handed the
        #: whole business. So a pharmacist is refused it on purpose, and the
        #: positive control has to be somebody the screen is actually for, or
        #: it stops proving anything. See
        #: `the-command-centre-is-for-whoever-runs-the-shop`.
        staff = User(pharmacy_id=shop.id, username=STAFF_USER,
                     full_name="Tendai Zuze", role="manager", active=True,
                     password_hash=auth.hash_password(STAFF_PASS))
        db.add_all([patient, driver, staff])
        db.commit()
        portal_pins.issue(db, patient, PATIENT_CODE)
        portal_pins.issue(db, driver, DRIVER_CODE)
    return db, shop.id


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app

    bad: list[str] = []
    db, shop_id = a_world()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        # ---- each door opens for its own person --------------------------
        r = client.post("/api/app/session",
                        json={"phone": PATIENT_PHONE, "code": PATIENT_CODE})
        if r.status_code != 200:
            return [f"the patient's own code answered {r.status_code}: "
                    f"{r.text[:140]}"]
        patient_token = r.json()["token"]

        r = client.post("/api/app/driver/session",
                        json={"phone": DRIVER_PHONE, "code": DRIVER_CODE})
        if r.status_code != 200:
            return bad + [f"the driver's own code answered {r.status_code}: "
                          f"{r.text[:140]}"]
        got = r.json()
        driver_token, driver_pass = got["token"], got["pass"]
        if got.get("driver") != "Tapiwa Moyo":
            bad.append(f"the driver door named {got.get('driver')!r}")

        r = client.post("/api/auth/login",
                        json={"username": STAFF_USER, "password": STAFF_PASS})
        if r.status_code != 200:
            return bad + [f"staff login answered {r.status_code}: "
                          f"{r.text[:140]}"]
        staff_token = r.json()["access_token"]

        # ---- the driver's round opens, with the pass from the same door ---
        # The pass is the point: the portal gate asks for the four digits
        # separately because a link can be forwarded without them, and typing
        # them at this door IS that proof.
        r = client.get(f"/api/portal/driver/{driver_token}",
                       headers={"X-Portal-Pass": driver_pass})
        if r.status_code != 200:
            bad.append(f"the driver's round answered {r.status_code} to the "
                       f"pass minted at the same moment as the token: "
                       f"{r.text[:140]}  --  the driver would be asked for "
                       f"the same four digits twice and the second time there "
                       f"is nothing to type them into")
        locked = client.get(f"/api/portal/driver/{driver_token}")
        if locked.status_code == 200:
            bad.append("the driver's round opened with NO code at all, so a "
                       "forwarded token is enough")

        # And the MAP, which is the route the app actually calls: the round
        # screen draws the line and the drops off this one, and a screen that
        # 401s on its own first read is a screen that looks broken.
        r = client.get(f"/api/portal/driver/{driver_token}/map",
                       headers={"X-Portal-Pass": driver_pass})
        if r.status_code != 200:
            bad.append(f"the driver's MAP answered {r.status_code} to the "
                       f"driver's own pass: {r.text[:140]}  --  this is the "
                       f"route the app's round screen reads")
        if client.get(f"/api/portal/driver/{driver_token}/map"
                      ).status_code == 200:
            bad.append("the driver's map opened with no code at all")

        # ---- and now the crossings, each way round -----------------------
        def as_(who: str) -> dict:
            return {"Authorization": f"Bearer {who}"}

        crossings = [
            ("a driver's token", driver_token, "/api/app/me",
             "the patient's own record"),
            ("a staff password token", staff_token, "/api/app/me",
             "the patient's own record"),
            ("the driver's PASS", driver_pass, "/api/app/me",
             "the patient's own record"),
            ("a patient's token", patient_token,
             "/api/reports/command-centre", "the dispensary's own figures"),
            ("a driver's token", driver_token,
             "/api/reports/command-centre", "the dispensary's own figures"),
        ]
        for named, token, path, what in crossings:
            r = client.get(path, headers=as_(token))
            if r.status_code not in (401, 403):
                bad.append(f"{named} was accepted by {what} ({path}): "
                           f"{r.status_code}")

        # The driver's round, asked for with a patient's token in the URL's
        # place. A patient session is not a driver link and must not read as
        # one.
        r = client.get(f"/api/portal/driver/{patient_token}",
                       headers={"X-Portal-Pass": driver_pass})
        if r.status_code == 200:
            bad.append("a patient's session token opened a driver's round")

        # And the other half of the driver's gate: the right token with
        # somebody else's pass.
        r = client.get(f"/api/portal/driver/{driver_token}",
                       headers={"X-Portal-Pass": patient_token})
        if r.status_code == 200:
            bad.append("a driver's round was unlocked by a pass that was not "
                       "a pass")

        # ---- the two newest credentials, both of which travel in headers -
        #
        # A till now sends `X-Actor` (who is standing at the keyboard) and
        # `X-Terminal` (which machine this is). Both are `portal_tokens` with
        # the kind inside the signature, exactly as the patient and driver
        # links are, so they join this guard rather than getting a fourth
        # token guard of their own.
        #
        # The crossing that matters most is an actor token in `Authorization`.
        # It is a signed statement naming a staff user, minted for four
        # digits, and if the bearer path ever read it as a session then four
        # digits would buy a twelve-hour credential with full branch scope -
        # which is precisely the trade `services/at_the_counter` refuses to
        # make, and says so in its own docstring.
        with tenancy.unscoped():
            staff_row = (db.query(User)
                         .filter(User.username == STAFF_USER).first())
        actor_token = portal_tokens.issue(kind=at_the_counter.KIND,
                                          subject_id=staff_row.id,
                                          ttl=at_the_counter.BACKSTOP_SECONDS)
        terminal_token = portal_tokens.issue(kind=terminals.TOKEN_KIND,
                                             subject_id=1, ttl=3600)

        for named, token in (("an actor token", actor_token),
                             ("a terminal token", terminal_token)):
            r = client.get("/api/reports/command-centre", headers=as_(token))
            if r.status_code not in (401, 403):
                bad.append(
                    f"{named} was accepted as a SESSION by the dispensary's "
                    f"own figures ({r.status_code}). Four digits would then "
                    f"buy a twelve-hour credential with full branch scope, "
                    f"which is the one thing this mechanism exists not to do")
            r = client.get("/api/app/me", headers=as_(token))
            if r.status_code not in (401, 403):
                bad.append(f"{named} was accepted by the patient's own "
                           f"record ({r.status_code})")

        # A TERMINAL IS NOT A PERSON, AND A PERSON IS NOT A MACHINE.
        #
        # Each of these is a header one line away from the other in `api.ts`,
        # so a copy-and-paste is the likely way they get crossed - and nothing
        # would fail, because both are validly signed by this deployment.
        for named, token in (("an actor token", actor_token),
                             ("a patient's token", patient_token),
                             ("the driver's PASS", driver_pass)):
            r = client.get("/api/terminals/me", headers={"X-Terminal": token})
            if r.status_code == 200 and r.json().get("enrolled"):
                bad.append(
                    f"{named} was honoured as a TERMINAL. A four-digit code "
                    f"is only safe because it is worth nothing away from the "
                    f"counter, and that claim rests entirely on which tokens "
                    f"count as a machine")

        for named, token in (("a terminal token", terminal_token),
                             ("a patient's token", patient_token)):
            r = client.post("/api/stock-takes", json={},
                            headers={**as_(staff_token), "X-Actor": token})
            # The actor path refuses with its own header, which is how this
            # tells a refused ACTOR from a refused capability. A 200 here
            # would mean something was recorded against whoever that token
            # happened to name.
            if r.status_code == 200 or "X-Actor-Stale" not in r.headers:
                bad.append(
                    f"{named} was not refused as an actor on a write "
                    f"({r.status_code}). An actor names whoever a record is "
                    f"written against, so a token of another kind reading as "
                    f"one puts the wrong person in the trail - confidently, "
                    f"and invisibly from the screen")

        # ---- the patient's own still works, which is the control ----------
        r = client.get("/api/app/me", headers=as_(patient_token))
        if r.status_code != 200:
            bad.append(f"the patient's own token stopped working: "
                       f"{r.status_code}")
        r = client.get("/api/reports/command-centre", headers=as_(staff_token))
        if r.status_code != 200:
            bad.append(f"the staff token could not read the figures the app's "
                       f"own glance screen shows: {r.status_code} "
                       f"{r.text[:120]}")
    finally:
        app.dependency_overrides.clear()
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  six credentials travel in headers and each opens one "
              "door: a driver and a member of staff are both refused the "
              "patient's record, a patient is refused the driver's round and "
              "the dispensary's figures, the driver's own pass is the one "
              "that unlocks the round, and neither an actor nor a terminal "
              "reads as a session, as each other, or as a machine")
        return 0
    print(f"\nFAIL  {len(bad)} crossing(s) between the app's doors\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Let the patient's record take any token that reads at all.

    The mistake is not an attack. It is `portal_tokens.read(token)` written
    without `expect=`, which is the shorter call, works for every honest
    caller, and hands a driver somebody's prescriptions.
    """
    import base64
    import json

    from app.services import portal_tokens
    original = portal_tokens.read

    def forgiving(token, *, expect):
        # Accept whatever kind the token says it is, which is what dropping
        # the check amounts to: the signature still verifies, the expiry is
        # still honoured, and a driver's token now reads as a patient's.
        try:
            encoded = token.split(".", 1)[0]
            padded = encoded + "=" * (-len(encoded) % 4)
            says = json.loads(base64.urlsafe_b64decode(padded))["k"]
        except Exception:                                   # noqa: BLE001
            says = expect
        return original(token, expect=says)

    portal_tokens.read = forgiving
    try:
        bad = faults()
    finally:
        portal_tokens.read = original
    if not bad:
        print("FAIL  the kind check was dropped from the token reader and "
              "this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
