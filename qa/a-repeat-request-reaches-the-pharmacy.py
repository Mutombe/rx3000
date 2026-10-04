# -*- coding: utf-8 -*-
"""Asking for a repeat reaches the pharmacy, and the answer reaches the patient.

WHY THE WHOLE ROUND TRIP AND NOT THE PIECES

The failure this exists to prevent is not a crash, it is a feature that only
half exists: a patient taps "ask for this", the app says it was asked for, and
the request lands in a table nobody opens. Every unit of that works. The
patient waits, the pharmacy never knew, and the first anybody hears is a phone
call about medicine that was never going to be ready.

So this walks the whole of it: a patient asks, the DISPENSARY WORKLIST shows
it, a pharmacist answers, and the patient's handset is told. If any link is
missing the feature is decoration, and that is what this fails on.

AND THE RULES THAT KEEP IT HONEST

A repeat nobody has left cannot be asked for, because an app saying yes and a
counter saying no is worse than not asking. Asking twice for one line makes
one request, because tapping twice on a slow connection is what everybody
does. A request belongs to the pharmacy it was made to and to nobody else.
"""
from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

from sqlalchemy import create_engine                        # noqa: E402
from sqlalchemy.orm import sessionmaker                     # noqa: E402

from app import tenancy                                     # noqa: E402
from app.database import Base                               # noqa: E402
from app.models import (Doctor, Patient, Pharmacy,          # noqa: E402
                        Prescription, PrescriptionItem, Product, User)
from app.services import patient_app, push, repeat_requests  # noqa: E402


