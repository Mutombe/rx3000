"""Who is actually at Lobengula, against who the database thinks is.

    python lobengula_staff_remote.py            # say what would change
    python lobengula_staff_remote.py --write    # move, and open the logins

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHAT IT DOES

It moves people who already have a login to Lobengula, correcting their role
where the roster disagrees with the record, and it opens a login for anybody
on the roster who has none.

THE PASSWORD IS NOT CHOSEN HERE, AND IS NOT PRINTED HERE.

`auth.temporary_password()` generates it, exactly as `POST /auth/users` does,
and that function's own note is the reason to use it rather than invent
anything: "a manager opening accounts for two pharmacists who start tomorrow"
has nobody at the keyboard, and "the real alternative is not a better
password, it is somebody inventing pharmacy123". Three groups of five, about
89 bits, short enough to dictate over a telephone and meant to be replaced the
same day.

It is written to a HANDOVER FILE on this machine and shown nowhere else - not
on this screen, not in a log. A credential read off a terminal has been copied
into whatever that terminal keeps, and the point of a password nobody has seen
is that nobody has seen it. The file path is printed; the contents are not.

Usernames follow the convention already in this shop - first initial and
surname, as `msimon` - lowercased, and the script refuses a collision rather
than inventing a suffix, because a username is how a colleague is addressed on
a roster and a silent `msimon2` is somebody else's account to them.

"TILL OPERATOR" IS `cashier`.

The roster is written in the words the pharmacy uses and the database has
eight roles. `ROLE_NOTES` describes `cashier` as "the till and the front
counter. Sells over the counter and takes returns", which is the job. The
mapping is written down here rather than assumed, because a role picked by
nearest-sounding word is exactly how `auth.py` records a qualified pharmacist
ending up set up as a cashier.

MATCHED ON THE WHOLE NAME, EXACTLY.

Three people in this shop are called Nyasha - Nyasha Banda the pharmacist,
Nyasha Dekeshe the accountant, and a till operator recorded as just "Nyasha" -
so a substring match on a first name would move the wrong one. A roster line
that does not match exactly one person is reported with its candidates and
skipped. Nothing is guessed.
"""
from __future__ import annotations

import os
import pathlib
import sys

WRITE = "--write" in sys.argv
BRANCH_CODE = "CX-LOB"

#: The pharmacy's words on the left, the database's role on the right.
AS_A_ROLE = {
    "pharmacist": "pharmacist",
    "till operator": "cashier",
}

#: The roster as given, verbatim.
ROSTER = [
    ("Tinashe Chikaka", "pharmacist"),
    ("Francisca Matsitsiro", "till operator"),
    ("Lorraine Manyati", "till operator"),
    ("Aquiline Katsunge", "pharmacist"),
    ("Nyasha Banda", "pharmacist"),
    ("Ethel Bare", "till operator"),
]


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
print(f"pharmacy {PHARMACY}, moving people to {BRANCH_CODE}")
print("MODE: write\n" if WRITE else "MODE: dry run, nothing is saved\n")


def tidy(name: str) -> str:
    return " ".join((name or "").split()).strip().lower()


