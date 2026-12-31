"""Correcting a dispensed line's DIRECTIONS is allowed; its medicine is not.

WHAT WAS WRONG.

`POST /prescriptions/{id}/alter` refused every edit to any line that had been
dispensed, with one sentence covering all of them:

    ASPIRIN 300MG 1000S has already been dispensed and cannot be altered -
    the register would no longer match the medicine. Reverse the dispensing
    first, or capture a new script.

The reason given is true of exactly one of the things that sentence refuses.
The register records a product and a quantity. Correcting the WORDS ON THE
LABEL cannot make it disagree with anything, because the register has never
held the directions.

So a dispenser fixing a typo on an aspirin label was told to reverse a real
dispensing - a reversal that goes to the funder, and which
`a-dispensing-is-single-use` records BonVie will not let the line be
re-claimed after. The way round the hold was worse than what it prevented,
which is what `a-hold-is-a-prediction-not-a-rule` is about.

WHAT MUST STAY REFUSED, and this guard holds both halves:

  * a QUANTITY cut below what has already gone out
  * emptying a script of its last medicine

(The MEDICINE on a dispensed line and REMOVING one were both on this list
and are not any more - they are answered rather than refused, by moving the
stock. `a-whole-script-is-corrected-at-once` holds those two.)

WHY A GUARD. The fix is a narrowing, and a narrowing is the easiest kind of
change to over-apply: one more `if` in the wrong place and the medicine
becomes editable too, which is the thing the original rule existed to stop.
Both directions are asserted here, so neither can drift without failing.

Run:   python -E qa/a-dispensed-line-can-still-be-corrected.py [--plant]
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

SCRATCH = Path(tempfile.gettempdir()) / "alter-after-dispensing.db"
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
        # ADMIN AND all_branches, because altering is a stepped-up action and
        # the guard is not here to test who may do it.
        boss = User(pharmacy_id=shop.id, username="tapiwa", role="admin",
                    full_name="Tapiwa Zulu", active=True, all_branches=True,
                    password_hash=auth.hash_password(PASSWORD))
        db.add(boss)
        patient = Patient(pharmacy_id=shop.id, first_name="Ada",
                          last_name="Moyo", phone="0772000000")
        db.add(patient)
        # The medicine from the report, and a second one to try to swap to.
        aspirin = Product(pharmacy_id=shop.id, name="ASPIRIN 300MG 1000S",
                          category="medicine", units_per_pack=1000,
                          cost_price=4.0, unit_price=9.0,
                          quantity_on_hand=500)
        other = Product(pharmacy_id=shop.id, name="PARACETAMOL 500MG 24S",
                        category="medicine", units_per_pack=24,
                        cost_price=0.5, unit_price=1.5, quantity_on_hand=500)
        doctor = Doctor(pharmacy_id=shop.id, name="Dr N Chitepo",
                        practice_number="0101234")
        db.add_all([aspirin, other, doctor])
        db.commit()

        # Dated batches at the branch: dispensing reads these, not the
        # product's group total, and an undated batch is not sellable.
        from datetime import date, timedelta
        good = date.today() + timedelta(days=365)
        db.add_all([
            StockBatch(pharmacy_id=shop.id, product_id=aspirin.id,
                       branch_id=branch.id, batch_number="B-ASP",
                       quantity_received=500, quantity_remaining=500,
                       expiry_date=good, status="active"),
            StockBatch(pharmacy_id=shop.id, product_id=other.id,
                       branch_id=branch.id, batch_number="B-PCM",
                       quantity_received=500, quantity_remaining=500,
                       expiry_date=good, status="active"),
        ])
        db.commit()
        return (db, boss.id, patient.id, aspirin.id, other.id, doctor.id)


def _head(db, user_id):
    with tenancy.unscoped():
        return {"Authorization":
                f"Bearer {auth.create_token(db.get(User, user_id), db)}"}


def walk(client, db, boss_id, patient_id, aspirin_id, other_id, doctor_id):
    boss = _head(db, boss_id)

    def shelf_of(product_id: int) -> float:
        """What the shelf says, read fresh.

        UNSCOPED AND EXPIRED, both for the same reason: this session has
        already read these rows, and a correction made through the HTTP
        client wrote them in another one. Reading our own cached copy would
        report the shelf as it was before the thing under test happened.
        """
        from app.models import Product
        with tenancy.unscoped():
            db.expire_all()
            return float(getattr(db.get(Product, product_id),
                                 "quantity_on_hand", 0) or 0)

    r = client.post("/api/prescriptions", headers=boss, json={
        "patient_id": patient_id, "doctor_id": doctor_id,
        "items": [{"product_id": aspirin_id, "quantity": 30,
                   "dosage_instructions": "One twice a day"}],
    })
    if r.status_code not in (200, 201):
        fail(f"writing the script answered {r.status_code}: {r.text[:200]}")
        return
    rx = r.json()
    item_id = rx["items"][0]["id"]

    r = client.post(f"/api/prescriptions/{rx['id']}/dispense", headers=boss,
                    json={"item_ids": [item_id], "pharmacist_initial": "TZ"})
    if r.status_code != 200:
        fail(f"dispensing answered {r.status_code}: {r.text[:240]}")
        return
    ok("a line is written and dispensed in full")

    def alter(**body):
        """One alteration, with the authorisation it needs.

        STEPPED UP EVERY TIME, because a grant is single-use by design. The
        first version of this guard sent no `X-Step-Up` header at all and
        every call came back 428 Precondition Required - which looks exactly
        like a refusal, so three of the checks here PASSED for the wrong
        reason and reported that the rule under test was holding when nothing
        had reached it. That is why the refusal checks below also assert what
        the refusal SAYS: a guard that cannot tell "no" from "not asked" is
        not a guard.
        """
        grant = client.post("/api/step-up", headers=boss,
                            json={"action": "script.alter",
                                  "password": PASSWORD})
        if grant.status_code != 200:
            fail(f"could not get authority to alter: {grant.status_code} "
                 f"{grant.text[:160]}")
            return grant
        token = (grant.json() or {}).get("token", "")
        return client.post(f"/api/prescriptions/{rx['id']}/alter",
                           headers={**boss, "X-Step-Up": token},
                           json={"item_id": item_id, **body})

    # ---- THE REPORTED CASE: the label's words, on a dispensed line -------
    r = alter(dosage_instructions="One three times a day after food",
              reason="The doctor's directions were mis-keyed at capture.")
    if r.status_code != 200:
        fail("THE REPORTED FAULT. Correcting the DIRECTIONS on a dispensed "
             f"line answered {r.status_code}: {r.text[:200]} - so a typo on "
             "a label can only be fixed by reversing a real dispensing, "
             "which goes to the funder and which some funders will not let "
             "the line be re-claimed after.")
    else:
        ok("the directions on a dispensed line can be corrected")
        from app.models import PrescriptionItem
        with tenancy.unscoped():
            db.expire_all()
            now = db.get(PrescriptionItem, item_id)
            words = (getattr(now, "dosage_instructions", "") or "")
        if "three times" not in words:
            fail(f"the call was accepted but the line still reads {words!r}, "
                 f"so the correction was reported and not made")
        else:
            ok("and the correction actually reached the line")

    # ---- days of supply, same reasoning ---------------------------------
    r = alter(supply_days=14, reason="Thirty tablets is a fortnight at TDS.")
    if r.status_code != 200:
        fail(f"the days of supply on a dispensed line answered "
             f"{r.status_code}: {r.text[:160]}")
    else:
        ok("the days of supply can be corrected too")

    # ---- THE MEDICINE: CHANGED, AND THE SHELF CHANGED WITH IT -----------
    #
    # THIS CHECK USED TO REQUIRE A REFUSAL, AND IT WAS A FORTNIGHT OUT OF
    # DATE. Written 29 November against the rule that a dispensed line's
    # medicine can never change; `a56ef365` on 15 December took that rule out
    # on purpose - "Correcting a script is a state the counter is in, not a
    # set of exceptions". The refusal was right about the danger and wrong
    # about the remedy: a counter told to reverse a real dispensing in order
    # to fix which medicine it names does neither, and keeps a script that
    # says something untrue.
    #
    # So the danger is answered instead of refused, and THAT is what this
    # checks. The medicine that was recorded as leaving goes back on the
    # shelf, the one that actually left comes off, and the sale line - which
    # is what a claim is built from - is corrected to name it. A swap that
    # moved no stock would be the original fault with the guard switched off.
    before_old = shelf_of(aspirin_id)
    before_new = shelf_of(other_id)
    r = alter(product_id=other_id,
              reason="The wrong medicine was recorded against this line.")
    if r.status_code != 200:
        fail(f"the medicine on a dispensed line could not be corrected: "
             f"{r.status_code} {r.text[:160]}. A counter sent to reverse a "
             f"real dispensing to fix a name does neither.")
    else:
        ok("the medicine on a dispensed line can be corrected")
        after_old = shelf_of(aspirin_id)
        after_new = shelf_of(other_id)
        if after_old - before_old != 30:
            fail(f"the medicine that was recorded as leaving did not go back "
                 f"on the shelf: {before_old} -> {after_old}, expected "
                 f"{before_old + 30}. The register now disagrees with the "
                 f"shelf, which is exactly what the old refusal was "
                 f"protecting.")
        elif before_new - after_new != 30:
            fail(f"the medicine that actually left was not taken off the "
                 f"shelf: {before_new} -> {after_new}, expected "
                 f"{before_new - 30}")
        else:
            ok("and the shelf was corrected both ways")
        with tenancy.unscoped():
            db.expire_all()
            from app.models import SaleItem
            sold = (db.query(SaleItem)
                    .filter(SaleItem.prescription_item_id == item_id).first())
        if sold is not None and sold.product_id != other_id:
            fail("the sale still names the old medicine, so the receipt and "
                 "any claim built from it describe a drug the patient never "
                 "received")
        elif sold is not None:
            ok("and the sale line names what actually left")

    r = alter(quantity=5, reason="Trying to cut it below what has gone out.")
    if r.status_code == 200:
        fail("A LINE WAS CUT TO 5 AFTER 30 HAD BEEN DISPENSED. The script "
             "now says less went out than the register says did.")
    else:
        ok("a quantity below what has gone out is still refused")

    # REMOVING A DISPENSED LINE IS NO LONGER REFUSED FOR BEING DISPENSED -
    # it undoes what it did; see `a-whole-script-is-corrected-at-once`, which
    # holds that rule and checks the stock goes back.
    #
    # What is asserted here is the rule that DOES still apply to this script,
    # and it is a different one: it has a single line, and a script with no
    # medicine on it is not a script. Asserted by the SENTENCE and not only
    # by the status, because this check used to read "removing a dispensed
    # line is still refused" and passed on this refusal instead - a guard
    # agreeing with itself about a rule that had already changed.
    r = alter(remove=True, reason="Trying to empty the script.")
    if r.status_code == 200:
        fail("THE LAST MEDICINE WAS TAKEN OFF THE SCRIPT, leaving a script "
             "with nothing on it. Voiding the whole thing is the way to get "
             "rid of it.")
    elif "only medicine" not in r.text.lower():
        fail(f"the last line was refused for the wrong reason, so this "
             f"check is no longer about what it says: {r.text[:200]}")
    else:
        ok("the last medicine cannot be taken off, and says so")

    # ---- and a RAISE is allowed, which leaves more to follow -------------
    r = alter(quantity=60, reason="The script was for sixty, not thirty.")
    if r.status_code != 200:
        fail(f"raising the quantity on a dispensed line answered "
             f"{r.status_code}: {r.text[:160]}. Raising contradicts nothing "
             f"- thirty went out and thirty more are owed.")
    else:
        ok("the quantity can still be raised, leaving more to follow")


def plant() -> int:
    """Put the blanket refusal back, exactly as it was.

    The bug this guard is about was one `if`, so the plant is one `if`: every
    edit to a dispensed line refused, whatever the edit was.
    """
    path = (ROOT / "backend" / "app" / "routers"
            / "dispensing_extras_router.py")
    original = path.read_text(encoding="utf-8")
    anchor = "    gone = sum((d.quantity or 0) for d in (item.dispensings or []))"
    if anchor not in original:
        print("the anchor this plant replaces is gone; the guard needs "
              "rewriting against the current code")
        return 1
    hurt = original.replace(
        anchor,
        "    if item.dispensings:\n"
        "        raise HTTPException(\n"
        "            status_code=400,\n"
        "            detail='has already been dispensed and cannot be "
        "altered')\n" + anchor,
        1)
    path.write_text(hurt, encoding="utf-8")
    try:
        # A FRESH PROCESS, AND NO BYTECODE. This process has already imported
        # the router, so re-reading the file here would test the version in
        # memory; and a .pyc written now outlives the restore below and fails
        # the next honest run on correct source.
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        out = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                             capture_output=True, text=True, env=env,
                             cwd=str(ROOT / "backend"))
    finally:
        path.write_text(original, encoding="utf-8")
    noticed = out.returncode != 0
    print(out.stdout[-2000:])
    print("PLANT NOTICED" if noticed else
          "PLANT NOT NOTICED - this guard does not hold the rule it claims to")
    return 0 if noticed else 1


def report() -> int:
    from fastapi.testclient import TestClient
    import app.main as main

    db, boss_id, patient_id, aspirin_id, other_id, doctor_id = a_shop()
    client = TestClient(main.app)
    walk(client, db, boss_id, patient_id, aspirin_id, other_id, doctor_id)
    for line in said:
        print(line)
    bad = [l for l in said if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(said)} checks failed.")
        return 1
    print(f"All {len(said)} checks passed: a dispensed line can be "
          f"corrected, medicine included, and the shelf moves with it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(plant() if PLANTING else report())
