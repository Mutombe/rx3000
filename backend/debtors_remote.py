"""The debtor book, and whether any of it belongs to a branch.
READ ONLY - counts and reads only.

    python debtors_remote.py            # CareXpress, pharmacy 5
    python debtors_remote.py 13

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHY

"Use these debtors for the Lobengula branch, the ones it has right now are
not its own." Before anything is written, this answers the question that
decides what "its own" can even mean here: `CreditAccount` carries no
`branch_id`, so a debtor in RX5000 belongs to the PHARMACY and every branch
of it sees the same book. If that is so, Lobengula is not holding another
branch's debtors by mistake - it is holding all of them by design, and the
fix is a column and a filter rather than a load of rows.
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
PHARMACY = int(sys.argv[1]) if len(sys.argv) > 1 else 5

from sqlalchemy import func, inspect                        # noqa: E402
from app.database import SessionLocal, engine               # noqa: E402
from app import models as m                                 # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped      # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
db = SessionLocal()
with unscoped():
    shop = db.query(m.Pharmacy).filter(m.Pharmacy.id == PHARMACY).first()
    print(f"pharmacy {PHARMACY}: {shop.name if shop else '(none)'}")
    branches = db.query(m.Branch).filter(
        m.Branch.pharmacy_id == PHARMACY).all()
    print("branches: " + ", ".join(f"{b.code}" for b in branches) + "\n")
set_current_pharmacy(PHARMACY)

# ------------------------------------------------ is a debtor branch-bound?
cols = [c["name"] for c in inspect(engine).get_columns("credit_accounts")]
print("credit_accounts columns on the live database:")
print("  " + ", ".join(cols))
print(f"\n  a branch column: "
      f"{'YES' if 'branch_id' in cols else 'NO - a debtor belongs to the whole pharmacy'}")

C = m.CreditAccount
total = db.query(func.count(C.id)).filter(C.pharmacy_id == PHARMACY).scalar()
live = db.query(func.count(C.id)).filter(C.pharmacy_id == PHARMACY,
                                         C.active.is_(True)).scalar()
print(f"\ndebtors on this pharmacy: {total:,}   ({live:,} still open)")

# ------------------------------------------------------ what they look like
rows = (db.query(C.account_number, C.name, C.active, C.credit_limit)
        .filter(C.pharmacy_id == PHARMACY)
        .order_by(C.name).limit(25).all())
print(f"\nthe first {len(rows)} by name")
for number, name, active, limit in rows:
    mark = "" if active else "   (closed)"
    print(f"  {str(number or '(no number)'):<12} {str(name)[:44]:<44}{mark}")

# -------------------------------------- is anything owed, and by whom
if hasattr(m, "AccountOpeningBalance"):
    O = m.AccountOpeningBalance
    opened = db.query(func.count(O.id)).filter(
        O.pharmacy_id == PHARMACY).scalar()
    # The ageing columns are the ones the legacy screen shows: Current, 30,
    # 60, 90 and older. There is no single `amount`.
    owed = db.query(func.coalesce(
        func.sum(O.current + O.days_30 + O.days_60 + O.days_90
                 + O.days_older), 0)).filter(
        O.pharmacy_id == PHARMACY).scalar()
    print(f"\nopening balances recorded: {opened:,}, "
          f"totalling {float(owed or 0):,.2f}")

# A debt is only ever safe to touch if nothing is hanging off it.
S = m.Sale
used = (db.query(S.account_id, func.count(S.id))
        .filter(S.pharmacy_id == PHARMACY, S.account_id.isnot(None))
        .group_by(S.account_id).all())
print(f"debtors with sales billed to them: {len(used):,}"
      f"   ({sum(int(n) for _, n in used):,} sales)")



# ------------------------------------------------------------------ a check
# ACCOUNT NUMBERS READ OFF THE PHOTOGRAPHS, against what is already loaded.
#
# This decides what the request even is. If they are already here, "use these
# debtors for Lobengula" means marking which of the 416 belong to that branch.
# If they are not, it means loading rows.
WANTED = """
A16649 A39548 A30416 A2379 A7812 A9465 A6560 A2877 A6951 A8569 A19419 A578
A27481 A5570 A10104 A11498 A48959 A3910 A31092 A15040 A5775 A7157 A9216 A487
A5971 A5484 A27029 A6740 A11298 A11462 A22273 A40297 A10314 A5926 A25508
A8953 A8159 A579 A6082 A7816 A52782 A17915 A11606 A11045 A17674 A4514 A10352
A9208 A28121 A28117 A34920 A448 A6184 A189 A9795 A6443 A21062
""".split()

here = {n: name for n, name in
        db.query(C.account_number, C.name)
        .filter(C.pharmacy_id == PHARMACY).all()}
found = [n for n in WANTED if n in here]
missing = [n for n in WANTED if n not in here]
print()
print(f"{len(WANTED)} account numbers read off the photographs")
print(f"  already in the book: {len(found)}")
print(f"  not here:            {len(missing)}")
if found:
    print()
    print("  a few that match, with the name RX5000 already holds")
    for n in found[:12]:
        print(f"    {n:<10} {here[n][:48]}")
if missing:
    print()
    print("  not found: " + " ".join(missing))
db.close()

# ------------------------------------------- where the existing book came from
# If the 416 already loaded name their origin, that answers which branch they
# belong to - and therefore what has to happen to them when Lobengula's own
# book arrives.
print()
print("what the existing opening balances say about their source")
if hasattr(m, "AccountOpeningBalance"):
    O = m.AccountOpeningBalance
    for src, n in (db.query(O.source, func.count(O.id))
                   .filter(O.pharmacy_id == PHARMACY)
                   .group_by(O.source).order_by(func.count(O.id).desc())
                   .limit(8).all()):
        print(f"  {str(src or '(blank)')[:60]:<60} {int(n):>6,}")
    for note, n in (db.query(O.note, func.count(O.id))
                    .filter(O.pharmacy_id == PHARMACY)
                    .group_by(O.note).order_by(func.count(O.id).desc())
                    .limit(5).all()):
        print(f"  note: {str(note or '(blank)')[:54]:<54} {int(n):>6,}")
print()
print("and what the debtor rows themselves say")
for note, n in (db.query(C.notes, func.count(C.id))
                .filter(C.pharmacy_id == PHARMACY)
                .group_by(C.notes).order_by(func.count(C.id).desc())
                .limit(6).all()):
    print(f"  {str(note or '(blank)')[:60]:<60} {int(n):>6,}")
db.close()
