"""What was the fault somebody is quoting the mark of.

READ ONLY. It opens the hosted database, prints, and writes nothing - the same
contract as `why_remote.py`, and the target comes the same way: `SEED_TARGET_URL`
from backend/.env, read before `app.config` is imported, because that module
reads `DATABASE_URL` once and never looks again.

WHY THIS FILE EXISTS.

`main.keep_the_fault` writes every unhandled error to the audit trail and hands
the counter an eight-digit mark - "Quote 28284900 to whoever looks after this
system and they can see exactly what it was." That sentence is a promise, and
until now there was nothing in the repository that could keep it: the mark went
into `AuditLog.summary` and the only way to get it back out was to write a
query by hand, which is how a wrong answer gets given confidently.

It is read UNSCOPED, deliberately. A fault is reported by somebody at one shop
and the row carries the tenant the request was running under - which, for a
fault that happened BEFORE the tenant was set, is nothing at all. A scoped read
finds those faults for no pharmacy and answers "no such mark" to a person
holding the number the product told them to quote.

    python what_was_that_fault.py 28284900        # one mark
    python what_was_that_fault.py --recent        # the last 30 faults
    python what_was_that_fault.py --recent --path /api/repeats
    python what_was_that_fault.py --like TypeError
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from app.database import SessionLocal                         # noqa: E402
from app.models import AuditLog                               # noqa: E402
from app.tenancy import unscoped                              # noqa: E402


def _say(row: AuditLog) -> None:
    when = row.created_at.strftime("%d %b %Y %H:%M:%S") if row.created_at else "?"
    who = row.username or (f"user {row.user_id}" if row.user_id else "nobody named")
    print(f"  {when}  {row.action or '?':6} {row.path or ''}")
    print(f"      {row.summary or '(nothing written down)'}")
    print(f"      by {who}"
          + (f", pharmacy {row.pharmacy_id}" if getattr(row, "pharmacy_id", None)
             else ", no pharmacy on the row"))
    print()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mark", nargs="?", help="the eight digits the counter quoted")
    ap.add_argument("--recent", action="store_true",
                    help="the last faults, whatever their mark")
    ap.add_argument("--path", default="", help="only faults on paths containing this")
    ap.add_argument("--like", default="", help="only faults whose text contains this")
    ap.add_argument("--limit", type=int, default=30)
    args = ap.parse_args()

    if not args.mark and not args.recent and not args.path and not args.like:
        ap.error("give a mark, or --recent")

    db = SessionLocal()
    try:
        with unscoped():
            q = db.query(AuditLog).filter(AuditLog.status_code == 500)
            if args.mark:
                q = q.filter(AuditLog.summary.like(f"[{args.mark}]%"))
            if args.path:
                q = q.filter(AuditLog.path.ilike(f"%{args.path}%"))
            if args.like:
                q = q.filter(AuditLog.summary.ilike(f"%{args.like}%"))
            rows = (q.order_by(AuditLog.created_at.desc())
                      .limit(args.limit if not args.mark else 5).all())

        if not rows:
            if args.mark:
                print(f"Nothing on file under {args.mark}.")
                print("A mark is kept for as long as the audit trail is. If this "
                      "one is old, or the fault happened before the trail could "
                      "be written, there is no row to read.")
            else:
                print("No unhandled faults on file for that.")
            return

        print(f"{len(rows)} fault(s):\n")
        for row in rows:
            _say(row)

        if not args.mark:
            # WHICH FAULT IS HAPPENING MOST, which is the question a list of
            # thirty is usually standing in for.
            tally: dict[str, int] = {}
            for row in rows:
                text = (row.summary or "")
                head = text.split("]", 1)[-1].strip().split(":", 1)[0]
                key = f"{row.path or '?'}  {head or '?'}"
                tally[key] = tally.get(key, 0) + 1
            print("How they group:")
            for key, n in sorted(tally.items(), key=lambda kv: -kv[1]):
                print(f"  {n:3}  {key}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
