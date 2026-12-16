"""Stamp the orphaned claim and give it a number of its own.

Claim #1388 was written through a bare SessionLocal with no tenancy stamp,
so it landed with pharmacy_id NULL: invisible to every scoped query, the
till included. Its claim number was therefore still free and a real counter
claim took it twenty minutes later, so there are two rows numbered
CLM261200362 and one of them belongs to nobody.

This stamps it to pharmacy 5 and renumbers it, leaving the counter's claim
alone. Nothing is written without --write.
"""
from __future__ import annotations
import io, os, sys

def _t() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for l in io.open(os.path.join(here, ".env"), encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")

def main() -> int:
    write = "--write" in sys.argv
    os.environ["DATABASE_URL"] = _t()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
    import sqlalchemy as sa
    from app.database import SessionLocal
    from app import tenancy
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(5)

    orphan = db.execute(sa.text(
        "select id, claim_number, sale_id, status, amount_claimed, "
        "amount_approved, patient_liable from claims where id = 1388"
    )).mappings().first()
    if orphan is None:
        sys.exit("Claim 1388 is gone.")
    print(f"orphan: #{orphan['id']} {orphan['claim_number']} "
          f"sale={orphan['sale_id']} {orphan['status']} "
          f"asked={orphan['amount_claimed']} allowed={orphan['amount_approved']} "
          f"patient={orphan['patient_liable']}")

    taken = {r[0] for r in db.execute(sa.text(
        "select claim_number from claims where claim_number like 'CLM2612%'"
    )).all()}
    n = 362
    while f"CLM261200{n}" in taken:
        n += 1
    fresh = f"CLM261200{n}"
    print(f"free number: {fresh}")
    if not write:
        print("\nNothing written. Pass --write to do it.")
        return 0
    db.execute(sa.text(
        "update claims set pharmacy_id = 5, claim_number = :n where id = 1388"),
        {"n": fresh})
    db.commit()
    print(f"\nstamped #1388 to pharmacy 5 as {fresh}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
