"""Look up the mark from a "Something went wrong at our end" message.

WHY THIS EXISTS.

`main.py:keep_the_fault` writes every unhandled 500 to the audit trail with a
short mark in the summary, and the screen tells the counter to quote it. That
was half a mechanism: the mark was being handed out with nothing on this side
able to read it back, so "quote 11470714 to whoever looks after this system"
was a promise the system could not keep. Somebody had to go and write a
one-off query every time - which, against the hosted database, is exactly the
shape of thing that should be a reviewable script in the repo rather than an
ad-hoc connection.

READ ONLY, deliberately and by construction. It opens a session, selects, and
prints. There is no write path in this file, which matters because the live
client's pharmacy is read-only and a support lookup is the most likely reason
anybody points a script at production in a hurry.

Usage:
    python -E backend/scripts/why.py 11470714          # one mark
    python -E backend/scripts/why.py --recent 20       # the last 20 faults
    python -E backend/scripts/why.py --recent 20 --path /api/stock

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
    setting it afterwards is a no-op that silently uses the wrong database -
    `a-guard-gets-its-own-database`, learned the hard way.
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
    # output gets pasted into chat. The host is enough to know which database
    # answered.
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mark", nargs="?", help="the 8-digit number from the message")
    ap.add_argument("--recent", type=int, default=0,
                    help="instead: the last N faults recorded")
    ap.add_argument("--path", default="", help="narrow --recent to a path")
    ap.add_argument("--live", action="store_true",
                    help="against SEED_TARGET_URL rather than DATABASE_URL")
    args = ap.parse_args()

    if not args.mark and not args.recent:
        ap.error("give a mark, or --recent N")

    where = _point_at_the_right_database(args.live)

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from app.database import SessionLocal           # noqa: E402
    from app.models import AuditLog                 # noqa: E402

    print(f"reading {where}\n")
    db = SessionLocal()
    try:
        q = db.query(AuditLog).filter(AuditLog.status_code == 500)
        if args.mark:
            q = q.filter(AuditLog.summary.like(f"[{args.mark}]%"))
        if args.path:
            q = q.filter(AuditLog.path.like(f"%{args.path}%"))
        rows = q.order_by(AuditLog.created_at.desc()).limit(
            args.recent or 25).all()

        if not rows:
            # SAY WHICH ABSENCE IT IS. A mark that is not there and a database
            # with no faults in it are different answers, and "no rows" reads
            # as the second when it is usually the first.
            if args.mark:
                any_fault = db.query(AuditLog).filter(
                    AuditLog.status_code == 500).count()
                print(f"Mark {args.mark} is not in this audit trail.")
                print(f"There are {any_fault:,} recorded faults here in all, "
                      f"so the trail itself is working - either the mark was "
                      f"read off the screen wrongly, or it happened against a "
                      f"different database than this one."
                      if any_fault else
                      "There are no recorded faults here at all, so this is "
                      "probably not the database the error happened on.")
            else:
                print("No faults recorded.")
            return 1

        for r in rows:
            when = r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at \
                else "(no time)"
            who = r.username or "(not signed in)"
            print(f"{when}  {r.action:6} {r.path}")
            print(f"    {r.summary}")
            print(f"    by {who}\n")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
