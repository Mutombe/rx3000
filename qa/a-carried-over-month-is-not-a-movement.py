"""Carried-over history stays out of the movement log, and cannot be doubled.

WHY THIS GUARD EXISTS

Chinamano joined us with a year of trade behind it and nothing in our movement
log, so every demand figure for that year read zero - not "we do not know",
but a confident nought. Reordering off that buys the wrong things.

Their old system could give monthly totals: units used, units bought, the cost
and retail that applied. Twelve numbers a line, with no sale, no batch, no day
and no person underneath them.

TWO WAYS TO PUT THAT IN, AND ONE OF THEM POISONS THE WELL.

The easy answer is twelve `StockMovement` rows a line. It needs no new table,
every existing report picks it up for free, and that is exactly what is wrong
with it: a fabricated movement is indistinguishable from a real one the moment
it is stored, and `StockMovement` is what stock valuation, margin and the
audit trail are built on. Those are trustworthy only because nothing may be
put there that did not happen here.

So it went into `product_months`, read by reordering and forecasting and by
nothing that values stock or reports margin. This guard holds that line, and
holds the other thing a monthly total cannot survive: being loaded twice.

    python -E qa/a-carried-over-month-is-not-a-movement.py
    python -E qa/a-carried-over-month-is-not-a-movement.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import re
import subprocess
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "months-guard.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.as_posix()
os.environ.setdefault("SECRET_KEY", "guard")

from app import branch_scope, models, tenancy                      # noqa: E402
from app.database import SessionLocal, engine                      # noqa: E402

MODELS = BACKEND / "app" / "models.py"

#: Modules that may read a carried-over month. Everything else may not.
ALLOWED = ("reorder", "forecast", "demand", "levels", "chinamano_stock_history",
           "money_pipeline_audit")

#: What must never read it, named rather than inferred, because these are the
#: reports whose whole value is that they are about what actually happened.
NEVER = ("valuation", "margin", "movement", "stock_value", "audit")


def a_database() -> None:
    models.Base.metadata.create_all(bind=engine)


def fixture(db):
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        branch = models.Branch(name="Chinamano", code="CHN", pharmacy_id=shop.id)
        db.add(branch)
        db.commit()
        p = models.Product(name="SYRINGES 10ML WITH NEEDLE", units_per_pack=120,
                           pharmacy_id=shop.id)
        db.add(p)
        db.commit()
        return shop.id, branch.id, p.id


def faults() -> list[str]:
    said: list[str] = []
    a_database()
    db = SessionLocal()
    shop, branch, product = fixture(db)

    with tenancy.unscoped(), branch_scope.every_branch():
        row = dict(branch_id=branch, product_id=product, month=date(2026, 5, 1),
                   quantity_used=2034.0 * 120, quantity_purchased=0.0,
                   imported_from="Propharm", pharmacy_id=shop)
        db.add(models.ProductMonth(**row))
        db.commit()

        # ---- THE SAME MONTH TWICE ------------------------------------
        # A report re-run, a file re-sent, a loader pointed at the new copy.
        # Without the index the second load doubles a year of demand and every
        # figure above it stays entirely plausible.
        doubled = False
        try:
            db.add(models.ProductMonth(**row))
            db.commit()
            doubled = True
        except Exception:
            db.rollback()
        if doubled:
            said.append(
                "The same line, branch and month can be stored twice. Loading "
                "an export a second time then doubles a year of demand, and "
                "nothing above it looks wrong.")

        # ---- IT IS NOT A MOVEMENT ------------------------------------
        if db.query(models.StockMovement).count():
            said.append(
                "Carrying a month over wrote a stock movement. A fabricated "
                "movement cannot be told from a real one once it is stored, "
                "and valuation, margin and the trail are all built on them.")

    # ---- AND NOTHING THAT VALUES STOCK READS IT ----------------------
    for path in sorted((BACKEND / "app").rglob("*.py")):
        text = io.open(path, encoding="utf-8", errors="replace").read()
        if "ProductMonth" not in text and "product_months" not in text:
            continue
        name = path.name.lower()
        if path.name == "models.py":
            continue
        if any(ok in name for ok in ALLOWED):
            continue
        if any(no in name for no in NEVER):
            said.append(
                f"{path.relative_to(ROOT)} reads carried-over months. That "
                f"file is about what actually happened here, and a monthly "
                f"total from somebody else's system is not.")
    return said


def plant() -> int:
    """Put each fault back and check the guard still sees it."""
    ok = True
    original = io.open(MODELS, encoding="utf-8", newline="").read()

    def run(label: str, word: str) -> bool:
        out = subprocess.run(
            [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            # A PLANTED MODULE MUST NOT BE CACHED. The bytecode outlives the
            # restore and the next honest run fails on correct source.
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        seen = word in (out.stdout + out.stderr)
        print(f"{label:<46} {'seen' if seen else 'MISSED'}")
        return seen

    # The unique index taken off, which is the only thing standing between a
    # re-sent file and a doubled year.
    hurt = original.replace(
        '        UniqueConstraint("branch_id", "product_id", "month",\n'
        '                         name="uq_product_month"),\n', "")
    if hurt == original:
        print(f"{'the unique month index removed':<46} COULD NOT PLANT")
        ok = False
    else:
        io.open(MODELS, "w", encoding="utf-8", newline="").write(hurt)
        try:
            ok = run("the unique month index removed", "stored twice") and ok
        finally:
            io.open(MODELS, "w", encoding="utf-8", newline="").write(original)
    return 0 if ok else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    bad = faults()
    for line in bad:
        print(" - " + line)
    print("ok  carried-over history is not a movement, and cannot be doubled"
          if not bad else "")
    raise SystemExit(1 if bad else 0)
