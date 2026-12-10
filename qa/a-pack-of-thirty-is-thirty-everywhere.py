"""One box of thirty, through every door stock goes in and out of.

WHAT WAS ASKED FOR

    "TEST IF PACKS AND UNITS ARE CORRECTED AND THE PROPER QUANTITY IS
     SELECTED IN ALL OUTLETS OF STOCK INCLUDING DISPENSARY CONSOLE
     QUANTITIES, TILL AND ALL OTHER"

and, before it, the whole reason the catalogue was taught its pack sizes:

    "stock is all about input and output ... if you dont clean up the
     tracking and plumbing between our input and output and constantly
     measuring the state of the pipe and its content you put us in a very
     bad place, inventory should always tell the truth"

THE TWO OUTLETS COUNT IN DIFFERENT UNITS, AND BOTH ARE RIGHT

That is the fact this guard exists to pin down, because it looks like a bug
every time somebody meets it:

    the till        sells PACKS at the PACK price. `pos_router` prices a
                    line `product.unit_price * quantity` and consumes stock
                    with `in_packs=True`, so both sides count boxes.
    the dispensary  dispenses UNITS at the UNIT price. `billed_per_unit` is
                    `per_unit()`, which is the pack price over the pack
                    size, and stock moves in units.

Two different readings of one `quantity` column, eighteen inches apart on
the same counter. The property that makes them safe is not that they agree
on the number - they do not - but that THEY AGREE ON THE MONEY AND ON THE
SHELF: one pack sold at the till must cost the patient exactly what thirty
tablets dispensed cost them, and must take exactly the same thirty units off
the shelf. Check 5 is that, and it is the one worth having.

WHY A PACK OF THIRTY AND NOT A PACK OF ONE

A pack of one is the state every product in this catalogue was in until the
backfill, and it hides every fault in here: with one unit to a pack, packs
and units are the same number, the pack price IS the unit price, and every
conversion is the identity. A guard written on a pack of 1 passes on code
that cannot tell the two apart at all.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-pack-everywhere-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import helpers, models, tenancy                     # noqa: E402
from app.database import Base, engine, job_session           # noqa: E402
from app.services import valuation                           # noqa: E402

Base.metadata.create_all(engine)

#: The pack, and what it is worth. Deliberately a size and a price that do
#: not divide to a round number of cents: 14.00 over 30 is 0.4666..., so a
#: reading that rounds per unit and then multiplies back is visible.
PER_PACK = 30
PACK_PRICE = 14.00
PACK_COST = 9.00


def near(a: float, b: float, by: float = 0.005) -> bool:
    return abs(float(a) - float(b)) <= by


def checks() -> list[str]:
    wrong: list[str] = []
    db = job_session()

    shop = models.Pharmacy(name="Rushinga Pharmacies")
    db.add(shop)
    db.commit()
    tenancy.set_current_pharmacy(shop.id)
    who = models.User(username="kdeshe", full_name="Kundai Deshe",
                      role="pharmacist", pharmacy_id=shop.id,
                      password_hash="x", active=True)
    branch = models.Branch(code="CHI", name="Chinamano", pharmacy_id=shop.id)
    db.add_all([who, branch])
    db.commit()

    product = models.Product(
        name="AMOXICILLIN 500MG (AMOXIL)", pharmacy_id=shop.id,
        generic_name="AMOXICILLIN", brand_name="AMOXIL",
        units_per_pack=PER_PACK, unit_price=PACK_PRICE, cost_price=PACK_COST,
        quantity_on_hand=0, vat_rate=0.0, category="medicine", schedule=2)
    db.add(product)
    db.commit()

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    def shelf() -> int:
        db.expire(product)
        return int(product.quantity_on_hand or 0)

    # ---- 1. THE MONEY, BOTH WAYS ---------------------------------------
    say(near(product.per_unit(), PACK_PRICE / PER_PACK, 0.0001),
        f"one unit sells for {PACK_PRICE / PER_PACK:.4f}, not the pack's "
        f"{PACK_PRICE:.2f} (got {product.per_unit():.4f})")
    say(near(product.unit_cost(), PACK_COST / PER_PACK, 0.0001),
        f"and costs {PACK_COST / PER_PACK:.4f} (got {product.unit_cost():.4f})")

    # ---- 2. IN: RECEIVING A PACK PUTS A PACK ON THE SHELF ---------------
    helpers.receive_stock_batch(
        db, product, 2, who.id, batch_number="B1",
        reference="GRV-1", in_packs=True, branch_id=branch.id)
    db.commit()
    say(shelf() == 2 * PER_PACK,
        f"receiving 2 packs puts {2 * PER_PACK} units on the shelf, not 2 "
        f"(got {shelf()})")

    # AND RECEIVING IN UNITS IS TAKEN AT ITS WORD. A part pack returned by a
    # ward is units, and the same door has to take both.
    helpers.receive_stock_batch(
        db, product, 15, who.id, batch_number="B2",
        reference="GRV-2", in_packs=False, branch_id=branch.id)
    db.commit()
    say(shelf() == 2 * PER_PACK + 15,
        f"and receiving 15 loose units adds 15 (got {shelf()})")

    # ---- 3. OUT: THE DISPENSARY COUNTS IN UNITS -------------------------
    was = shelf()
    helpers.move_stock(db, product, -10, "dispense", who.id,
                       reference="RX-1")
    db.commit()
    say(shelf() == was - 10,
        f"dispensing 10 tablets takes 10 off the shelf (got "
        f"{was - shelf()})")

    # And what the patient is charged for them, through the one accessor
    # six sites share.
    line = models.PrescriptionItem(
        prescription_id=0, product_id=product.id, quantity=10,
        pharmacy_id=shop.id)
    line.product = product
    say(near(line.billed_per_unit(), PACK_PRICE / PER_PACK, 0.0001),
        f"and is charged {PACK_PRICE / PER_PACK:.4f} each, not the pack "
        f"price (got {line.billed_per_unit():.4f})")

    # A HAND-SET PRICE IS ALSO PER UNIT, and overrides the shelf.
    line.unit_price_override = 0.60
    say(near(line.billed_per_unit(), 0.60),
        f"a hand-set price is per unit too (got {line.billed_per_unit()})")
    line.unit_price_override = None

    # ---- 4. OUT: THE TILL COUNTS IN PACKS -------------------------------
    was = shelf()
    helpers.move_stock(db, product, -1, "sale", who.id, reference="INV-1",
                       in_packs=True)
    db.commit()
    say(shelf() == was - PER_PACK,
        f"selling 1 pack at the till takes {PER_PACK} units off the shelf, "
        f"not 1 (got {was - shelf()})")

    # ---- 5. AND THE TWO OUTLETS AGREE ----------------------------------
    #
    # THE CHECK THIS GUARD IS FOR. The till and the dispensary count in
    # different units on purpose; what they must never do is disagree about
    # what a patient pays for the same medicine, or about what leaves the
    # shelf.
    till_charges = PACK_PRICE * 1                      # pos_router's formula
    dispensary_charges = product.per_unit() * PER_PACK  # billed_per_unit x qty
    say(near(till_charges, dispensary_charges),
        f"one pack at the till ({till_charges:.2f}) costs the same as "
        f"{PER_PACK} tablets dispensed ({dispensary_charges:.2f})")

    till_units = helpers.in_units(product, 1, True)
    say(till_units == PER_PACK,
        f"and takes the same {PER_PACK} units off the shelf "
        f"(got {till_units})")

    # ---- 6. WHAT THE SHELF IS WORTH ------------------------------------
    #
    # `quantity_on_hand` is units and `cost_price` is a pack, so the one
    # multiplication nobody may write is units x cost_price. `valuation` is
    # the door that divides.
    here = shelf()
    say(near(valuation.at_cost(product, here), here * (PACK_COST / PER_PACK)),
        f"{here} units are worth {here * PACK_COST / PER_PACK:.2f} at cost, "
        f"not {here * PACK_COST:.2f} (got "
        f"{valuation.at_cost(product, here):.2f})")
    say(near(valuation.at_retail(product, here),
             here * (PACK_PRICE / PER_PACK)),
        f"and {here * PACK_PRICE / PER_PACK:.2f} at retail (got "
        f"{valuation.at_retail(product, here):.2f})")
    say(near(valuation.packs_at_cost(product, 2), 2 * PACK_COST),
        f"while 2 PACKS at cost is {2 * PACK_COST:.2f} (got "
        f"{valuation.packs_at_cost(product, 2):.2f})")

    # ---- 7. AND A PRODUCT NOBODY HAS TOLD US ABOUT STILL WORKS ----------
    #
    # 1 is the default and the commonest row: a bottle, a tube, every front
    # shop line. Everything above has to collapse to the identity for it, or
    # the fix for packs breaks everything that never had one.
    bottle = models.Product(
        name="COUGH SYRUP 100ML", pharmacy_id=shop.id, units_per_pack=1,
        unit_price=6.0, cost_price=3.0, quantity_on_hand=0, vat_rate=0.0,
        category="front_shop")
    db.add(bottle)
    db.commit()
    helpers.receive_stock_batch(db, bottle, 4, who.id, batch_number="B3",
                                reference="GRV-3", in_packs=True,
                                branch_id=branch.id)
    db.commit()
    db.expire(bottle)
    say(int(bottle.quantity_on_hand or 0) == 4,
        f"a bottle is one unit to a pack, so 4 received is 4 on the shelf "
        f"(got {bottle.quantity_on_hand})")
    say(near(bottle.per_unit(), 6.0),
        f"and its unit price is its pack price (got {bottle.per_unit()})")

    db.close()
    return wrong


PLANTS = {
    # The shelf valued at the pack cost per unit - the 30x overstatement the
    # stock screen was doing before `valuation` existed.
    "value": ("backend/app/services/valuation.py",
              "def at_cost(product: Product, units: float | int | None = None) -> float:",
              "def at_cost(product: Product, units: float | int | None = None) -> float:\n"
              "    return round(float(product.cost_price or 0.0) * float(\n"
              "        product.quantity_on_hand if units is None else units), 2)"),
    # The dispensary charging the pack price for one tablet, which is the
    # fault that was reported.
    "each": ("backend/app/models.py",
             "        return (self.unit_price or 0.0) / self.per_pack",
             "        return (self.unit_price or 0.0)"),
    # Receiving a pack putting one unit on the shelf.
    "receive": ("backend/app/helpers.py",
                "    if not in_packs:",
                "    if True:"),
}


def plant(which: str) -> int:
    path, before, after = PLANTS[which]
    target = ROOT / path
    # RESTORED BYTE FOR BYTE.
    #
    # `read_text` translates newlines on the way in and `write_text(...,
    # newline="")` writes them back as it found them in memory - so a
    # CRLF repo came back LF and every planted file was left "modified"
    # with no content change at all. A whole-file line-ending diff is a
    # diff nobody can review, and it sits in the tree waiting to be
    # committed by the next `git add -A`. Bytes in, bytes out.
    raw = target.read_bytes()
    was = raw.decode("utf-8")
    flat = was.replace("\r\n", "\n")
    if before not in flat:
        print(f"PLANT NOT APPLIED - what \"{which}\" plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env.pop("DATABASE_URL", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print(f"PLANT NOT CAUGHT - \"{which}\" changed nothing this measures")
        return 1
    said = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print(f"plant \"{which}\" caught:")
    print("  " + (said[0].strip() if said else run.stdout[-300:]))
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL a pack of {PER_PACK} is not {PER_PACK} everywhere "
              f"({len(wrong)} wrong)")
        return 1
    print(f"\nok   a pack of {PER_PACK} is {PER_PACK} at every door, and the "
          f"till and the dispensary agree on the money")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
