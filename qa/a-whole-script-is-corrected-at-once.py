"""Every correction on one script goes in one call, behind one code.

WHAT WAS WRONG, reported from the counter on 31 December 2026 as
"script altering is not working at all".

There were two ways to correct a script and neither did the job.

  * `/alter` knew every rule about a line that has already supplied
    something, and could only ever do ONE line - behind a single-use
    authorisation, so three corrected lines was three codes typed with a
    patient waiting.
  * `/revise` took the whole table in one call and REFUSED OUTRIGHT the
    moment anything on the script had gone out.

So a dispenser correcting a script the pharmacy had already dispensed - the
ordinary reason to correct a script - had no route at all. The console fell
back to copying the table onto a new script, and could not do that either
when the medicines were among the ones already supplied, so it ended at

    AMOXICILLIN, SALBUTAMOL, DICLOFENAC have already been dispensed on
    RX261100005, so nothing was dispensed now.

WHAT THIS GUARD HOLDS

  1. `/correct` applies SEVERAL lines of a DISPENSED script in ONE call:
     a quantity raised, directions rewritten, a medicine swapped.
  2. The swap still moves the stock BOTH WAYS. The whole reason the old
     refusal existed was that a naive rewrite leaves the shelf naming a
     medicine the patient never received; the fix is to correct the shelf,
     not to refuse, and if that ever stops happening the refusal was right.
  3. A line that has gone out CAN be taken off, and the stock goes back.
  4. The one thing that still cannot happen: a quantity cut below what has
     already been dispensed. Seven cannot have been dispensed against a
     line for five.
  5. NOTHING IS WRITTEN WHEN ANY LINE IS REFUSED. One commit, so a
     correction never half-lands - a script nobody can describe is worse
     than a correction that did not happen.

Run:   python -E qa/a-whole-script-is-corrected-at-once.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "correct-whole-script.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (Branch, Doctor, Patient,               # noqa: E402
                        Pharmacy, Product, StockBatch, User)

PASSWORD = "rx5000guard"
PLANTING = "--plant" in sys.argv
said: list[str] = []
ok = lambda m: said.append("ok    " + m)          # noqa: E731
fail = lambda m: said.append("FAIL  " + m)        # noqa: E731

#: The four medicines, in the shape the reported script had.
MEDS = [("AMOXICILLIN 500MG", 1000), ("COTRIMOXAZOLE 480MG", 100),
        ("SALBUTAMOL 100MCG", 200), ("DICLOFENAC 50MG", 500)]


def a_shop():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        db.add(Branch(pharmacy_id=shop.id, code="CEN", name="Central",
                      address="Central Avenue", city="Harare"))
        boss = User(pharmacy_id=shop.id, username="tapiwa", role="admin",
                    full_name="Tapiwa Zulu", active=True, all_branches=True,
                    password_hash=auth.hash_password(PASSWORD))
        patient = Patient(pharmacy_id=shop.id, first_name="Ada",
                          last_name="Moyo", phone="0772000000")
        doctor = Doctor(pharmacy_id=shop.id, name="Dr N Chitepo",
                        practice_number="0101234")
        db.add_all([boss, patient, doctor])
        made = []
        for name, pack in MEDS:
            p = Product(pharmacy_id=shop.id, name=name, category="medicine",
                        units_per_pack=pack, cost_price=1.0, unit_price=4.0,
                        quantity_on_hand=500)
            db.add(p)
            made.append(p)
        # The medicine nothing is on yet, to swap one line TO.
        spare = Product(pharmacy_id=shop.id, name="AMOXICILLIN/CLAVULANATE",
                        category="medicine", units_per_pack=20,
                        cost_price=2.0, unit_price=7.0, quantity_on_hand=500)
        db.add(spare)
        db.commit()

        from datetime import date, timedelta
        good = date.today() + timedelta(days=365)
        branch = db.query(Branch).first()
        for p in made + [spare]:
            db.add(StockBatch(pharmacy_id=shop.id, product_id=p.id,
                              branch_id=branch.id,
                              batch_number=f"B-{p.id}",
                              quantity_received=500, quantity_remaining=500,
                              expiry_date=good, status="active"))
        db.commit()
        return (db, boss.id, patient.id, doctor.id,
                [p.id for p in made], spare.id)


def _head(db, user_id):
    with tenancy.unscoped():
        return {"Authorization":
                f"Bearer {auth.create_token(db.get(User, user_id), db)}"}


def shelf_of(db, product_id: int) -> float:
    """What the shelf says, read fresh.

    UNSCOPED AND EXPIRED: this session has already read these rows and the
    correction was written through the HTTP client in another one, so our
    cached copy is the shelf as it was BEFORE the thing under test.
    """
    from app.models import Product as P
    with tenancy.unscoped():
        db.expire_all()
        return float(getattr(db.get(P, product_id), "quantity_on_hand", 0) or 0)


def walk(client, db, boss_id, patient_id, doctor_id, med_ids, spare_id):
    boss = _head(db, boss_id)

    r = client.post("/api/prescriptions", headers=boss, json={
        "patient_id": patient_id, "doctor_id": doctor_id,
        "items": [{"product_id": pid, "quantity": q,
                   "dosage_instructions": "As prescribed"}
                  for pid, q in zip(med_ids, (10, 21, 1, 12))],
    })
    if r.status_code not in (200, 201):
        fail(f"writing the script answered {r.status_code}: {r.text[:200]}")
        return
    rx = r.json()
    ids = [i["id"] for i in rx["items"]]

    r = client.post(f"/api/prescriptions/{rx['id']}/dispense", headers=boss,
                    json={"item_ids": ids, "pharmacist_initial": "TZ"})
    if r.status_code != 200:
        fail(f"dispensing answered {r.status_code}: {r.text[:240]}")
        return
    ok("a four-line script is written and dispensed in full")

    def correct(lines, reason):
        """One correction, with the one authorisation it needs.

        STEPPED UP ONCE FOR THE WHOLE CALL, which is the point: a grant is
        single-use, and the old route spent one per line.

        The refusal checks below also assert what the refusal SAYS. A guard
        that cannot tell "no" from "not asked" passes on a 428 and reports a
        rule as holding when nothing ever reached it.
        """
        grant = client.post("/api/step-up", headers=boss,
                            json={"action": "script.alter",
                                  "password": PASSWORD})
        if grant.status_code != 200:
            fail(f"could not get authority: {grant.status_code} "
                 f"{grant.text[:160]}")
            return grant
        return client.post(
            f"/api/prescriptions/{rx['id']}/correct",
            headers={**boss, "X-Step-Up": (grant.json() or {}).get("token", "")},
            json={"lines": lines, "reason": reason})

    # ---- 1 and 2: three lines at once, on a script that has gone out ----
    before_cotri = shelf_of(db, med_ids[1])
    before_spare = shelf_of(db, spare_id)
    r = correct([
        {"item_id": ids[0], "quantity": 20},
        {"item_id": ids[1], "product_id": spare_id},
        {"item_id": ids[3], "dosage_instructions": "Two at night with food"},
    ], "The script was mis-keyed at capture.")
    if r.status_code != 200:
        fail(f"THE REPORTED FAULT. Correcting three lines of a dispensed "
             f"script answered {r.status_code}: {r.text[:260]} - so a "
             f"counter correcting a script it has already handed over has "
             f"no route at all.")
        return
    ok("three lines of a dispensed script are corrected in one call")

    from app.models import PrescriptionItem
    with tenancy.unscoped():
        db.expire_all()
        one = db.get(PrescriptionItem, ids[0])
        two = db.get(PrescriptionItem, ids[1])
        four = db.get(PrescriptionItem, ids[3])
        got = (one.quantity, two.product_id, four.dosage_instructions or "")
    if got[0] != 20:
        fail(f"the quantity reads {got[0]}, not 20 - the call was accepted "
             f"and the correction was not made")
    elif got[1] != spare_id:
        fail(f"the medicine was not swapped: the line still holds "
             f"{got[1]}. A correction reported and not made is worse than "
             f"one refused.")
    elif "night" not in got[2].lower():
        fail(f"the directions still read {got[2]!r}")
    else:
        ok("and all three took effect - quantity, medicine and directions")

    after_cotri = shelf_of(db, med_ids[1])
    after_spare = shelf_of(db, spare_id)
    if after_cotri - before_cotri != 21:
        fail(f"the medicine recorded as leaving did not go back on the "
             f"shelf: {before_cotri} -> {after_cotri}, expected "
             f"{before_cotri + 21}. The register now disagrees with the "
             f"shelf, which is exactly what the old refusal protected.")
    elif before_spare - after_spare != 21:
        fail(f"the medicine that actually left was not taken off the shelf: "
             f"{before_spare} -> {after_spare}")
    else:
        ok("and the shelf was corrected both ways for the swap")

    # ---- 4 and 5: a refusal takes the whole correction with it ----------
    with tenancy.unscoped():
        db.expire_all()
        words_before = db.get(PrescriptionItem, ids[2]).dosage_instructions
    r = correct([
        {"item_id": ids[2], "dosage_instructions": "One puff when needed"},
        {"item_id": ids[3], "quantity": 2},
    ], "Trying to cut a line below what has gone out.")
    if r.status_code == 200:
        fail("A LINE WAS CUT TO 2 AFTER 12 HAD BEEN DISPENSED. The script "
             "now says less went out than the register says did.")
    elif "dispensed" not in r.text.lower():
        fail(f"the refusal did not say what was in the way: {r.text[:200]}")
    else:
        ok("a quantity below what has gone out is still refused")
        with tenancy.unscoped():
            db.expire_all()
            words_now = db.get(PrescriptionItem, ids[2]).dosage_instructions
        if words_now != words_before:
            fail("THE OTHER LINE IN THE SAME CALL WAS WRITTEN ANYWAY. A "
                 "correction that half-lands leaves a script nobody can "
                 "describe - either all of it happens or none of it does.")
        else:
            ok("and nothing else in that call was written")

    # ---- 3: a dispensed line can be taken off, and the stock goes back --
    before_diclo = shelf_of(db, med_ids[3])
    r = correct([{"item_id": ids[3], "remove": True}],
                "Captured twice - it was never on the prescription.")
    if r.status_code != 200:
        fail(f"taking a dispensed line off answered {r.status_code}: "
             f"{r.text[:240]}. The commonest correction at a counter is the "
             f"wrong medicine keyed onto a script that has since gone out, "
             f"and refusing it keeps a script that says something untrue.")
    else:
        with tenancy.unscoped():
            db.expire_all()
            gone = db.get(PrescriptionItem, ids[3])
        if gone is not None:
            fail("the call was accepted and the line is still on the script")
        else:
            ok("a dispensed line can be taken off the script")
        after_diclo = shelf_of(db, med_ids[3])
        if after_diclo - before_diclo != 12:
            fail(f"what physically left the shelf did not go back on it: "
                 f"{before_diclo} -> {after_diclo}, expected "
                 f"{before_diclo + 12}")
        else:
            ok("and what had gone out went back on the shelf")


def the_console_route(client, db, boss, rx_id, med_ids, spare_id):
    """And the same thing through `/revise`, which is what Finish sends.

    THE CONSOLE DOES NOT CALL `/correct`. Pressing Finish on a script opened
    through Alter reconciles the whole table with `/revise`, and `/revise`
    used to refuse any script that had dispensed anything - which is the
    exact dead end that was photographed:

        AMOXICILLIN, SALBUTAMOL, DICLOFENAC have already been dispensed on
        RX261100005, so nothing was dispensed now.

    So the guard has to walk that door too. A fix that only reaches
    `/correct` leaves the console exactly where it was.
    """
    with tenancy.unscoped():
        db.expire_all()
    from app.models import PrescriptionItem
    rows = [i for i in (db.query(PrescriptionItem)
                        .filter(PrescriptionItem.prescription_id == rx_id)
                        .order_by(PrescriptionItem.id).all())]
    grant = client.post("/api/step-up", headers=boss,
                        json={"action": "script.alter", "password": PASSWORD})
    token = (grant.json() or {}).get("token", "")
    # READ AS A NUMBER, NOT OFF THE ROW. `rows[0]` is a live ORM object and
    # the swap below changes its `product_id`, so asking it afterwards which
    # medicine it USED to hold gives the new one - and the shelf check then
    # measures the wrong product and reports a fault that is the guard's.
    # Caught by this guard failing on correct code, which is the cheap way
    # round.
    was_product = int(rows[0].product_id)
    was_qty = int(rows[0].quantity or 0)
    #: What has actually gone out on that line, which is what moves.
    gone = sum((d.quantity or 0) for d in (rows[0].dispensings or []))
    #: A medicine the script does not hold, so the swap cannot collide with
    #: a line that is already there.
    target = next(m for m in med_ids if m not in
                  {int(i.product_id) for i in rows})
    before = shelf_of(db, was_product)
    r = client.post(
        f"/api/prescriptions/{rx_id}/revise",
        headers={**boss, "X-Step-Up": token},
        json={"lines": [
            # The whole table, as the console sends it - the first line's
            # medicine swapped, the rest unchanged.
            {"item_id": rows[0].id, "product_id": target,
             "quantity": rows[0].quantity,
             "dosage_instructions": rows[0].dosage_instructions or "",
             "icd10_code": rows[0].icd10_code or ""},
        ] + [{"item_id": i.id, "product_id": i.product_id,
              "quantity": i.quantity,
              "dosage_instructions": i.dosage_instructions or "",
              "icd10_code": i.icd10_code or ""} for i in rows[1:]],
            "reason": "Corrected at the counter before dispensing"})
    _ = (was_qty, spare_id)
    if r.status_code != 200:
        fail(f"THE PHOTOGRAPHED DEAD END. The console's own route, "
             f"`/revise`, answered {r.status_code} on a dispensed script: "
             f"{r.text[:240]}")
        return
    ok("the console's route corrects a dispensed script too")
    with tenancy.unscoped():
        db.expire_all()
        now = db.get(PrescriptionItem, rows[0].id)
        held = now.product_id if now else None
    if held != target:
        fail(f"`/revise` reported a correction and the line still holds "
             f"{held}")
    elif shelf_of(db, was_product) - before != gone:
        fail("`/revise` swapped the medicine and did NOT move the stock, "
             "which is the naive rewrite the old refusal existed to "
             "prevent. The shelf now names a medicine the patient never "
             "received.")
    else:
        ok("and it moved the stock, which is why it may do this at all")


def plant() -> int:
    """Put the blanket refusal back, exactly as it was.

    The bug was one `if` covering every line of the script, so the plant is
    that `if`: a script with anything dispensed on it refused as a whole.
    """
    path = (ROOT / "backend" / "app" / "routers"
            / "dispensing_extras_router.py")
    original = path.read_text(encoding="utf-8")
    anchor = ("    for ask in [l for l in lines if not l.remove]:")
    if anchor not in original:
        print("the anchor this plant replaces is gone; the guard needs "
              "rewriting against the current code")
        return 1
    hurt = original.replace(
        anchor,
        "    if any(i.dispensings for i in (rx.items or [])):\n"
        "        raise HTTPException(\n"
        "            status_code=400,\n"
        "            detail='has already been dispensed, so it cannot be "
        "revised as a whole.')\n" + anchor,
        1)
    path.write_text(hurt, encoding="utf-8")
    try:
        # A FRESH PROCESS, AND NO BYTECODE. This process has already imported
        # the router, so re-reading the file here would test the version in
        # memory; and a .pyc written now outlives the restore below and
        # fails the next honest run on correct source.
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        out = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                             capture_output=True, text=True, env=env,
                             cwd=str(ROOT / "backend"))
    finally:
        path.write_text(original, encoding="utf-8")
    noticed = out.returncode != 0
    print(out.stdout[-2500:])
    print("PLANT NOTICED" if noticed else
          "PLANT NOT NOTICED - this guard does not hold the rule it claims to")
    return 0 if noticed else 1


def report() -> int:
    from fastapi.testclient import TestClient
    import app.main as main

    db, boss_id, patient_id, doctor_id, med_ids, spare_id = a_shop()
    client = TestClient(main.app)
    walk(client, db, boss_id, patient_id, doctor_id, med_ids, spare_id)
    if not [l for l in said if l.startswith("FAIL")]:
        from app.models import Prescription
        with tenancy.unscoped():
            rx_id = db.query(Prescription).order_by(
                Prescription.id.desc()).first().id
        the_console_route(client, db, _head(db, boss_id), rx_id, med_ids,
                          spare_id)
    for line in said:
        print(line)
    bad = [l for l in said if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(said)} checks failed.")
        return 1
    print(f"All {len(said)} checks passed: a whole script is corrected in "
          f"one call, dispensed lines included.")
    return 0


if __name__ == "__main__":
    raise SystemExit(plant() if PLANTING else report())
