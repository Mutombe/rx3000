"""Correcting a script re-prices its bag and moves the stock, once.

WHAT WENT WRONG, REPRODUCED RATHER THAN SUPPOSED

Reported from the counter on 1 January 2027: after altering a script in the
console "the prices are not changing, the altered version is inheriting the
prices from the previous script version", and "sometimes it creating a new
script completly after altering".

Both were one cause and both were reproduced against the running API the same
morning. A script for 10 units at 18.00 was dispensed, altered to 40, and sent
again the way the console sends a correction:

  inside two minutes   `already_at_the_till` called it the same press and
                       returned the standing sale untouched - 10 units,
                       180.00, against a script that now said 40. The till
                       would have collected 180.00 for 720.00 of medicine.

  after two minutes    a 409, overruled because the correction has to go
                       through, and then TWO pending sales stood against one
                       script line - 180.00 and 720.00 - with two dispensing
                       rows, 10 and 40, and the shelf down FIFTY units for a
                       patient owed forty.

The duplicate check had two answers, the same press and a real further supply,
and a correction is neither. Which one it fell into depended on a stopwatch.

THE STOCK RULE THIS ALSO GUARDS, stated by the pharmacy in these words: "if we
alter a script, it means something in the stock quantitues changes, imagine we
have changed a script from drug x to y, it means whatever had been taken when
we dispensed x is returned and y has been reduced instead, it goes the same if
we change the quantity".

WHAT IS ASSERTED, by calling the rules rather than by reading them:

  the bag is superseded      correcting a script takes the unpaid bag away
                             rather than leaving it beside the new one
  the shelf is put back      what physically left on the superseded bag goes
                             back, as its own movement
  a paid bag is refused      money that changed hands is not rewritten behind
                             the counter, and the refusal names the invoice
  the register is refused    a controlled line is corrected by a signed entry,
                             never by deleting what the register refers to
  a live claim is refused    undoing a dispensing behind a claim the funder
                             still holds would leave them holding a claim
                             against a bill that no longer exists

    python -E qa/a-corrected-script-is-one-bag-not-two.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

#: Its own file, per `a-guard-gets-its-own-database`.
_db = pathlib.Path(tempfile.gettempdir()) / "qa_corrected_bag.db"
if _db.exists():
    _db.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_db.as_posix()}"

from fastapi import HTTPException                             # noqa: E402

from app.database import Base, engine, SessionLocal           # noqa: E402
from app import models as m                                   # noqa: E402
from app.services import correcting_the_bag                    # noqa: E402
from app.tenancy import set_current_pharmacy                   # noqa: E402

PASS, FAIL = [], []


def ok(what: str) -> None:
    PASS.append(what)
    print(f"  ok   {what}")


def no(what: str, why: str) -> None:
    FAIL.append(what)
    print(f"  X    {what}\n       {why}")


def build():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    shop = m.Pharmacy(name="Guard Pharmacy", active=True)
    db.add(shop)
    db.flush()
    set_current_pharmacy(shop.id)
    who = m.User(username="dispenser", full_name="A Dispenser",
                 password_hash="x", role="pharmacist", pharmacy_id=shop.id)
    sick = m.Patient(first_name="A", last_name="PATIENT", pharmacy_id=shop.id)
    pill = m.Product(name="ACTRAPID 100IU/ml", unit_price=18.0,
                     quantity_on_hand=100, pharmacy_id=shop.id)
    db.add_all([who, sick, pill])
    db.flush()
    db.commit()
    return db, shop, who, sick, pill


def a_script_at_the_till(db, shop, who, sick, pill, *, qty: int,
                         status: str = "pending", number: str = "INV0001"):
    """A script dispensed and sitting unpaid: line, sale, sale line, dispensing."""
    rx = m.Prescription(patient_id=sick.id, pharmacy_id=shop.id,
                        status="active", rx_number=f"RX{number[-4:]}")
    db.add(rx)
    db.flush()
    line = m.PrescriptionItem(prescription_id=rx.id, product_id=pill.id,
                              quantity=qty, pharmacy_id=shop.id)
    db.add(line)
    db.flush()
    sale = m.Sale(sale_number=number, patient_id=sick.id, status=status,
                  total=round(18.0 * qty, 2), subtotal=round(18.0 * qty, 2),
                  pharmacy_id=shop.id,
                  created_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    db.add(sale)
    db.flush()
    db.add(m.SaleItem(sale_id=sale.id, product_id=pill.id,
                      prescription_item_id=line.id, quantity=qty,
                      unit_price=18.0, line_total=round(18.0 * qty, 2),
                      pharmacy_id=shop.id))
    db.add(m.Dispensing(prescription_item_id=line.id, quantity=qty,
                        dispensed_by_id=who.id, sale_id=sale.id,
                        pharmacy_id=shop.id))
    # What the dispensing took off the shelf.
    pill.quantity_on_hand = (pill.quantity_on_hand or 0) - qty
    db.flush()
    db.commit()
    return rx, line, sale


def main() -> int:
    db, shop, who, sick, pill = build()

    # ------------------------------------------- 1. the bag is superseded
    rx, line, sale = a_script_at_the_till(db, shop, who, sick, pill,
                                          qty=10, number="INV0001")
    shelf_before = pill.quantity_on_hand          # 90, ten having gone out
    said = correcting_the_bag.supersede(db, rx, [line], sale, user=who,
                                        reason="corrected and sent again")
    db.commit()
    db.refresh(pill)
    db.refresh(sale)

    if sale.status != "void":
        no("the bag being corrected is taken away",
           f"{sale.sale_number} is still {sale.status}, so the corrected "
           f"dispensing would stand beside it and the counter would see two")
    else:
        ok("the unpaid bag being corrected is voided, not left standing")

    if pill.quantity_on_hand != shelf_before + 10:
        no("what left the shelf on that bag goes back",
           f"the shelf is {pill.quantity_on_hand} and should be "
           f"{shelf_before + 10}; the corrected dispensing takes its own "
           f"quantity, so without this the shelf is down twice")
    else:
        ok("what physically left on the superseded bag is back on the shelf")

    left = db.query(m.Dispensing).filter(
        m.Dispensing.prescription_item_id == line.id).count()
    if left:
        no("the superseded dispensing rows go with the bag",
           f"{left} row(s) remain, so the patient is recorded as having had "
           f"the medicine twice")
    else:
        ok("the superseded dispensing rows go with the bag")

    # READ WITHOUT THE TENANCY SCOPE. `move_stock` leaves the stamping to
    # the session's listener, which in the running app sets it on every row -
    # 137 of 137 in the development database. In a guard's own process there
    # is no request to hang that context on, so a scoped query here would
    # report the movement missing when it is sitting in the table.
    from sqlalchemy import text as _sql
    moved = list(db.execute(_sql(
        "select reason_code, notes from stock_movements "
        "where reason_code = 'script_altered'")).all())
    if not moved:
        no("the return is its own movement",
           "the shelf changed with nothing on the record explaining it")
    elif not any("back on the shelf" in (row[1] or "").lower() for row in moved):
        no("the movement says why the stock came back",
           "a correction that moves the shelf without explaining itself is "
           "a count nobody can reconcile")
    else:
        ok("the return is written as its own movement, naming the script")

    if not any("back on the shelf" in s for s in said["undone"]):
        no("what was undone is said back to the screen",
           f"it returned {said['undone']}, so the counter is not told why "
           f"the earlier bag vanished")
    else:
        ok("what was undone is said back, so the counter knows where it went")

    # ------------------------------------------------- 2. a paid bag is not
    rx2, line2, paid = a_script_at_the_till(db, shop, who, sick, pill,
                                            qty=5, status="paid",
                                            number="INV0002")
    try:
        correcting_the_bag.supersede(db, rx2, [line2], paid, user=who,
                                     reason="corrected")
        no("a bag somebody has paid for is refused",
           "it was re-priced behind the counter; money that has changed "
           "hands is corrected by a credit at the till, in daylight")
    except HTTPException as exc:
        db.rollback()
        if "INV0002" not in str(exc.detail):
            no("the refusal names the invoice",
               f"it said {exc.detail!r}, which nobody can act on")
        elif "till" not in str(exc.detail).lower():
            no("the refusal names the way out",
               f"it said {exc.detail!r} and never says to credit it")
        else:
            ok("a paid bag is refused, naming the invoice and the way out")

    # --------------------------------------- 3. the controlled register is not
    rx3, line3, bag3 = a_script_at_the_till(db, shop, who, sick, pill,
                                            qty=7, number="INV0003")
    db.add(m.RegisterEntry(prescription_item_id=line3.id, product_id=pill.id,
                           entry_type="dispense", quantity_delta=-7, schedule=6,
                           user_id=who.id, pharmacy_id=shop.id))
    db.commit()
    try:
        correcting_the_bag.supersede(db, rx3, [line3], bag3, user=who,
                                     reason="corrected")
        no("a line written into the controlled register is refused",
           "the register entry would have been left describing a dispensing "
           "that no longer exists; it is corrected by a signed entry")
    except HTTPException as exc:
        db.rollback()
        if "register" not in str(exc.detail).lower():
            no("the refusal names the register",
               f"it said {exc.detail!r}")
        else:
            ok("a controlled line in the register is refused, naming it")

    # ------------------------------------------- 4. a live claim is not either
    rx4, line4, bag4 = a_script_at_the_till(db, shop, who, sick, pill,
                                            qty=3, number="INV0004")
    aid = m.MedicalAid(name="A FUNDER", scheme_code="AF")
    db.add(aid)
    db.flush()
    db.add(m.Claim(sale_id=bag4.id, status="APPROVED", claim_number="CLM9",
                   patient_id=sick.id, medical_aid_id=aid.id,
                   pharmacy_id=shop.id))
    db.commit()
    try:
        correcting_the_bag.supersede(db, rx4, [line4], bag4, user=who,
                                     reason="corrected")
        no("a bag behind a claim the funder holds is refused",
           "the funder would be left holding CLM9 against a bill that no "
           "longer exists")
    except HTTPException as exc:
        db.rollback()
        if "CLM9" not in str(exc.detail):
            no("the refusal names the claim",
               f"it said {exc.detail!r}, so nobody knows which to reverse")
        else:
            ok("a bag behind a live claim is refused, naming the claim")

    # ----------------- 5. the route actually asks, on a correction and only then
    route = (ROOT / "backend" / "app" / "routers"
             / "prescriptions_router.py").read_text(encoding="utf-8")
    if "correcting_the_bag.standing_bag" not in route:
        no("the dispense route supersedes the bag on a correction",
           "nothing calls it, so every correction goes back to being a "
           "duplicate press or a second supply")
    elif 'and not getattr(body, "altering", False)' not in route:
        no("the duplicate check stands aside for a correction",
           "a correction still reaches it and is asked to confirm it is a "
           "further supply, which is how the two bags were made")
    else:
        ok("the route supersedes on a correction and only then")

    print(f"\n  {len(PASS)} passed, {len(FAIL)} failed\n")
    return 1 if FAIL else 0


#: Each turns a rule back off at its source, to prove the check above would
#: have noticed. Real edits, re-run in a fresh process.
PLANTS = {
    "the standing bag is left alone": [
        "backend/app/services/correcting_the_bag.py",
        "        sale.status = \"void\"",
        "        sale.status = sale.status",
    ],
    "the stock is not put back": [
        "backend/app/services/correcting_the_bag.py",
        "        if gone and item is not None and item.product is not None:",
        "        if False and item is not None and item.product is not None:",
    ],
    "a paid bag is re-priced anyway": [
        "backend/app/services/correcting_the_bag.py",
        '    if (sale.status or "") not in UNPAID:',
        "    if False:",
    ],
    "the register stops refusing": [
        "backend/app/services/correcting_the_bag.py",
        "    _refuse_if_the_register_holds_it(db, items)",
        "    pass  # _refuse_if_the_register_holds_it(db, items)",
    ],
    "the duplicate check catches corrections again": [
        "backend/app/routers/prescriptions_router.py",
        '            and not getattr(body, "altering", False):',
        "            and True:",
    ],
}


def plant() -> int:
    missed = []
    for name, (rel, frm, to) in PLANTS.items():
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        if frm not in was:
            print(f"  ??   could not plant: {name}")
            missed.append(name)
            continue
        path.write_text(was.replace(frm, to, 1), encoding="utf-8")
        try:
            # A fresh process and no bytecode: this one has already imported
            # the module, and a .pyc written now outlives the restore.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(HERE / pathlib.Path(__file__).name)],
                cwd=ROOT, capture_output=True, env=env)
            if done.returncode == 0:
                print(f"  X    NOT CAUGHT: {name}")
                missed.append(name)
            else:
                print(f"  ok   caught: {name}")
        finally:
            path.write_text(was, encoding="utf-8")
            for junk in (ROOT / rel).parent.glob("__pycache__/*.pyc"):
                try:
                    junk.unlink()
                except OSError:
                    pass
    print(f"\n  {len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught\n")
    return 1 if missed else 0


if __name__ == "__main__":
    print(__doc__.strip().split("\n")[0])
    print()
    sys.exit(plant() if "--plant" in sys.argv else main())
