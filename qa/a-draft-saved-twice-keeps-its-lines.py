# -*- coding: utf-8 -*-
"""Saving a draft twice does not destroy what points at its lines.

WHAT WENT WRONG, WITH A MARK ON IT

`PUT /prescriptions/{id}/draft` deleted every line and wrote the list again.
Eight tables point at `prescription_items` and not one of them cascades, so
deleting a line anything still references is a ForeignKeyViolation. On 16
December 2026 at 02:41 a dispenser got "Something went wrong at our end.
Quote 88868388" - and 88868388 reads:

    PUT /api/prescriptions/209926/draft
    IntegrityError: ForeignKeyViolation - update or delete on
    "prescription_items" violates "price_overrides_prescription_item_id_fkey"

They had agreed a price on a line while capturing, saved the draft, and come
back to finish it. The override pointed at the line; the line was being
deleted under it.

The same delete-and-rebuild re-issued every id on every save, which is why
`Dispense.tsx` carries a long comment about `item_id` being dead the moment
anybody pressed Save for later - the dispense that followed posted an empty
list and was told "No valid items selected".

WHAT HOLDS IT NOW

The lines are reconciled by product, which is the join the console already
makes everywhere else and is safe because `addItem` refuses a second row for
the same medicine. A line that stays keeps its id and everything pointing at
it stays valid. A line the screen no longer holds has its ingredients deleted
and its price authorisation RELEASED - not destroyed, because it is the
record of an approval that really happened - and is then deleted.

Run: python qa/a-draft-saved-twice-keeps-its-lines.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROUTER = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-draft-saved-twice.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def _behaviour() -> list[str]:
    from app import tenancy                                       # noqa: E402
    from app.database import Base, engine, SessionLocal           # noqa: E402
    from app.models import (Branch, Pharmacy, Patient, Prescription,  # noqa: E402
                            PrescriptionItem, PriceOverride, Product, User)
    from app.routers.prescriptions_router import save_draft       # noqa: E402
    from app import schemas                                       # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="GRD", name="Guard Branch"))
    db.flush()
    user = User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard Dispenser", role="pharmacist",
                password_hash="x", active=True)
    db.add(user)
    kept = Product(id=1, pharmacy_id=1, name="GUARD KEPT", unit_price=10.0,
                   quantity_on_hand=50, schedule=2)
    dropped = Product(id=2, pharmacy_id=1, name="GUARD DROPPED",
                      unit_price=8.0, quantity_on_hand=50, schedule=2)
    db.add_all([kept, dropped])
    db.add(Patient(id=1, pharmacy_id=1, first_name="Guard",
                   last_name="Patient"))
    db.flush()
    rx = Prescription(id=1, pharmacy_id=1, patient_id=1, status="draft",
                      draft_ref="DRAFTGUARD", date_prescribed=date.today(),
                      notes="")
    db.add(rx); db.flush()
    for n, product in ((1, kept), (2, dropped)):
        db.add(PrescriptionItem(id=n, prescription_id=1,
                                product_id=product.id, quantity=1,
                                repeats_allowed=0, repeats_used=0,
                                dosage_instructions="ONE DAILY"))
    db.flush()
    # A PRICE AGREED WHILE CAPTURING, on each line. This is the row that
    # turned a save into a 500.
    for n, product in ((1, kept), (2, dropped)):
        db.add(PriceOverride(product_id=product.id, was=product.unit_price,
                             now=1.0, quantity=1, reason="guard",
                             kind="price", requested_by_id=1,
                             approved_by_id=1, prescription_item_id=n,
                             prescription_id=1))
    db.commit()

    out: list[str] = []

    def line(product_id, quantity):
        return schemas.PrescriptionItemCreate(
            product_id=product_id, quantity=quantity,
            dosage_instructions="TWO DAILY")

    # SAVE IT AGAIN, keeping one medicine and taking the other off - which is
    # the ordinary thing a dispenser does to a draft.
    body = schemas.PrescriptionCreate(patient_id=1, doctor_id=None,
                                      draft=True, items=[line(1, 5)])
    try:
        save_draft(1, body, db=db, user=user)
    except Exception as exc:
        out.append(f"saving a draft whose line carries an agreed price blew "
                   f"up: {type(exc).__name__}: {str(exc)[:160]}. That is mark "
                   f"88868388 at the counter - 'Something went wrong at our "
                   f"end' - on the button a dispenser presses to finish a "
                   f"draft.")
        db.rollback()
        db.close()
        return out

    db.expire_all()
    rx = db.get(Prescription, 1)
    left = sorted((i.product_id, i.id, i.quantity) for i in rx.items)
    if [p for p, _, _ in left] != [1]:
        out.append(f"the draft does not hold what was saved: {left}")
    if left and left[0][1] != 1:
        out.append(f"the kept line was given a new id ({left[0][1]} instead "
                   f"of 1), so every `item_id` the console is holding is now "
                   f"stale and the dispense that follows posts an empty list")
    if left and left[0][2] != 5:
        out.append(f"the kept line was not updated: quantity {left[0][2]} "
                   f"instead of 5")

    # THE APPROVAL THAT REALLY HAPPENED IS STILL ON FILE.
    overrides = db.query(PriceOverride).all()
    if len(overrides) != 2:
        out.append(f"a price somebody authorised was destroyed by a draft "
                   f"being saved: {len(overrides)} of 2 left. It is the record "
                   f"of an approval, not a property of the line.")
    orphaned = [o for o in overrides if o.prescription_item_id == 2]
    if orphaned:
        out.append("an authorisation still points at a line that has been "
                   "deleted, which is the foreign key that threw the 500")
    db.close()
    return out


def faults() -> list[str]:
    out: list[str] = []
    router = _read(ROUTER)
    if "held = {existing.product_id: existing for existing in rx.items}" \
            not in router:
        out.append("the draft save no longer reconciles its lines by product, "
                   "so every save re-issues their ids and anything pointing "
                   "at one is a foreign key violation waiting at the counter")
    if "PriceOverride.prescription_item_id: None" not in router:
        out.append("a price authorisation is not released from a line being "
                   "removed, so taking a medicine off a draft is a 500")

    console = _read(CONSOLE)
    # THE BUTTON, NOT THE WORDS. Two comments in that file still say
    # "Finish capturing" and should: they record what was there and why it
    # went. What must not come back is a control wired to it.
    if "onClick={finaliseDraft}" in console:
        out.append("the console still has a second primary button for a "
                   "draft, so finishing one takes two presses and the first "
                   "of them is the save that threw the 500")
    if '(rx as any).status === "draft"' not in console:
        out.append("the dispense walk no longer finishes a draft on the way "
                   "through, so dispensing one is refused by the server for "
                   "having no number")
    # THE WALK RUNS IN THE TRAY, AFTER THE SCREEN HAS CLEARED.
    #
    # `scriptPayload` reads component state, which is right where it is
    # called - from a button, with the console in front of the dispenser.
    # Called from the dispensing walk it would read an EMPTY table: a draft
    # saved with no lines and then finalised, which destroys the script the
    # dispenser is in the middle of finishing. The walk builds its payload
    # from the snapshot instead, through one mapper.
    walk = console.split("async function dispenseTheScript")
    if len(walk) < 2:
        out.append("`dispenseTheScript` has gone, so this guard cannot read "
                   "the walk it is about")
    elif "scriptPayload()" in walk[1]:
        out.append("the dispensing walk builds a payload from component "
                   "state. It runs in the tray AFTER the console is cleared, "
                   "so that reads an empty table - a draft saved with no "
                   "lines and then finished.")
    if "const tableAsLines = () => items.map" not in console:
        out.append("the walk no longer has one mapper for the table, so the "
                   "new-script payload and the draft save can drift - which "
                   "is how `components` came to be on two of three payloads")

    if "const sharesNothing = !items.some" not in console:
        out.append("the console no longer notices that it is holding an old "
                   "script number with none of that script's medicines on "
                   "it, so the dispenser gets 'None of the lines on screen "
                   "are on that script any more' and has to copy, press New "
                   "script, and paste")

    out.extend(_behaviour())
    return out


PLANTS = [
    (ROUTER,
     "        (db.query(PriceOverride)\n           .filter(PriceOverride.prescription_item_id.in_(ids))\n           .update({PriceOverride.prescription_item_id: None},\n                   synchronize_session=False))",
     "        pass",
     "a price authorisation is left pointing at a deleted line",
     "not released from a line being removed"),
    (ROUTER,
     "    held = {existing.product_id: existing for existing in rx.items}",
     "    held = {}",
     "the draft save goes back to rebuilding every line",
     "no longer reconciles its lines by product"),
    (CONSOLE,
     "                          onClick={() => openFinish()}>",
     "                          onClick={finaliseDraft}>",
     "the draft gets its own second button back",
     "second primary button for a draft"),
    (CONSOLE,
     "          notes: complianceNotes ?? \"\",\n          draft: true,\n          items: tableAsLines(),\n        });",
     "        }, scriptPayload());",
     "the walk goes back to reading the cleared screen",
     "reads an empty table"),
    (CONSOLE,
     '      if ((rx as any).status === "draft") {',
     "      if (false) {",
     "a draft is no longer finished on the way through",
     "no longer finishes a draft"),
    (CONSOLE,
     "        const sharesNothing = !items.some((r) => onTheScript.has(r.product.id));",
     "        const sharesNothing = false;",
     "an old script number with none of its medicines errors again",
     "no longer notices that it is holding an old script number"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original:
            for a, b in (("\n", "\r\n"), ("\r\n", "\n")):
                if needle.replace(a, b) in original:
                    needle, hurt = needle.replace(a, b), hurt.replace(a, b)
                    break
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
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
        print("PASS: a draft saves without destroying what points at its "
              "lines, finishes in one press, and an old script number with "
              "none of its medicines takes a new one by itself.")
    raise SystemExit(1 if problems else 0)
