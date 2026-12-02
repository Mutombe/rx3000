"""Give each debtor a branch, and put Lobengula's own book on Lobengula.
DRY RUN BY DEFAULT. Nothing is written without --write.

    python lobengula_debtors_remote.py                       # say what it would do
    python lobengula_debtors_remote.py --stamp-central       # (dry) Central's 316
    python lobengula_debtors_remote.py --load <file.csv>     # (dry) Lobengula's book
    python lobengula_debtors_remote.py --stamp-central --load <file.csv> --write

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHAT THIS IS FOR

"Can you please use these Debtors for Lobengula branch. The ones it had right
now are not its own."

They were not. `CreditAccount` had no branch at all, so all 416 debtors on the
account showed at every branch - and the rows say in their own notes where
they came from:

    Loaded from Debtors Age Analysis for Trading period 202609      316
    Debtors Age Analysis, trading period 202609, Care Xpress Cen    205
    Carried over from the previous system                            99

Those 316 are CENTRAL AVENUE's book. Lobengula was reading Central's debtors,
which no amount of loading fixes while one list is shared. So `branch_id` now
exists on the table, and this puts the right rows behind it.

THE 99 ARE LEFT ALONE, and deliberately. "Carried over from the previous
system" does not say whose they are, and a debtor stamped to the wrong branch
is a debt that disappears from the branch that is owed it. NULL means the
group and stays visible everywhere, which is the honest answer until somebody
says otherwise.

A NUMBER IS NOT AN IDENTITY. Of 57 account numbers read off the Lobengula
photographs, two already exist on this account and BOTH name somebody else:

    A5484   KATERERA on Lobengula's list     ISAAC MUKOVA in RX5000
    A6184   STEEL BUILDING COMPANY           MARODZA, E in RX5000

The old system reissues numbers. So a row loaded here is matched on the
NAME AND the number together, and a collision creates a new account rather
than writing over the one that is there.

NO BALANCES. The photographs' money columns could not be lined up with their
names, so this loads the debtor and not the debt. Balances come later from an
export, through `AccountOpeningBalance`, which already has the exact columns
the old screen shows.
"""
from __future__ import annotations

import argparse
import csv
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


ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--pharmacy", type=int, default=5)
ap.add_argument("--stamp-central", action="store_true",
                help="put the age-analysis rows behind CX-CEN")
ap.add_argument("--load", default="",
                help="the checked CSV of Lobengula's debtors")
ap.add_argument("--write", action="store_true", help="actually do it")
args = ap.parse_args()

os.environ["DATABASE_URL"] = _target()

from app.database import SessionLocal                       # noqa: E402
from app import models as m                                 # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped      # noqa: E402

#: The note the Central import left on every row it created.
CENTRAL_MARK = "Debtors Age Analysis for Trading period 202609"


def tidy(text: str) -> str:
    return " ".join(str(text or "").split()).upper()


print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print("DRY RUN - nothing will be written\n" if not args.write
      else "WRITING\n")

db = SessionLocal()
with unscoped():
    shop = db.query(m.Pharmacy).filter(
        m.Pharmacy.id == args.pharmacy).first()
    if shop is None:
        sys.exit(f"no pharmacy {args.pharmacy}")
    branches = {b.code: b for b in db.query(m.Branch).filter(
        m.Branch.pharmacy_id == args.pharmacy).all()}
print(f"pharmacy {args.pharmacy}: {shop.name}")
print("branches: " + ", ".join(sorted(branches)) + "\n")
set_current_pharmacy(args.pharmacy)

C = m.CreditAccount
everything = db.query(C).filter(C.pharmacy_id == args.pharmacy).all()
print(f"debtors on the account: {len(everything):,}")
behind = {}
for row in everything:
    behind[row.branch_id] = behind.get(row.branch_id, 0) + 1
for where, n in sorted(behind.items(), key=lambda kv: -kv[1]):
    code = next((b.code for b in branches.values() if b.id == where),
                "no branch, so visible everywhere")
    print(f"  {code:<34} {n:>5,}")

