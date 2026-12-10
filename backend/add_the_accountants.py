# -*- coding: utf-8 -*-
"""Put the two accountants on the books, with the reach their job needs.

Asked for by the client on 9 December 2026, by name:

    Nyasha Dekeshe
    Nicole Chiuriri
    Nicole was registered as a pharmacist / Change her to accountant

and about both of them: "since they are Care Xpress staff they see everything
from all branches, they can be able to filter branches as well", and "a lot of
things they just see/read, especially the numbers aspect of things".

WHAT THE ACCOUNTANT ROLE MEANS, so this script does not have to say it twice
--------------------------------------------------------------------------
`permissions.py` holds the answer and has since before this was asked: the
reconciliation, the creditors, the claims, the ledger and the money reports,
and - as of this change - the HR numbers through `hr.view` and `hr.pay_view`.
`ACCOUNTANT_WITHHELD` in the same file lists what they deliberately do not
get, with a reason each, including `record.delete`. Nothing about either
person is configured here; they are given a role, and the role is the policy.

WHY `all_branches` AND NOT A BRANCH
-----------------------------------
`models.py` wrote the case down before it arrived: "a bookkeeper who must
reconcile all four branches needs the second without the first." A branch
assignment would narrow them to one shop, which is the opposite of the ask.
With `all_branches` set they see the group and can then narrow the screen
themselves - one branch, two of them, or all - with the picker in the top bar.

WHY THIS IS A SCRIPT AND NOT A MIGRATION
----------------------------------------
Two named people at one pharmacy are not a schema change, and a migration
that creates staff accounts would run again at every other pharmacy on the
next deploy. It is also not idempotent by accident: it refuses rather than
guesses if either person is already there in a shape it did not expect.

HOW TO RUN IT
-------------
    cd backend
    python -E add_the_accountants.py --pharmacy <id>          # says what it would do
    python -E add_the_accountants.py --pharmacy <id> --yes    # does it

It prints each password ONCE, to be handed over and changed. Nothing is
written to a file and nothing is logged: `auth.temporary_password` exists for
exactly this, and its own docstring says a password meant to live a few hours
is better than "pharmacy123" typed by whoever opened the account.

THE PASSWORD IS NOT FORCED TO CHANGE, and that is worth knowing rather than
assuming. `temporary_password` says it is "meant to be replaced the same day"
and nothing in the product makes anybody replace it. Until that exists, the
change is a thing a person does, not a thing the system insists on.
"""
from __future__ import annotations

import argparse
import sys

#: The people, and what each one is. `make` says whether the account is
#: expected to exist already: Nicole's does and is a pharmacist's.
THE_TWO = [
    {"username": "ndekeshe", "full_name": "Nyasha Dekeshe", "make": True},
    {"username": "nchiuriri", "full_name": "Nicole Chiuriri", "make": False},
]

ROLE = "accountant"


def surname(full_name: str) -> str:
    return full_name.strip().split()[-1].lower()


def find(db, models, person: dict):
    """The account, by username first and then by the name on it.

    Two lookups because the username is a guess about a convention and the
    full name is what the client actually sent. Matching on the surname rather
    than the whole string: "Nicole Chiuriri" and "Nicole  Chiuriri" are the
    same person and a strict comparison would make a second account for her,
    which is the fault `reissue_password` was written to stop.
    """
    User = models.User
    found = db.query(User).filter(User.username == person["username"]).first()
    if found is not None:
        return found, "username"
    like = f"%{surname(person['full_name'])}%"
    from sqlalchemy import func

    rows = (db.query(User)
              .filter(func.lower(User.full_name).like(like))
              .all())
    if len(rows) == 1:
        return rows[0], "name"
    if len(rows) > 1:
        names = ", ".join(f"{r.username} ({r.full_name})" for r in rows)
        raise SystemExit(
            f"More than one account matches {person['full_name']}: {names}. "
            f"Say which with --username, rather than letting this guess.")
    return None, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pharmacy", type=int, required=True,
                    help="the pharmacy id these two work for")
    ap.add_argument("--yes", action="store_true",
                    help="actually write. Without it, says what it would do.")
    args = ap.parse_args()

    from app import auth, tenancy
    from app import models
    from app.database import job_session

    token = tenancy.set_current_pharmacy(args.pharmacy)
    db = job_session()
    said: list[str] = []
    try:
        with tenancy.unscoped():
            shop = db.get(models.Pharmacy, args.pharmacy)
        if shop is None:
            raise SystemExit(f"There is no pharmacy {args.pharmacy}.")
        print(f"pharmacy {args.pharmacy}: {shop.name}")

        for person in THE_TWO:
            found, how = find(db, models, person)

            if found is None:
                if not person["make"]:
                    raise SystemExit(
                        f"{person['full_name']} was expected to have an "
                        f"account already and does not. Nothing has been "
                        f"written. Check the name before going further.")
                issued = auth.temporary_password()
                row = models.User(
                    username=person["username"],
                    full_name=person["full_name"],
                    password_hash=auth.hash_password(issued),
                    role=ROLE,
                    # THE REACH, and deliberately no branch. See the note at
                    # the top: a branch would narrow them to one shop.
                    all_branches=True,
                    branch_id=None,
                    active=True,
                )
                db.add(row)
                said.append(f"  NEW   {person['username']}  "
                            f"{person['full_name']}  password: {issued}")
                continue

            # There already is one. Say what is changing about it rather than
            # overwriting it silently: her role is the whole point of the
            # request and her password is not ours to touch.
            was = found.role
            changes = []
            if found.role != ROLE:
                found.role = ROLE
                changes.append(f"role {was} -> {ROLE}")
            if not found.all_branches:
                found.all_branches = True
                changes.append("now sees every branch")
            if found.branch_id is not None:
                # Left alone, and SAID. Clearing it would be the right thing
                # for reach and the wrong thing for the record: her branch is
                # where she actually works and `StaffTransfer` exists because
                # that history matters. `all_branches` already overrides it.
                changes.append(f"still recorded at branch {found.branch_id}, "
                               f"which all_branches overrides")
            said.append(f"  FOUND {found.username}  {found.full_name}  "
                        f"(matched by {how})"
                        + ("  " + "; ".join(changes) if changes
                           else "  nothing to change")
                        + "\n        password UNCHANGED - use Staff > "
                          "temporary password if she needs a new one")

        print("\n".join(said))
        if not args.yes:
            db.rollback()
            print("\nNothing was written. Run it again with --yes.")
            return 0
        # job_session does NOT commit. See database.py.
        db.commit()
        print("\nWritten. Hand the password over and have it changed today.")
        return 0
    finally:
        db.close()
        tenancy.reset_current_pharmacy(token)


if __name__ == "__main__":
    sys.exit(main())
