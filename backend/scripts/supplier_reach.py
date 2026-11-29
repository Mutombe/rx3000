"""How a purchase order can actually reach each supplier. READ ONLY.

`order_send` emails the order to `Supplier.email` and refuses without one.
So the question "what about suppliers who are not on the portal, or have it
and do not use it" is really: how many suppliers can this pharmacy reach at
all, and by what?

Run:  python -E backend/scripts/supplier_reach.py [--live]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent.parent))

if "--live" in sys.argv:
    from dotenv import load_dotenv
    load_dotenv(HERE.parent.parent / ".env")
    live = os.environ.get("SEED_TARGET_URL", "")
    if not live:
        raise SystemExit("SEED_TARGET_URL is not set.")
    os.environ["DATABASE_URL"] = live

from app import tenancy                                       # noqa: E402
from app.database import job_session                          # noqa: E402
from app.models import Pharmacy, PurchaseOrder, Supplier      # noqa: E402


def main() -> int:
    db = job_session()
    with tenancy.unscoped():
        shops = {p.id: p.name for p in db.query(Pharmacy).all()}
        for shop_id, name in sorted(shops.items()):
            rows = (db.query(Supplier)
                    .filter(Supplier.pharmacy_id == shop_id).all())
            if not rows:
                continue
            emailed = [s for s in rows if (s.email or "").strip()]
            phoned = [s for s in rows
                      if (getattr(s, "phone", "") or "").strip()]
            neither = [s for s in rows
                       if not (s.email or "").strip()
                       and not (getattr(s, "phone", "") or "").strip()]
            sent = (db.query(PurchaseOrder)
                    .filter(PurchaseOrder.pharmacy_id == shop_id,
                            PurchaseOrder.sent_at.isnot(None)).count())
            orders = (db.query(PurchaseOrder)
                      .filter(PurchaseOrder.pharmacy_id == shop_id).count())
            print(f"{name}")
            print(f"  {len(rows)} supplier(s): {len(emailed)} with an email, "
                  f"{len(phoned)} with a telephone number, "
                  f"{len(neither)} with neither")
            print(f"  {orders} order(s) raised, {sent} ever transmitted")
            if neither:
                print("  reachable only by walking in or ringing a number "
                      "nobody recorded:")
                for s in neither[:8]:
                    print(f"    {s.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
