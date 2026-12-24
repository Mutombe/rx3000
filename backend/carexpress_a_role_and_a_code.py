# -*- coding: utf-8 -*-
"""Two corrections at CareXpress: a pharmacist at Lobengula, and a code cleared.

WHY A SCRIPT AND NOT THE TWO ADMIN SCREENS.

Both of these are things the screens can do. They are written down here
because of what the screens cannot do, which is say WHY afterwards - and in
both cases the why is the whole of the work.

1. THE PHARMACIST ALREADY HAS A LOGIN, AND IT IS THE WRONG ONE.

   Asked for: "create a pharmacist account for Francisca Tanyaradzwa
   Matsitsiro, she is in Lobengula". She is already in the register - as
   `fmatsitsiro`, "Tanyaradzwa Francisca Matsitsiro", a CASHIER at CHINAMANO.
   Same three names in a different order, which is exactly how one person
   comes to be typed in twice.

   Creating the account as asked would have made the second one. `auth_router`
   already names what that costs, in the comment over the password reset: it
   "meant a second account for a person who already had one, which is how two
   logins come to belong to one pharmacist and the controlled register stops
   being able to say which of them checked an item." A controlled-drugs
   register that cannot name the pharmacist is the one record in this product
   that an inspector reads.

   So the dormant row is CORRECTED rather than joined. It is safe to correct:
   it has never signed in - zero rows in the trail - holds no code, and has no
   per-user permission overrides, which `carexpress_staff.py` warns can
   outrank a role and leave somebody a pharmacist who still cannot do the
   thing they were promoted for.

   Her password is reissued because nobody has it: the row has never been
   used and the temporary password it was created with is not on file.

2. THE SYSTEM IS RIGHT THAT HE HAS A CODE. HE SET IT HIMSELF.

   Reported: "this pharmacist needs to create a fresh pin, the system already
   says he has a pin, and yet he hasnt create any."

   The trail disagrees, and it is specific. `POST /api/auth/pin` 200 on
   12 December at 15:18:18, from his own session, noted as "Set the till code
   for Joel Machoko" - and `users.pin_set_at` carries that same timestamp to
   the microsecond. He has since tried four times to change it, on 23 and
   24 December, and been refused 403 each time; `pin_failures` stands at 3,
   which is `pins.check` counting three wrong current codes, plus one refusal
   at the password.

   That is not a system claiming a code nobody made. It is a forgotten code,
   twelve days old, and `set_own_pin` deliberately will not let a password
   alone replace one: "Anyone who learned a password - over a shoulder, off a
   note by the till, because it was shared once - could quietly mint that
   person's code and from then on pass every authorisation prompt as them."

   The route out is the one that endpoint names in the same breath: an
   administrator CLEARS the code, which is recorded, and the owner sets a
   fresh one with their password. That has been done here once already, for
   Nyasha Banda on 2 December. It is done here for the same reason and with
   the same words, so the trail reads the same.

   Nothing is invented for him. An administrator can take a code away and can
   never choose one, which is the property the whole feature rests on.

    python -E carexpress_a_role_and_a_code.py            # say what it would do
    python -E carexpress_a_role_and_a_code.py --write
"""
from __future__ import annotations

import argparse
import io
import os
import sys

PHARMACY = 5
OUT = "new-staff-logins.txt"

#: The dormant cashier row, and what it should have been.
HER_USERNAME = "fmatsitsiro"
HER_NAME = "Francisca Tanyaradzwa Matsitsiro"
HER_ROLE = "pharmacist"
HER_BRANCH = "CX-LOB"

#: Whose code is cleared, and the words the trail already uses for it.
HIS_USERNAME = "jmachoko"
CLEARED_BECAUSE = "(administratively, at the pharmacy's request)"

#: The administrator the act is recorded against. `clear_pin` requires
#: `staff.manage`, and this is the account that holds it here.
ADMIN_USERNAME = "carexpress"


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("No SEED_TARGET_URL in backend/.env")