def a_world():
    """Two pharmacies, one patient on both, a script with repeats at each."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    tenancy.install(Session)
    db = Session()
    tenancy.stamp(db)
    made = {}
    with tenancy.unscoped():
        for name in ("Alpha", "Beta"):
            shop = Pharmacy(name=name)
            db.add(shop)
            db.commit()
            doctor = Doctor(pharmacy_id=shop.id, name="Dr Naidoo")
            product = Product(pharmacy_id=shop.id, name=f"{name} Tablets")
            patient = Patient(pharmacy_id=shop.id, first_name="Nomsa",
                              last_name="Khumalo", phone="+263772123456",
                              address="14 Samora Machel, Harare")
            db.add_all([doctor, product, patient])
            db.commit()
            script = Prescription(pharmacy_id=shop.id, patient_id=patient.id,
                                  doctor_id=doctor.id, status="active",
                                  date_prescribed=date.today())
            db.add(script)
            db.commit()
            item = PrescriptionItem(
                pharmacy_id=shop.id, prescription_id=script.id,
                product_id=product.id, quantity=30, repeats_allowed=5,
                repeats_used=1,
                next_repeat_date=date.today() + timedelta(days=2))
            spent = PrescriptionItem(
                pharmacy_id=shop.id, prescription_id=script.id,
                product_id=product.id, quantity=30, repeats_allowed=2,
                repeats_used=2,
                next_repeat_date=date.today() + timedelta(days=2))
            staff = User(pharmacy_id=shop.id, username=f"{name.lower()}staff",
                         password_hash="x", full_name="A Pharmacist",
                         role="pharmacist")
            db.add_all([item, spent, staff])
            db.commit()
            made[name] = {"shop": shop.id, "patient": patient.id,
                          "item": item.id, "spent": spent.id,
                          "user": staff.id}
    return db, made


def verified(db, phone="+263772123456"):
    account = patient_app.account_for(db, phone)
    account.verified_at = datetime.utcnow()
    db.commit()
    return account


def faults() -> list[str]:
    bad: list[str] = []
    db, made = a_world()
    me = verified(db)
    patient_app.claim(db, me, made["Alpha"]["shop"])
    patient_app.claim(db, me, made["Beta"]["shop"])
    links = {l.pharmacy_id: l for l in patient_app.live_links(db, me)}
    alpha, beta = made["Alpha"], made["Beta"]

    push.register(db, kind="account", subject_id=me.id,
                  token="ExponentPushToken[mine]")
    went: list[dict] = []
    posted = push._post
    push._post = lambda ms: (went.extend(ms), [{"status": "ok"} for _ in ms])[1]

    try:
        tenancy.set_current_pharmacy(alpha["shop"])

        # ---- a repeat with none left cannot be asked for ------------------
        try:
            repeat_requests.ask(db, link=links[alpha["shop"]],
                                item_id=alpha["spent"])
            bad.append("a line with no repeats left was accepted; the app "
                       "would say yes and the counter would say no")
        except repeat_requests.CannotAsk:
            pass

        # ---- somebody else's line cannot be asked for --------------------
        try:
            repeat_requests.ask(db, link=links[alpha["shop"]],
                                item_id=beta["item"])
            bad.append("a line on ANOTHER pharmacy's books was accepted")
        except repeat_requests.CannotAsk:
            pass

        # ---- asking works, and twice is still once -----------------------
        row = repeat_requests.ask(db, link=links[alpha["shop"]],
                                  item_id=alpha["item"], want="deliver")
        if not row.deliver_to:
            bad.append("asked for delivery and no address was carried, so "
                       "the shop has nowhere to send it")
        try:
            repeat_requests.ask(db, link=links[alpha["shop"]],
                                item_id=alpha["item"])
            bad.append("asking twice made two requests; one box of tablets "
                       "is now two jobs in a queue")
        except repeat_requests.CannotAsk:
            pass

        # ---- THE PHARMACY CAN SEE IT -------------------------------------
        seen = repeat_requests.waiting(db)
        if len(seen) != 1:
            bad.append(f"the dispensary sees {len(seen)} request(s), not 1. A "
                       f"request nobody can see is a feature that exists only "
                       f"in the app.")
        elif not seen[0]["patient"] or not seen[0]["product"]:
            bad.append(f"the request reached the worklist without a patient "
                       f"or a medicine on it: {seen[0]}")

        # ---- and Beta cannot -------------------------------------------
        tenancy.set_current_pharmacy(beta["shop"])
        if repeat_requests.waiting(db):
            bad.append("a request made to Alpha showed on Beta's worklist")
        tenancy.set_current_pharmacy(alpha["shop"])

        # ---- answering tells the patient ---------------------------------
        went.clear()
        answered = repeat_requests.answer(
            db, request_id=row.id, status="ready", user_id=alpha["user"])
        if answered is None:
            bad.append("the request could not be answered")
        if not went:
            bad.append("the pharmacy said it was ready and the patient's "
                       "handset was told nothing")
        elif "Alpha" not in went[0]["body"]:
            bad.append(f"the notice did not name the pharmacy: {went[0]}")

        # ---- answering twice does nothing --------------------------------
        if repeat_requests.answer(db, request_id=row.id, status="ready",
                                  user_id=alpha["user"]) is not None:
            bad.append("an answered request was answered again")

        # ---- a READY request must not block that line for ever -----------
        # Nothing closes a request when the medicine is handed over, so
        # without the dispensing check the patient could never ask again.
        try:
            repeat_requests.ask(db, link=links[alpha["shop"]],
                                item_id=alpha["item"])
            bad.append("a line that is ready and not yet collected was asked "
                       "for again")
        except repeat_requests.CannotAsk:
            pass

        from app.models import Dispensing

        db.add(Dispensing(pharmacy_id=alpha["shop"],
                          prescription_item_id=alpha["item"], quantity=30,
                          dispensed_by_id=alpha["user"],
                          dispensed_at=datetime.utcnow()))
        db.commit()
        try:
            second = repeat_requests.ask(db, link=links[alpha["shop"]],
                                         item_id=alpha["item"])
        except repeat_requests.CannotAsk as exc:
            bad.append(f"after collecting it, asking again was refused: "
                       f"{exc}. That line is blocked for this patient for "
                       f"ever.")
            second = None

        # ---- a refusal must carry a reason -------------------------------
        if second is None:
            return bad
        try:
            repeat_requests.answer(db, request_id=second.id, status="declined",
                                   user_id=alpha["user"], reason="")
            bad.append("a request was refused with no reason, which is a "
                       "phone call to the shop to find out why")
        except ValueError:
            pass

        # ---- the patient sees where it got to ----------------------------
        said = repeat_requests.mine(db, link=links[alpha["shop"]])
        if not said or not said[0].get("says"):
            bad.append("the patient's own list says nothing about status")
    finally:
        push._post = posted
        tenancy.set_current_pharmacy(None)
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a patient asks, the dispensary worklist shows it, a "
              "pharmacist answers and the handset is told; a spent repeat, "
              "another shop's line and a second tap are all refused")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong with asking for a repeat\n")
    for line in bad:
        print("  " + line)
    print("\n  A request that lands where nobody looks is a feature that")
    print("  exists in the app and nowhere else, and the patient finds out.")
    return 1


def plant() -> int:
    """Take the request off the worklist, leaving the rest working."""
    original = repeat_requests.waiting
    repeat_requests.waiting = lambda db, **kw: []
    try:
        bad = faults()
    finally:
        repeat_requests.waiting = original
    if not bad:
        print("FAIL  requests were hidden from the dispensary and this said "
              "nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
