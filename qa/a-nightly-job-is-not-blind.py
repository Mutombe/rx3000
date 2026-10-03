# -*- coding: utf-8 -*-
"""The jobs that run at seven in the morning can actually see the estate.

THE FAILURE THIS CATCHES, WHICH HAD ALREADY HAPPENED

A scheduled job has no request behind it and therefore no tenant in force.
The tenant filter narrows an unset tenant to rows with NO pharmacy rather than
to every row, deliberately: forgetting then shows up as an empty screen rather
than as one shop reading another's patients.

The cost is that a job which simply queries is blind, and blind SILENTLY,
because an empty result is exactly what a quiet night looks like. Measured on
the development database before this was fixed:

    due repeats the job could see        0      the estate held    591
    birthdays the job could see          0      the estate held      5

Both jobs had been running every morning, finding nothing, logging nothing,
and queueing nothing. The messages they were supposed to write were never
written, so the sender had nothing to send, so nothing downstream ever looked
wrong either. A pharmacy would conclude that reminders were a feature nobody
used.

`unscoped()` is not the fix and is the same bug twice: these jobs WRITE
`Message` rows, which are tenant rows themselves, and a row written with no
pharmacy in force is stamped with none and is invisible to the shop meant to
send it.

So this builds an estate that definitely has something to find, runs the jobs
as the scheduler runs them, and checks they found it AND that what they wrote
belongs to somebody.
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

import app.database as database                             # noqa: E402
from app import tenancy                                     # noqa: E402
from app.database import Base                               # noqa: E402
from app.models import (Doctor, Message, Patient,           # noqa: E402
                        Pharmacy, Prescription,
                        PrescriptionItem, Product)
from app.services import scheduler                          # noqa: E402


def an_estate():
    """Two pharmacies, each with a repeat due and a birthday today."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    tenancy.install(Session)

    db = Session()
    tenancy.stamp(db)
    today = date.today()
    with tenancy.unscoped():
        for name in ("Alpha", "Beta"):
            shop = Pharmacy(name=name)
            db.add(shop)
            db.commit()
            doctor = Doctor(pharmacy_id=shop.id, name="Dr Naidoo")
            product = Product(pharmacy_id=shop.id, name=f"{name} Tablets")
            # Born today, so the birthday job has something to find.
            patient = Patient(pharmacy_id=shop.id, first_name="Nomsa",
                              last_name=name, phone="+26377212345",
                              date_of_birth=date(1990, today.month, today.day))
            db.add_all([doctor, product, patient])
            db.commit()
            script = Prescription(pharmacy_id=shop.id, patient_id=patient.id,
                                  doctor_id=doctor.id, status="active",
                                  date_prescribed=today)
            db.add(script)
            db.commit()
            db.add(PrescriptionItem(
                pharmacy_id=shop.id, prescription_id=script.id,
                product_id=product.id, quantity=30, repeats_allowed=5,
                repeats_used=1, next_repeat_date=today + timedelta(days=1)))
            db.commit()
    return db, Session


def faults() -> list[str]:
    bad: list[str] = []
    db, Session = an_estate()

    # The scheduler makes its own sessions. Point them at this estate.
    original = database.SessionLocal
    database.SessionLocal = Session
    scheduler_session = getattr(scheduler, "job_session", None)
    database.job_session.__globals__["SessionLocal"] = Session

    def job_session():
        fresh = Session()
        tenancy.stamp(fresh)
        return fresh

    scheduler.job_session = job_session
    try:
        with tenancy.unscoped():
            due = db.query(PrescriptionItem).count()
            birthdays = db.query(Patient).count()

        queued = scheduler.queue_repeat_reminders()
        if queued < due:
            bad.append(
                f"the repeat job queued {queued} reminder(s) for {due} due "
                f"repeat(s). A job has no tenant in force, so an unguarded "
                f"query sees only rows belonging to no pharmacy, which is "
                f"none of them.")

        birthdays_queued = scheduler.queue_birthday_messages()
        if birthdays_queued < birthdays:
            bad.append(
                f"the birthday job queued {birthdays_queued} for {birthdays} "
                f"patient(s) with a birthday today")

        # AND WHAT IT WROTE BELONGS TO SOMEBODY. This is the second half of
        # the same bug: a Message stamped with no pharmacy is invisible to the
        # shop that has to send it, so the queue looks empty from every side.
        with tenancy.unscoped():
            orphans = (db.query(Message)
                       .filter(Message.pharmacy_id.is_(None)).count())
            written = db.query(Message).count()
        if written and orphans:
            bad.append(
                f"{orphans} of {written} queued message(s) were written with "
                f"no pharmacy, so the shop that has to send them cannot see "
                f"them. unscoped() fixes the read and causes this.")

        # The sender must be able to see its own queue.
        #
        # Delivery itself is stubbed: this is checking that the QUERY finds
        # the queue, which is what was broken, and a guard that actually
        # opened an SMTP connection would be a guard nobody could run.
        if written and not orphans:
            from app.services import messaging

            posted = messaging.deliver

            def pretend(message):
                message.status = "sent"

            messaging.deliver = pretend
            try:
                sent = scheduler.send_pending_messages()
            finally:
                messaging.deliver = posted
            if sent == 0:
                bad.append(
                    f"the sender found none of the {written} pending "
                    f"message(s); Message is a tenant row and the sender has "
                    f"no tenant either")

        # And the tenant is put back, or whatever runs next is scoped wrong.
        if tenancy.current_pharmacy_id() is not None:
            bad.append(f"a job left the current pharmacy set to "
                       f"{tenancy.current_pharmacy_id()}")
    finally:
        database.SessionLocal = original
        if scheduler_session is not None:
            scheduler.job_session = scheduler_session
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  the nightly jobs see every pharmacy's due repeats and "
              "birthdays, what they queue is stamped with the shop that must "
              "send it, the sender can find its own queue, and the tenant is "
              "put back afterwards")
        return 0
    print(f"\nFAIL  {len(bad)} nightly job(s) cannot see the estate\n")
    for line in bad:
        print("  " + line)
    print("\n  A blind job finds nothing, logs nothing and looks exactly")
    print("  like a quiet night. This one ran for months.")
    return 1


def plant() -> int:
    """Put the tenant back the way it was: query with nothing in force."""
    original = scheduler.each_pharmacy

    def blind(db):
        # The shape every one of these jobs had: no pharmacy set, one pass.
        yield None

    scheduler.each_pharmacy = blind
    try:
        bad = faults()
    finally:
        scheduler.each_pharmacy = original
    if not bad:
        print("FAIL  the jobs were made to run with no pharmacy in force and "
              "this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