db = SessionLocal()
with unscoped():
    branch = (db.query(m.Branch)
              .filter(m.Branch.pharmacy_id == PHARMACY,
                      m.Branch.code == BRANCH_CODE).one_or_none())
    if branch is None:
        sys.exit(f"pharmacy {PHARMACY} has no branch coded {BRANCH_CODE}.")
    print(f"branch: {branch.name}  (id {branch.id})\n")

    everybody = (db.query(m.User)
                 .filter(m.User.pharmacy_id == PHARMACY).all())
    where = {b.id: (b.code or str(b.id)) for b in
             db.query(m.Branch).filter(m.Branch.pharmacy_id == PHARMACY).all()}

    moves: list[tuple] = []
    missing: list[tuple[str, str]] = []
    already: list[str] = []

    for name, said_role in ROSTER:
        role = AS_A_ROLE.get(said_role.lower())
        if role is None or role not in auth.ROLES:
            sys.exit(f"{said_role!r} does not map to a role. Known: "
                     f"{', '.join(sorted(AS_A_ROLE))}.")

        hits = [u for u in everybody if tidy(u.full_name) == tidy(name)]
        if len(hits) != 1:
            # Not exactly one. Offer what it DID see, so a spelling can be
            # corrected rather than a guess being made.
            near = [u for u in everybody
                    if tidy(name).split()[-1] in tidy(u.full_name)]
            missing.append((name, said_role))
            print(f"  ?  {name} ({said_role}): "
                  f"{'no login found' if not hits else f'{len(hits)} matches'}")
            for u in near[:4]:
                print(f"       nearest: {u.full_name} - {u.role} at "
                      f"{where.get(u.branch_id, 'no branch')}")
            continue

        who = hits[0]
        was_branch = where.get(who.branch_id, "no branch")
        if who.branch_id == branch.id and who.role == role:
            already.append(f"{who.full_name} is already {role} at {BRANCH_CODE}")
            continue
        moves.append((who, was_branch, role))

    print()
    for note in already:
        print(f"  =  {note}")
    for who, was_branch, role in moves:
        bits = []
        if who.branch_id != branch.id:
            bits.append(f"branch {was_branch} -> {BRANCH_CODE}")
        if who.role != role:
            bits.append(f"role {who.role!r} -> {role!r}")
        print(f"  >  users#{who.id} {who.full_name}: {', '.join(bits)}")

    # ------------------------------------------------ the logins to open
    #
    # Usernames are unique across the whole deployment, not the pharmacy - see
    # the refusal text on `POST /auth/users` - so the check is against every
    # user there is.
    taken = {(u.username or "").lower() for u in db.query(m.User).all()}
    opening = []
    for name, said_role in missing:
        bits = tidy(name).split()
        handle = (bits[0][0] + bits[-1]) if len(bits) > 1 else bits[0]
        handle = "".join(ch for ch in handle if ch.isalnum())
        if handle in taken:
            # NO INVENTED SUFFIX. A username is how a colleague is named on a
            # roster, and a silent `ebare2` is somebody else's account to the
            # person holding it.
            print(f"  !  {name}: the username {handle!r} is already taken. "
                  f"Refusing to invent another - this one needs a username "
                  f"chosen for them.")
            continue
        opening.append((name, AS_A_ROLE[said_role.lower()], handle))
        taken.add(handle)

    if opening:
        print(f"\n  {len(opening)} login(s) to open at {BRANCH_CODE}:")
        for name, role, handle in opening:
            print(f"  +  {name:22} {role:12} username {handle}")
        print("     Each gets a server-generated temporary password, written "
              "to a\n     handover file and shown nowhere else.")

    # WHO STILL HAS NO TILL CODE. Printed on every run, write or not, because
    # it is the thing to chase after a roster change and it cannot be done for
    # them: `POST /auth/pin` refuses to let anybody set somebody else's, and
    # an administrator may only CLEAR one. A new colleague with no code cannot
    # answer an authorisation prompt or unlock a quiet till, and the only
    # person who can fix that is them, on their own profile.
    print(f"\n  till codes at {BRANCH_CODE}:")
    for u in (db.query(m.User)
              .filter(m.User.pharmacy_id == PHARMACY,
                      m.User.branch_id == branch.id)
              .order_by(m.User.role, m.User.full_name).all()):
        code = "has a code" if u.pin_hash else "NO CODE YET"
        print(f"    {u.role:12} {u.full_name:24} {code}")

    if not moves and not opening:
        print("\nnothing to move or open.")
        db.close()
        raise SystemExit(0)

    if not WRITE:
        print("\ndry run. Re-run with --write to save.")
        db.close()
        raise SystemExit(0)

    for who, _was, role in moves:
        who.branch_id = branch.id
        who.role = role

    handover = []
    for name, role, handle in opening:
        # THE SERVER PICKS THE PASSWORD, exactly as `POST /auth/users` does.
        # Nothing here chooses one and nothing here prints one.
        issued = auth.temporary_password()
        db.add(m.User(username=handle,
                      password_hash=auth.hash_password(issued),
                      full_name=name, role=role,
                      pharmacy_id=PHARMACY, branch_id=branch.id,
                      active=True))
        handover.append((name, role, handle, issued))
    db.commit()

    if handover:
        out = pathlib.Path.home() / "Desktop" / "lobengula-logins.txt"
        lines = ["Lobengula logins.",
                 "",
                 "Hand each of these over in person and have them change the",
                 "password at first sign in. Delete this file afterwards.",
                 ""]
        for name, role, handle, issued in handover:
            lines += [f"{name}  ({role})",
                      f"    username  {handle}",
                      f"    password  {issued}",
                      ""]
        out.write_text("\n".join(lines), encoding="utf-8")
        print(f"\n  {len(handover)} temporary password(s) written to:")
        print(f"    {out}")
        print("  Deliberately not printed here: a credential read off a "
              "terminal has\n  been copied into whatever that terminal keeps.")

    print("\nwritten. Reading it back - everybody now at " + BRANCH_CODE + ":")
    print("  (a PIN is the person's own to choose; this only says who has "
          "one yet)")
    for u in (db.query(m.User)
              .filter(m.User.pharmacy_id == PHARMACY,
                      m.User.branch_id == branch.id)
              .order_by(m.User.role, m.User.full_name).all()):
        gone = "" if u.active else "  (deactivated)"
        code = "has a PIN" if u.pin_hash else "no PIN yet"
        print(f"  {u.role:12} {u.full_name:24} {code}{gone}")

db.close()
