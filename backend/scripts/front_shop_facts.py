"""What the front shop actually holds: lay-bys, debts, and order approval.

READ ONLY. Three questions that have to be answered from data rather than
from the code, because all three decide whether a change is safe:

  1. LAY-BYS. Taking the screen off the menu is reversible; it is still a
     feature whose rows nobody can then reach. How many are there, and is
     any money sitting in one?

  2. MONEY OWED. Renaming it "Debts" is only right if that is what the rows
     are. How many, and how much?

  3. ORDER APPROVAL. The control exists and is enforced on send - and its
     threshold defaults to nought, which means OFF. So "who approves a
     purchase order" may already have the answer "nobody", and that is a
     setting rather than a bug.

Run:  python -E backend/scripts/front_shop_facts.py [--live]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent.parent))

if "--live" in sys.argv:
    # The hosted database, read from the environment the repo already holds.
    # Never echoed: only counts and totals come back out of here.
    from dotenv import load_dotenv
    load_dotenv(HERE.parent.parent / ".env")
    live = os.environ.get("SEED_TARGET_URL", "")
    if not live:
        raise SystemExit("SEED_TARGET_URL is not set, so there is no live "
                         "database to read. Run without --live for the local "
                         "snapshot.")
    os.environ["DATABASE_URL"] = live

from app import tenancy                                       # noqa: E402
from app.database import job_session                          # noqa: E402
from app.models import (LayBy, Pharmacy, PurchaseOrder, Sale)  # noqa: E402


def main() -> int:
    db = job_session()
    with tenancy.unscoped():
        shops = {p.id: p.name for p in db.query(Pharmacy).all()}

        print("LAY-BYS")
        rows = db.query(LayBy).all()
        if not rows:
            print("  none at all, in any pharmacy. Nothing is reachable only "
                  "through that screen.")
        else:
            by_shop: dict[int, list] = {}
            for r in rows:
                by_shop.setdefault(r.pharmacy_id, []).append(r)
            for shop_id, mine in sorted(by_shop.items()):
                states: dict[str, int] = {}
                held = 0.0
                for r in mine:
                    key = (getattr(r, "status", "") or "none").lower()
                    states[key] = states.get(key, 0) + 1
                    held += float(getattr(r, "deposit_paid", 0) or 0)
                shape = ", ".join(f"{n} {k}" for k, n in sorted(states.items()))
                print(f"  {shops.get(shop_id, shop_id)}: {len(mine)} "
                      f"({shape}); {held:.2f} taken in deposits")

        print()
        print("MONEY OWED - part-paid sales where the medicine went out")
        # THE SAME TEST THE SCREEN MAKES, which is a status and not a
        # balance column. Asking `amount_outstanding > 0` reported "nothing
        # outstanding anywhere" against a database that may hold plenty -
        # the same shape of confident wrong answer as querying a
        # tenant-scoped table unscoped. See pos_router.money_owed.
        owed = [s for s in db.query(Sale).all()
                if (getattr(s, "status", "") == "part_paid"
                    or (getattr(s, "status", "") == "pending"
                        and getattr(s, "transferred_at", None) is not None))]
        if not owed:
            print("  nothing outstanding anywhere.")
        else:
            by_shop2: dict[int, float] = {}
            counts: dict[int, int] = {}
            for s in owed:
                still = (float(getattr(s, "total_amount", 0) or 0)
                         - float(getattr(s, "amount_paid", 0) or 0))
                by_shop2[s.pharmacy_id] = (
                    by_shop2.get(s.pharmacy_id, 0.0) + max(0.0, still))
                counts[s.pharmacy_id] = counts.get(s.pharmacy_id, 0) + 1
            for shop_id, total in sorted(by_shop2.items()):
                print(f"  {shops.get(shop_id, shop_id)}: "
                      f"{counts[shop_id]} sale(s), {total:.2f} outstanding")

        print()
        print("PURCHASE ORDER APPROVAL")
        from app.services import config as cfg
        for shop_id, name in sorted(shops.items()):
            orders = (db.query(PurchaseOrder)
                      .filter(PurchaseOrder.pharmacy_id == shop_id).count())
            if not orders:
                continue
            approved = (db.query(PurchaseOrder)
                        .filter(PurchaseOrder.pharmacy_id == shop_id,
                                PurchaseOrder.approved_at.isnot(None))
                        .count())
            tenancy.set_current_pharmacy(shop_id)
            try:
                over = cfg.number(db, "orders.approve_over", 0.0)
            except Exception as exc:                 # noqa: BLE001
                over = f"could not read ({exc})"
            print(f"  {name}: {orders} order(s), {approved} ever approved; "
                  f"threshold {'OFF' if over == 0 else over}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
