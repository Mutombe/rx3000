# -*- coding: utf-8 -*-
"""A person with a handset can sign in, find their pharmacy and see their care.

WHAT THIS IS FOR

`an-account-sees-only-what-it-linked.py` proves the dangerous property: that
an account reaches nothing it has not linked. This proves the ordinary one,
which is that the whole path actually works end to end through the real HTTP
stack: the four digits the pharmacy gave somebody sign them in, the sign in
links that pharmacy, the token is accepted, the second pharmacy can be added,
and the record that comes back is theirs.

THE WORLD HERE HAS TWO PHARMACIES ON PURPOSE, both holding the same phone
number with a DIFFERENT code each. That is the case the old door got wrong and
the case this guard exists for.

A phone number is not one patient row. Verifying and counting a failure in the
same breath, which is what one subject behind a portal link can afford, means
that typing Alpha's code counts a wrong try at Beta: after five honest sign ins
the patient is locked out of Beta by the system, for being right. So the door
asks every candidate before it counts anything, and the planted fault below is
exactly that mistake put back.

Run in process against a TestClient rather than a live server, because a dev
server serving code from two minutes ago has cost this project more than one
morning, and a guard that passes against stale code is worse than no guard.

Nothing reads a code back out of the database, which is the point of hashing
it, so the codes are SET here with the same function the counter screen uses.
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
from app.models import Branch, Patient, Pharmacy            # noqa: E402
from app.services import app_door, portal_pins              # noqa: E402

PHONE = "0772 123 456"
#: Alpha's code and Beta's. Neither is a weak one, because `portal_pins`
#: refuses those and the guard should not be testing a refusal by accident.
ALPHA_CODE = "7193"
BETA_CODE = "4826"
#: A number no row carries. Its refusal must be word for word the refusal a
#: known number with a wrong code gets.
STRANGER = "0771 000 999"


def a_world():
    """Two pharmacies, both with the same patient's number, in memory."""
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
        alpha = Pharmacy(name="Alpha Pharmacy")
        beta = Pharmacy(name="Beta Pharmacy")
        db.add_all([alpha, beta])
        db.commit()
        db.add(Branch(pharmacy_id=alpha.id, code="AVN", name="Avondale",
                      address="12 King George Road", city="Harare",
                      latitude=-17.8019, longitude=31.0353))
        db.add(Branch(pharmacy_id=beta.id, code="BOR", name="Borrowdale",
                      address="4 Whitwell Road", city="Harare",
                      latitude=-17.7421, longitude=31.0968))
        at_alpha = Patient(pharmacy_id=alpha.id, first_name="Nomsa",
                           last_name="Khumalo", phone="+263772123456")
        at_beta = Patient(pharmacy_id=beta.id, first_name="N",
                          last_name="Khumalo", phone="0772123456")
        db.add_all([at_alpha, at_beta])
        db.commit()
        portal_pins.issue(db, at_alpha, ALPHA_CODE)
        portal_pins.issue(db, at_beta, BETA_CODE)
    return db, Session, alpha.id, beta.id


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app
    from app.models import PatientAccount, PatientLink

    bad: list[str] = []
    db, Session, alpha_id, beta_id = a_world()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        # ---- the directory is public and carries no patient --------------
        r = client.get("/api/app/pharmacies")
        if r.status_code != 200:
            return [f"the pharmacy directory answered {r.status_code}"]
        shops = r.json()["pharmacies"]
        if len(shops) != 2:
            bad.append(f"the directory should list both pharmacies: {shops}")
        if "Khumalo" in r.text:
            bad.append("the PUBLIC pharmacy directory carried a patient name")
        if not shops or not shops[0]["branches"] or \
                shops[0]["branches"][0]["latitude"] is None:
            bad.append("the directory gave no branch coordinates, so the app "
                       "cannot offer the nearest branch")

        # ---- the door says nothing about who exists ----------------------
        wrong = client.post("/api/app/session",
                            json={"phone": PHONE, "code": "1092"})
        stranger = client.post("/api/app/session",
                               json={"phone": STRANGER, "code": "1092"})
        if wrong.status_code != 400 or stranger.status_code != 400:
            bad.append(f"a wrong code answered {wrong.status_code} and an "
                       f"unknown number {stranger.status_code}; a wrong code "
                       f"must be refused and both must look the same")
        if wrong.json() == stranger.json():
            pass
        else:
            bad.append("the sign in screen tells a stranger whether a number "
                       f"is on a pharmacy's books: {wrong.text[:80]} versus "
                       f"{stranger.text[:80]}")

        landline = client.post("/api/app/session",
                               json={"phone": "0242701234", "code": ALPHA_CODE})
        if landline.status_code != 400:
            bad.append("a landline was accepted as a mobile number")

        # ---- Alpha's code signs in, and links Alpha ----------------------
        r = client.post("/api/app/session",
                        json={"phone": PHONE, "code": ALPHA_CODE})
        if r.status_code != 200:
            return bad + [f"Alpha's own code answered {r.status_code}: "
                          f"{r.text[:160]}"]
        body = r.json()
        token = body["token"]
        auth = {"Authorization": f"Bearer {token}"}
        if body.get("linked_now") != 1 or body.get("linked") != 1:
            bad.append(f"signing in with a pharmacy's code should link that "
                       f"pharmacy and only it: {body}")

        account = (db.query(PatientAccount)
                   .filter(PatientAccount.phone == "+263772123456").first())
        if account is None or not account.usable:
            return bad + ["signing in left no usable account"]
        proofs = {l.pharmacy_id: l.proved_by
                  for l in db.query(PatientLink).all()}
        if proofs.get(alpha_id) != "code":
            bad.append(f"the link Alpha's code made is recorded as "
                       f"{proofs.get(alpha_id)!r}, not 'code'")
        if beta_id in proofs:
            bad.append("typing Alpha's code linked Beta as well, which is a "
                       "record the patient never proved")

        # ---- AND THE CODE IS NOT SPENT, which is the whole design --------
        # It is the four digits the pharmacy issued, not a one time code. A
        # patient opening the app next month types the same ones.
        for attempt in range(2, 5):
            again = client.post("/api/app/session",
                                json={"phone": PHONE, "code": ALPHA_CODE})
            if again.status_code != 200:
                bad.append(f"sign in number {attempt} with the same code "
                           f"answered {again.status_code}; the pharmacy's "
                           f"code is a standing credential, not an OTP")
                break

        # ---- AND BETA IS NOT LOCKED OUT BY ANY OF THAT --------------------
        # The guard's reason for existing. Four sign ins at Alpha; Beta's
        # lockout is five wrong tries.
        r = client.post("/api/app/session",
                        json={"phone": PHONE, "code": BETA_CODE})
        if r.status_code != 200:
            bad.append(f"after signing in at Alpha, Beta's own code answered "
                       f"{r.status_code}: {r.text[:160]}  --  a patient is "
                       f"locked out of one pharmacy for signing in at another")
        elif r.json().get("linked_now") != 1:
            bad.append(f"Beta's code should have linked Beta: {r.json()}")

        # ---- no token, no record -----------------------------------------
        if client.get("/api/app/me").status_code != 401:
            bad.append("the record was served without a session")
        if client.get("/api/app/me",
                      headers={"Authorization": "Bearer rubbish"}
                      ).status_code != 401:
            bad.append("a forged token was accepted")

        # ---- the record comes back, for both -----------------------------
        r = client.get("/api/app/me", headers=auth)
        if r.status_code != 200:
            return bad + [f"the record answered {r.status_code}: {r.text[:160]}"]
        shown = r.json()["pharmacies"]
        if len(shown) != 2:
            bad.append(f"the record should show both pharmacies, showed "
                       f"{len(shown)}")
        elif "record" not in shown[0]:
            bad.append(f"the pharmacy came back without a record: "
                       f"{list(shown[0])}")
        else:
            for want in ("scripts", "history", "allergies"):
                if want not in shown[0]["record"]:
                    bad.append(f"the record is missing {want!r}, which the "
                               f"web portal already returns")

        # ---- discovery still works, and adding by phone is the weaker way -
        r = client.get("/api/app/pharmacies/holding", headers=auth)
        held = r.json()["pharmacies"]
        if len(held) != 2:
            bad.append(f"discovery should offer both pharmacies, gave {held}")

        # ---- unlinking takes it away, and re-adding is recorded weaker ----
        link_id = client.get("/api/app/links",
                             headers=auth).json()["links"][0]["id"]
        if client.delete(f"/api/app/links/{link_id}",
                         headers=auth).status_code != 200:
            bad.append("unlinking failed")
        after = client.get("/api/app/me", headers=auth).json()["pharmacies"]
        if len(after) != 1:
            bad.append(f"an unlinked pharmacy still showed its record: "
                       f"{len(after)} left")

        r = client.post("/api/app/links", json={"pharmacy_id": alpha_id},
                        headers=auth)
        if r.status_code != 200 or r.json().get("linked") != 1:
            bad.append(f"adding a pharmacy back answered {r.status_code}: "
                       f"{r.text[:120]}")
        else:
            back = (db.query(PatientLink)
                    .filter(PatientLink.pharmacy_id == alpha_id,
                            PatientLink.revoked_at.is_(None)).first())
            if back is not None and back.proved_by != "phone":
                bad.append(f"a link made from the pharmacies screen is "
                           f"recorded as {back.proved_by!r}; it was proved by "
                           f"the number alone and must say so")

        nowhere = client.post("/api/app/links", json={"pharmacy_id": 9999},
                              headers=auth)
        if nowhere.status_code != 404:
            bad.append("linking a pharmacy that does not hold this number "
                       f"answered {nowhere.status_code}, not 404")
    finally:
        app.dependency_overrides.clear()
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a patient signs in with the four digits their pharmacy "
              "gave them, which links that pharmacy and no other, works again "
              "next month, and does not lock them out of a second pharmacy "
              "holding the same number; without a session, a forged token or "
              "a link they get nothing")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with the patient app sign in\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Count the failure before trying the others, which is the bug this
    door was built to avoid: it is what `portal_pins.check` does, and reaching
    for it here is the obvious and wrong simplification."""
    original = app_door.open_up

    def one_at_a_time(db, candidates, code):
        # Verify and count in the same breath, per candidate, exactly as a
        # portal link can afford to. Every single sign in still works.
        opened = []
        for row in candidates:
            try:
                portal_pins.check(db, row, code)
                opened.append(row)
            except portal_pins.PortalPinError:
                continue
        if not opened:
            raise app_door.Refused(app_door.NOTHING)
        return opened

    app_door.open_up = one_at_a_time
    try:
        bad = faults()
    finally:
        app_door.open_up = original
    if not bad:
        print("FAIL  a wrong try was counted against every pharmacy holding "
              "the number and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
