"""Look up the mark from a "Something went wrong at our end" message.

WHY THIS EXISTS.

`main.py:keep_the_fault` writes every unhandled 500 to the audit trail with a
short mark in the summary, and the screen tells the counter to quote it. That
was half a mechanism: the mark was being handed out with nothing on this side
able to read it back, so "quote 11470714 to whoever looks after this system"
was a promise the system could not keep.

READ ONLY, deliberately and by construction. It opens a session, selects, and
prints. There is no write path in this file, which matters because the live
client's pharmacy is read-only and a support lookup is the most likely reason
anybody points a script at production in a hurry.

UNSCOPED, AND THAT IS THE WHOLE TRICK. `AuditLog` carries `TenantMixin`, so
every query against it is filtered to the current pharmacy - and a script has
no current pharmacy. The first version of this file therefore reported "there
are no recorded faults here at all" against a database holding plenty, which
is worse than a wrong answer: it is a confident one that reads as "the error
happened on a different system", and sends the next hour in the wrong place.

A fault is also the record MOST likely to carry no pharmacy at all. The
middleware that records it sits outside the one that resolves the tenant, so
a request that died early never had a pharmacy to stamp - and that is exactly
the kind of fault somebody comes here looking for.

Usage:
    python -E backend/scripts/why.py 11470714 --live    # one mark
    python -E backend/scripts/why.py --recent 20 --live # the last 20 faults
    python -E backend/scripts/why.py --recent 20 --path /api/goods-receipts

    --live    against SEED_TARGET_URL from backend/.env (the hosted database)
              Without it, whatever DATABASE_URL already points at.

The hosted database needs `dangerouslyDisableSandbox` - a refused connection
there looks exactly like broken DNS.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def _point_at_the_right_database(live: bool) -> str:
    """Set DATABASE_URL *before* the app is imported, and say which one.

    The app reads DATABASE_URL at import time and builds its engine there, so
    setting it afterwards is a no-op that silently uses the wrong database.
    """
    if not live:
        return os.environ.get("DATABASE_URL", "(DATABASE_URL as it stands)")

    env = pathlib.Path(__file__).resolve().parents[1] / ".env"
    if not env.exists():
        raise SystemExit(f"no {env} to read SEED_TARGET_URL from")
    target = ""
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            target = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not target:
        raise SystemExit("SEED_TARGET_URL is not set in backend/.env")
    os.environ["DATABASE_URL"] = target
    # NEVER the connection string itself: it carries the password, and this
    # output gets pasted into chat. The host says which database answered.
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mark", nargs="?", help="the 8-digit number from the message")
    ap.add_argument("--recent", type=int, default=0,
                    help="instead: the last N faults recorded")
    ap.add_argument("--path", default="", help="narrow to a path")
    ap.add_argument("--live", action="store_true",
                    help="against SEED_TARGET_URL rather than DATABASE_URL")
    args = ap.parse_args()

    if not args.mark and not args.recent:
        ap.error("give a mark, or --recent N")

    where = _point_at_the_right_database(args.live)

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from app import tenancy                         # noqa: E402
    from app.database import SessionLocal           # noqa: E402
    from app.models import AuditLog, Pharmacy       # noqa: E402

    print(f"reading {where}\n")
    db = SessionLocal()
    try:
        with tenancy.unscoped():
            q = db.query(AuditLog).filter(AuditLog.status_code == 500)
            if args.mark:
                q = q.filter(AuditLog.summary.like(f"[{args.mark}]%"))
            if args.path:
                q = q.filter(AuditLog.path.like(f"%{args.path}%"))
            rows = q.order_by(AuditLog.created_at.desc()).limit(
                args.recent or 25).all()

            if not rows:
                # SAY WHICH ABSENCE IT IS. A mark that is not there and a
                # trail with nothing in it are different answers, and "no
                # rows" reads as the second when it is usually the first.
                total = db.query(AuditLog).count()
                faults = db.query(AuditLog).filter(
                    AuditLog.status_code == 500).count()
                if args.mark:
                    print(f"Mark {args.mark} is not in this audit trail.")
                if faults:
                    print(f"There are {faults:,} recorded faults here, so the "
                          f"trail works - either the mark was read off the "
                          f"screen wrongly, or it happened against another "
                          f"database.")
                elif total:
                    print(f"There are {total:,} audit rows here and none of "
                          f"them a fault. The trail is being written, so "
                          f"either nothing has 500'd on this database, or "
                          f"recording the fault is itself failing - "
                          f"keep_the_fault swallows its own errors by design.")
                else:
                    print("This audit trail is completely empty, which means "
                          "it is almost certainly not the database the error "
                          "happened on.")
                return 1

            for r in rows:
                when = (r.created_at.strftime("%Y-%m-%d %H:%M:%S")
                        if r.created_at else "(no time)")
                who = r.username or "(not signed in)"
                if getattr(r, "pharmacy_id", None):
                    shop = db.get(Pharmacy, r.pharmacy_id)
                    at = f" at {shop.name}" if shop else f" at #{r.pharmacy_id}"
                else:
                    # Said, not left blank: it tells you the request died
                    # before the tenant was resolved, which narrows the hunt.
                    at = (" (no pharmacy stamped - it failed before the "
                          "tenant was resolved)")
                print(f"{when}  {r.action:6} {r.path}")
                print(f"    {r.summary}")
                print(f"    by {who}{at}\n")
            return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
