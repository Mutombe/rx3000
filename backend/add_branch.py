"""Open another shop for a pharmacy that already trades.

    python -E add_branch.py <pharmacy_id> <CODE> "<name>" "<city>" [--write]

WHAT A NEW BRANCH DOES AND DOES NOT NEED, measured rather than assumed

    catalogue   NOTHING TO DO. `products` has no branch_id: the price list is
                shop-wide, so a new branch can see all 17,796 of CareXpress's
                products the moment it exists. `branches_remote.py` makes the
                same point.
    stock       EMPTY, AND CORRECTLY SO. Stock is `StockBatch.branch_id`, so a
                new shop holds nothing until something is transferred in or
                received from a supplier. Seeding it would be inventing stock.
    terminals,  NONE EXIST FOR ANY CareXpress BRANCH. These rows are written
    targets,    by the first person who does the thing. There is nothing to
    user_branches   copy from a sibling shop.
    AHFoZ       LEFT BLANK, WHICH IS THE ORDINARY CASE. A blank
                `ahfoz_number` means this shop claims under the business's
                number - CareXpress have one AHFoZ number, 270822, and no
                per-premises numbers. Filling it in with the group's would
                claim it is the branch's own.

So the whole of opening a shop is the `branches` row, and this mirrors
`POST /api/branches` exactly: the same clash check, the same `is_default` rule
(only ever true for the first branch a pharmacy has), the same uppercase code.

Dry by default. It prints what it would open and writes nothing until --write.
"""
from __future__ import annotations

import io
import os
import sys


def _target() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for line in io.open(os.path.join(here, ".env"), encoding="utf-8",
                        newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env")


def main() -> int:
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    pharmacy_id = int(sys.argv[1])
    code = sys.argv[2].strip().upper()
    name = sys.argv[3].strip()
    city = sys.argv[4].strip()
    write = "--write" in sys.argv

    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

    from app import audit, tenancy
    from app.database import SessionLocal
    from app.models import Branch, Pharmacy, Product, Setting, User

    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(pharmacy_id)

    shop = db.get(Pharmacy, pharmacy_id)
    if shop is None:
        sys.exit(f"There is no pharmacy {pharmacy_id}.")

    existing = (db.query(Branch)
                .filter(Branch.pharmacy_id == pharmacy_id)
                .order_by(Branch.id).all())
    clash = [b for b in existing if b.code == code]
    if clash:
        sys.exit(f"{shop.name} already has a branch coded {code}: "
                 f"{clash[0].name} (#{clash[0].id}).")

    print(f"pharmacy:   {shop.name} (#{shop.id})")
    #: NOT A COLUMN ON `Pharmacy`. The provider number AHFoZ issued lives in
    #: `settings` under `company.ahfoz_number`, which is where
    #: `claim_switch` reads it from and what every claim is adjudicated
    #: against. Printed here because the branch's own is deliberately left
    #: blank, and "blank" only means "claims under the group's" if the
    #: group has one.
    group_number = (db.query(Setting)
                    .filter(Setting.key == "company.ahfoz_number")
                    .first())
    group_number = (group_number.value or "").strip() if group_number else ""
    print(f"AHFoZ:      {group_number or 'none on file'} "
          f"(the branch claims under it; its own stays blank)")
    print("has:        " + ", ".join(f"{b.code} {b.name}" for b in existing))
    print(f"opening:    {code}  {name}  in {city}")
    print(f"default:    {'yes - it is the first' if not existing else 'no'}")
    print(f"catalogue:  {db.query(Product).count()} product(s), shop-wide, "
          f"so it starts with the full list")
    print("stock:      none, until something is transferred in or received")

    if not write:
        print("\nNothing written. Pass --write to open it.")
        return 0

    branch = Branch(pharmacy_id=pharmacy_id, code=code, name=name, city=city,
                    registration_no="", ahfoz_number="", phone="", email="",
                    address="", responsible_pharmacist="",
                    is_default=not existing, active=True)
    db.add(branch)
    db.flush()

    #: THE ENDPOINT DOES NOT AUDIT THIS AND IT SHOULD. Opening a shop is a
    #: structural change to a tenant - every stock figure, every cash-up and
    #: every claim afterwards is filed against a branch - so the trail says
    #: who opened it even when it was opened from here.
    actor = (db.query(User)
             .filter(User.pharmacy_id == pharmacy_id, User.role == "admin")
             .order_by(User.id).first())
    if actor is not None:
        audit.note(db, actor, f"Branch {code} ({name}) opened in {city}",
                   path="/api/branches")
    db.commit()
    db.refresh(branch)
    print(f"\nopened #{branch.id} {branch.code} {branch.name} "
          f"(default={branch.is_default}, active={branch.active})"
          + (f", signed by {actor.username}" if actor else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
