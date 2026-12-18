# -*- coding: utf-8 -*-
"""An authorisation is spent when the medicine goes out, not when a line is made.

WHAT WENT WRONG

A supervisor types a code to authorise a price. The approval is written
against the line it was given for. `_hand_set_price` then refused it the
moment that line sat on a DIFFERENT script - which is right against a second
line helping itself to one approval, and wrong in the case the counter
actually hits:

  1. the price is authorised on a line, somebody typing their code for it
  2. the funder refuses the claim - 161, a biometric link, anything
  3. the counter presses "Put these on a new script", which is the button
     this product puts in front of them for exactly this moment
  4. the new script's lines are new rows; the approval still points at the
     old ones; every line comes back "That price authorisation has already
     been used"

Nothing had been used. The old script dispensed nothing, claimed nothing and
will never be touched again. A supervisor has to walk back to the counter and
type the same code a second time, with a sick patient waiting - which was
photographed on 17 December 2026 as four stacked refusals on one script.

Measured on production the same day: 1,925 authorisations are bound to a
line, and 246 of those lines NEVER DISPENSED.

The till never had this bug. `pos_router._hand_set_price` asks
`sale_item_id or used_at`, which is a real spend. This asks the same question
in a script's terms.

WHAT IS CHECKED

  a refused script       the line never dispensed, so the approval moves to
                         the retry. This is the whole complaint.
  a dispensed line       REFUSED. A second line reaching for one approval is
                         what the rule is for, and it still is.
  a reversed dispensing  moves. The medicine came back; nothing went out.
  the same script        allowed - a draft is saved by replacing every item,
                         and a script is temp-saved and then finished.
  the other three rules  somebody else's code, another medicine, and a claim
                         authorisation read as a price - all still refused.

Run: python qa/an-authorisation-is-spent-when-the-medicine-goes-out.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
RX = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"an-authorisation-spent-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from fastapi import HTTPException
    from app import branch_scope, models, tenancy
    from app.database import Base, SessionLocal, engine
    from app.routers import prescriptions_router as pr

    Base.metadata.create_all(engine)
    bad: list[str] = []

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)

        shop = models.Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        user = models.User(username="guard", full_name="A Guard",
                           password_hash="x", pharmacy_id=shop.id)
        other = models.User(username="guard2", full_name="Another Guard",
                            password_hash="x", pharmacy_id=shop.id)
        med = models.Product(name="A MEDICINE", unit_price=10.0,
                             pharmacy_id=shop.id)
        med2 = models.Product(name="ANOTHER MEDICINE", unit_price=10.0,
                              pharmacy_id=shop.id)
        who = models.Patient(first_name="A", last_name="Patient",
                             pharmacy_id=shop.id)
        db.add_all([user, other, med, med2, who])
        db.flush()

        def script():
            rx = models.Prescription(patient_id=who.id, pharmacy_id=shop.id)
            db.add(rx)
            db.flush()
            item = models.PrescriptionItem(prescription_id=rx.id,
                                           product_id=med.id, quantity=1,
                                           pharmacy_id=shop.id)
            db.add(item)
            db.flush()
            return rx, item

        def approval(item, kind="price", by=None, product=None):
            row = models.PriceOverride(
                product_id=(product or med).id, was=10.0, now=5.0,
                requested_by_id=(by or user).id, prescription_item_id=item.id,
                pharmacy_id=shop.id, kind=kind)
            db.add(row)
            db.flush()
            return row

        def went_out(item, reversed_at=None):
            db.add(models.Dispensing(prescription_item_id=item.id, quantity=1,
                                     dispensed_by_id=user.id,
                                     dispensed_at=datetime.utcnow(),
                                     reversed_at=reversed_at,
                                     pharmacy_id=shop.id))
            db.flush()
            db.expire_all()

        def taken(row, rx_id):
            """What the console gets back, as a word."""
            try:
                pr._hand_set_price(db, user, row.id, med.id, rx_id=rx_id)
                return "allowed"
            except HTTPException as e:
                return str(e.detail)

        # 1. THE REFUSED SCRIPT, PUT ON A NEW ONE. The complaint itself.
        refused_rx, refused_item = script()
        held = approval(refused_item)
        retry_rx, _ = script()
        said = taken(held, retry_rx.id)
        if said != "allowed":
            bad.append(
                "a claim was refused and the lines were put on a new script, "
                "and the price authorisation would not travel with them: "
                f"\"{said}\". Nothing had been dispensed on the old script.")

        # 2. A LINE THAT ACTUALLY WENT OUT. The rule's real job.
        gone_rx, gone_item = script()
        spent = approval(gone_item)
        went_out(gone_item)
        second_rx, _ = script()
        said = taken(spent, second_rx.id)
        if said == "allowed":
            bad.append(
                "an authorisation whose line HAS been dispensed was accepted "
                "on a second script. One approval has become a standing "
                "discount, which is what this rule exists to stop.")

        # 3. A REVERSED DISPENSING IS NOT A DISPENSING.
        back_rx, back_item = script()
        unspent = approval(back_item)
        went_out(back_item, reversed_at=datetime.utcnow())
        third_rx, _ = script()
        said = taken(unspent, third_rx.id)
        if said != "allowed":
            bad.append(
                "the medicine was handed over and then reversed, so nothing "
                f"went out, and the authorisation was still refused: \"{said}\".")

        # 4. THE SAME SCRIPT, REWRITTEN. Temp save must not destroy a price.
        same_rx, same_item = script()
        again = approval(same_item)
        if taken(again, same_rx.id) != "allowed":
            bad.append(
                "a script saved and then finished lost the price it had just "
                "been given a password for.")

        # 5. ITS OWN LINE, AFTER THAT LINE HAS GONE OUT. This is where the
        #    same-script rule carries weight: a script that has dispensed and
        #    is then re-saved must keep the price it was authorised, because
        #    the approval is ON that line, not reaching across to another.
        own_rx, own_item = script()
        its_own = approval(own_item)
        went_out(own_item)
        said = taken(its_own, own_rx.id)
        if said != "allowed":
            bad.append(
                "a script that had dispensed was saved again and lost its own "
                f"authorised price: \"{said}\". The approval is on that very "
                "line; it is not reaching across to a second one.")

        # 6. THE THREE RULES THAT MUST NOT HAVE MOVED.
        _, mine = script()
        theirs = approval(mine, by=other)
        if "somebody else" not in taken(theirs, None):
            bad.append("an authorisation issued to another user was accepted.")
        _, line = script()
        wrong_med = approval(line, product=med2)
        if "different medicine" not in taken(wrong_med, None):
            bad.append("an authorisation for another medicine was accepted "
                       "as this one's price.")
        _, cl = script()
        claim = approval(cl, kind="claim")
        if "not a price" not in taken(claim, None).lower() + \
                taken(claim, None):
            bad.append("a CLAIM authorisation was read as a price, which "
                       "charges the patient what the scheme was to be asked.")
        db.rollback()
    return bad


PLANTS = [
    (RX,
     """    return any((d.quantity or 0) > 0 and getattr(d, "reversed_at", None) is None
               for d in (held.dispensings or []))""",
     """    return True""",
     "a line on another script is 'used' again, dispensed or not",
     "would not travel with them"),
    (RX,
     """    return any((d.quantity or 0) > 0 and getattr(d, "reversed_at", None) is None
               for d in (held.dispensings or []))""",
     """    return False""",
     "nothing is ever spent, so one approval is a standing discount",
     "standing discount"),
    (RX,
     """    if rx_id is not None and held.prescription_id == rx_id:
        return False""",
     """    if False:
        return False""",
     "the same script counts as a second one",
     "lost its own authorised price"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:700])
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: an authorisation travels to a retry when nothing went "
              "out, and is refused once the medicine has.")
    raise SystemExit(1 if problems else 0)
