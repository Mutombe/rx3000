# -*- coding: utf-8 -*-
"""One formula without a batch size does not break the whole formula book.

`mixtures.yield_quantity` has always been nullable, nothing requires it on
the way in, and a formula loaded from another system does not arrive with
one - Care Xpress's 41 came out of their old export, which records an expiry
and no batch size at all.

`MixtureOut` declared it a bare `float`. So that one column failed Pydantic
validation and `GET /api/compounding/mixtures` answered 500 for the ENTIRE
list: not a gap in a cell, the whole screen, with every other formula on it
perfectly intact. `compounding.cost` had the same shape of fault one layer
down - it multiplied the yield unguarded, so costing such a formula raised
a TypeError.

THE RULE THIS PINS

A schema has to admit what its column admits, and a value nobody recorded is
carried through as null rather than coerced to nought - a batch that yields
nothing is a claim, and this is the absence of one. `yieldSays` in
`Compounding.tsx` is what turns it into words on screen.

Run: python qa/a-formula-with-no-yield-does-not-take-the-list-down.py [--plant]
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

SCRATCH = Path(tempfile.gettempdir()) / "a-formula-with-no-yield.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from sqlalchemy import text                                         # noqa: E402

from app import schemas, tenancy                                     # noqa: E402
from app.database import Base, engine, job_session                   # noqa: E402
from app.models import (Mixture, MixtureIngredient, Pharmacy,         # noqa: E402
                        Product, StockCategory)
from app.services import compounding                                 # noqa: E402


def a_book_holding_one_formula_with_no_batch_size():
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
    base = Product(pharmacy_id=shop.id, name="Emulsifying ointment 500g",
                   category="medicine", category_id=cat.id,
                   units_per_pack=500, cost_price=20.0, unit_price=40.0,
                   quantity_on_hand=1000)
    db.add(base)
    db.commit()

    made = []
    for code, yq in (("GRD-TYPED", 100.0), ("GRD-LOADED", None)):
        m = Mixture(pharmacy_id=shop.id, code=code,
                    name=f"A {code.lower()} ointment", form="ointment",
                    yield_quantity=yq, yield_unit="" if yq is None else "g",
                    compounding_fee=0.0, shelf_life_days=30,
                    method="", directions="", active=True)
        db.add(m)
        db.commit()
        db.add(MixtureIngredient(pharmacy_id=shop.id, mixture_id=m.id,
                                 product_id=base.id, quantity=50.0, unit="g"))
        db.commit()
        if yq is None:
            # FORCED TO NULL, BECAUSE PASSING None DOES NOT PRODUCE ONE.
            #
            # `yield_quantity` carries `default=1.0` at the ORM layer while
            # the column itself is nullable, so anything written through a
            # model gets 1.0 and the fixture quietly tested nothing - it
            # failed before the plant and "caught" the plant for the wrong
            # reason. A null only arrives the way the real ones did: a raw
            # load that never names the column. That is what this reproduces.
            db.execute(text("UPDATE mixtures SET yield_quantity = NULL "
                            "WHERE id = :i"), {"i": m.id})
            db.commit()
            db.expire(m)
            if m.yield_quantity is not None:
                sys.exit("fixture is wrong: the yield did not go null")
        db.refresh(m)
        made.append(m)
    return db, made


def faults() -> list[str]:
    bad: list[str] = []
    db, (typed, loaded) = a_book_holding_one_formula_with_no_batch_size()

    # ---- the list, which is the thing that went down -------------------
    try:
        out = [schemas.MixtureOut.model_validate(m) for m in (typed, loaded)]
    except Exception as e:                                   # noqa: BLE001
        bad.append(f"the formula book would not serialise at all: "
                   f"{type(e).__name__}. One formula without a batch size "
                   f"answers 500 for every formula beside it.")
        return bad
    absent = next((o for o in out if o.code == "GRD-LOADED"), None)
    if absent is None:
        bad.append("the formula with no batch size vanished from the list")
    elif absent.yield_quantity is not None:
        bad.append(f"a batch size nobody recorded reads as "
                   f"{absent.yield_quantity!r}, which is a claim about the "
                   f"batch rather than the absence of one")

    # ---- and costing it, one layer down --------------------------------
    for m in (typed, loaded):
        try:
            got = compounding.cost(db, m, 1.0)
        except Exception as e:                               # noqa: BLE001
            bad.append(f"costing {m.code} raised {type(e).__name__} - a "
                       f"formula with no batch size still has ingredients "
                       f"and still has a cost")
            continue
        if round(float(got["ingredient_cost"]), 2) != 2.0:
            bad.append(f"{m.code} costs {got['ingredient_cost']}, not 2.00")
        if m.yield_quantity is None and got["yield_quantity"] is not None:
            bad.append(f"{m.code} reports a yield of "
                       f"{got['yield_quantity']!r} where none is recorded")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"FAIL  {len(bad)} fault(s):")
        for b in bad:
            print("   -", b)
        return 1
    print("ok  a formula with no batch size lists, costs, and says so - and "
          "the formulae beside it are unaffected")
    return 0


def plant() -> int:
    """Declare the yield a bare float again, as it was."""
    target = ROOT / "backend" / "app" / "schemas.py"
    src = target.read_text(encoding="utf-8")
    anchor = "    yield_quantity: Optional[float] = None"
    if anchor not in src:
        print("FAIL  could not plant: the yield is no longer declared here, "
              "so plant mode is testing nothing")
        return 1
    target.write_text(
        src.replace(anchor, "    yield_quantity: float", 1), encoding="utf-8")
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
                print("     ", l.strip()[:150])
        return 0
    print("FAIL  planted fault NOT caught. It said:\n" + said[:600])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