# ------------------------------------------------------- Central's own
if args.stamp_central:
    cen = branches.get("CX-CEN")
    if cen is None:
        sys.exit("there is no CX-CEN branch on this pharmacy")
    theirs = [row for row in everything
              if CENTRAL_MARK in (row.notes or "") and row.branch_id is None]
    print(f"\nCentral Avenue's age-analysis rows, not yet placed: "
          f"{len(theirs):,}")
    for row in theirs[:5]:
        print(f"  {row.account_number:<12} {row.name[:46]}")
    if len(theirs) > 5:
        print(f"  ... and {len(theirs) - 5:,} more")
    if args.write:
        for row in theirs:
            row.branch_id = cen.id
        db.commit()
        print(f"  WRITTEN: {len(theirs):,} rows now behind CX-CEN")
    else:
        print(f"  would place {len(theirs):,} rows behind CX-CEN")

    left = [row for row in everything
            if row.branch_id is None and CENTRAL_MARK not in (row.notes or "")]
    print(f"\nleft with no branch on purpose: {len(left):,}")
    print("  these say 'Carried over from the previous system', which does "
          "not say\n  whose they are. NULL keeps them visible everywhere "
          "until somebody says.")

# ------------------------------------------------------ Lobengula's own
if args.load:
    lob = branches.get("CX-LOB")
    if lob is None:
        sys.exit("there is no CX-LOB branch on this pharmacy")
    source = pathlib.Path(args.load)
    if not source.exists():
        sys.exit(f"{source} not found")

    by_name = {}
    for row in everything:
        by_name.setdefault((tidy(row.name), tidy(row.account_number)), row)

    make, already, odd = [], [], []
    with source.open(encoding="utf-8-sig", newline="") as fh:
        for line in csv.DictReader(fh):
            surname = " ".join(str(line.get("surname") or "").split())
            initials = " ".join(str(line.get("initials") or "").split())
            number = " ".join(str(line.get("account_no") or "").split())
            if not surname or not number:
                odd.append(line)
                continue
            # The old system writes "SURNAME, INITIALS", which is how the
            # 416 already here are named. Matching the shape means a later
            # export lines up with what this created.
            name = f"{surname}, {initials}" if initials else surname
            key = (tidy(name), tidy(number))
            if key in by_name:
                already.append(name)
            else:
                make.append((name, number))

    print(f"\nLobengula's book, from {source.name}")
    print(f"  rows read:            {len(make) + len(already) + len(odd):,}")
    print(f"  to create:            {len(make):,}")
    print(f"  already here exactly: {len(already):,}")
    if odd:
        print(f"  skipped, no name or no number: {len(odd):,}")

    # The reissued numbers, named rather than silently worked around.
    clash = [(name, number) for name, number in make
             if any(tidy(r.account_number) == tidy(number)
                    for r in everything)]
    if clash:
        print(f"\n  {len(clash)} number(s) already exist under a DIFFERENT "
              f"name, so a new\n  account is created rather than the old one "
              f"overwritten:")
        for name, number in clash:
            was = next(r for r in everything
                       if tidy(r.account_number) == tidy(number))
            print(f"    {number:<10} here: {was.name[:30]:<30} "
                  f"loading: {name[:30]}")

    if args.write:
        for name, number in make:
            db.add(C(name=name[:160], account_number=number[:30],
                     branch_id=lob.id, pharmacy_id=args.pharmacy,
                     active=True,
                     notes="Lobengula branch book, read from the old "
                           "system's Select Debtor screen, 2 December 2026. "
                           "No opening balance: the photographed figures "
                           "could not be matched to their rows."))
        db.commit()
        print(f"\n  WRITTEN: {len(make):,} debtors created behind CX-LOB")
    else:
        print(f"\n  would create {len(make):,} debtors behind CX-LOB")
        for name, number in make[:8]:
            print(f"    {number:<10} {name}")
        if len(make) > 8:
            print(f"    ... and {len(make) - 8:,} more")

if not args.stamp_central and not args.load:
    print("\nnothing asked for. Pass --stamp-central and/or --load <file>.")

db.close()
