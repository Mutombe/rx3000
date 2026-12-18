# -*- coding: utf-8 -*-
"""A script that has already supplied is not a dead end, and never a repeat.

WHAT WENT WRONG

`/revise` refuses outright when any line on the script has gone out. That
refusal is RIGHT: medicine left the shelf, the register says so, and
rewriting the script as a whole would contradict a record already written.

What was wrong is what happened next. It reached the counter as a red
sentence naming two ways out - "Correct the line itself, or reverse the
dispensing first" - and offering NEITHER, with a patient waiting.
Photographed on 17 December 2026 at 12:53, one minute after the same
dispenser had hit a different refusal on the same script. Reported as:
"THEN ALTER IT, OR CREATE A NEW AUTOMATIC SCRIPT NUMBER INSTEAD OF BUGGING
THE USER ... HE WANTS TO SERVE A SICK PATIENT WAITING IN LINE."

THE REFUSAL COULD NOT BE ACTED ON BECAUSE IT WAS ONLY A SENTENCE. A screen
that wants to do something about a particular refusal had the choice of
matching its wording - which breaks the first time somebody improves it -
or doing nothing. So the refusal names itself now, and the console takes the
one way out that needs no decision: the corrected table goes on a NEW
script and the old one is left exactly as it was.

AND THE PART THAT MAKES THAT SAFE

The refusal fires when ANY line on the script has gone out, and the
commonest reason to be there is a medicine ADDED beside lines that were
dispensed - nothing on the table has been supplied, so a new script hands
nothing over twice.

A medicine that IS one of the ones already dispensed is a different act.
`already_at_the_till.waiting_for` would normally catch a repeated press, but
it keys on `prescription_item_id` and A NEW SCRIPT HAS NEW LINE IDS - so it
cannot see the first supply, and nothing downstream would stop a second one.
That single case is handed back to the dispenser, because whether a patient
is given the same medicine twice is not a thing to infer from a table
somebody was editing.

WHAT IS CHECKED

  the refusal names itself    `code` is ALREADY_DISPENSED, and it carries
                              the product ids that went out. Without the ids
                              the console cannot tell the safe case from the
                              repeat, and would have to refuse both or allow
                              both.
  it is still a refusal       the endpoint does not quietly revise a script
                              that has supplied.
  the message still reads     anything that only prints the error is
                              unaffected, because `readableDetail` prefers
                              `message`.
  the console acts on it      Dispense.tsx writes a new script on that code
                              and on no other.
  and never repeats a supply  a product already dispensed stops it, by id.

Run: python qa/a-script-that-has-supplied-is-not-a-dead-end.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXTRAS = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"
DISPENSE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
API = ROOT / "frontend" / "src" / "api.ts"
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"a-script-that-supplied-{os.getpid()}.sqlite")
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
    from app.routers import dispensing_extras_router as ex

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
                                 status="active", rx_number="RX-GUARD-1")
        db.add(rx)
        db.flush()
        line = models.PrescriptionItem(prescription_id=rx.id,
                                       product_id=med.id, quantity=1,
                                       pharmacy_id=shop.id)
        db.add(line)
        db.flush()
        db.add(models.Dispensing(prescription_item_id=line.id, quantity=1,
                                 dispensed_by_id=user.id,
                                 dispensed_at=datetime.utcnow(),
                                 pharmacy_id=shop.id))
        db.flush()
        db.expire_all()

        class Line:
            def __init__(self):
                self.item_id = None
                self.product_id = med.id
                self.quantity = 2
                self.dosage_instructions = "twice a day"
                self.icd10_code = ""
                self.no_claim = False
                self.components = []

        try:
            ex.revise_script(rx.id, [Line()], "a correction", db, user, None)
            bad.append(
                "a script that has already dispensed was revised as a whole. "
                "The register says the medicine went out; rewriting the "
                "script would contradict a record already written.")
        except HTTPException as e:
            d = e.detail
            if not isinstance(d, dict):
                bad.append(
                    "the refusal is a sentence and nothing else, so the "
                    "console can only print it. That is the dead end a "
                    "dispenser was photographed reading with a patient "
                    "waiting - two ways out named and neither offered.")
            else:
                if d.get("code") != "ALREADY_DISPENSED":
                    bad.append("the refusal does not name itself, so a "
                               "handler would have to match its wording.")
                if med.id not in (d.get("product_ids") or []):
                    bad.append(
                        "the refusal does not say WHICH medicines went out, "
                        "so the console cannot tell a medicine added beside "
                        "them from a SECOND SUPPLY of one of them - and the "
                        "duplicate check keys on line ids a new script does "
                        "not share.")
                if "already been dispensed" not in str(d.get("message") or ""):
                    bad.append("the refusal no longer carries a sentence a "
                               "person can read.")
        db.rollback()

    # ---- and the console actually acts on it ---------------------------
    api = read(API)
    if "this.code = code" not in api or "this.detail = detail" not in api:
        bad.append(
            "`ApiError` no longer carries the server's code and particulars, "
            "so a named refusal arrives as prose again.")

    screen = read(DISPENSE)
    if 'err?.code !== "ALREADY_DISPENSED"' not in screen:
        bad.append(
            "Dispense.tsx no longer recognises ALREADY_DISPENSED, so the "
            "refusal is a dead end at the counter again.")
    if "writeANewScript()" not in screen:
        bad.append("there is no new script for the corrections to go onto.")
    # The repeat check, and that it is BEFORE the new script is written.
    # Anchored on the check itself, not on its sentence: the sentence is a
    # template literal split across lines and a search for it matches
    # nothing, which reads as the check being absent.
    # AND IT IS BUILT FROM WHAT THE SERVER SAID, not merely present. An
    # empty set makes `repeats` empty for every table, so the check reads
    # as being there and stops nothing - which is the whole bug wearing the
    # shape of its own fix.
    if "new Set(alreadyOut)" not in screen:
        bad.append(
            "the repeat check no longer reads the ids the server sent, so "
            "it cannot find a repeat and a medicine already dispensed goes "
            "out a second time on a new script.")
    if "err.detail.product_ids" not in screen:
        bad.append(
            "`alreadyOut` is never filled from the refusal, so the repeat "
            "check is asked about an empty list and a medicine already "
            "dispensed goes out a second time.")
    stop = screen.find("const repeats = items.filter((r) => "
                       "supplied.has(r.product.id));")
    make = screen.find("rx = await writeANewScript();",
                       screen.find("if (revisionRefused) {"))
    if stop < 0:
        bad.append(
            "nothing stops a medicine that has ALREADY been dispensed from "
            "going onto a new script and out of the door a second time. The "
            "till's duplicate check keys on `prescription_item_id` and a new "
            "script has new line ids, so it would not see the first supply.")
    elif 0 <= make < stop:
        bad.append(
            "the new script is written BEFORE the repeat is checked, so a "
            "second supply is recorded and then refused - a number spent and "
            "a script left behind on the worklist.")
    return bad


PLANTS = [
    (EXTRAS,
     '''            detail={
                "code": "ALREADY_DISPENSED",''',
     '''            detail={
                "code": "SOMETHING_ELSE",''',
     "the refusal stops naming itself",
     "does not name itself"),
    (EXTRAS,
     '''                "product_ids": sorted({i.product_id for i in supplied
                                       if i.product_id}),''',
     '''                "product_ids": [],''',
     "the refusal stops saying which medicines went out",
     "SECOND SUPPLY"),
    (DISPENSE,
     '''          const supplied = new Set(alreadyOut);
          const repeats = items.filter((r) => supplied.has(r.product.id));''',
     '''          const supplied = new Set<number>();
          const repeats = items.filter((r) => supplied.has(r.product.id));''',
     "a medicine already dispensed goes out again on a new script",
     "a second time"),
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
        print("PASS: a script that has supplied still refuses to be revised, "
              "says so in a way the console can act on, and the corrections "
              "go on a new script - unless that would hand the same medicine "
              "over twice.")
    raise SystemExit(1 if problems else 0)
