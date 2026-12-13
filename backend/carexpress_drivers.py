# -*- coding: utf-8 -*-
"""Put Care Xpress's drivers on the delivery page, at every branch.

The drivers page was EMPTY on the live account - 0 rows - so no waybill could
name anybody and no delivery label could be printed. The three people who
actually drive are on the sign-in sheet as "Driver", but that is a job
description on a piece of paper: in the database all three are `cashier`,
because a driver is not a role the login system has. So they had to be read
off the sheet and matched to their usernames.

WHY ONE ROW EACH AND NOT THREE ROWS EACH.

Asked for as "all of them from any branch, in each branch". The branch filter
keeps a NULL `branch_id` at every branch - the same rule that lets a
head-office debtor be billed anywhere - so ONE row with no branch appears on
all three delivery pages. Three copies per driver would be nine rows, three
waybill histories per person, and a fourth shop would need three more.

`Driver.__branch_optional__` is what makes that survive a restart; without it
the boot backfill stamps the lot Central Avenue's and the other two pages go
empty overnight.

    python -E carexpress_drivers.py            # say what it would do
    python -E carexpress_drivers.py --write
    python -E carexpress_drivers.py --undo
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

#: Read off the sign-in sheet issued 09 September 2026. The username is the
#: join: a name can be spelled two ways and a username cannot.
DRIVERS = [
    ("ftsoka",  "motorbike"),
    ("imutiro", "motorbike"),
    ("npastor", "motorbike"),
]
PHARMACY = 5
MARK = "SHEET-2026-09-09"


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def code_for(full_name: str) -> str:
    """Initials, which is what a dispatcher writes on a waybill by hand."""
    bits = [b for b in full_name.replace("-", " ").split() if b]
    return ("".join(b[0] for b in bits[:3]) or "D").upper()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--undo", action="store_true")
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    engine = create_engine(target_url(), pool_pre_ping=True)

    with engine.begin() as c:
        if args.undo:
            n = c.execute(text("DELETE FROM drivers WHERE pharmacy_id=:p "
                               "AND notes = :m"),
                          {"p": PHARMACY, "m": MARK}).rowcount
            print(f"removed {n} driver(s) this script had added")
            return 0

        planned, skipped = [], []
        for username, vehicle in DRIVERS:
            u = c.execute(text("SELECT id, full_name, username FROM users "
                               "WHERE pharmacy_id=:p AND username=:u"),
                          {"p": PHARMACY, "u": username}).fetchone()
            if u is None:
                skipped.append(f"{username}: no such user at pharmacy {PHARMACY}")
                continue
            already = c.execute(text(
                "SELECT id, branch_id FROM drivers WHERE pharmacy_id=:p "
                "AND (user_id=:u OR LOWER(full_name)=LOWER(:n))"),
                {"p": PHARMACY, "u": u.id, "n": u.full_name}).fetchone()
            if already:
                skipped.append(
                    f"{u.full_name}: already a driver (row {already.id}, "
                    f"branch {already.branch_id})")
                continue
            planned.append((u.id, u.full_name, code_for(u.full_name), vehicle))

        for _, name, code, vehicle in planned:
            print(f"  + {name:<26} {code:<5} {vehicle:<10} every branch")
        for s in skipped:
            print(f"  - {s}")
        if not planned:
            print("\nNothing to add.")
            return 0
        if not args.write:
            print(f"\n{len(planned)} driver(s) would be added. "
                  f"Re-run with --write.")
            return 0

        for user_id, name, code, vehicle in planned:
            c.execute(text("""
                INSERT INTO drivers (pharmacy_id, full_name, code, user_id,
                                     branch_id, vehicle_type, active, notes,
                                     cash_float, cod_limit, created_at)
                VALUES (:p, :n, :c, :u, NULL, :v, TRUE, :m, 0, 0, NOW())
            """), {"p": PHARMACY, "n": name, "c": code, "u": user_id,
                   "v": vehicle, "m": MARK})
        print(f"\nwrote {len(planned)} driver(s), each on every branch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
