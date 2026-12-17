"""Give a staff member a new temporary password, and correct their name.

    python -E reissue_staff_login.py <username> [--name "Full Name"] [--write]

THE PASSWORD IS NEVER PRINTED HERE, and never goes into a chat log, a terminal
history or a commit. The product generates a strong one and hands it back
exactly once; this writes that one copy to backend/new-login-<username>.txt -
which .gitignore already refuses - and prints only the path.

It does exactly what POST /api/auth/users/{id}/temporary-password does, for
somebody who cannot reach that screen: a fresh password, AND THE TILL PIN
CLEARED WITH IT. The route explains why the PIN has to go - leaving it would
let whoever knew the old one reset the password straight back and lock the
person out again - and a copy of this that reissued the password alone would
reintroduce that hole quietly.

The name is corrected the same way the users screen does it: trimmed, capped
at 120, and only when a non-empty one is given. The USERNAME is deliberately
left alone. It is the sign-in, it is unique across the whole deployment, and
renaming somebody is not a reason to change what they type.
"""
from __future__ import annotations

import io
import os
import sys


def _target() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for line in io.open(os.path.join(here, ".env"), encoding="utf-8",
                        newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env")


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    username = sys.argv[1].strip().lower()
    write = "--write" in sys.argv
    new_name = ""
    if "--name" in sys.argv:
        at = sys.argv.index("--name")
        if at + 1 >= len(sys.argv):
            sys.exit("--name needs the name after it.")
        new_name = sys.argv[at + 1].strip()[:120]

    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

    from app import auth, tenancy
    from app.database import SessionLocal
    from app.models import Branch, User

    db = SessionLocal()
    tenancy.stamp(db)
    person = auth.find_by_username(db, username)
    if person is None:
        sys.exit(f"No sign-in called {username!r}.")
    tenancy.set_current_pharmacy(person.pharmacy_id)
    if person.user_type != "staff":
        sys.exit(f"{person.full_name} is not a member of staff.")
    if person.is_demo:
        sys.exit("That is a demonstration account.")

    branch = db.get(Branch, person.branch_id) if person.branch_id else None
    print(f"username: {person.username}")
    print(f"name:     {person.full_name}"
          + (f"   ->   {new_name}" if new_name
             and new_name != person.full_name else "   (unchanged)"))
    print(f"role:     {person.role}")
    print(f"branch:   {branch.name if branch else 'no branch'}")
    print(f"till PIN: {'set - will be cleared' if person.pin_hash else 'none'}")
    print("password: a new one will be issued and written to a file")
    if not write:
        print("\nNothing written. Pass --write to do it.")
        return 0

    if new_name and new_name != person.full_name:
        person.full_name = new_name
    issued = auth.temporary_password()
    person.password_hash = auth.hash_password(issued)
    #: Goes with the password, exactly as the route does it.
    if hasattr(person, "pin_hash"):
        person.pin_hash = None
    db.commit()
    db.refresh(person)

    # THE ONE COPY, ON DISK, NOT ON A SCREEN.
    here = os.path.dirname(os.path.abspath(__file__))
    where = os.path.join(here, f"new-login-{person.username}.txt")
    with io.open(where, "w", encoding="utf-8", newline="") as handle:
        handle.write(
            f"{person.full_name}\n"
            f"branch:   {branch.name if branch else 'no branch'}\n"
            f"role:     {person.role}\n"
            f"username: {person.username}\n"
            f"password: {issued}\n\n"
            "Temporary. Give it to her directly and have her change it at "
            "first sign-in, then delete this file.\n"
            "Her till code was cleared with it; she sets her own on the till.\n")
    print(f"\n{person.full_name} (#{person.id}) updated.")
    print(f"the password is in {where} - give it to her and delete it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
