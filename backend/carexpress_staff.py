# -*- coding: utf-8 -*-
"""Set up two till operators at Chinamano, and make Sonia a pharmacist.

WHY A SCRIPT AND NOT THE ADMIN SCREEN

The screen is the right way to add one person. These three need the same
things done the same way at a branch nobody is sitting at, and the promotion
has to be checked against the per-user grants as well as the role - a
`UserPermission` row denying something outranks the role it was denied
against, so changing `role` alone can leave somebody a pharmacist who still
cannot do the thing they were promoted for.

THE PASSWORD IS NOT CHOSEN HERE AND IS NEVER PRINTED.

`auth.temporary_password()` picks it, exactly as `POST /users` does, and it is
written to the file named by --secrets and nowhere else. The product's own
comment says why the server picks it: the person starts on Monday and is not
at the keyboard, and left to a manager what gets typed is one password for the
whole shop. Each one is to be handed over and changed.

    python -E carexpress_staff.py                      # say what it would do
    python -E carexpress_staff.py --write --secrets <path>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHARMACY = 5
BRANCH_CODE = "CX-CHI"

#: Full name, username, role. The username follows the sheet already in use at
#: this pharmacy - first initial, then surname, lower case (ftsoka, imutiro).
NEW_STAFF = [
    ("Plaxedes Ndhlalambi", "pndhlalambi", "cashier"),
    ("Blessed Zhou",        "bzhou",       "cashier"),
]
#: "Till OP" is `cashier`. It is the only role in `auth.ROLES` that
#: `till.TILL_ROLES` admits, so it is not a naming preference - a till refuses
#: anybody else.

PROMOTE_TO = "pharmacist"


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--secrets", default="",
                    help="where to write the temporary passwords")
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    engine = create_engine(target_url(), pool_pre_ping=True)

    with engine.begin() as c:
        branch = c.execute(text(
            "SELECT id, name FROM branches WHERE pharmacy_id=:p AND code=:c"),
            {"p": PHARMACY, "c": BRANCH_CODE}).fetchone()
        if branch is None:
            print(f"No branch {BRANCH_CODE} at pharmacy {PHARMACY}.")
            return 1
        branch_id, branch_name = branch
        print(f"Branch: {branch_name} (id {branch_id})")
        print()

        # ---- the two new people ----------------------------------------
        print("NEW ACCOUNTS")
        todo = []
        for full_name, username, role in NEW_STAFF:
            # Usernames are unique across the DEPLOYMENT, not the pharmacy -
            # see the message `POST /users` returns - so this looks everywhere.
            clash = c.execute(text(
                "SELECT id, full_name, pharmacy_id FROM users "
                "WHERE lower(username)=:u"), {"u": username}).fetchone()
            same = c.execute(text(
                "SELECT id, username, role FROM users "
                "WHERE pharmacy_id=:p AND upper(full_name)=:n"),
                {"p": PHARMACY, "n": full_name.upper()}).fetchone()
            if same:
                # NAMED, NOT JUST COUNTED. "Already here" is only good news if
                # they are already at the right branch with the right role; an
                # account at another shop is a person who still cannot sign in
                # at this till.
                who = c.execute(text(
                    "SELECT branch_id, all_branches, active, role "
                    "FROM users WHERE id=:i"), {"i": same[0]}).fetchone()
                where = ("every branch" if who[1] else
                         (c.execute(text("SELECT name FROM branches WHERE id=:b"),
                                    {"b": who[0]}).scalar() if who[0]
                          else "no branch"))
                print(f"  {full_name:<24} ALREADY HERE as {same[1]} "
                      f"({who[3]}, {where}, active={who[2]})")
                if who[0] != branch_id and not who[1]:
                    print(f"      NOT at {branch_name} - they cannot sign in "
                          f"at that till as things stand")
                continue
            if clash:
                print(f"  {full_name:<24} username {username} is TAKEN by "
                      f"{clash[1]} - needs a different one")
                continue
            print(f"  {full_name:<24} -> {username} ({role}) at {branch_name}")
            todo.append((full_name, username, role))

        # ---- Sonia ------------------------------------------------------
        print()
        print("PROMOTION")
        sonias = c.execute(text(
            "SELECT id, username, full_name, role, branch_id, all_branches, "
            "       active "
            "FROM users WHERE pharmacy_id=:p AND upper(full_name) LIKE '%SONIA%' "
            "ORDER BY id"), {"p": PHARMACY}).fetchall()
        if not sonias:
            print("  Nobody at this pharmacy has SONIA in their name.")
        for s in sonias:
            print(f"  id {s[0]:<5} {s[2]:<28} {s[1]:<14} role={s[3]:<11} "
                  f"branch={s[4]} all_branches={s[5]} active={s[6]}")
            grants = c.execute(text(
                "SELECT capability, allow, active, expires_on FROM user_permissions "
                "WHERE user_id=:u ORDER BY capability"), {"u": s[0]}).fetchall()
            if grants:
                print(f"      {len(grants)} per-user grant(s):")
                for g in grants:
                    print(f"        {g[0]:<34} allow={g[1]} active={g[2]} "
                          f"expires={g[3]}")
            else:
                print("      no per-user grants - the role is the whole story")

        if len(sonias) != 1:
            print()
            print("  Not promoting: there must be exactly one match to be "
                  "sure which person is meant.")

        if not args.write:
            print("\nDry run. Add --write (and --secrets <path>) to apply.")
            return 0

        if not args.secrets:
            print("\nRefusing to write without --secrets: the temporary "
                  "passwords have to land somewhere, and it is not here.")
            return 1

        # ---- write ------------------------------------------------------
        sys.path.insert(0, str(HERE))
        from app import auth

        lines = []
        for full_name, username, role in todo:
            issued = auth.temporary_password()
            c.execute(text(
                "INSERT INTO users (username, password_hash, full_name, role, "
                "                   user_type, active, branch_id, "
                "                   all_branches, actor_epoch, pharmacy_id) "
                "VALUES (:u, :h, :n, :r, 'staff', true, :b, false, 0, :p)"), {
                "u": username, "h": auth.hash_password(issued),
                "n": full_name, "r": role, "b": branch_id, "p": PHARMACY})
            lines.append(f"{full_name}\t{username}\t{issued}")
            print(f"  created {username}")

        if len(sonias) == 1:
            s = sonias[0]
            if s[3] == PROMOTE_TO:
                print(f"  {s[2]} is already a {PROMOTE_TO}")
            else:
                c.execute(text("UPDATE users SET role=:r WHERE id=:i"),
                          {"r": PROMOTE_TO, "i": s[0]})
                print(f"  {s[2]}: {s[3]} -> {PROMOTE_TO}")
            # A denial outranks the role it was denied against. Anything
            # switched off for her by hand would survive the promotion and
            # fail at a counter, so it is cleared and named.
            off = c.execute(text(
                "SELECT capability FROM user_permissions "
                "WHERE user_id=:u AND allow=false AND active=true"),
                {"u": s[0]}).fetchall()
            for o in off:
                print(f"  clearing a standing denial: {o[0]}")
            if off:
                c.execute(text(
                    "UPDATE user_permissions SET active=false "
                    "WHERE user_id=:u AND allow=false AND active=true"),
                    {"u": s[0]})

        if lines:
            out = Path(args.secrets)
            out.write_text(
                "Temporary passwords - hand over and change at first sign-in.\n"
                "name\tusername\tpassword\n" + "\n".join(lines) + "\n",
                encoding="utf-8")
            print(f"\nTemporary passwords written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
