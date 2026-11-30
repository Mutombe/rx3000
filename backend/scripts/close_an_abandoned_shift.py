"""Close a till shift nobody ever counted, and say on the record that nobody did.

WHY THIS EXISTS. Asked for directly: "CLOSE ISHEANESU'S SHIFT THAT IS OPEN ...
USE THE ADMIN ACCOUNT". There is no route for it. `POST /shifts/{id}/cashup`
is the only thing that closes a shift, and it closes it as a CONSEQUENCE of
counting the drawer - "Counting the drawer is what ends the shift". That is the
right design and it has no answer for a drawer that was walked away from, which
is why Chinamano has had shifts open for weeks.

WHAT THIS REMOVES, stated before it runs rather than discovered later:

  * The count never happens. `counted_at` stays null, `counted_by_id` stays
    null, and no variance is ever computed for this run. Whatever was in the
    drawer against whatever the system expected is now permanently unknowable
    for this shift - not wrong, UNKNOWN, which is the honest state and is why
    this script refuses to invent a count.
  * The cash-up screen will show this run as closed with no figures. That is
    deliberate: a zero would read as "counted, and it balanced".
  * Any sale still in flight against this shift would land in a closed run.
    So the script reports the shift's sales and the last one's time before it
    touches anything.

WHOSE ACT IT IS. `shift.user_id` is left alone - it is the person who opened
the drawer and stays answerable for it. The closing is recorded against the
administrator who asked for it, in `closed_by_id` where the column exists and
in the audit trail either way, because an administrative close is the
administrator's act and not the cashier's.

Usage:
    python -E backend/scripts/close_an_abandoned_shift.py --live --who ishe
    python -E backend/scripts/close_an_abandoned_shift.py --live --who ishe \\
        --close --as carexpress
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
from datetime import datetime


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
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--who", default="",
                    help="match the shift owner's username or full name")
    ap.add_argument("--shift", type=int, default=0, help="one shift by id")
    ap.add_argument("--close", action="store_true",
                    help="actually close it. Without this, nothing is written.")
    ap.add_argument("--as", dest="actor", default="",
                    help="the username the close is recorded against")
    args = ap.parse_args()

    where = _point_at_the_right_database(args.live)
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from sqlalchemy import func                              # noqa: E402
    from app import tenancy                                  # noqa: E402
    from app.database import SessionLocal                    # noqa: E402
    from app.models import Pharmacy, Sale, Shift, User       # noqa: E402
    from app.services import audit                           # noqa: E402

    print(f"reading {where}")
    print(f"writing: {'YES' if args.close else 'no - this is a look only'}")
    print()

    db = SessionLocal()
    try:
        with tenancy.unscoped():
            shops = {p.id: p.name for p in db.query(Pharmacy).all()}
            q = (db.query(Shift)
                 .filter(Shift.closed_at.is_(None))
                 .order_by(Shift.opened_at))
            if args.shift:
                q = db.query(Shift).filter(Shift.id == args.shift)
            rows = q.all()

            people = {u.id: u for u in db.query(User).all()}
            if args.who:
                needle = args.who.lower()
                rows = [s for s in rows
                        if needle in (people.get(s.user_id).username
                                      or "").lower()
                        or needle in (people.get(s.user_id).full_name
                                      or "").lower()]
            if not rows:
                print("No open shift matches that.")
                return 0

            actor = None
            if args.actor:
                actor = (db.query(User)
                         .filter(func.lower(User.username)
                                 == args.actor.lower()).first())
                if actor is None:
                    raise SystemExit(f"no user called '{args.actor}'")

            for s in rows:
                owner = people.get(s.user_id)
                # WHAT WENT THROUGH IT, because closing a run that is still
                # taking money is the one way this does harm.
                sales = (db.query(func.count(Sale.id),
                                  func.max(Sale.created_at))
                         .filter(Sale.shift_id == s.id).one())
                count, last = sales[0] or 0, sales[1]
                print(f"shift #{s.id}  {shops.get(s.pharmacy_id, '?')}")
                print(f"  owner        {owner.full_name if owner else '?'} "
                      f"({owner.username if owner else s.user_id})")
                print(f"  opened       {s.opened_at:%d %b %Y %H:%M}")
                print(f"  status       {s.status}")
                print(f"  till / run   {s.till_no or '-'} / "
                      f"{getattr(s, 'run_number', None) or '-'}")
                print(f"  float        {s.opening_float}")
                print(f"  counted      "
                      f"{'yes' if getattr(s, 'counted_at', None) else 'NEVER'}")
                print(f"  sales        {count}"
                      + (f", last at {last:%d %b %Y %H:%M}" if last
                         else ", none at all"))
                if not args.close:
                    print("  -> would be closed, with no count recorded")
                    print()
                    continue

                s.status = "closed"
                s.closed_at = datetime.utcnow()
                # ONLY WHERE THE COLUMN EXISTS. Setting an attribute the model
                # does not declare writes nothing and reports success.
                if hasattr(s, "closed_by_id") and actor is not None:
                    s.closed_by_id = actor.id
                note = (getattr(s, "cashup_notes", None) is not None
                        and "cashup_notes" or "notes")
                if hasattr(s, note):
                    said = (getattr(s, note) or "").strip()
                    stamp = (f"Closed administratively on "
                             f"{datetime.utcnow():%d %b %Y %H:%M} without a "
                             f"count. The drawer was never counted, so this "
                             f"run has no variance.")
                    setattr(s, note, (said + "\n" + stamp).strip())
                if actor is not None:
                    audit.note(db, actor,
                               f"Closed shift #{s.id} "
                               f"({owner.full_name if owner else s.user_id}) "
                               f"administratively, with no cash count")
                # `job_session` is not in use here, but the house rule holds
                # either way: nothing is written until this is called.
                db.commit()
                print("  -> CLOSED, with no count recorded")
                print()
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
