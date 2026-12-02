"""Melisa Simon runs Lobengula, and is named on its licence.

    python lobengula_manager_remote.py            # say what would change
    python lobengula_manager_remote.py --write    # make the change

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py` and `branches_remote.py`, before `app.config` is imported.

WHAT IT CHANGES - two fields, and nothing else

    users.role                       cashier -> manager   (her row only)
    branches.responsible_pharmacist  ""      -> her name  (CX-LOB only)

WHY IT IS TWO FIELDS AND NOT ONE

"Manager and pharmacist as well" cannot be one record. `users.role` is a
single string out of `auth.ROLES`, and every route gates on an explicit list -
`require_role("admin", "manager", "pharmacist")` and so on - so holding
`manager` confers nothing a `pharmacist` holds, and there is no second slot to
put the other in. A person has one role here.

What the law actually asks for is a different field, and it was empty:
`Branch.responsible_pharmacist`, the name on the licence for that premises. It
is blank on all three CareXpress branches. So the honest reading of the
request is the pair above - she runs the shop, and she is the named
responsible pharmacist at Lobengula.

BE CLEAR ABOUT WHAT THAT DOES NOT DO. `responsible_pharmacist` is free text on
the branch. It appears on the licence and in reports; it grants no capability.
It does NOT give her the `pharmacist` role's dispensing rights, and after this
runs Lobengula still has nobody holding that role - 6 cashiers and 2 managers.
If she must also dispense, her role has to BE `pharmacist`, and then she loses
pricing, new products and approvals. That is a real choice and this script
does not make it quietly.

WHAT IT LEAVES ALONE

Rayon Bingandadi keeps `manager`. Lobengula then has two, which is normal for
a branch with six tills and was confirmed as wanted. Nobody else's role
changes, no other branch is touched, and no stock, price or script is read for
writing.

CAREXPRESS IS THE LIVE CLIENT AND IS READ ONLY BY STANDING RULE. This script
is the exception, confirmed for these two fields on 2 December 2026. It
refuses to run if it cannot find exactly one matching person, because a
role written onto the wrong row at a live pharmacy is somebody's permissions.
"""
from __future__ import annotations

import os
import pathlib
import sys

WRITE = "--write" in sys.argv
BRANCH_CODE = "CX-LOB"
#: Matched case-insensitively on both halves, because the spelling in the
#: request was "Mellisa" and the record says "Melisa". One L, one S.
LOOK_FOR = ("melisa", "simon")
WANT_ROLE = "manager"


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
PHARMACY = 5

from app.database import SessionLocal                        # noqa: E402
from app import auth, models as m                            # noqa: E402
from app.tenancy import unscoped                             # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY}, branch {BRANCH_CODE}")
print("MODE: write\n" if WRITE else "MODE: dry run, nothing is saved\n")

if WANT_ROLE not in auth.ROLES:
    sys.exit(f"{WANT_ROLE} is not a role. Choose one of: "
             f"{', '.join(sorted(auth.ROLES))}.")

db = SessionLocal()
with unscoped():
    branch = (db.query(m.Branch)
              .filter(m.Branch.pharmacy_id == PHARMACY,
                      m.Branch.code == BRANCH_CODE).one_or_none())
    if branch is None:
        sys.exit(f"pharmacy {PHARMACY} has no branch coded {BRANCH_CODE}.")
    print(f"branch: {branch.name}  (id {branch.id})")

    # EXACTLY ONE PERSON, OR NOTHING HAPPENS. A role written onto the wrong
    # row is somebody's permissions, and two people can share a first name.
    found = [u for u in db.query(m.User)
             .filter(m.User.pharmacy_id == PHARMACY,
                     m.User.branch_id == branch.id).all()
             if all(bit in (u.full_name or "").lower() for bit in LOOK_FOR)]
    if not found:
        sys.exit(f"nobody at {BRANCH_CODE} is named "
                 f"{' '.join(LOOK_FOR)}. Nothing written.")
    if len(found) > 1:
        for u in found:
            print(f"  candidate: #{u.id} {u.full_name} ({u.role})")
        sys.exit(f"{len(found)} people match. Name the id instead of "
                 f"guessing. Nothing written.")

    her = found[0]
    name = (her.full_name or her.username or "").strip()
    print(f"person: #{her.id} {name}  (username {her.username})\n")

    says = (branch.responsible_pharmacist or "").strip()
    moves = []
    if her.role != WANT_ROLE:
        moves.append(f"  users#{her.id}.role                      "
                     f"{her.role!r} -> {WANT_ROLE!r}")
    if says != name:
        moves.append(f"  branches#{branch.id}.responsible_pharmacist  "
                     f"{says!r} -> {name!r}")

    if not moves:
        print("already so: she holds the role and is named on the licence. "
              "Nothing to write.")
        db.close()
        raise SystemExit(0)

    for line in moves:
        print(line)

    # Said out loud every run, because it is the part of the request this
    # cannot satisfy and the part somebody will assume it did.
    # WHAT THE NEW ROLE ACTUALLY LETS HER DO, read from the capability matrix
    # rather than asserted. Dispensing is NOT gated by `users.role` - the
    # dispensary's routes take `get_current_user` and no `require_role`, and
    # the real control is `services/permissions`, whose defaults each shop can
    # override from the Role Matrix screen. So a role list copied out of the
    # source would be a guess about this shop, and this reads the shop.
    from app.services import permissions as perm
    from app.tenancy import set_current_pharmacy
    set_current_pharmacy(PHARMACY)
    print(f"\nwhat {WANT_ROLE!r} may do at this shop:")
    for key in ("dispense.prescription", "dispense.otc",
                "dispense.controlled", "script.manage"):
        may = perm.role_allows(db, WANT_ROLE, key)
        print(f"    {'yes' if may else 'NO':3}  {key}")
    if not perm.role_allows(db, WANT_ROLE, "dispense.controlled"):
        print("  So she dispenses ordinary scripts and sells over the "
              "counter, but not\n  controlled medicines - that one is on the "
              "pharmacist role only. Granting\n  it is a per-shop toggle on "
              "the Role Matrix screen, not a code change.")
    held = [u for u in db.query(m.User)
            .filter(m.User.pharmacy_id == PHARMACY,
                    m.User.branch_id == branch.id,
                    m.User.role == "pharmacist",
                    m.User.active.is_(True)).all()]
    print(f"  {BRANCH_CODE} holds {len(held)} active user(s) on pharmacist.")

    if not WRITE:
        print("\ndry run. Re-run with --write to save.")
        db.close()
        raise SystemExit(0)

    her.role = WANT_ROLE
    branch.responsible_pharmacist = name[:120]
    db.commit()
    print("\nwritten. Reading it back:")
    db.refresh(her)
    db.refresh(branch)
    print(f"  {name} is {her.role} at {branch.code}")
    print(f"  licence names: "
          f"{branch.responsible_pharmacist or 'nothing typed'}")

db.close()
