# -*- coding: utf-8 -*-
"""A parcel going out tells the person it belongs to, and nobody else.

WHAT THIS IS FOR

The lock screen guard checks what a notification may SAY. This checks who it
goes TO, which is the other half and the one with a worse failure: telling the
wrong handset that a delivery is on its way is a disclosure that somebody is a
patient of a pharmacy at all, to a person who has no business knowing.

Three ways that happens, all of them quiet:

  THE LINK IS IGNORED. The notice goes to every account rather than the ones
  linked to that patient record. On a machine with one account it is
  identical, and it ships.

  THE PHARMACY IS IGNORED. A link is to ONE pharmacy's record of a person. An
  account linked at Beta being told about a dispatch from Alpha has learned
  that Alpha has them on its books, which it may not.

  A REVOKED LINK STILL FIRES. Somebody removes a pharmacy from their app and
  keeps being told about it.

HERMETIC. Builds its own world in memory and sends nothing: `push._post` is
replaced so the Expo endpoint is never called, which is also what makes the
tickets predictable.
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

from app import tenancy                                     # noqa: E402
from app.database import Base                               # noqa: E402
from app.models import Patient, Pharmacy                    # noqa: E402
from app.services import patient_app, push                  # noqa: E402


def a_world():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    tenancy.install(Session)
    db = Session()
    tenancy.stamp(db)
    with tenancy.unscoped():
        alpha, beta = Pharmacy(name="Alpha"), Pharmacy(name="Beta")
        db.add_all([alpha, beta])
        db.commit()
        mine_a = Patient(pharmacy_id=alpha.id, first_name="Nomsa",
                         last_name="Khumalo", phone="+263772123456")
        mine_b = Patient(pharmacy_id=beta.id, first_name="Nomsa",
                         last_name="Khumalo", phone="+263772123456")
        other = Patient(pharmacy_id=alpha.id, first_name="Tendai",
                        last_name="Moyo", phone="+263772987654")
        db.add_all([mine_a, mine_b, other])
        db.commit()
    return db, alpha.id, beta.id, mine_a.id, mine_b.id, other.id


def verified(db, phone):
    account = patient_app.account_for(db, phone)
    account.verified_at = datetime.utcnow()
    db.commit()
    return account


def faults() -> list[str]:
    bad: list[str] = []
    db, alpha, beta, mine_a, mine_b, other_id = a_world()

    me = verified(db, "+263772123456")
    them = verified(db, "+263772987654")

    # Every handset registered, so that anything reaching the wrong one shows.
    push.register(db, kind="account", subject_id=me.id,
                  token="ExponentPushToken[mine]", platform="android")
    push.register(db, kind="account", subject_id=them.id,
                  token="ExponentPushToken[theirs]", platform="android")

    # I am on Alpha's books and Beta's; they are on Alpha's.
    patient_app.claim(db, me, alpha)
    patient_app.claim(db, me, beta)
    patient_app.claim(db, them, alpha)

    # Nothing leaves the building. The tickets are all "ok", which is the
    # generous case: anything going astray will be counted.
    went: list[dict] = []
    original = push._post

    def pretend(messages):
        went.extend(messages)
        return [{"status": "ok"} for _ in messages]

    push._post = pretend
    try:
        # ---- Alpha dispatches MY parcel ---------------------------------
        went.clear()
        patient_app.tell_the_patient(db, patient_id=mine_a, pharmacy_id=alpha,
                                     notice="on_the_way")
        to = {m["to"] for m in went}
        if to != {"ExponentPushToken[mine]"}:
            bad.append(f"Alpha dispatching my parcel reached {to or 'nobody'}, "
                       f"not just my handset")
        if went and "Alpha" not in went[0]["body"]:
            bad.append(f"the notice did not name the pharmacy: "
                       f"{went[0]['body']!r}")

        # ---- Alpha dispatches SOMEBODY ELSE'S ---------------------------
        went.clear()
        patient_app.tell_the_patient(db, patient_id=other_id,
                                     pharmacy_id=alpha, notice="on_the_way")
        to = {m["to"] for m in went}
        if "ExponentPushToken[mine]" in to:
            bad.append("another patient's dispatch reached my handset")
        if to != {"ExponentPushToken[theirs]"}:
            bad.append(f"their dispatch reached {to or 'nobody'}")

        # ---- the pharmacy on the link is honoured -----------------------
        # Beta's record of me, dispatched by ALPHA. Nobody should hear.
        went.clear()
        patient_app.tell_the_patient(db, patient_id=mine_b, pharmacy_id=alpha,
                                     notice="on_the_way")
        if went:
            bad.append("a dispatch quoted against the wrong pharmacy's "
                       "record still notified somebody; a link is to ONE "
                       "pharmacy's record")

        # ---- revoking stops it ------------------------------------------
        link = [l for l in patient_app.live_links(db, me)
                if l.pharmacy_id == alpha][0]
        patient_app.revoke(db, me, link.id)
        went.clear()
        patient_app.tell_the_patient(db, patient_id=mine_a, pharmacy_id=alpha,
                                     notice="on_the_way")
        if went:
            bad.append("a pharmacy removed from the app still notified it")

        # ---- a handset the service says is gone is marked, not retried ---
        push._post = lambda messages: [
            {"status": "error", "details": {"error": "DeviceNotRegistered"}}
            for _ in messages]
        patient_app.tell_the_patient(db, patient_id=other_id,
                                     pharmacy_id=alpha, notice="on_the_way")
        if push.handsets(db, kind="account", subject_id=them.id):
            bad.append("a handset the push service said was gone is still "
                       "being sent to")
    finally:
        push._post = original
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a dispatch reaches the handsets linked to that patient "
              "record at that pharmacy and no others: not another patient's, "
              "not the same person's record at a different pharmacy, and not "
              "one they have removed")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with who gets told\n")
    for line in bad:
        print("  " + line)
    print("\n  Telling the wrong handset a delivery is on its way discloses")
    print("  that somebody is a patient of that pharmacy at all.")
    return 1


def plant() -> int:
    """Forget the pharmacy, the way a tidy-up of the query would."""
    original = patient_app.tell_the_patient

    def sloppy(db, *, patient_id, pharmacy_id, notice, data=None):
        from app.models import PatientLink

        # The pharmacy filter, gone. Still looks right, and on a patient who
        # uses one pharmacy it behaves identically.
        links = (db.query(PatientLink)
                 .filter(PatientLink.patient_id == patient_id,
                         PatientLink.revoked_at.is_(None)).all())
        name = patient_app._shop_name(db, pharmacy_id)
        return sum(push.tell(db, kind="account", subject_id=l.account_id,
                             notice=notice, pharmacy=name, data=data)
                   for l in links)

    patient_app.tell_the_patient = sloppy
    try:
        bad = faults()
    finally:
        patient_app.tell_the_patient = original
    if not bad:
        print("FAIL  the pharmacy filter was dropped and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
