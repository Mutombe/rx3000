# -*- coding: utf-8 -*-
"""Dispensing again after "not dispensed" takes a new number.

WHAT WENT WRONG

"Not dispensed" is the right undo and it does the right things:
`non_dispense` deletes the dispensings, hands back the repeat it consumed,
clears any open hold, writes a ScriptChange - and CANCELS THE SCRIPT.

The console went on holding that script. So a dispenser who marked a script
not dispensed and then dispensed it again was dispensing against a cancelled
record, with the same lines and a fresh authorisation code.

AND IT DID NOT EVEN FAIL CLEANLY. The walk got all the way to putting the
authorised prices onto the lines, and `set_a_line_price` is the one endpoint
on that path which checks the status:

    "Nothing has been dispensed. A price approved at the counter could not
     be put on the script, and charging the shelf price instead is not this
     screen's to decide: PREDNISOLONE (CAPS) 5MG TABLET (This script is
     cancelled. Its prices are what it was dispensed at.)"

Photographed at 09:45 on 18 December 2026, reported as "why are we getting
this error after non dispensing and then dispensing again, everything the
same, except the authorisation code". Nothing about the second attempt was
wrong. The script under it was.

The supervisor's code had already been spent by then, on a line the server
then refused - which is the second cost and the one that sends somebody
walking back to the counter.

WHY A NEW NUMBER RATHER THAN UN-CANCELLING

The cancellation is a record that the patient did not go through with it,
and `non_dispense` writes a ScriptChange saying so. Reviving the script
would erase the only trace of the first attempt. A new number keeps both
facts: that one was refused, and that this one went out.

WHAT IS CHECKED

  the premise            "not dispensed" really does cancel the script, and
                         really does leave the lines and the patient intact.
                         If it stops cancelling, this guard is about nothing
                         and should be read again rather than trusted.
  the refusal is real    a price cannot be put on a cancelled script. That
                         rule is right and stays; it is what made the fault
                         visible rather than silent.
  the console looks      Dispense.tsx takes a new number when the script it
                         holds is cancelled.
  and only for that      a `dispensed` script is a repeat and keeps its
                         number; taking one would scatter a patient's supply
                         across two records.

Run: python qa/a-script-cancelled-by-not-dispensed-is-not-reused.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
DISPENSE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
RX = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
ND = ROOT / "backend" / "app" / "services" / "non_dispense.py"
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"a-cancelled-script-{os.getpid()}.sqlite")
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


def read(path: pathlib.Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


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
        med = models.Product(name="A MEDICINE", unit_price=10.0,
                             pharmacy_id=shop.id)
        who = models.Patient(first_name="A", last_name="Patient",
                             pharmacy_id=shop.id)
        db.add_all([user, med, who])
        db.flush()
        rx = models.Prescription(patient_id=who.id, pharmacy_id=shop.id,
                                 status="cancelled", rx_number="RX-GUARD-C")
        db.add(rx)
        db.flush()
        line = models.PrescriptionItem(prescription_id=rx.id,
                                       product_id=med.id, quantity=1,
                                       pharmacy_id=shop.id)
        db.add(line)
        db.flush()
        priced = models.PriceOverride(product_id=med.id, was=10.0, now=5.0,
                                      requested_by_id=user.id,
                                      pharmacy_id=shop.id, kind="price")
        db.add(priced)
        db.flush()

        # THE REFUSAL IS REAL AND MUST STAY. It is what turned a silent
        # dispensing against a cancelled record into something anybody saw.
        try:
            pr.set_a_line_price(rx.id, line.id, priced.id, db, user)
            bad.append(
                "an authorised price was accepted onto a CANCELLED script. "
                "The refusal is what made this fault visible at all; without "
                "it the dispensing goes out against a cancelled record and "
                "nobody is told.")
        except HTTPException as e:
            if "cancelled" not in str(e.detail).lower():
                bad.append("a cancelled script was refused for some other "
                           f"reason: {e.detail}")

        # THE CLAIM ENDPOINT BESIDE IT HAS THE SAME RULE, and had to be
        # checked separately: its status check is byte-identical to the
        # price one, which is how a plant aimed at the price endpoint
        # silently landed on this one instead.
        claimed = models.PriceOverride(product_id=med.id, was=10.0, now=4.0,
                                       requested_by_id=user.id,
                                       pharmacy_id=shop.id, kind="claim")
        db.add(claimed)
        db.flush()
        try:
            pr.set_a_line_claim(rx.id, line.id, claimed.id, db, user)
            bad.append(
                "an authorised CLAIM amount was accepted onto a cancelled "
                "script. The scheme would be asked for a figure agreed "
                "against a script the patient never took.")
        except HTTPException:
            pass
        db.rollback()

    # THE PREMISE: "not dispensed" is what cancels it.
    nd = read(ND)
    if 'rx.status = "cancelled"' not in nd:
        bad.append(
            "`non_dispense` no longer cancels the script. This guard exists "
            "because it does - if that changed deliberately, read this guard "
            "again rather than deleting the console check it protects.")

    # AND THE CONSOLE TAKES A NEW NUMBER FOR IT.
    screen = read(DISPENSE)
    if 'status || "") === "cancelled"' not in screen:
        bad.append(
            "Dispense.tsx no longer notices that the script it is holding "
            "was cancelled, so dispensing again after \"not dispensed\" goes "
            "out against a cancelled record and dies on the price it was "
            "given a supervisor's code for.")
    else:
        where = screen.find('status || "") === "cancelled"')
        after = screen[where:where + 600]
        if "writeANewScript()" not in after:
            bad.append(
                "the cancelled script is noticed and then used anyway - "
                "nothing takes a new number for it.")
        if "startedFresh = true" not in after:
            bad.append(
                "a new script is written without marking the attempt fresh, "
                "so a later refusal cannot give the number back and the "
                "revision path will try to reconcile a script just created.")
    if '"dispensed"' in screen[screen.find('=== "cancelled"'):
                               screen.find('=== "cancelled"') + 400]:
        bad.append(
            "a `dispensed` script is being given a new number too. That is a "
            "repeat, and it keeps its number - taking one scatters a "
            "patient's supply across two records.")
    return bad


PLANTS = [
    (DISPENSE,
     '''      if (already && String((rx as any).status || "") === "cancelled") {''',
     '''      if (false && String((rx as any).status || "") === "x") {''',
     "the console stops noticing a cancelled script",
     "goes out against a cancelled record"),
    (DISPENSE,
     '''        rx = await writeANewScript();
        startedFresh = true;
        adoptIds(rx);
        toast.ok(`${wasCalled} was cancelled when it was marked not `''',
     '''        startedFresh = false;
        adoptIds(rx);
        toast.ok(`${wasCalled} was cancelled when it was marked not `''',
     "it notices and reuses the script anyway",
     "nothing takes a new number"),
    # ANCHORED ON THE PRICE ENDPOINT'S OWN SENTENCE. The claim endpoint
    # beside it has a byte-identical status check, so a plant on the bare
    # line replaced THAT one, the price refusal still fired, and the plant
    # read as missed against correct source.
    (RX,
     '''    if rx.status in ("cancelled", "dispensed"):
        raise HTTPException(
            status_code=400,
            detail=f"This script is {rx.status}. Its prices are what it was dispensed at.")''',
     '''    if rx.status in ("dispensed",):
        raise HTTPException(
            status_code=400,
            detail=f"This script is {rx.status}. Its prices are what it was dispensed at.")''',
     "a price can be put on a cancelled script again",
     "onto a CANCELLED script"),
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
        print("PASS: a script cancelled by \"not dispensed\" keeps its record "
              "and the next dispensing takes a new number.")
    raise SystemExit(1 if problems else 0)
