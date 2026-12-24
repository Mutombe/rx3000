"""Create one staff account, the way the admin screen creates it.

THE PASSWORD IS NOT INVENTED HERE AND IS NOT PRINTED HERE. `auth`
generates a strong one and it is written to a gitignored file for whoever
is setting the person up to hand over and have changed. A password typed
by a manager is one password for the whole shop; a password read off a
chat transcript is a password everybody in the transcript has.

    python -E add_staff.py "Tembo Tadiwa" ttembo cashier CX-LOB
    python -E add_staff.py "Tembo Tadiwa" ttembo cashier CX-LOB --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = "new-staff-logins.txt"


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from app import auth, branch_scope, tenancy                    # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import Branch, User                            # noqa: E402


def main() -> int:
    if len(ARGS) != 4:
        raise SystemExit('python -E add_staff.py "<full name>" <username> '
                         '<role> <branch code>')
    full_name, username, role, code = ARGS
    role = role.strip().lower()
    if role not in auth.ROLES:
        raise SystemExit(f"{role} is not a role. One of: "
                         f"{', '.join(auth.ROLES)}")
    db = job_session()
    tenancy.set_current_pharmacy(5)
    try:
        with branch_scope.every_branch():
            if auth.find_by_username(db, username):
                raise SystemExit(
                    f"{username} already signs in here. Usernames are unique "
                    f"across the deployment, so add a surname or an initial.")
            branch = (db.query(Branch).filter(Branch.pharmacy_id == 5,
                                              Branch.code == code).first())
            if branch is None:
                raise SystemExit(f"No branch {code} at this pharmacy.")
            print(f"\n  {full_name}")
            print(f"    username {username}")
            print(f"    role     {role}")
            print(f"    branch   {branch.name} (#{branch.id})")
            caps = len([1 for _k, _n, rs in __import__(
                "app.services.permissions", fromlist=["x"]).CAPABILITIES
                if role in rs])
            print(f"    grants   {caps} capabilities")
            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0
            issued = auth.temporary_password()
            person = User(pharmacy_id=5, username=username,
                          full_name=full_name, role=role,
                          branch_id=branch.id, active=True,
                          all_branches=False,
                          password_hash=auth.hash_password(issued))
            db.add(person)
            db.commit()
            db.refresh(person)
            io.open(OUT, "a", encoding="utf-8").write(
                f"{full_name}\n  username {username}\n"
                f"  password {issued}\n  role     {role}\n"
                f"  branch   {branch.name}\n"
                f"  Hand this over and have it changed. Then delete this "
                f"entry.\n\n")
            print(f"\n  created as #{person.id}")
            print(f"  the password is in backend/{OUT} - it is not printed "
                  f"here and is not in the repository")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
