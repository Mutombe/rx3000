# -*- coding: utf-8 -*-
"""Where a shift went, when the cash office says it is not there.

A shift is branch-scoped, so "it is gone" almost always means "it is somewhere
else" - and there is one way for a shift to move on its own. `branches
.ensure_backfilled` runs at every boot and stamps EVERY row with a NULL
`branch_id` with the DEFAULT branch. A shift opened while the top bar was
showing all branches has no branch to take (see `branch_scope._fill`: it logs
and leaves the row alone when it cannot tell which shop), so the next restart
quietly files it under Central Avenue.

Read-only. Prints no connection string.

    python -E where_is_the_shift.py [--days 3] [--pharmacy 5]
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--pharmacy", type=int, default=5)
    ap.add_argument("--who", default="")
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    engine = create_engine(target_url(), pool_pre_ping=True)

    with engine.connect() as c:
        print("BRANCHES")
        for row in c.execute(text(
                "SELECT id, code, name, is_default FROM branches "
                "WHERE pharmacy_id=:p ORDER BY id"), {"p": args.pharmacy}):
            print(f"  {row.id:>3}  {row.code:<6} {row.name:<30} "
                  f"{'DEFAULT' if row.is_default else ''}")

        print(f"\nSHIFTS IN THE LAST {args.days} DAY(S), pharmacy {args.pharmacy}")
        rows = c.execute(text("""
            SELECT s.id, s.opened_at, s.closed_at, s.branch_id,
                   b.name AS branch, u.username, u.full_name,
                   s.opening_float, s.counted_cash, s.status
              FROM shifts s
              JOIN users u ON u.id = s.user_id
         LEFT JOIN branches b ON b.id = s.branch_id
             WHERE s.pharmacy_id = :p
               AND s.opened_at >= NOW() - (:d || ' days')::interval
          ORDER BY s.opened_at DESC
        """), {"p": args.pharmacy, "d": args.days}).fetchall()
        if not rows:
            print("  No shift has been opened in that window at all.")
        for r in rows:
            where = r.branch or ("NO BRANCH" if r.branch_id is None
                                 else f"branch {r.branch_id}")
            print(f"  shift {r.id:<6} {str(r.opened_at)[:16]}  "
                  f"{(r.full_name or r.username)[:24]:<24} {where:<30} "
                  f"{'closed ' + str(r.closed_at)[:16] if r.closed_at else 'OPEN'}")

        if args.who:
            print(f"\nUSERS MATCHING {args.who!r}")
            for r in c.execute(text(
                    "SELECT id, username, full_name, branch_id, active "
                    "FROM users WHERE pharmacy_id=:p AND "
                    "(LOWER(full_name) LIKE :q OR LOWER(username) LIKE :q)"),
                    {"p": args.pharmacy, "q": f"%{args.who.lower()}%"}):
                print(f"  user {r.id:<5} {r.username:<16} {r.full_name or '':<28} "
                      f"home branch {r.branch_id}  {'active' if r.active else 'INACTIVE'}")

        print("\nSHIFTS WITH NO BRANCH AT ALL (any date)")
        n = c.execute(text("SELECT COUNT(*) FROM shifts WHERE pharmacy_id=:p "
                           "AND branch_id IS NULL"), {"p": args.pharmacy}).scalar()
        print(f"  {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