os.environ["DATABASE_URL"] = _target()

from app import audit, auth, branch_scope, tenancy        # noqa: E402
from app.database import job_session                      # noqa: E402
from app.models import Branch, User, UserPermission        # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    db = job_session()
    tenancy.set_current_pharmacy(PHARMACY)
    try:
        with branch_scope.every_branch():
            by_name = {u.username: u for u in db.query(User).filter(
                User.pharmacy_id == PHARMACY,
                User.username.in_([HER_USERNAME, HIS_USERNAME,
                                   ADMIN_USERNAME])).all()}
            for want in (HER_USERNAME, HIS_USERNAME, ADMIN_USERNAME):
                if want not in by_name:
                    raise SystemExit(f"No user {want} at pharmacy {PHARMACY}.")
            her, him, admin = (by_name[HER_USERNAME], by_name[HIS_USERNAME],
                               by_name[ADMIN_USERNAME])

            branch = (db.query(Branch)
                      .filter(Branch.pharmacy_id == PHARMACY,
                              Branch.code == HER_BRANCH).first())
            if branch is None:
                raise SystemExit(f"No branch {HER_BRANCH} at this pharmacy.")

            # ---- 1. the pharmacist ------------------------------------
            print(f"\n1. {her.full_name}  (#{her.id}, {her.username})")
            was = (db.get(Branch, her.branch_id).name
                   if her.branch_id else "no branch")
            print(f"     name     {her.full_name!r}  ->  {HER_NAME!r}")
            print(f"     role     {her.role}  ->  {HER_ROLE}")
            print(f"     branch   {was}  ->  {branch.name} (#{branch.id})")
            denies = (db.query(UserPermission)
                      .filter(UserPermission.user_id == her.id).all())
            # A per-user row outranks the role it was granted or denied
            # against, so a promotion that ignores them promotes nobody.
            print(f"     overrides {len(denies)} "
                  f"(a denial here would outrank the new role)")
            for d in denies:
                print(f"       {d.capability}: allowed={d.allowed}")
            if her.pin_hash:
                print("     CODE     already set - left alone, it is hers")

            # ---- 2. the cleared code ----------------------------------
            print(f"\n2. {him.full_name}  (#{him.id}, {him.username})")
            print(f"     code set at   {him.pin_set_at}")
            print(f"     failures      {him.pin_failures}  "
                  f"locked until {him.pin_locked_until}")
            print(f"     clearing it so he can choose a fresh one with his "
                  f"password")
            print(f"     recorded against {admin.username}")

            if not args.write:
                print("\n  Nothing written. Pass --write.\n")
                return 0

            issued = auth.temporary_password()
            her.full_name = HER_NAME
            her.role = HER_ROLE
            her.branch_id = branch.id
            her.all_branches = False
            her.active = True
            her.password_hash = auth.hash_password(issued)
            audit.note(db, admin,
                       f"Made {HER_NAME} a {HER_ROLE} at {branch.name} and "
                       f"reissued the password {CLEARED_BECAUSE}")

            # Exactly what `DELETE /api/auth/pin/{user_id}` does, no more.
            him.pin_hash = None
            him.pin_set_at = None
            him.pin_failures = 0
            him.pin_locked_until = None
            audit.note(db, admin,
                       f"Cleared the till code for "
                       f"{him.full_name or him.username} {CLEARED_BECAUSE}")
            db.commit()

            io.open(OUT, "a", encoding="utf-8").write(
                f"{HER_NAME}\n  username {her.username}\n"
                f"  password {issued}\n  role     {HER_ROLE}\n"
                f"  branch   {branch.name}\n"
                f"  Hand this over and have it changed. Then delete this "
                f"entry.\n\n")
            print(f"\n  done. her password is in backend/{OUT} - it is not "
                  f"printed here and is not in the repository")
            print(f"  his code is cleared; he sets a fresh one from his "
                  f"profile, or at the next prompt, with his password\n")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
