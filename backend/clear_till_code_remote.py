"""Clear somebody's forgotten till code so they can make a new one.

    python clear_till_code_remote.py "Nyasha Banda"            # say what would happen
    python clear_till_code_remote.py "Nyasha Banda" --write    # clear it

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

IT CANNOT TELL YOU WHAT A CODE IS, AND NOR CAN ANYTHING ELSE.

`User.pin_hash` holds a one-way hash. The digits are not stored anywhere, by
anybody, so there is nothing to look up - `GET /auth/pin` returns whether a
code exists and its own docstring ends "Never the PIN." That is not a
precaution bolted on; it is the thing the feature is for. `DELETE /pin/{id}`
puts it plainly:

    "An administrator can take a code away and cannot choose one, which keeps
    the property the whole feature rests on: nobody but the owner has ever
    known the code, so an action carrying somebody's name was authorised by
    that person. An administrator who could set a code could act as anybody."

So a forgotten code is not recovered. It is cleared, and the owner makes a new
one on their own profile - the button that now says Create PIN.

CLEARING IS A NUISANCE, NOT A LOCKOUT. Until they make a new one their till
will not lock and the authorisation prompts fall back to asking for their
password. They can still work.

This does exactly what the route does - all four columns, and the audit
entry - because clearing three of them and leaving `pin_locked_until` set
would clear a code and keep the lock that came with it.
"""
from __future__ import annotations

import os
import pathlib
import sys

args = [a for a in sys.argv[1:] if not a.startswith("--")]
WRITE = "--write" in sys.argv
if not args:
    sys.exit('Say whose code to clear, in full: '
             'python clear_till_code_remote.py "Nyasha Banda"')
WANTED = args[0]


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
PHARMACY = int(args[1]) if len(args) > 1 else 5

from app.database import SessionLocal                        # noqa: E402
from app import audit, models as m                           # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped       # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY}")
print("MODE: write\n" if WRITE else "MODE: dry run, nothing is saved\n")


def tidy(name: str) -> str:
    return " ".join((name or "").split()).strip().lower()


db = SessionLocal()
set_current_pharmacy(PHARMACY)
with unscoped():
    everybody = db.query(m.User).filter(m.User.pharmacy_id == PHARMACY).all()

# EXACTLY ONE PERSON. Three people at this shop are called Nyasha, so a first
# name is not a name. A code cleared off the wrong row locks the wrong person
# out of their own attribution.
hits = [u for u in everybody if tidy(u.full_name) == tidy(WANTED)]
if not hits:
    near = [u for u in everybody
            if tidy(WANTED).split()[-1] in tidy(u.full_name)
            or tidy(WANTED).split()[0] in tidy(u.full_name)]
    print(f"nobody at this shop is called {WANTED!r}.")
    for u in near[:6]:
        print(f"  did you mean: {u.full_name}  ({u.role})")
    sys.exit(1)
if len(hits) > 1:
    print(f"{len(hits)} people are called {WANTED!r}:")
    for u in hits:
        print(f"  users#{u.id} {u.full_name} ({u.role})")
    sys.exit("Name one of them by id instead. Nothing cleared.")

who = hits[0]
print(f"person: users#{who.id} {who.full_name}  ({who.role})")
print(f"  has a code:        {'yes' if who.pin_hash else 'no'}")
print(f"  set at:            {who.pin_set_at or 'never'}")
print(f"  failed attempts:   {who.pin_failures or 0}")
print(f"  locked until:      {who.pin_locked_until or 'not locked'}")

print("\nWHAT THE CODE IS: not stored, and not recoverable. `pin_hash` is a")
print("one-way hash, so nobody - no administrator, no engineer, no script -")
print("can read the digits. That is what makes a code answer for who did an")
print("action. It can only be cleared.")

if not who.pin_hash:
    print(f"\n{who.full_name} has no code set, so there is nothing to clear. "
          f"They can\nmake one on their own profile.")
    db.close()
    raise SystemExit(0)

print(f"\nwould clear the code for {who.full_name}:")
print("  pin_hash, pin_set_at, pin_failures and pin_locked_until all reset")
print(f"  {who.full_name} then makes a new one on their own profile.")
print("  Until they do, their till will not lock and the authorisation")
print("  prompts ask for their password instead. They can still work.")

if not WRITE:
    print("\ndry run. Re-run with --write to clear it.")
    db.close()
    raise SystemExit(0)

who.pin_hash = None
who.pin_set_at = None
who.pin_failures = 0
who.pin_locked_until = None

# THE SAME TRAIL THE ROUTE WRITES. A code that changed with nothing recorded
# is the one case where this feature's own evidence would be missing, and the
# actor is named as the script rather than borrowed from a real person who did
# not press anything.
with unscoped():
    actor = (db.query(m.User)
             .filter(m.User.pharmacy_id == PHARMACY,
                     m.User.role == "admin",
                     m.User.active.is_(True))
             .order_by(m.User.id).first())
audit.note(db, actor,
           f"Cleared the till code for {who.full_name or who.username} "
           f"(administratively, at the pharmacy's request)",
           path="clear_till_code_remote.py")
db.commit()

db.refresh(who)
print("\ncleared. Reading it back:")
print(f"  {who.full_name} has a code: {'yes' if who.pin_hash else 'no'}")
print(f"  locked until: {who.pin_locked_until or 'not locked'}")
print(f"\n{who.full_name} should open her profile and press Create PIN.")
db.close()
