# -*- coding: utf-8 -*-
"""A claim trail that cannot be written must not take the act down with it.

WHY THIS GUARD EXISTS

`claim_trail` promises it at the top of its own file: "Nothing here may break a
dispensing. A trail that can refuse a claim is a trail that gets switched off,
and then there is no trail. Every write swallows its own failure and says so in
the log." `record` duly wraps everything in `try/except`, logs a warning and
returns None.

That promise was not kept on Postgres, and the way it failed is the reason this
guard exists rather than a comment.

`ClaimEvent.what` is `String(20)`. `documents_late_accepted` is 23 characters -
the only name in the whole vocabulary that did not fit. SQLite ignores a
varchar length and Postgres enforces it, so every local run and every test
passed and only the live database threw `StringDataRightTruncation`. It threw
at the one moment that name is ever written: a supporting document the hour had
run out on, which the funder had just ACCEPTED. The success end of the retry
was the one line with a landmine under it.

And swallowing that exception was not enough. A failed `flush` leaves the
Postgres transaction ABORTED, so returning None kept the promise to the
caller's eye and broke it in fact: the caller's own commit - the thing being
recorded - died with `PendingRollbackError`, twenty lines after the real cause.

It stayed invisible because the trail is written one claim per HTTP request,
and a poisoned session is thrown away at the end of a request. Offering Care
Xpress Chinamano's 32 held documents in ONE session is what showed it, on 21
November 2026: the first file NH263 accepted took the run down with it and the
31 behind it were never sent.

WHAT IT PROVES

  * every registered event name fits the column it is stored in, and the check
    that enforces that refuses a name that does not;
  * a `record` that fails leaves the session usable, so the caller's next
    commit still works - which is the whole promise;
  * the caller's own work survives, because that work is what the trail exists
    to describe;
  * an unknown event name is still declined without touching the session at
    all, since that path never reaches the database;
  * and a successful write still writes.

Run: python qa/a-trail-write-never-breaks-what-it-records.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-trail-write-never-breaks.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                          # noqa: E402
from app.database import Base, engine, job_session               # noqa: E402
from app.models import (Claim, ClaimEvent, MedicalAid,           # noqa: E402
                        Patient, Pharmacy, Sale)
from app.services import claim_trail                             # noqa: E402


def a_shop_with_a_claim():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Borrowdale Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        # `MedicalAid` carries no tenant column - a scheme is the same scheme
        # whoever is looking at it - so it is created without one.
        aid = MedicalAid(name="Generation Health", scheme_code="GH")
        patient = Patient(pharmacy_id=shop.id, first_name="Nomsa",
                          last_name="Khumalo")
        db.add_all([aid, patient])
        db.commit()
        sale = Sale(pharmacy_id=shop.id, sale_number="INV-1", total=15.0,
                    patient_id=patient.id)
        db.add(sale)
        db.commit()
        claim = Claim(pharmacy_id=shop.id, claim_number="CLM-1",
                      sale_id=sale.id, patient_id=patient.id,
                      medical_aid_id=aid.id, amount_claimed=15.0,
                      status="approved")
        db.add(claim)
        db.commit()
        return db, shop.id, claim.id, patient.id


def faults() -> list[str]:
    bad: list[str] = []
    db, shop_id, claim_id, patient_id = a_shop_with_a_claim()

    width = ClaimEvent.__table__.c.what.type.length or 0
    if not width:
        return ["ClaimEvent.what has no declared width, so this guard cannot "
                "say whether a name fits it"]

    # ------------------------------------------------------------------
    # 1. EVERY NAME FITS. The original fault, stated as a fact about the
    #    vocabulary rather than about one name, because the next one added is
    #    the one that will not fit.
    # ------------------------------------------------------------------
    over = sorted((len(k), k) for k in claim_trail.EVENTS if len(k) > width)
    if over:
        bad.append(f"ClaimEvent.what holds {width} characters and these names "
                   "are longer, so they can be registered and never stored on "
                   "Postgres: "
                   + ", ".join(f"{name} ({n})" for n, name in over))

    # And the check that keeps it that way actually refuses one.
    was = dict(claim_trail.EVENTS)
    try:
        claim_trail.EVENTS["x" * (width + 1)] = "too long to store"
        try:
            claim_trail._names_fit_the_column()
            bad.append("`_names_fit_the_column` accepted a name too long for "
                       "the column, so the rule it exists to keep is not kept")
        except RuntimeError:
            pass
    finally:
        claim_trail.EVENTS.clear()
        claim_trail.EVENTS.update(was)

    # ------------------------------------------------------------------
    # 2. A FAILED WRITE LEAVES THE SESSION USABLE, which is the promise.
    #
    #    THE FLUSH REALLY FAILS. It is tempting to monkeypatch `db.flush` and
    #    raise the `DataError` Postgres gave, and the first version of this
    #    guard did exactly that - and passed with the fix REMOVED. A patched
    #    flush never goes through SQLAlchemy's own machinery, so the session is
    #    never put into the needs-rollback state that is the whole fault; the
    #    guard was testing its own stub.
    #
    #    So the write is made to fail the way a write fails: `claim_id` is
    #    NOT NULL, and `record` is asked to record against no claim. That is a
    #    genuine flush error through the real session on any database, which
    #    is what leaves the transaction needing a rollback - and it is also
    #    the shape of the original fault, a value the column will not take.
    # ------------------------------------------------------------------
    with tenancy.unscoped():
        patient = db.get(Patient, patient_id)
        patient.last_name = "Khumalo-Moyo"          # the caller's own work
        db.commit()

        patient = db.get(Patient, patient_id)
        patient.phone = "0772 000 000"              # work the trail describes

        try:
            said = claim_trail.record(db, None, "submitted",
                                      said="a guard's unlandable event")
        except Exception as exc:                               # noqa: BLE001
            bad.append(f"`record` raised instead of swallowing: {exc!r}")
            said = None

        if said is not None:
            bad.append("`record` reported success on a write the database "
                       "refused")

        # THE PROMISE ITSELF: the caller can still commit the thing the trail
        # was describing. This is the assertion the bug failed.
        try:
            db.commit()
        except Exception as exc:                               # noqa: BLE001
            bad.append("after a trail write failed, the caller's own commit "
                       f"could not run: {type(exc).__name__}. That is the "
                       "trail breaking what it records.")
            try:
                db.rollback()
            except Exception:                                  # noqa: BLE001
                pass
        # And nothing of the trail's own half-written row survived.
        if db.query(ClaimEvent).filter(ClaimEvent.claim_id.is_(None)).count():
            bad.append("a claim event with no claim was stored")

    # ------------------------------------------------------------------
    # 3. AND A SUCCESSFUL WRITE STILL WRITES, so none of the above was bought
    #    by making `record` do nothing.
    # ------------------------------------------------------------------
    with tenancy.unscoped():
        row = claim_trail.record(db, claim_id, "documents_late_ok",
                                 said="a guard's accepted document")
        if row is None:
            bad.append("a perfectly good trail event was not written")
        else:
            db.commit()
        landed = (db.query(ClaimEvent)
                  .filter(ClaimEvent.claim_id == claim_id,
                          ClaimEvent.what == "documents_late_ok").count())
        if landed != 1:
            bad.append(f"{landed} rows for an event written once")

    # ------------------------------------------------------------------
    # 4. AN UNKNOWN NAME IS DECLINED WITHOUT TOUCHING THE DATABASE.
    # ------------------------------------------------------------------
    with tenancy.unscoped():
        before = db.query(ClaimEvent).count()
        if claim_trail.record(db, claim_id, "not_a_real_event") is not None:
            bad.append("an unregistered event name was written")
        if db.query(ClaimEvent).count() != before:
            bad.append("an unregistered event name reached the database")

    # ------------------------------------------------------------------
    # 5. THE CALL SITE USES A NAME THAT EXISTS. A rename that misses one
    #    caller turns every late acceptance into a logged warning and no row,
    #    which is the silence this whole module exists to break.
    # ------------------------------------------------------------------
    import re

    for path in sorted((ROOT / "backend" / "app").rglob("*.py")):
        if path.name == "claim_trail.py":
            continue
        src = path.read_text(encoding="utf-8", errors="replace")
        for name in re.findall(r"claim_trail\.record\(\s*[^,]+,\s*[^,]+,\s*"
                               r"[\"']([a-z_]+)[\"']", src):
            if name not in claim_trail.EVENTS:
                bad.append(f"{path.name} records {name!r}, which is not a "
                           "registered event, so nothing is ever written")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  every event name fits its column and an over-long one is "
              "refused, a failed trail write leaves the session usable so the "
              "caller's own commit still runs, a good write still writes, an "
              "unknown name never reaches the database, and every call site "
              "names an event that exists")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about a trail write that cannot land\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Go back to swallowing the exception and leaving the session aborted.

    The fault exactly as it stood: `record` logs and returns None, the
    transaction stays in its failed state, and the caller's commit - the act
    the trail was describing - dies afterwards with a different error.
    """
    target = ROOT / "backend" / "app" / "services" / "claim_trail.py"
    src = target.read_text(encoding="utf-8")
    anchor = "        try:\n            if not db.is_active:\n                db.rollback()\n"
    if anchor not in src:
        print("FAIL  could not plant: `record` no longer releases the session "
              "where this guard expects, so plant mode is testing nothing")
        return 1
    broken = src.replace(
        anchor, "        try:\n            if False:\n                db.rollback()\n", 1)
    # IN A FRESH PROCESS, because this one has imported `claim_trail` already.
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: a trail write that failed left the "
              "session broken and the caller could not commit")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
