"""Who operates RX5000 on the hosted deployment, and granting it deliberately.

    python operator_remote.py                     # read only: who holds it
    python operator_remote.py --grant <username>
    python operator_remote.py --revoke <username>

Same contract as `check_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported, because that module reads
`DATABASE_URL` once and never looks again.

WHY THIS IS A SCRIPT AND NOT A SCREEN

`is_platform_admin` is the one flag in the system that turns tenancy off. An
account holding it can create pharmacies and move users between them, and a
user who can move users between tenants can read another pharmacy's patients by
moving themselves into it and back. Every endpoint that does any of this is
behind `require_platform_admin`, which checks the flag and nothing else —
`require_role` treats `admin` as passing every check, which is right inside a
pharmacy and precisely wrong here.

A screen for granting it would therefore have to be behind the flag it grants,
which is a bootstrap that cannot start, and a screen behind anything weaker
would be a way for a customer's administrator to award themselves the thing the
flag exists to withhold. So it is granted from outside the application, by
somebody with the database credentials, which is the same set of people who
could have done it with SQL anyway. The value here is that it says who already
holds it, names the pharmacy an account belongs to before changing it, and
refuses to leave nobody able to reach the estate at all.

ON EXISTING DEPLOYMENTS nobody carries it until `tenancy_backfill` promotes the
founding administrator — the first account with role `admin`, and only when no
platform administrator exists at all, so it never re-promotes one that was
deliberately demoted.
"""
from __future__ import annotations

import os
import pathlib
import sys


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


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                   # noqa: E402
from app.database import SessionLocal                         # noqa: E402

LOOK = text(
    "SELECT u.id, u.username, u.full_name, u.role, u.active,"
    "       COALESCE(u.is_platform_admin, FALSE), p.name"
    "  FROM users u LEFT JOIN pharmacies p ON p.id = u.pharmacy_id"
    " WHERE COALESCE(u.is_demo, FALSE) = FALSE"
    " ORDER BY COALESCE(u.is_platform_admin, FALSE) DESC, u.id")


def holders(db):
    return [r for r in db.execute(LOOK).fetchall() if r[5]]


def show(db) -> None:
    rows = db.execute(LOOK).fetchall()
    held = [r for r in rows if r[5]]
    print(f"\n{len(held)} account(s) operate RX5000:\n")
    for r in held:
        print(f"  {r[0]:>4}  {r[1]:<24} {r[3]:<12} {r[6] or '(no pharmacy)'}")
    print(f"\nand {len(rows) - len(held)} other real account(s). An "
          f"administrator of a pharmacy is not one of these, and should not be:"
          f"\nthe flag crosses tenants and their role does not.\n")


def find(db, username: str):
    for r in db.execute(LOOK).fetchall():
        if r[1].lower() == username.lower():
            return r
    return None


def change(db, username: str, to: bool) -> int:
    row = find(db, username)
    if row is None:
        print(f"No account is called '{username}'. Nothing changed.")
        return 1

    if bool(row[5]) == to:
        print(f"{row[1]} already {'operates' if to else 'does not operate'} "
              f"RX5000. Nothing changed.")
        return 0

    if not to and len(holders(db)) <= 1:
        print(f"{row[1]} is the only account that operates RX5000. Taking it "
              f"away would leave nobody able to reach the estate screen, and "
              f"nothing in the application can put it back. Grant it to "
              f"somebody else first.")
        return 1

    where = row[6] or "(no pharmacy)"
    print(f"\n  {row[1]} — {row[2] or 'no name on file'}, {row[3]}, at {where}")
    if to:
        print(f"\n  This will let that account create pharmacies and move users"
              f"\n  between them. An account that can move a user between "
              f"tenants can\n  read another pharmacy's patients by moving "
              f"itself into one, so it\n  belongs to whoever operates RX5000 "
              f"and not to a customer.")
        if row[6]:
            print(f"\n  NOTE: this account belongs to {where}. If that is a "
                  f"customer's\n  pharmacy rather than yours, this is the thing "
                  f"the flag exists to stop.")
    typed = input(f"\nType the username again to confirm: ").strip()
    if typed != row[1]:
        print("That is not the same username. Nothing changed.")
        return 1

    db.execute(text("UPDATE users SET is_platform_admin = :v WHERE id = :i"),
               {"v": to, "i": row[0]})
    db.commit()
    print(f"\n{row[1]} now {'operates' if to else 'does not operate'} RX5000.")
    return 0


def main() -> int:
    args = sys.argv[1:]
    db = SessionLocal()
    try:
        if not args:
            show(db)
            return 0
        if len(args) == 2 and args[0] in ("--grant", "--revoke"):
            return change(db, args[1], args[0] == "--grant")
        print(__doc__.strip().splitlines()[1])
        print("  python operator_remote.py [--grant USERNAME | --revoke USERNAME]")
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
