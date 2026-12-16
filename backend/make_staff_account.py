"""Create one staff account and place them in a branch.

    python -E make_staff_account.py "Full Name" <role> <branch_id> [--write]

THE PASSWORD IS NEVER PRINTED HERE. The product generates a strong one and
hands it back exactly once; this writes that one copy to a file on this
machine and prints only the path. A temporary password read out in a chat
log or a terminal history is a password that outlives the person who needed
it.

The account is created through the same checks the application uses - the
username must be free, the role must be a real one - and placed through
`placement.place`, so the move is on the staff history like any other.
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
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    full_name = sys.argv[1].strip()
    role = sys.argv[2].strip().lower()
    branch_id = int(sys.argv[3])
    write = "--write" in sys.argv
    pharmacy = int(next((a.split("=")[1] for a in sys.argv
                         if a.startswith("--pharmacy=")), "5"))

    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

    from app import auth, tenancy
    from app.database import SessionLocal
    from app.models import Branch, User
    from app.services import placement

    db = SessionLocal()
    #: STAMPED. A bare session writes rows with no pharmacy on them, which
    #: are invisible to every scoped query afterwards.
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(pharmacy)

    if role not in auth.ROLES:
        sys.exit(f"{role!r} is not a role. One of: {', '.join(auth.ROLES)}.")
    branch = db.get(Branch, branch_id)
    if branch is None or branch.pharmacy_id != pharmacy:
        sys.exit(f"Branch {branch_id} is not a branch of this pharmacy.")

    # first initial + surname, which is how everybody else here is named.
    parts = [p for p in full_name.split() if p]
    username = (parts[0][0] + parts[-1]).lower()
    username = "".join(c for c in username if c.isalnum())
    taken = auth.find_by_username(db, username)
    if taken:
        sys.exit(f"{username!r} is already somebody's sign-in "
                 f"({taken.full_name}). Usernames are unique across the "
                 f"whole deployment; choose another by hand.")

    print(f"name:     {full_name}")
    print(f"username: {username}")
    print(f"role:     {role}")
    print(f"branch:   {branch.name} ({branch.code})")
    print(f"pharmacy: {pharmacy}")
    if not write:
        print("\nNothing written. Pass --write to create it.")
        return 0

    issued = auth.temporary_password()
    person = User(username=username, password_hash=auth.hash_password(issued),
                  full_name=full_name, role=role, user_type="staff",
                  active=True, pharmacy_id=pharmacy)
    db.add(person)
    db.commit()
    db.refresh(person)

    placement.place(db, person, branch_id, actor=person,
                    reason="Account created.")
    db.commit()

    # THE ONE COPY, ON DISK, NOT ON A SCREEN.
    here = os.path.dirname(os.path.abspath(__file__))
    where = os.path.join(here, f"new-login-{username}.txt")
    with io.open(where, "w", encoding="utf-8", newline="") as handle:
        handle.write(
            f"{full_name}\n"
            f"branch:   {branch.name}\n"
            f"role:     {role}\n"
            f"username: {username}\n"
            f"password: {issued}\n\n"
            "Temporary. Give it to them directly and have them change it at "
            "first sign-in, then delete this file.\n")
    print(f"\ncreated #{person.id} and placed at {branch.name}.")
    print(f"the password is in {where} - give it to them and delete it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
