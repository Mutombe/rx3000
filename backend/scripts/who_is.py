"""What an account actually is, when a screen will not show itself to it.

WHY THIS EXISTS. "the care xpress admin does not have access to the head
office, WHY ?" - and the honest answer was three guesses, because nothing on
this side could look. A sidebar entry can be hidden by a capability, by the
`all_branches` flag, by the platform flag, or by the account not being what
somebody assumed it was, and those have four different answers.

READ ONLY, by construction: it opens a session, selects, and prints. The live
client's pharmacy is read-only and a support lookup is the likeliest reason
anybody points a script at production in a hurry.

UNSCOPED, for the reason `why.py` records: `User` carries `TenantMixin`, a
script has no current pharmacy, and the scoped answer is "there is no such
person" against a table holding them - a confident wrong answer.

NO SECRET IS PRINTED. Not the connection string, not a hash, not a PIN.
Whether a code is SET is a fact a support question turns on; what it is, is
not, and this could not read it if it wanted to - it is a salted hash.

Usage:
    python -E backend/scripts/who_is.py --live kdeshe
    python -E backend/scripts/who_is.py --live --role admin
    python -E backend/scripts/who_is.py --live --pharmacy 5 --role admin
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys

#: The sidebar entries people ask about, and what hides each one.
#:
#: Kept here rather than inferred, because the rule lives in the FRONT end -
#: `Layout.tsx` - and a script that guessed at it would answer confidently
#: and wrongly the first time somebody changed it.
HIDDEN_BY = [
    ("Head office", "reports.money", True),
    ("Branch performance", "", True),
    ("Pharmacies", "", True),
]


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
    ap.add_argument("username", nargs="?", default="")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--role", default="", help="everybody with this role")
    ap.add_argument("--pharmacy", type=int, default=0)
    args = ap.parse_args()

    where = _point_at_the_right_database(args.live)
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from sqlalchemy import func                            # noqa: E402
    from app import tenancy                                # noqa: E402
    from app.database import SessionLocal                  # noqa: E402
    from app.models import Pharmacy, User                  # noqa: E402
    from app.services import permissions                   # noqa: E402

    print(f"reading {where}\n")
    db = SessionLocal()
    try:
        with tenancy.unscoped():
            q = db.query(User)
            if args.username:
                q = q.filter(func.lower(User.username) == args.username.lower())
            if args.role:
                q = q.filter(User.role == args.role)
            if args.pharmacy:
                q = q.filter(User.pharmacy_id == args.pharmacy)
            rows = q.order_by(User.pharmacy_id, User.username).all()
            if not rows:
                print("Nobody matches that.")
                return 0

            shops = {p.id: p.name for p in db.query(Pharmacy).all()}
            for u in rows:
                shop = shops.get(u.pharmacy_id, f"pharmacy {u.pharmacy_id}")
                print(f"{u.username}  ({u.full_name or 'no name'})")
                print(f"  pharmacy      {u.pharmacy_id} - {shop}")
                print(f"  role          {u.role}")
                print(f"  active        {bool(u.active)}")
                print(f"  all_branches  {bool(u.all_branches)}")
                print(f"  platform      {bool(getattr(u, 'is_platform_admin', False))}")
                print(f"  branch_id     {getattr(u, 'branch_id', None)}")
                # A CODE IS SET OR IT IS NOT. What it is cannot be read from
                # here and must not be: it is a salted hash, and the whole
                # trail rests on nobody but the owner having known it.
                # CAN THIS PERSON CLEAR SOMEBODY ELSE'S CODE. The whole
                # recovery path for a forgotten PIN runs through
                # `staff.manage`, and the only screen that offers it is one a
                # single-branch account cannot see - so holding the
                # capability and being able to reach it are different facts,
                # and a support answer needs both.
                try:
                    may_clear = permissions.can(db, u, "staff.manage")
                except Exception:                          # noqa: BLE001
                    may_clear = None
                print(f"  staff.manage  {may_clear}")
                print(f"  till code     {'set' if u.pin_hash else 'not set'}"
                      + (f", locked until {u.pin_locked_until:%d %b %H:%M}"
                         if getattr(u, 'pin_locked_until', None) else "")
                      + (f", {u.pin_failures} failed attempt(s)"
                         if getattr(u, 'pin_failures', 0) else ""))
                # THE CHECK ITSELF, NOT THE REQUIREMENT.
                #
                # The first version of this printed "needs reports.money"
                # whenever an entry declared one, without asking whether this
                # person HAS it - which reads as the cause and is not one.
                # `reports.money` is granted to `admin` by the capability
                # table, so that answer would have sent somebody to grant a
                # permission they already had. A support script that states a
                # rule instead of evaluating it is worse than no script.
                for name, cap, group_wide in HIDDEN_BY:
                    why = []
                    if group_wide and not u.all_branches:
                        why.append("all_branches is off")
                    if cap:
                        try:
                            held = permissions.can(db, u, cap)
                        except Exception as exc:          # noqa: BLE001
                            held = None
                            why.append(f"{cap} could not be evaluated: {exc}")
                        if held is False:
                            why.append(f"does not have {cap}")
                    print(f"  {name:<20} "
                          + ("hidden: " + ", ".join(why) if why else "shown"))
                print()
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
