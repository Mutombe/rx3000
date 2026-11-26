"""Put a member of staff on the system, from the machine they are standing at.

WHY THIS EXISTS AS A SCRIPT. `POST /api/auth/users` has been on the server
since the beginning and has never had a caller: there is no screen anywhere
in this product for adding a member of staff. So a pharmacy that hires a
pharmacist cannot give her a login at all, and the only way one gets made is
somebody reaching into the database.

THE PASSWORD IS NEVER AN ARGUMENT. It is read from the keyboard with echo
off, which means it does not appear in a shell history, in a process list, in
a terminal scrollback, or in whatever is reading over your shoulder. That is
the whole reason this takes the trouble to prompt rather than accept
`--password`, and it is why the person creating the account can be somebody
other than the person who will use it: hand them the keyboard for the two
lines that matter.

Nothing here does anything the API would not do. It calls `auth.hash_password`
for the hash and `placement.place` for the branch, so the account that comes
out is indistinguishable from one made any other way - including the staff
transfer written into the history, which is what makes "where was she in
March" answerable later.

    python -E scripts/add_staff.py --username achikono \
        --full-name "Ashley Chikono" --role pharmacist \
        --pharmacy 5 --branch 5

Add `--dry-run` to see exactly what it would do and write nothing.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))


def _point_at_the_live_database() -> None:
    """Read the hosted connection string out of `.env` ourselves.

    BEFORE THE APP IS IMPORTED, which is why this runs at the top of the file
    and reads `sys.argv` by hand rather than waiting for argparse: the engine
    is built at import time, so a `DATABASE_URL` set after that import is set
    too late and the script writes cheerfully into the local snapshot while
    saying it is live.

    It is read from the file rather than taken as an argument so that the
    connection string - which carries a password - never appears in a command,
    a shell history, a process list or a terminal scrollback. The same reason
    the account password is prompted for rather than passed in.
    """
    if "--live" not in sys.argv:
        return
    env = HERE / ".env"
    if not env.exists():
        raise SystemExit(f"--live needs {env}, which is not there.")
    for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            os.environ["DATABASE_URL"] = (
                line.split("=", 1)[1].strip().strip('"').strip("'"))
            print("  pointing at the LIVE database.")
            return
    raise SystemExit(f"No SEED_TARGET_URL in {env}, so there is no live "
                     f"database to point at.")


_point_at_the_live_database()

from app import auth, tenancy                         # noqa: E402
from app.database import SessionLocal                 # noqa: E402
from app.models import Branch, Pharmacy, User         # noqa: E402
from app.services import auth_rules, placement        # noqa: E402


#: Deliberately no I, l, 1, O or 0. This gets read off a screen and typed
#: into a phone by somebody who did not choose it, and a password that cannot
#: be transcribed is a password that becomes a support call.
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"


def a_temporary_password() -> str:
    """One that is strong, typable, and meant to be replaced immediately.

    WHEN THIS IS THE RIGHT ANSWER, AND IT IS NOT THE DEFAULT. Prompting is,
    because a password nobody else ever sees is better than one that has been
    read aloud. But a manager who is hiring two pharmacists and has to SEND
    them their logins cannot prompt: the people are not at the keyboard, and
    the alternative is that somebody invents "pharmacy123" instead.

    So this exists, it is explicit on the command line, and it prints a line
    saying the password is temporary rather than quietly handing over
    something that looks permanent.

    Three groups of five from an unambiguous alphabet is about 89 bits -
    more than enough for something that should be replaced the same day, and
    short enough to be dictated over a telephone.
    """
    import secrets

    return "-".join("".join(secrets.choice(_ALPHABET) for _ in range(5))
                    for _ in range(3))


def ask_for_a_password() -> str:
    """Twice, with echo off, and refused if the system would refuse it.

    Checked HERE rather than after the account exists, because a password
    rejected by the rules at first sign-in leaves somebody with an account
    they cannot get into and nobody able to set it for them - an administrator
    can change a name, a role and whether somebody still works here, and
    cannot change a password.
    """
    if not sys.stdin.isatty():
        raise SystemExit(
            "This needs a real terminal: it asks for the password with the\n"
            "echo turned off, and it will not take one as an argument.\n"
            "Open PowerShell in this folder and run it there.")

    while True:
        first = getpass.getpass("Password for the new account: ")
        problem = auth_rules.password_problem(first)
        if problem:
            print(f"  {problem}")
            continue
        again = getpass.getpass("Type it again: ")
        if first != again:
            print("  Those two do not match. Again.")
            continue
        return first


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--username", required=True,
                    help="What they type to sign in. Unique across the whole "
                         "deployment, not just this pharmacy.")
    ap.add_argument("--full-name", required=True,
                    help="Their name as it should appear on a dispensing.")
    ap.add_argument("--role", default="pharmacist",
                    help=f"One of: {', '.join(auth.ROLES)}")
    ap.add_argument("--pharmacy", type=int, required=True,
                    help="Which pharmacy they work for.")
    ap.add_argument("--branch", type=int, default=None,
                    help="Which shop. Leave it off for somebody who works "
                         "across all of them, such as head office.")
    ap.add_argument("--actor", default="",
                    help="The username of whoever is authorising this. The "
                         "staff transfer is recorded against them.")
    ap.add_argument("--temporary-password", action="store_true",
                    help="Generate a password and PRINT IT, instead of "
                         "asking for one. For when the person is not at the "
                         "keyboard and has to be sent their login. It is "
                         "shown once and is meant to be changed the same "
                         "day.")
    ap.add_argument("--live", action="store_true",
                    help="Write to the hosted database rather than "
                         "the local snapshot. Read from .env at the "
                         "top of this file, before the app is "
                         "imported.")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    role = args.role.strip().lower()
    if role not in auth.ROLES:
        print(f"{args.role!r} is not a role. Choose one of: "
              f"{', '.join(auth.ROLES)}.")
        return 2

    tenancy.set_current_pharmacy(args.pharmacy)
    db = SessionLocal()
    tenancy.stamp(db)
    try:
        with tenancy.unscoped():
            shop = (db.query(Pharmacy)
                    .filter(Pharmacy.id == args.pharmacy).first())
        if shop is None:
            print(f"There is no pharmacy {args.pharmacy}.")
            return 2

        branch = None
        if args.branch is not None:
            branch = (db.query(Branch)
                      .filter(Branch.id == args.branch,
                              Branch.pharmacy_id == args.pharmacy).first())
            if branch is None:
                print(f"Branch {args.branch} is not one of "
                      f"{shop.name}'s shops.")
                return 2

        # UNIQUE ACROSS THE DEPLOYMENT, not within the pharmacy - the column
        # says so and the API's own message says so. Checked before asking for
        # a password, so nobody types one twice for nothing.
        with tenancy.unscoped():
            taken = db.query(User).filter(User.username == args.username).first()
        if taken is not None:
            print(f"Somebody already signs in as {args.username!r}. "
                  f"Usernames are unique across the whole deployment, so add "
                  f"a surname or an initial.")
            return 2

        actor = None
        if args.actor:
            actor = (db.query(User)
                     .filter(User.username == args.actor.strip()).first())
            if actor is None:
                print(f"No user called {args.actor!r} to record this against.")
                return 2

        where = f"{branch.name} ({branch.code})" if branch else "every shop"
        print(f"  {args.full_name}, {role}, at {shop.name} — {where}")
        print(f"  signing in as {args.username}")

        if args.dry_run:
            print("\n  dry run: nothing written. Drop --dry-run to do it.")
            return 0

        if args.temporary_password:
            password = a_temporary_password()
            handed_over = password
        else:
            password = ask_for_a_password()
            handed_over = ""

        user = User(
            username=args.username.strip(),
            password_hash=auth.hash_password(password),
            full_name=args.full_name.strip()[:120],
            role=role,
            user_type="staff",
            active=True,
            pharmacy_id=args.pharmacy,
        )
        # NOT KEPT A MOMENT LONGER THAN THE HASH NEEDS IT.
        del password
        db.add(user)
        db.flush()

        if branch is not None:
            # THROUGH THE SERVICE, so the move is written to the staff
            # transfer history and not only to the column. The column answers
            # "where is she now"; the rows answer "where was she in March",
            # and only the second can be asked of a controlled register.
            placement.place(db, user, branch.id, actor=actor or user,
                            reason="Account opened")

        db.commit()
        print(f"\n  done — user {user.id}, {user.username}")
        if handed_over:
            print(f"\n  TEMPORARY PASSWORD: {handed_over}")
            print("  Send it, and have them change it the moment they are "
                  "in. Until they do,\n  anybody who has seen this line can "
                  "sign in as them.")
        print("  They should change this password themselves once they are "
              "in, and set a till PIN,\n  which is also what lets them reset "
              "their own password later without an administrator.")
        return 0
    except Exception as why:
        db.rollback()
        print(f"\n  nothing was written: {why}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
