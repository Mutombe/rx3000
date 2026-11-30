"""Every till shift still open, and what went through it.

READ ONLY. It selects and prints; there is no flag that writes. Closing a
shift is a financial act with no route behind it - the product ends a shift
only as a consequence of counting the drawer - so it is not smuggled in here
beside a listing.

WHY THIS EXISTS. Shifts have been sitting open at Chinamano for weeks and
nothing on this side could say which, whose, or whether money was still going
through them. "Four shifts still open" was a note in a backlog rather than a
fact anybody could check.

WHAT TO READ IT FOR. `counted` is the one that matters: a shift whose drawer
was counted is reconciled and merely has a flag left set; one that was never
counted has no variance and never will have, and closing it is a decision
somebody has to take knowingly.

UNSCOPED, for the reason `why.py` records: `Shift` carries `TenantMixin` and a
script has no current pharmacy, so the scoped answer is "there are none"
against a table holding them.

Usage:
    python -E backend/scripts/open_shifts.py --live
    python -E backend/scripts/open_shifts.py --live --who ishe
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def _point_at_the_right_database(live: bool) -> str:
    """Set DATABASE_URL *before* the app is imported, and say which one."""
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
    # NEVER the connection string itself: it carries the password.
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--who", default="",
                    help="match the owner's username or full name")
    args = ap.parse_args()

    where = _point_at_the_right_database(args.live)
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from sqlalchemy import func                              # noqa: E402
    from app import tenancy                                  # noqa: E402
    from app.database import SessionLocal                    # noqa: E402
    from app.models import Pharmacy, Sale, Shift, User       # noqa: E402

    print(f"reading {where}")
    print()
    db = SessionLocal()
    try:
        with tenancy.unscoped():
            shops = {p.id: p.name for p in db.query(Pharmacy).all()}
            people = {u.id: u for u in db.query(User).all()}
            rows = (db.query(Shift)
                    .filter(Shift.closed_at.is_(None))
                    .order_by(Shift.opened_at).all())
            if args.who:
                needle = args.who.lower()

                def mine(s):
                    u = people.get(s.user_id)
                    return bool(u) and (needle in (u.username or "").lower()
                                        or needle in (u.full_name or "").lower())
                rows = [s for s in rows if mine(s)]
            if not rows:
                print("No shift is open.")
                return 0

            for s in rows:
                u = people.get(s.user_id)
                # WHAT WENT THROUGH IT. An open shift with recent sales is
                # somebody still trading; one with none for a fortnight is a
                # drawer that was walked away from, and they are different
                # problems with different answers.
                count, last, took = (
                    db.query(func.count(Sale.id), func.max(Sale.created_at),
                             func.coalesce(func.sum(Sale.total), 0.0))
                    .filter(Sale.shift_id == s.id).one())
                print(f"shift #{s.id}  {shops.get(s.pharmacy_id, '?')}")
                print(f"  owner      {u.full_name if u else '?'} "
                      f"({u.username if u else s.user_id})")
                print(f"  opened     {s.opened_at:%d %b %Y %H:%M}")
                print(f"  status     {s.status}")
                print(f"  till/run   {s.till_no or '-'} / "
                      f"{getattr(s, 'run_number', None) or '-'}")
                print(f"  float      {s.opening_float}")
                print(f"  counted    "
                      f"{'yes, ' + format(s.counted_at, '%d %b %H:%M') if getattr(s, 'counted_at', None) else 'NEVER - no variance exists for this run'}")
                print(f"  sales      {count or 0}, {took or 0:.2f} in base"
                      + (f", last {last:%d %b %Y %H:%M}" if last
                         else " - none at all"))
                # A COUNT THAT WAS ENTERED AND NEVER COMMITTED.
                #
                # `counted_at` is what the product treats as "this drawer has
                # been counted", and it is set in the same request that stores
                # the figures. But the columns are separate, so a figure can
                # sit in `counted_cash` with no `counted_at` beside it - a
                # count somebody typed that never landed. Printed on its own
                # line because "NEVER counted" and "counted, not committed"
                # are different problems and the first reading hides the
                # second.
                for field in ("counted_cash", "counted_by_id", "cashup_notes",
                              "expected_cash", "variance", "draw_no"):
                    if hasattr(s, field):
                        value = getattr(s, field)
                        if value not in (None, "", 0, 0.0):
                            print(f"  {field:<10} {value}")
                print()
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
