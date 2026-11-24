# -*- coding: utf-8 -*-
"""Twenty tablets on a shelf came off a drum, and the drum knows it.

WHAT THIS IS ABOUT

    "most of the medicine that is done for Free Type labels is the medicine
    that comes prepacked from the manufacturer eg. paracetamol comes in packs
    of 1000 tins, now when they create freetype label they are going to create
    another line, which means the stock for the this new line is derived from
    the prepacked stock"

A counter counts twenty paracetamol into a bag out of a tin of a thousand. The
tin stayed at a thousand on the shelf figure and the twenty were a sticker
somebody typed by hand with no medicine behind it, so the difference surfaced
at the next stocktake looking exactly like theft.

WHAT HAS TO BE TRUE TOGETHER, AND WHY NONE OF IT IS OPTIONAL

    the arithmetic is the shelf's       - packs are `on hand // pack size` and
                                          the remainder is said, not swallowed
    nothing is created or lost          - both lines count DISPENSABLE units,
                                          so a repack is a transfer and the
                                          two figures must move by the same
                                          number in opposite directions
    the batch follows the medicine      - a recall reaching the drum has to
                                          reach the packs made out of it, and
                                          the only thing carrying it across is
                                          the number on the sticker
    the sticker has no patient on it    - these go over the counter; a blank
                                          bold line where a name would be
                                          reads as a name that failed to print
    the pack line is the same medicine  - schedule and ingredient come across,
                                          or a controlled drug lands on an
                                          ordinary shelf under a new name

AND THE TWO REFUSALS, because a route that cannot say no turns a typo into a
thousand missing tablets: more packs than the shelf holds, and a pack line
whose own pack size is a different number from the one being counted out.

    python -E qa/a-pack-comes-out-of-the-tin-it-was-made-from.py
    python -E qa/a-pack-comes-out-of-the-tin-it-was-made-from.py --plant
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-repack.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from fastapi import HTTPException                           # noqa: E402

from app import branch_scope, helpers, models, tenancy      # noqa: E402
from app.database import Base, SessionLocal, engine         # noqa: E402
from app.routers import repack_router                       # noqa: E402

Base.metadata.create_all(engine)

#: One scratch database, several builds. Every unique column has to differ.
_NTH = 0


def build(on_hand: int = 1000):
    """One shop, one drum of a thousand, received as a dated batch."""
    global _NTH
    _NTH += 1
    n = _NTH
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name=f"Guard Pharmacy {n}")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        branch = models.Branch(name="Main", code=f"MAIN{n}",
                               pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        branch_scope.stamp(db)

        who = models.User(username=f"kudzai{n}", password_hash="x",
                          full_name="Kudzai Dembo", role="pharmacist",
                          pharmacy_id=shop.id)
        drum = models.Product(
            name=f"PARACETAMOL TABS 1000S {n}", stock_code=f"PARA1000-{n}",
            active_ingredient="paracetamol", dosage_form="tablet",
            strength="500mg", manufacturer="Varichem",
            # A SCHEDULED LINE ON PURPOSE. The pack it makes has to carry the
            # schedule across, and a guard built on an unscheduled medicine
            # could not tell whether it did.
            schedule=3,
            units_per_pack=1000, pack_size="1000S",
            unit_price=20.0, cost_price=10.0,
            quantity_on_hand=0, pharmacy_id=shop.id)
        db.add_all([who, drum])
        db.flush()
        helpers.receive_stock_batch(
            db, drum, on_hand, who.id, batch_number=f"VX-{n}0041",
            expiry_date=__import__("datetime").date(2028, 3, 31),
            reference="opening stock", branch_id=branch.id)
        db.commit()
        return {"db": db, "user": db.get(models.User, who.id),
                "drum": db.get(models.Product, drum.id), "shop": shop.id}


def faults() -> list[str]:
    bad: list[str] = []
    state = build()
    db, user, drum = state["db"], state["user"], state["drum"]
    with tenancy.unscoped(), branch_scope.every_branch():
        # ---- 1. the arithmetic is the shelf's --------------------------
        plan = repack_router.plan(product_id=drum.id, pack_size=20,
                                  db=db, user=user)
        if plan["packs"] != 50:
            bad.append(f"a thousand makes {plan['packs']} packs of twenty, "
                       "and fifty is the answer")
        if plan["left_over"] != 0:
            bad.append(f"{plan['left_over']} left over out of a thousand "
                       "counted into twenties, and nothing is the answer")
        odd = repack_router.plan(product_id=drum.id, pack_size=30,
                                 db=db, user=user)
        if odd["packs"] != 33 or odd["left_over"] != 10:
            bad.append(f"a thousand in thirties is {odd['packs']} packs and "
                       f"{odd['left_over']} over, not 33 and 10")
        if "10" not in odd["says"]:
            bad.append("the sentence does not say what is left in the tin, "
                       "which is the number somebody is about to ask about")

        # ---- 2. nothing is created and nothing is lost -----------------
        before = db.get(models.Product, drum.id).quantity_on_hand
        done = repack_router.make_packs(
            body={"from_product_id": drum.id, "pack_size": 20, "packs": 50,
                  "directions": "Two when needed"},
            db=db, user=user, _may=None)
        db.commit()
        after = db.get(models.Product, drum.id).quantity_on_hand
        pack_line = db.get(models.Product, done["repack"]["to_product_id"])
        if before - after != 1000:
            bad.append(f"the drum went from {before} to {after}: fifty packs "
                       "of twenty is a thousand units off it")
        if (pack_line.quantity_on_hand or 0) != 1000:
            bad.append(f"the pack line holds {pack_line.quantity_on_hand} "
                       "units, and a thousand went on to it - both lines "
                       "count dispensable units, so the figures must match")
        if not done["made_line"]:
            bad.append("no pack line was opened, so the packs went somewhere "
                       "that already existed and nobody chose")

        # ---- 3. the pack line is the same medicine ---------------------
        if (pack_line.schedule or 0) != 3:
            bad.append(f"the pack line is schedule {pack_line.schedule} and "
                       "the drum is 3: a controlled medicine has landed on "
                       "an ordinary shelf under a new name")
        if "paracetamol" not in (pack_line.active_ingredient or "").lower():
            bad.append("the pack line carries no active ingredient, so it "
                       "can be neither substituted nor claimed for")
        if repack_router._per_pack(pack_line) != 20:
            bad.append(f"the pack line says {repack_router._per_pack(pack_line)}"
                       " per pack and twenty were counted into it")

        # ---- 4. the batch follows the medicine -------------------------
        row = db.get(models.Repack, done["repack"]["id"])
        if not (row.batch_number or ""):
            bad.append("the repack recorded no batch, so a recall on the drum "
                       "cannot reach the packs made out of it")
        label = done["label"]
        if label.get("batch_number") != row.batch_number:
            bad.append("the sticker names a different batch from the repack")
        if not label.get("expiry_date"):
            bad.append("the sticker carries no expiry, and the drum's batch "
                       "had one")

        # ---- 5. no patient on an over-the-counter sticker --------------
        if label.get("patient_name"):
            bad.append(f"the sticker names {label['patient_name']!r}: these "
                       "packs go over the counter and belong to nobody")
        if label.get("rx_number"):
            bad.append("the sticker carries a script number, and no script "
                       "was dispensed")
        if label.get("quantity") != 20:
            bad.append(f"the sticker says {label.get('quantity')} and the "
                       "pack holds twenty")
        if "Two when needed" not in (label.get("dosage_instructions") or ""):
            bad.append("the directions typed at the counter are not on the "
                       "sticker")
        if not label.get("pharmacy_name"):
            bad.append("the sticker does not say which pharmacy made it")
        # AND THE ROLL LEAVES THE LINE OUT. The payload being empty is only
        # half of it: `labelLines` pushed the patient unconditionally, so an
        # empty name came off a 42mm sticker as a blank bold line exactly
        # where a name would be - which reads as a name that failed to print.
        roll = (ROOT / "frontend" / "src" / "deviceAgent.ts").read_text(
            encoding="utf-8", errors="replace")
        if "if (l.patient_name) {" not in roll:
            bad.append("the label roll prints the patient line whether or "
                       "not there is a patient, so an over-the-counter pack "
                       "gets a blank bold line where a name would be")

        # ---- 6. and the two refusals -----------------------------------
        # The drum is empty now - fifty packs took the whole thousand - so
        # asking for more is the same refusal a typo would meet.
        try:
            repack_router.make_packs(
                body={"from_product_id": drum.id, "pack_size": 20,
                      "packs": 99},
                db=db, user=user, _may=None)
            bad.append("ninety-nine packs were made out of a shelf that "
                       "holds enough for none")
        except HTTPException:
            pass
        db.rollback()

        try:
            repack_router.make_packs(
                body={"from_product_id": drum.id, "pack_size": 50,
                      "packs": 1, "to_product_id": pack_line.id},
                db=db, user=user, _may=None)
            bad.append("fifty tablets were counted into a line whose pack "
                       "holds twenty, so one of the two numbers is now a lie")
        except HTTPException:
            pass
        db.rollback()
    return bad


PLANTS = {
    "the remainder is swallowed": (
        "backend/app/routers/repack_router.py",
        "    return max(0, on_hand) // pack_size, max(0, on_hand) % pack_size",
        "    return max(0, on_hand) // pack_size, 0",
    ),
    "the packs are made without taking anything off the drum": (
        "backend/app/routers/repack_router.py",
        """    allocations = helpers.consume_stock_fefo(
        db, source, units, "repack", user.id,""",
        """    allocations = helpers.consume_stock_fefo(
        db, source, 0, "repack", user.id,""",
    ),
    "the batch does not follow the medicine": (
        "backend/app/routers/repack_router.py",
        """            batch_number = batch.batch_number
            expiry = batch.expiry_date""",
        """            batch_number = ""
            expiry = None""",
    ),
    "the pack line loses the schedule": (
        "backend/app/routers/repack_router.py",
        "        schedule=source.schedule or 0,",
        "        schedule=0,",
    ),
    "a patient's name goes on an over-the-counter sticker": (
        "backend/app/routers/repack_router.py",
        '        patient_name="",',
        '        patient_name=(user.full_name or ""),',
    ),
    "the roll prints a blank line where the patient would be": (
        "frontend/src/deviceAgent.ts",
        "  if (l.patient_name) {",
        "  if (true) {",
    ),
    "more packs than the shelf holds are made anyway": (
        "backend/app/routers/repack_router.py",
        "    if packs > possible:",
        "    if False:",
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a pack does not come cleanly out of the tin it was "
              "made from")
        for line in bad:
            print(f"  - {line}")
        return 1
    print("ok   a repack moves the stock, carries the batch, and prints a "
          "sticker with no patient on it")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print(f"  ?? {name}: the line to break was not found once "
                  f"({text.count(old)})")
            missed.append(name)
            continue
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        try:
            # A FRESH PROCESS, and no bytecode: this one has imported the
            # module already, and a cached .pyc outlives the restore.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
