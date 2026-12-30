# -*- coding: utf-8 -*-
"""Reissue one staff password, the way the admin screen reissues it.

WHY, FOR THIS ONE. A cashier at Lobengula was refused at the login screen
with a password ten characters long and unbroken. `auth.temporary_password()`
has only ever produced three groups of five separated by hyphens, so whatever
she was typing was never issued by this system - it came from a note, another
product, or somebody's memory. The account itself is sound: it exists, the
username is exactly six characters with no stray space, and it is active.

THE PIN GOES WITH IT, AND THAT IS NOT INCIDENTAL. `POST /users/{id}/reset
-password` clears the till code in the same breath, and says why: leaving it
would let whoever knew the old code reset the password straight back and lock
the person out again. She set hers on 2 December; she chooses a fresh one with
the new password. Agreed with the pharmacy before running.

The password is not chosen here and is not printed here.

    python -E carexpress_reissue_a_password.py ncatch
    python -E carexpress_reissue_a_password.py ncatch --write
"""
from __future__ import annotations

import argparse
import io
import os

PHARMACY = 5
OUT = "new-staff-logins.txt"
ADMIN_USERNAME = "carexpress"


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("No SEED_TARGET_URL in backend/.env")


os.environ["DATABASE_URL"] = _target()

from app import audit, auth, branch_scope, tenancy     # noqa: E402
from app.database import job_session                   # noqa: E402
from app.models import Branch, User                    # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("username")
    #: Where they work now. A dormant account created at the wrong shop is
    #: corrected rather than duplicated - see the note in
    #: `carexpress_a_role_and_a_code.py` about two logins for one person.
    ap.add_argument("--branch", default="",
                    help="branch CODE to place them at, e.g. CX-CHI")
    ap.add_argument("--role", default="", help="change their role too")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    db = job_session()
    tenancy.set_current_pharmacy(PHARMACY)
    try:
        with branch_scope.every_branch():
            who = (db.query(User)
                   .filter(User.pharmacy_id == PHARMACY,
                           User.username == args.username).first())
            if who is None:
                raise SystemExit(f"No {args.username} at pharmacy {PHARMACY}.")
            admin = (db.query(User)
                     .filter(User.pharmacy_id == PHARMACY,
                             User.username == ADMIN_USERNAME).first())
            if admin is None:
                raise SystemExit("No administrator account to record this against.")
            branch = db.get(Branch, who.branch_id) if who.branch_id else None
            moving = None
            if args.branch:
                moving = (db.query(Branch)
                          .filter(Branch.pharmacy_id == PHARMACY,
                                  Branch.code == args.branch).first())
                if moving is None:
                    raise SystemExit(f"No branch {args.branch} here.")
            if args.role and args.role not in auth.ROLES:
                raise SystemExit(f"{args.role} is not a role. One of: "
                                 f"{', '.join(auth.ROLES)}")

            print(f"\n  {who.full_name}  (#{who.id}, {who.username})")
            print(f"    role     {who.role}"
                  + (f"  ->  {args.role}" if args.role else ""))
            print(f"    branch   {branch.name if branch else 'no branch'}"
                  + (f"  ->  {moving.name}" if moving else ""))
            print(f"    active   {who.active}")
            print(f"    password -> reissued")
            print(f"    till code-> {'CLEARED (she had one, set '
                                     f'{who.pin_set_at})' if who.pin_hash
                                     else 'none to clear'}")
            if not args.write:
                print("\n  Nothing written. Pass --write.\n")
                return 0

            issued = auth.temporary_password()
            who.password_hash = auth.hash_password(issued)
            if moving:
                who.branch_id = moving.id
                branch = moving
            if args.role:
                who.role = args.role
            had_code = bool(who.pin_hash)
            who.pin_hash = None
            who.pin_set_at = None
            who.pin_failures = 0
            who.pin_locked_until = None
            audit.note(db, admin,
                       f"Reissued the password for {who.full_name or who.username}"
                       + (f" and placed them at {branch.name}" if moving else "")
                       + (f" as a {args.role}" if args.role else "")
                       + (" and cleared their till code with it" if had_code else "")
                       + " (administratively, at the pharmacy's request)")
            db.commit()

            io.open(OUT, "a", encoding="utf-8").write(
                f"{who.full_name}\n  username {who.username}\n"
                f"  password {issued}\n  role     {who.role}\n"
                f"  branch   {branch.name if branch else 'no branch'}\n"
                f"  Hand this over and have it changed. She sets a fresh till "
                f"code afterwards. Then delete this entry.\n\n")
            print(f"\n  done. the password is in backend/{OUT} - not printed "
                  f"here, not in the repository\n")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
