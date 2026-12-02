"""Who may dispense at a shop, as that shop actually has it set. READ ONLY.

    python dispense_rights_remote.py          # CareXpress, pharmacy 5
    python dispense_rights_remote.py 13

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHY THIS CANNOT BE READ OFF A ROLE NAME

Dispensing is not gated by `users.role` and never was. The dispensary's routes
take `get_current_user` and no `require_role`, and the real control is the
capability matrix in `services/permissions`: three capabilities for the three
routes across the top of the dispensary, each with a DEFAULT role list, each
overridable per pharmacy from the Role Matrix screen.

So "can a manager dispense?" has two answers - what the product ships, and
what this shop has done to it - and only the second one matters to somebody
standing at a counter. This prints both, per role, for the capabilities that
decide it.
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
PHARMACY = int(sys.argv[1]) if len(sys.argv) > 1 else 5

from app.database import SessionLocal                        # noqa: E402
from app import auth, models as m                            # noqa: E402
from app.services import permissions as perm                 # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped       # noqa: E402

WATCH = ("dispense.prescription", "dispense.otc", "dispense.controlled",
         "script.manage", "claims.submit")

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY}\n")

db = SessionLocal()
with unscoped():
    shop = db.query(m.Pharmacy).filter(m.Pharmacy.id == PHARMACY).first()
    print(f"shop: {shop.name if shop else '(no such pharmacy)'}\n")

# SCOPED, per `a-probe-must-run-scoped`: the grants are tenant rows, and an
# unscoped read answers with somebody else's permissions or with none.
set_current_pharmacy(PHARMACY)

defaults = {key: set(roles) for key, name, roles in perm.CAPABILITIES}
labels = {key: name for key, name, roles in perm.CAPABILITIES}

roles = [r for r in auth.ROLES]
wide = max(len(r) for r in roles) + 1
print(f"{'':26} " + " ".join(f"{r[:wide-1]:>{wide}}" for r in roles))
for key in WATCH:
    if key not in defaults:
        print(f"{key:26}  (no such capability)")
        continue
    cells = []
    for role in roles:
        live = perm.role_allows(db, role, key)
        was = role in defaults[key]
        # A capital letter is a grant; a dot is a refusal. A trailing * is
        # this shop differing from what the product ships - the only thing
        # on this grid that nobody can infer.
        mark = "Y" if live else "."
        cells.append(f"{mark + ('*' if live != was else ''):>{wide}}")
    print(f"{key:26} " + " ".join(cells))

print("\n  Y = may do it here    . = may not    * = changed from the default")
print("\ncapabilities above, in words:")
for key in WATCH:
    if key in labels:
        print(f"  {key:26} {labels[key]}")

print("\nand the default role lists the product ships:")
for key in WATCH:
    if key in defaults:
        print(f"  {key:26} {', '.join(sorted(defaults[key]))}")

db.close()
