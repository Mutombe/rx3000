# -*- coding: utf-8 -*-
"""Put the Chinamano opening balances under Chinamano.

46 opening `SupplierInvoice` rows were keyed off Chinamano's own age analysis
and loaded before a bill could name a shop, so all three branches were shown
all 46. They carry `posted_reference = 'OPENING-CHINAMANO'`, which is how they
are found again here - the reference was set so `post_invoice` would refuse
them (it debits STOCK, and these are opening balances, not deliveries), and it
doubles as the mark of where they came from.

Nothing else is touched. An invoice with no branch is the GROUP's and stays
that way: the wholesaler's monthly statement, the insurance premium, and every
row recorded before the column existed.

    python -E chinamano_creditor_branch.py            # say what it would do
    python -E chinamano_creditor_branch.py --write
    python -E chinamano_creditor_branch.py --undo     # back to the group
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHARMACY = 5
MARK = "OPENING-CHINAMANO"
BRANCH_CODE = "CX-CHI"


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--undo", action="store_true")
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    engine = create_engine(target_url(), pool_pre_ping=True)

    with engine.begin() as c:
        has = c.execute(text(
            "SELECT COUNT(*) FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='supplier_invoices' "
            "AND column_name='branch_id'")).scalar()
        if not has:
            print("supplier_invoices has no branch_id yet - deploy the "
                  "migration first, then run this.")
            return 1

        branch = c.execute(text(
            "SELECT id, name FROM branches WHERE pharmacy_id=:p AND code=:c"),
            {"p": PHARMACY, "c": BRANCH_CODE}).fetchone()
        if branch is None:
            print(f"No branch {BRANCH_CODE} at pharmacy {PHARMACY}.")
            return 1

        rows = c.execute(text(
            "SELECT COUNT(*), COALESCE(SUM(total),0) FROM supplier_invoices "
            "WHERE pharmacy_id=:p AND posted_reference=:m"),
            {"p": PHARMACY, "m": MARK}).fetchone()
        n, money = rows[0], round(float(rows[1] or 0), 2)
        placed = c.execute(text(
            "SELECT COUNT(*) FROM supplier_invoices WHERE pharmacy_id=:p "
            "AND posted_reference=:m AND branch_id IS NOT NULL"),
            {"p": PHARMACY, "m": MARK}).scalar()

        print(f"{n} opening invoice(s) marked {MARK}, {money} in all")
        print(f"   {placed} already carry a branch, {n - placed} do not")

        if args.undo:
            back = c.execute(text(
                "UPDATE supplier_invoices SET branch_id=NULL WHERE "
                "pharmacy_id=:p AND posted_reference=:m"),
                {"p": PHARMACY, "m": MARK}).rowcount
            print(f"put {back} invoice(s) back to the group")
            return 0

        if not n:
            print("Nothing to place.")
            return 0
        if not args.write:
            print(f"\nWould set branch {branch.id} ({branch.name}) on {n} "
                  f"invoice(s). Re-run with --write.")
            return 0

        done = c.execute(text(
            "UPDATE supplier_invoices SET branch_id=:b WHERE pharmacy_id=:p "
            "AND posted_reference=:m"),
            {"b": branch.id, "p": PHARMACY, "m": MARK}).rowcount
        print(f"\nplaced {done} invoice(s) at {branch.name}")

        # SAID BACK, PER BRANCH, so the figure can be read against the screen.
        print("\nUnpaid creditors by shop, after this:")
        for r in c.execute(text("""
            SELECT COALESCE(b.name, 'the group as a whole') AS shop,
                   COUNT(*) AS n, ROUND(SUM(si.total)::numeric, 2) AS money
              FROM supplier_invoices si
         LEFT JOIN branches b ON b.id = si.branch_id
             WHERE si.pharmacy_id = :p AND si.status <> 'paid'
          GROUP BY 1 ORDER BY 3 DESC"""), {"p": PHARMACY}):
            print(f"   {r.shop:<32} {r.n:>4} invoice(s)  {r.money}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
