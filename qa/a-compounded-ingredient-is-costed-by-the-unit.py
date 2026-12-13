# -*- coding: utf-8 -*-
"""An ingredient taken from a pack is costed by the unit, not by the pack.

THE WHOLE POINT OF A FORMULA IS THAT THE PRICE IS DERIVED

`Compounding.tsx` says it: "the whole point of a formula is that the price is
derived rather than guessed". A derived price that is wrong by the pack size
is worse than a guess, because nobody checks it.

`compounding.cost` read `product.cost_price` into a variable called
`unit_cost` and multiplied it by a quantity counted in DISPENSABLE UNITS -
`quantity_on_hand` says so outright, and the function's own `short` check
compares the quantity against it. So 50g out of a 500g tub was costed at 50
times the tub.

This is the fault the rest of the system has already been through twice.
`quantity_on_hand` carries the scar - "before this it counted packs while
dispensing subtracted units, so a single script took a thousand capsules off
the shelf figure" - and `migrate.py`'s `_batch_costs_are_per_unit` repaired
`stock_batches.unit_cost` for holding a pack cost in a per-unit column.
`Product.unit_cost()` is the answer they arrived at.

WHAT THIS GUARD PINS

An ointment taking a tenth of a 500g tub costs a tenth of the tub, and the
stock check and the cost agree about what a quantity means - because the bug
is only visible when they disagree, and either one alone looks right.

Run: python qa/a-compounded-ingredient-is-costed-by-the-unit.py [--plant]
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

SCRATCH = Path(tempfile.gettempdir()) / "a-compound-unit-cost.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                              # noqa: E402
from app.database import Base, engine, job_session                   # noqa: E402
from app.models import (Mixture, MixtureIngredient, Pharmacy,         # noqa: E402
                        Product, StockCategory)
from app.services import compounding                                 # noqa: E402

#: A 500g tub costing 20.00, so one gram is exactly 4 cents and no rounding
#: can hide a pack-size error.
TUB_GRAMS = 500
TUB_COST = 20.0
TAKES = 50.0            # a tenth of the tub
RIGHT = 2.0             # 50 x 0.04


def a_formula_that_takes_part_of_a_pack():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="A Guard Pharmacy")
        db.add(shop)
        db.commit()
    tenancy.set_current_pharmacy(shop.id)

    cat = StockCategory(pharmacy_id=shop.id, code="GRD", name="Guard")
    db.add(cat)
    db.commit()

    base = Product(
        pharmacy_id=shop.id, name="Emulsifying ointment 500g",
        category="medicine", category_id=cat.id,
        # The pack IS the point: 500 grams in one tub.
        units_per_pack=TUB_GRAMS, pack_size=str(TUB_GRAMS),
        cost_price=TUB_COST, unit_price=TUB_COST * 2,
        # Counted in dispensable units: two tubs is a thousand grams.
        quantity_on_hand=TUB_GRAMS * 2)
    db.add(base)
    db.commit()

    mix = Mixture(pharmacy_id=shop.id, code="GRD-1", name="A guard ointment",
                  form="ointment", yield_quantity=100.0, active=True)
    db.add(mix)
    db.commit()
    db.add(MixtureIngredient(pharmacy_id=shop.id, mixture_id=mix.id,
                             product_id=base.id, quantity=TAKES, unit="g"))
    db.commit()
    db.refresh(mix)
    return db, mix


def faults() -> list[str]:
    bad: list[str] = []
    db, mix = a_formula_that_takes_part_of_a_pack()
    got = compounding.cost(db, mix, 1.0)

    line = (got.get("ingredients") or [None])[0]
    if line is None:
        bad.append("the costing returned no ingredient line at all")
        return bad
    line = line if isinstance(line, dict) else line.__dict__

    got_cost = round(float(line.get("line_cost") or 0), 2)
    if abs(got_cost - RIGHT) > 0.01:
        over = got_cost / RIGHT if RIGHT else 0
        bad.append(
            f"{TAKES:.0f}g out of a {TUB_GRAMS}g tub costing {TUB_COST:.2f} "
            f"was costed at {got_cost:.2f}, not {RIGHT:.2f} - "
            f"{over:.0f} times over, which is the pack size")

    unit = round(float(line.get("unit_cost") or 0), 4)
    if unit > TUB_COST / 2:
        bad.append(f"the per-unit cost reads {unit}, which is the PACK cost - "
                   f"the column is called unit_cost and this is not one")

    # THE TWO HALVES MUST AGREE ABOUT WHAT A QUANTITY IS.
    #
    # Either alone looks right: a cost in packs is plausible, and a stock
    # check in units is plausible. Only together do they show the fault.
    if line.get("short"):
        bad.append(
            f"{TAKES:.0f}g was called short against {TUB_GRAMS * 2}g on hand, "
            f"so the stock check and the cost disagree about the unit")

    total = round(float(got.get("ingredient_cost") or 0), 2)
    if abs(total - RIGHT) > 0.01:
        bad.append(f"the batch's ingredient cost is {total:.2f}, not {RIGHT:.2f}")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"FAIL  {len(bad)} fault(s):")
        for b in bad:
            print("   -", b)
        return 1
    print(f"ok  {TAKES:.0f}g of a {TUB_GRAMS}g tub costs {RIGHT:.2f}, and the "
          f"stock check agrees it is {TAKES:.0f} units and not {TAKES:.0f} packs")
    return 0


def plant() -> int:
    """Read the pack cost into the per-unit variable again."""
    target = ROOT / "backend" / "app" / "services" / "compounding.py"
    src = target.read_text(encoding="utf-8")
    anchor = "        unit_cost = product.unit_cost()"
    if anchor not in src:
        print("FAIL  could not plant: the ingredient cost is no longer read "
              "here, so plant mode is testing nothing")
        return 1
    target.write_text(
        src.replace(anchor, "        unit_cost = product.cost_price or 0.0", 1),
        encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught:")
        for l in said.splitlines():
            if l.strip().startswith("-"):
                print("     ", l.strip()[:160])
        return 0
    print("FAIL  planted fault NOT caught. It said:\n" + said[:600])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
