# -*- coding: utf-8 -*-
"""A count opened over a department covers that department's products.

`in_scope` matched `products.category`, a text column that at CareXpress
holds exactly two values - `medicine` and `front_shop`. The department
picker offers the names in `stock_categories`, which is what every product
is actually filed under: 16,081 of 17,407 carry a `category_id`, and
DISPENSARY alone holds 2,817.

So NOUGHT of the twelve departments on offer matched a single product. Every
count opened over a department covered nothing at all, and ST261200003 was
empty on arrival. That is half of "i press start stocktake, seems like
nothing is happening" - the count opened, correctly, over nothing.

Run: python qa/a-department-count-covers-the-department.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICE = ROOT / "backend" / "app" / "services" / "stocktake.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-department-count.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from app import tenancy                                    # noqa: E402
    from app.database import Base, engine, SessionLocal        # noqa: E402
    from app.models import (Branch, Pharmacy, Product,         # noqa: E402
                            StockCategory)
    from app.services import stocktake as st                   # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="ONE", name="Branch one"))
    db.add(StockCategory(id=1, pharmacy_id=1, name="DISPENSARY", code="DIS"))
    db.add(StockCategory(id=2, pharmacy_id=1, name="COSMETICS", code="COS"))
    db.flush()
    #: FILED THE WAY PRODUCTION IS. The department is `category_id`; the text
    #: column holds the coarse two-value split and knows nothing of
    #: departments. A guard that set `category` to "DISPENSARY" would be
    #: testing a shape the pharmacy does not have.
    for n, (name, cat_id, text) in enumerate([
            ("AMOXICILLIN 500MG", 1, "medicine"),
            ("PARACETAMOL 500MG", 1, "medicine"),
            ("LIP BALM", 2, "front_shop"),
            ("UNFILED THING", None, "medicine")], start=1):
        db.add(Product(id=n, pharmacy_id=1, name=name, category_id=cat_id,
                       category=text, active=True))
    db.commit()

    out: list[str] = []
    got = {p.name for p in st.in_scope(db, category="DISPENSARY",
                                       branch_id=1)}
    if got != {"AMOXICILLIN 500MG", "PARACETAMOL 500MG"}:
        out.append(f"a count over the DISPENSARY department covers {got or 'nothing'}. "
                   f"Every department scope opened a count over nothing, and "
                   f"an empty count is indistinguishable from a button that "
                   f"does not work.")

    other = {p.name for p in st.in_scope(db, category="COSMETICS", branch_id=1)}
    if other != {"LIP BALM"}:
        out.append(f"a count over COSMETICS covers {other or 'nothing'} - a "
                   f"department scope that does not narrow is not a scope")

    # THE TEXT COLUMN STILL WORKS, because the demonstration tenant and a
    # jurisdiction pack fill that one in, and a pharmacy filing by one must
    # not lose the other.
    coarse = {p.name for p in st.in_scope(db, category="front_shop",
                                          branch_id=1)}
    if coarse != {"LIP BALM"}:
        out.append(f"the plain category column no longer narrows: "
                   f"{coarse or 'nothing'} came back for front_shop")

    everything = {p.name for p in st.in_scope(db, branch_id=1)}
    if len(everything) != 4:
        out.append(f"a count with no department named covers {len(everything)} "
                   f"of 4 - an empty scope must not narrow")
    db.close()
    return out


PLANTS = [
    (SERVICE, "            Product.category_id.in_(by_name.subquery().select())\n"
              "            | (func.lower(Product.category) == wanted))",
     "            func.lower(Product.category) == wanted)",
     "the department goes back to the two-value text column",
     "covers nothing"),
    (SERVICE, "            Product.category_id.in_(by_name.subquery().select())\n"
              "            | (func.lower(Product.category) == wanted))",
     "            Product.category_id.in_(by_name.subquery().select()))",
     "the text column stops being honoured",
     "no longer narrows"),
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
        print("PASS: a department scope covers that department's products, "
              "by either way of filing them.")
    raise SystemExit(1 if problems else 0)
