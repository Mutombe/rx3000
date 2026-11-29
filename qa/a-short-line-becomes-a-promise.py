"""A line the shelf cannot cover is handed over short and the rest written down.

WHAT WAS WRONG, AND FOR HOW LONG.

`POST /prescriptions/{id}/dispense` reads `body.supply` per line, hands over
what it is told to, and calls `to_follows.record` for the balance. That branch
has existed, with a docstring describing it as "the common case and already
handled", since it was written - and the dispensary console has never once
sent `supply`. So the fallback took over on every script:

    supplied = body.supply.get(item.id, item.quantity)

...which is the full quantity, every time, whatever is on the shelf. The
to-follow branch was unreachable code, and what the dispenser actually got
was the whole script refused with the patient at the counter because one
line of four was short.

Four to-follows exist at the live pharmacy against twenty thousand dispensed
lines in ninety days, and those four were raised by hand from a button inside
a line's drawer.

WHY A GUARD AND NOT JUST THE FIX. The two halves are in different languages
and different repositories of attention: the server's half was correct the
whole time and still produced nothing, because the only caller did not use
it. A test of `to_follows.record` passes. A test of the dispense handler with
`supply` passed. Nothing asserted that the two ends were joined, which is the
only thing that was ever wrong.

So this drives the HTTP call the console makes, with the shape the console
sends, and then looks in the to-follow table.

Run:   python -E qa/a-short-line-becomes-a-promise.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "short-line-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (Branch, Doctor, OwedItem,              # noqa: E402
                        Patient, Pharmacy, Product, StockBatch, User)

PASSWORD = "rx5000guard"
said: list[str] = []
ok = lambda m: said.append("ok    " + m)          # noqa: E731
fail = lambda m: said.append("FAIL  " + m)        # noqa: E731


def a_shop():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        branch = Branch(pharmacy_id=shop.id, code="CEN", name="Central",
                        address="Central Avenue", city="Harare")
        db.add(branch)
        boss = User(pharmacy_id=shop.id, username="tapiwa", role="admin",
                    full_name="Tapiwa Zulu", active=True, all_branches=True,
                    password_hash=auth.hash_password(PASSWORD))
        db.add(boss)
        patient = Patient(pharmacy_id=shop.id, first_name="Ada",
                          last_name="Moyo", phone="0772000000")
        db.add(patient)
        # THIRTY WRITTEN, TWELVE ON THE SHELF. The whole case.
        short = Product(pharmacy_id=shop.id, name="AMOXICILLIN 500MG 21S",
                        category="medicine", units_per_pack=21,
                        cost_price=2.0, unit_price=5.0, quantity_on_hand=12)
        plenty = Product(pharmacy_id=shop.id, name="PARACETAMOL 500MG 24S",
                         category="medicine", units_per_pack=24,
                         cost_price=0.5, unit_price=1.5,
                         quantity_on_hand=500)
        # A FINALISED SCRIPT NEEDS A PRESCRIBER, which the server is right
        # to insist on and the fixture had not supplied.
        doctor = Doctor(pharmacy_id=shop.id, name="Dr N Chitepo",
                        practice_number="0101234")
        db.add_all([short, plenty, doctor])
        db.commit()

        # REAL BATCHES AT THE BRANCH, not just a number on the product.
        #
        # `Product.quantity_on_hand` is the GROUP figure; dispensing checks
        # what this branch can actually reach, which is the sum of its
        # `StockBatch` rows - and refuses a line it cannot cover from them.
        # A fixture that sets only the product total gets "0 available at
        # this branch" and proves nothing about short supply, because the
        # script never gets far enough to be short.
        #
        # Dated, because an undated batch is not sellable: the FEFO walk
        # refuses it by name, which would be a second way to fail this guard
        # for a reason that is not the rule under test.
        from datetime import date, timedelta
        good = date.today() + timedelta(days=365)
        db.add_all([
            StockBatch(pharmacy_id=shop.id, product_id=short.id,
                       branch_id=branch.id, batch_number="B-SHORT",
                       quantity_received=12, quantity_remaining=12,
                       expiry_date=good, status="active"),
            StockBatch(pharmacy_id=shop.id, product_id=plenty.id,
                       branch_id=branch.id, batch_number="B-PLENTY",
                       quantity_received=500, quantity_remaining=500,
                       expiry_date=good, status="active"),
        ])
        db.commit()
        return (db, shop.id, boss.id, patient.id, short.id, plenty.id,
                doctor.id)


def _head(db, user_id):
    with tenancy.unscoped():
        return {"Authorization":
                f"Bearer {auth.create_token(db.get(User, user_id), db)}"}


def walk(client, db, boss_id, patient_id, short_id, plenty_id,
         doctor_id):
    boss = _head(db, boss_id)

    r = client.post("/api/prescriptions", headers=boss, json={
        "patient_id": patient_id,
        "doctor_id": doctor_id,
        "items": [
            {"product_id": short_id, "quantity": 30,
             "dosage_instructions": "One three times a day"},
            {"product_id": plenty_id, "quantity": 20,
             "dosage_instructions": "Two when needed"},
        ],
    })
    if r.status_code not in (200, 201):
        fail(f"writing the script answered {r.status_code}: {r.text[:200]}")
        return
    rx = r.json()
    lines = {i["product_id"]: i["id"] for i in rx.get("items", [])}
    if len(lines) != 2:
        fail(f"the script came back with {len(lines)} line(s), not 2")
        return
    ok("a two-line script is written, one line the shelf cannot cover")

    # THE SHAPE THE CONSOLE SENDS: every line dispensed, and a supply map
    # naming only the one that is short.
    r = client.post(f"/api/prescriptions/{rx['id']}/dispense", headers=boss,
                    json={"item_ids": list(lines.values()),
                          # The console sends these on every dispensing; a
                          # guard that leaves them out is testing a request
                          # the product never makes.
                          "pharmacist_initial": "TZ",
                          "supply": {str(lines[short_id]): 12}})
    if r.status_code != 200:
        fail(f"dispensing short answered {r.status_code}: {r.text[:240]}. "
             f"The whole script is refused because one line is short, which "
             f"is what happens at the counter with the patient waiting.")
        return
    ok("a script with a short line goes out instead of being refused whole")

    with tenancy.unscoped():
        db.expire_all()
        owed = db.query(OwedItem).all()
    if not owed:
        fail("nothing was handed over short and NOTHING WAS WRITTEN DOWN. "
             "The balance exists only in the dispenser's head, which is the "
             "paper list this feature replaces.")
        return
    if len(owed) != 1:
        fail(f"{len(owed)} to-follows were raised for one short line")
    else:
        row = owed[0]
        want = 30 - 12
        got = getattr(row, "quantity_owed", 0)
        if got != want:
            fail(f"the promise is for {got} and the shortfall was {want}. A "
                 f"to-follow for the wrong number is worse than none: the "
                 f"patient is promised something nobody checked.")
        else:
            ok(f"the balance of {want} is written down as a to-follow")
        if getattr(row, "patient_id", None) != patient_id:
            fail("the to-follow is not attached to the patient it was "
                 "promised to, so nobody can be rung when it arrives")
        else:
            ok("it is attached to the patient who was promised it")
        if (getattr(row, "status", "") or "") != "outstanding":
            fail(f"a fresh promise is {row.status!r} rather than "
                 f"outstanding, so it is not on the list anybody works")
        else:
            ok("it lands on the outstanding list")

    # ---- the line that WAS covered must not be owed anything -----------
    with tenancy.unscoped():
        stray = [o for o in db.query(OwedItem).all()
                 if getattr(o, "product_id", None) == plenty_id]
    if stray:
        fail("a to-follow was raised for a line the shelf covered in full. "
             "A promise nobody owes puts the dispensary on the telephone "
             "about medicine the patient already has.")
    else:
        ok("a line the shelf covered in full owes nothing")

    # ---- and the stock actually moved by what was handed over ----------
    with tenancy.unscoped():
        db.expire_all()
        left = db.get(Product, short_id).quantity_on_hand
    if left != 0:
        fail(f"twelve were handed over from a shelf of twelve and "
             f"{left} remain. The shelf and the promise disagree, so one of "
             f"them is lying to the next dispenser.")
    else:
        ok("the shelf went down by what was handed over, not by what was "
           "written")


def report() -> int:
    from fastapi.testclient import TestClient
    import app.main as main

    (db, _shop, boss_id, patient_id, short_id, plenty_id,
     doctor_id) = a_shop()
    client = TestClient(main.app)
    walk(client, db, boss_id, patient_id, short_id, plenty_id,
         doctor_id)
    for line in said:
        print(line)
    bad = [l for l in said if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(said)} checks failed.")
        return 1
    print(f"All {len(said)} checks passed: a short line is a promise, not a "
          f"refusal.")
    return 0


def plant() -> int:
    """Ignore the supply map, which is the state the product shipped in.

    Not an invented fault: making `supply` unreadable reproduces exactly what
    the console did for the whole life of the feature - send nothing, and let
    the fallback hand over the full written quantity.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        "        supplied = body.supply.get(item.id, item.quantity)\n",
        "        supplied = item.quantity  # planted: the map is ignored\n", 1)
    if broken == src:
        print("FAIL  could not plant: the supply lookup is no longer shaped "
              "the way this guard expects, so plant mode tests nothing")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: the supply map ignored, which is "
              "what left the to-follow branch unreachable for the whole "
              "life of the feature")
        return 0
    print("FAIL  the planted fault went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
