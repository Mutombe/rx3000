"""Move one member of staff to another shop.

    python -E move_staff_to_branch.py <username> <branch_id> "why" [--write]

WHY THIS EXISTS RATHER THAN A NEW ACCOUNT

Asked to "create a cashier for X", the first thing to check is whether X is
already here. Francisca Matsitsiro was: an active cashier at Lobengula with no
shifts, no sales and no till PIN - an account created and never used. A second
account for the same person would have split her history in two and left a
dormant login nobody is answerable for, which is how a shop ends up with more
sign-ins than staff.

The product does this itself at POST /api/auth/users/{id}/placement. This is
the same service call for someone who cannot reach that screen, and it goes
through `placement.place`, so the move lands on the staff history as a
`StaffTransfer` with a reason and an actor, exactly like one made in the UI.
Nothing here writes a branch_id by hand.

Dry by default. It prints what would move and changes nothing until --write.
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
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    username = sys.argv[1].strip().lower()
    branch_id = int(sys.argv[2])
    reason = sys.argv[3].strip()
    write = "--write" in sys.argv

    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

    from app import auth, tenancy
    from app.database import SessionLocal
    from app.models import Branch, Sale, Shift, User
    from app.services import placement

    db = SessionLocal()
    tenancy.stamp(db)

    person = auth.find_by_username(db, username)
    if person is None:
        sys.exit(f"No sign-in called {username!r}.")
    tenancy.set_current_pharmacy(person.pharmacy_id)

    to_branch = db.get(Branch, branch_id)
    if to_branch is None or to_branch.pharmacy_id != person.pharmacy_id:
        sys.exit(f"Branch {branch_id} is not a shop of this pharmacy.")
    was = db.get(Branch, person.branch_id) if person.branch_id else None

    #: WHAT SHE IS LEAVING BEHIND, said before anything moves. A cashier with
    #: an open drawer or today's sales at the old shop is a different
    #: conversation from one who has never worked there.
    shifts = db.query(Shift).filter(Shift.user_id == person.id).count()
    open_now = (db.query(Shift)
                .filter(Shift.user_id == person.id,
                        Shift.status != "closed").count())
    sales = db.query(Sale).filter(Sale.cashier_id == person.id).count()

    print(f"name:     {person.full_name}")
    print(f"username: {person.username}")
    print(f"role:     {person.role}")
    print(f"from:     {was.name if was else 'no branch'}")
    print(f"to:       {to_branch.name} ({to_branch.code})")
    print(f"history:  {shifts} shift(s), {open_now} still open, {sales} sale(s)")
    print(f"till PIN: {'set' if person.pin_hash else 'never set'}")
    print(f"reason:   {reason}")

    if open_now:
        sys.exit("\nShe has a drawer that is not closed. Close and count it at "
                 "the shop she is leaving before moving her, or the cash-up "
                 "belongs to a branch she is no longer in.")
    if not write:
        print("\nNothing written. Pass --write to move her.")
        return 0

    #: The move is signed by the administrator, not by her: she did not decide
    #: it, and a history that says she moved herself answers nobody's question.
    actor = (db.query(User)
             .filter(User.pharmacy_id == person.pharmacy_id,
                     User.role == "admin").order_by(User.id).first()) or person
    try:
        move = placement.place(db, person, branch_id, actor=actor,
                               reason=reason)
    except placement.PlacementError as exc:
        sys.exit(f"\n{exc}")
    db.commit()

    fresh = auth.find_by_username(db, username)
    landed = db.get(Branch, fresh.branch_id) if fresh.branch_id else None
    print(f"\nmoved #{fresh.id} to {landed.name if landed else 'no branch'} "
          f"(transfer #{move.id}, signed by {actor.username}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
