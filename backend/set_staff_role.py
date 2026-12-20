"""Change one person's role, saying exactly what it grants before it does.

    python -E set_staff_role.py <username> <role> [--write]

A ROLE IS A SET OF CAPABILITIES, NOT A JOB TITLE. `services/permissions`
decides what somebody may do from it, so changing it silently changes who may
dispense a controlled medicine. This prints the difference - what is gained
and what is lost - and writes nothing without --write.

IT REFUSES A ROLE THAT WOULD TAKE SOMETHING AWAY WITHOUT SAYING SO. A move
that only adds is reported and applied; a move that removes a capability is
still applied, but the loss is listed first and has to be read.

The username, the branch and the password are untouched. A role is what
somebody may do; it is not who they are or where they stand.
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
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    username = sys.argv[1].strip().lower()
    wanted = sys.argv[2].strip().lower()
    write = "--write" in sys.argv

    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

    from app import auth, tenancy
    from app.database import SessionLocal
    from app.models import Branch
    from app.services.permissions import CAPABILITIES

    if wanted not in auth.ROLES:
        sys.exit(f"{wanted!r} is not a role. They are: "
                 + ", ".join(auth.ROLES))

    db = SessionLocal()
    tenancy.stamp(db)
    person = auth.find_by_username(db, username)
    if person is None:
        sys.exit(f"Nobody signs in as {username!r}.")

    was = person.role or ""
    if was == wanted:
        print(f"{person.full_name} is already {wanted}. Nothing to do.")
        return 0

    had = {k for k, _, roles in CAPABILITIES if was in roles}
    gets = {k for k, _, roles in CAPABILITIES if wanted in roles}
    # UNSCOPED, OR IT READS AS "every branch" FOR EVERYBODY. The session is
    # tenant-filtered and this script sets no pharmacy, so `db.get` found no
    # Branch row and the line below fell through to its own wording for
    # somebody who works everywhere. It said "branch: every branch" about a
    # person standing at one shop - harmless to the write, which never
    # touches the branch, and exactly the kind of wrong sentence somebody
    # makes a decision on.
    with tenancy.unscoped():
        branch = (db.get(Branch, person.branch_id)
                  if person.branch_id and not person.all_branches else None)
    where = (branch.name if branch
             else "every branch" if person.all_branches
             else "no branch on file")

    print(f"name:   {person.full_name}  (#{person.id}, {person.username})")
    print(f"branch: {where}")
    print(f"role:   {was}  ->  {wanted}")
    print()
    lost = sorted(had - gets)
    if lost:
        print("LOSES - read this before the gains:")
        for k in lost:
            print(f"   - {k}")
        print()
    print("gains:")
    for k in sorted(gets - had):
        print(f"   + {k}")
    if not (gets - had):
        print("   (nothing)")
    if wanted in auth.REGISTERED_TO_DISPENSE:
        print()
        print(f"   {wanted} is a DISPENSING role: this person will be able to "
              "hand out\n   prescription medicines and sign for them.")
    print()

    if not write:
        print("Nothing written. Pass --write to do it.")
        return 0

    person.role = wanted
    db.commit()
    print(f"{person.full_name} (#{person.id}) is now {wanted}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
