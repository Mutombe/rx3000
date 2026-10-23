"""Give one staff account a new password on the hosted deployment.

    python password_remote.py <username>              # say what would happen
    python password_remote.py <username> --apply      # do it, and print it once

Same contract as `operator_remote.py`: the target comes from `SEED_TARGET_URL`
in backend/.env, read before `app.config` is imported, because that module
reads `DATABASE_URL` once and never looks again.

WHY THIS IS A SCRIPT AND NOT A SCREEN

There is a screen, and this is not a substitute for it: an administrator inside
a pharmacy can change a member of staff's password, and that is where it should
normally happen. This is for the case the screen cannot reach - nobody left who
can sign in as an administrator, or an account whose password was set by an
import and never worked. That is a database job, done by somebody with the
database credentials, and it is written down here so it is done the same way
twice and says what it did.

THE PASSWORD IS MADE HERE AND NOT TYPED IN. A password passed on a command line
is in the shell's history, in the terminal's scrollback and in any transcript of
the session, for as long as those live. So this generates one, writes the hash,
prints the password once, and keeps no copy of it anywhere.

WHAT IT DELIBERATELY WILL NOT DO. It will not touch an account that is not
`staff` - a patient's portal code and a prescriber's credential are a different
mechanism with a different gate - and it will not create an account. It changes
a password on a row that already exists, and nothing else about the row.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import secrets
import sys

#: Dropped on purpose: 0/O, 1/l/I. Somebody reads this down a telephone.
ALPHABET = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LENGTH = 12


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


parser = argparse.ArgumentParser()
parser.add_argument("username")
parser.add_argument("--apply", action="store_true",
                    help="write the new hash and print the password once")
args = parser.parse_args()
os.environ["DATABASE_URL"] = _target()

from app import models as m                                  # noqa: E402
from app.auth import hash_password, verify_password          # noqa: E402
from app.database import job_session                         # noqa: E402
from app.tenancy import unscoped                             # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print("MODE:   " + ("APPLY - this writes" if args.apply
                    else "dry run - nothing will be written"))
print()

db = job_session()
with unscoped():
    rows = db.query(m.User).filter(m.User.username == args.username).all()
    if not rows:
        sys.exit(f"No account is named {args.username!r}.")
    if len(rows) != 1:
        sys.exit(f"{len(rows)} accounts are named {args.username!r}; "
                 "this will not guess between them.")
    user = rows[0]
    if (user.user_type or "staff") != "staff":
        sys.exit(f"{args.username} is a {user.user_type} login, which does not "
                 "sign in with a password. Nothing was changed.")

    print(f"  {user.full_name} - {user.role}, pharmacy {user.pharmacy_id}, "
          f"{'active' if user.active else 'NOT ACTIVE'}")
    if not user.active:
        print("  A new password will not let this account in while it is "
              "switched off. Switch it on first, on the staff screen.")

    if not args.apply:
        print("\nNothing was written. Re-run with --apply to do it.")
        db.close()
        raise SystemExit(0)

    fresh = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    user.password_hash = hash_password(fresh)
    # Read back from what was actually stored rather than trusting the call:
    # an account nobody can sign into is the fault this exists to repair, and
    # it would be a poor one to leave behind.
    if not verify_password(fresh, user.password_hash):
        db.rollback()
        sys.exit("The new hash does not verify. Nothing was written.")
    db.commit()
    print(f"\n  {args.username}  {fresh}")
    print("\n  Said once. There is no copy of it here or anywhere else, so "
          "hand it over and have it changed.")
db.close()
