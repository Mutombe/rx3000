"""What the hosted catalogue carries for NH263 codes, and what it is missing.

Same contract as `find_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported.

WHY THIS EXISTS. A medicine with no code is built into a claim as a tariff
with an empty code, and their section 2.1 says a blank must not appear in the
JSON at all - so NH263 do not refuse that line, they refuse the whole
document, and every other medicine on the script goes down with it. One
uncoded product on a busy shelf is a claim that fails for reasons naming no
medicine. `nexus_claim` now refuses such a claim here first, naming the
product; this says how many products that is, and which.

    python codes_remote.py                 # the tally, for one pharmacy
    python codes_remote.py mirena          # and the rows matching a name

Reads only. Nothing here writes.
"""
from __future__ import annotations

import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
# A sleeping hosted database takes its time waking up, and the wait the
# application uses is sized for somebody watching a screen. Nobody is
# watching this one, so it may wait.
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
TERM = sys.argv[1] if len(sys.argv) > 1 else ""
PHARMACY = int(sys.argv[2]) if len(sys.argv) > 2 else 5

from sqlalchemy import func                                  # noqa: E402

from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.tenancy import unscoped                             # noqa: E402

db = SessionLocal()
with unscoped():
    products = db.query(m.Product).filter(m.Product.pharmacy_id == PHARMACY)
    total = products.count()
    coded = products.filter(func.coalesce(m.Product.nappi_code, "") != "").count()
    print(f"pharmacy {PHARMACY}: {total:,} products, {coded:,} carry a code, "
          f"{total - coded:,} do not")

    # The ones that matter most are the ones that actually move: a code
    # missing from a product nobody dispenses costs nothing.
    moving = (db.query(m.Product.id, m.Product.name, m.Product.nappi_code,
                       func.count(m.SaleItem.id).label("times"))
              .join(m.SaleItem, m.SaleItem.product_id == m.Product.id)
              .filter(m.Product.pharmacy_id == PHARMACY,
                      func.coalesce(m.Product.nappi_code, "") == "")
              .group_by(m.Product.id, m.Product.name, m.Product.nappi_code)
              .order_by(func.count(m.SaleItem.id).desc())
              .limit(20).all())
    print(f"\nuncoded and dispensed at least once, worst first:")
    for row in moving:
        print(f"  {row.times:>6,} sales  #{row.id:<7} {row.name[:60]}")

    if TERM:
        rows = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == PHARMACY,
                        m.Product.name.ilike(f"%{TERM}%"))
                .order_by(m.Product.name).all())
        print(f"\n{len(rows)} product(s) matching {TERM!r}")
        for p in rows:
            print(f"  #{p.id:<7} {(p.nappi_code or 'no code'):<10} "
                  f"{(p.stock_code or '-'):<12} {p.name[:50]:<52} "
                  f"{p.quantity_on_hand or 0:>7,} on hand")
db.close()
