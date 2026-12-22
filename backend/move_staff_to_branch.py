"""Move one member of staff to another shop.

    python -E move_staff_to_branch.py <username> <branch_id> "why" [--write]
                                      [--cover-old-branch]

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

AN OPEN DRAWER IS A ROUTE, NOT A WALL

`Shift` is branch-scoped, so a drawer left open at the shop somebody is
leaving becomes UNREACHABLE the moment they are placed elsewhere:
`shifts_router.current_open_shift` runs under the new branch's scope and does
not find it. The cash-up is then owed by a shop the person can no longer see,
and - because the "you already have a drawer open" check cannot see it either
- they can open a second one. That is what the refusal below is protecting.

It is a prediction rather than a rule, so there is a way through it.
`--cover-old-branch` places them at the new shop AND leaves them covering the
old one, which widens `branch_scope.visible_branch_ids` to include it: the
open drawer stays visible and countable, while every NEW row they write goes
to the new shop, because `branches.standing_branch` answers with where they
are PLACED before it looks at what they can see.

The cover is deliberately given no end date. One that expires before the
drawer is counted orphans it again, silently, on a day nobody is watching.
Drop it with `placement.drop_cover` once the count is in.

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
    cover_old = "--cover-old-branch" in sys.argv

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

    if open_now and not cover_old:
        sys.exit(
            f"\n{open_now} drawer(s) are still open at "
            f"{was.name if was else 'the shop being left'}. A shift is "
            f"branch-scoped, so moving them now puts the cash-up out of their "
            f"reach: nobody can count it and they can open a second drawer "
            f"on top of it.\n\nEither count it in first, or pass "
            f"--cover-old-branch to move them and leave them covering "
            f"{was.name if was else 'it'} until the count is in.")
    if open_now and cover_old:
        print(f"\ncover:    {was.name if was else 'the old shop'} stays "
              f"reachable, so the open drawer can still be counted. No end "
              f"date: one that expires before the count orphans it again.")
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
    if cover_old and was is not None:
        placement.add_cover(
            db, person, was.id, actor=actor,
            reason=f"Counting in the drawer left open at {was.name}")
        print(f"cover:    still reaching {was.name} ({was.code}).")
    db.commit()

    fresh = auth.find_by_username(db, username)
    landed = db.get(Branch, fresh.branch_id) if fresh.branch_id else None
    print(f"\nmoved #{fresh.id} to {landed.name if landed else 'no branch'} "
          f"(transfer #{move.id}, signed by {actor.username}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
