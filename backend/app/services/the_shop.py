"""The shop's own session: a till that is signed in as nobody.

WHAT THIS IS FOR

A till used to need a person to sign in before it would do anything, and that
person's session then lasted twelve hours. So every morning somebody typed a
username and a long password into a machine that twelve other people would use
that day, and for the rest of the day the record of who did what said "the
person who signed in at eight".

The incumbent these pharmacies come from has no login at all: a branch licence
is activated once and the machine is then open. That is the thing to match, and
the licence is the wrong way to match it. A licence file is a password with no
name on it - copyable off a disk, silent about which shop it belongs to, and
impossible to withdraw from one machine without re-licensing the estate.

So the machine gets a session of its own instead, and the enrolment in
`services/terminals` is what issues it. One password, typed once, by the person
installing the till. Never again on that machine.

WHAT IT HOLDS, WHICH IS NOTHING

The principal below carries `role = "terminal"`, and that role appears in no
capability's default list and is deliberately absent from `auth.ROLES`. So
`permissions.role_has` answers False for every capability in the product, by
construction rather than by configuration - there is no row anybody could add
on the role matrix to change it, because the matrix only offers the eight real
roles.

That was measured rather than assumed. Of 357 GET routes, 33 sit behind a
capability or a role, and every one of them is back-office: the audit trail,
the user list, the role matrix, the ledger, payables, suppliers, stock
administration, the Pastel export. Not one till read is gated. So a principal
holding nothing can still run a counter - search a product, read a price, pull
up a patient, look at a script - and is refused exactly the 33 reads that
should never have been reachable from a shop floor in the first place.

Every write asks for a code, and the authority for it comes from whoever typed
that code. That is `auth.acting_user` and it already works; this only removes
the person who used to have to be signed in underneath it.

WHY A PERSON'S SESSION WOULD NOT HAVE DONE

The obvious shortcut is to let the session of whoever enrolled the machine be
the machine's session. It is one line and it is the whole hole: an
administrator enrols a till on Monday and that till holds an administrator's
authority until somebody notices. Head office becomes reachable from the shop
floor by doing nothing at all.

The parent has to be the shop, not a person.

WHAT IT GIVES US THAT A PERSON'S SESSION DID NOT

The principal is placed in exactly one branch, so `branch_scope.for_user`
answers with one shop. That turns on a check in `at_the_counter.read_actor`
which is skipped today for anybody whose session sees several branches: a code
belonging to somebody who does not work at this branch is refused here. An
administrator's session saw every branch, so that check never fired on the till
they had signed into.

WHY IT CANNOT BE SIGNED INTO

`password_hash` is a sentinel with no `$` in it, and `auth.verify_password`
splits on `$` inside a `try` that returns False on anything unexpected. So no
string verifies against it, including the sentinel itself. It fails closed, and
it fails closed by the shape of the stored value rather than by a check
somebody has to remember to write.

It holds no PIN either, so it can never be named at a counter: there is no
code to type, which means the machine cannot be made to vouch for itself.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import tenancy
from ..models import Branch, Terminal, User

#: The role the shop's own session carries.
#:
#: Absent from `auth.ROLES` on purpose. `permissions.role_has` resolves a
#: capability by asking whether the role is in that capability's list, so a
#: role that is in none of them holds nothing - and because the role matrix
#: screen iterates `ROLES`, there is no row a pharmacy could add to grant it
#: something by accident.
#:
#: `assistant` was once retired from `ROLES` for exactly this property, and
#: the comment there is worth reading: a role that grants nothing is the worst
#: possible thing to offer somebody in a dropdown. This one is never offered.
#: Granting nothing is the entire job.
ROLE = "terminal"

#: The user type. The fourth kind, beside staff, patient and prescriber.
KIND = "terminal"

#: A stored password that nothing can match. See the module docstring.
NO_PASSWORD = "this-till-has-no-password-and-cannot-be-signed-into"


def username_for(pharmacy_id: int, branch_id: int) -> str:
    """The principal's username.

    `User.username` is unique across the whole deployment rather than per
    pharmacy - `auth.find_by_username` explains why - so the pharmacy has to
    be in the name and not only the branch.
    """
    return f"till.{int(pharmacy_id)}.{int(branch_id)}"


def principal(db: Session, *, pharmacy_id: int, branch_id: int) -> User:
    """The shop's own session for this branch, created on first use.

    One per branch rather than one per terminal, because what it claims is
    "this machine is in this shop" and two tills in one shop make the same
    claim. A per-terminal row would multiply the principals without saying
    anything a per-branch one does not.

    Unscoped on the read for the same reason `get_current_user` is: this is
    called from the enrolment path, where no tenant is in force yet.
    """
    name = username_for(pharmacy_id, branch_id)
    with tenancy.unscoped():
        row = db.query(User).filter(User.username == name).first()
        if row is not None:
            # Re-asserted on every use rather than trusted from creation. If
            # somebody edits the row in the database - gives it a role, turns
            # it into staff, places it in another branch - the next request
            # puts it back. A principal that is supposed to hold nothing is
            # worth checking rather than assuming, because nothing about the
            # request would look wrong if it had been changed.
            changed = False
            for field, want in (("role", ROLE), ("user_type", KIND),
                                ("branch_id", int(branch_id)),
                                ("password_hash", NO_PASSWORD),
                                ("all_branches", False),
                                ("is_platform_admin", False),
                                ("pin_hash", None),
                                ("active", True)):
                if getattr(row, field, None) != want:
                    setattr(row, field, want)
                    changed = True
            if changed:
                db.commit()
            return row

        branch = db.query(Branch).filter(Branch.id == int(branch_id)).first()
        where = (branch.name if branch is not None else "").strip()

        row = User(
            username=name,
            password_hash=NO_PASSWORD,
            # What the audit trail says for a write nobody put a code to. It
            # has to read as a machine and not as a person, or the trail
            # quietly acquires a member of staff called "Southerton" who
            # cannot be spoken to about what they did.
            full_name=(f"{where} till" if where else "A till"),
            role=ROLE,
            user_type=KIND,
            active=True,
            pharmacy_id=int(pharmacy_id),
            branch_id=int(branch_id),
            all_branches=False,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def for_terminal(db: Session, terminal: Terminal) -> User:
    """The shop session a given enrolled machine should hold."""
    return principal(db, pharmacy_id=terminal.pharmacy_id,
                     branch_id=terminal.branch_id)


def is_the_shop(user: User | None) -> bool:
    """Is this session the machine's rather than a person's.

    Asked by anything whose answer differs for the two: the audit basis, the
    sentence a screen shows about who is signed in, and whether a session
    should be given an expiry at all.

    Reads the type rather than the role, because the type is what the record
    IS and the role is only what it may do. A row whose role had been edited
    would still be a till.
    """
    if user is None:
        return False
    return (getattr(user, "user_type", "") or "").strip() == KIND
