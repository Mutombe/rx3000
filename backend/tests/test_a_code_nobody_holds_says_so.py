"""Four digits are answered by whose they are, not by who is standing there.

WHAT HAPPENED.

The authorisation prompt pre-selects whoever is signed in. A colleague typing
their OWN code at somebody else's till was answered:

    That PIN was not accepted. 4 attempt(s) left. This was checked against
    System Administrator, who is signed in here. If somebody else is
    authorising this, choose their name first - their own code works on any
    till.

Three things wrong with that sentence, and all three were the same cause. It
named the wrong person, it spent one of THAT person's five attempts, and it
told somebody with a perfectly good code that their code was bad.

The cause: when the digits matched nobody, `approver` was left as the
pre-selected signed-in person and the ordinary check ran against them.

AND IT IS NOT AN EDGE CASE. Measured on production, 18 November 2026: at
RX5000 Pharmacy Central exactly ONE of fifteen active staff holds a code, and
it is `admin`. So every colleague's code typed at that till matched nobody and
landed in that branch.

WHAT IS PROVED HERE, the three answers four digits can have:

  1. they belong to somebody else here       -> that person authorises it, and
                                                the grant is recorded in their
                                                name
  2. they belong to nobody here              -> it says so, and says what to do
                                                about it
  3. a name was genuinely chosen and the code
     is not theirs                           -> refused against THAT person,
                                                with their own attempt count,
                                                because the naming is what
                                                pointed the lockout

And that an unknown code spends nobody's personal attempts: the count goes to
the machine, which is what `pins.whose` has always said the control is.
"""
import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

_DB = pathlib.Path(tempfile.gettempdir()) / "rx5000_codes_test.db"
if _DB.exists():
    _DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_DB.as_posix()}"

from app import models, tenancy                                # noqa: E402
from app.database import Base, SessionLocal, engine            # noqa: E402
from app.services import pins, stepup                          # noqa: E402
from app.tenancy import set_current_pharmacy                   # noqa: E402

Base.metadata.create_all(bind=engine)
set_current_pharmacy(1)

#: An action a manager may approve and anybody may approve for themselves, so
#: these tests are about the CODE and not about the approval policy.
ACTION = "test.code_identification"
stepup.register(stepup.Action(
    key=ACTION, name="A test action",
    why="So these tests are about the code, not the policy.",
    approvers=("admin", "manager", "pharmacist"),
    self_approval=True))


def _world():
    db = SessionLocal()
    tenancy.stamp(db)
    if not db.get(models.Pharmacy, 1):
        db.add(models.Pharmacy(id=1, name="Test"))
        db.commit()
        for uid, name, role in ((1, "The Administrator", "admin"),
                                (2, "A Pharmacist", "pharmacist"),
                                (3, "Nobody With A Code", "cashier")):
            db.add(models.User(id=uid, username=f"u{uid}", password_hash="x",
                               full_name=name, role=role, pharmacy_id=1))
            db.commit()
        # Only two of the three hold a code, which is the shape production is
        # actually in. Not 1111 or 2222: `set_pin` refuses a repeated or
        # sequential code, and it is right to.
        pins.set_pin(db, db.get(models.User, 1), "4729")
        pins.set_pin(db, db.get(models.User, 2), "5186")
        db.commit()
    return db


def _ask(db, actor, pin, approver_username=""):
    return stepup.request(db, action_key=ACTION, actor=actor, pin=pin,
                          approver_username=approver_username)


def test_a_colleagues_code_authorises_in_their_own_name():
    """The code says who, and the grant is recorded against them."""
    db = _world()
    try:
        admin = db.get(models.User, 1)
        grant = _ask(db, admin, "5186")          # the pharmacist's code
        assert grant.approved_by_id == 2, grant.approved_by_id
        assert grant.requested_by_id == 1, grant.requested_by_id
    finally:
        db.close()


def test_a_code_nobody_holds_says_nobody_holds_it():
    db = _world()
    try:
        admin = db.get(models.User, 1)
        try:
            _ask(db, admin, "9999")
            assert False, "an unknown code was accepted"
        except stepup.StepUpError as exc:
            said = str(exc)
        assert "Nobody here uses that code" in said, said
        # AND IT DOES NOT NAME THE PERSON SIGNED IN. That sentence is the
        # whole complaint.
        assert "Checked against you" not in said, said
        assert "The Administrator" not in said, said
        assert "attempt(s) left" not in said, said
    finally:
        db.close()


def test_an_unknown_code_spends_nobodys_attempts():
    """Five wrong guesses must not lock out whoever happens to be signed in."""
    db = _world()
    try:
        admin = db.get(models.User, 1)
        for digits in ("9001", "9002", "9003", "9004", "9005", "9006"):
            try:
                _ask(db, admin, digits)
            except stepup.StepUpError:
                pass
        db.refresh(admin)
        assert (admin.pin_failures or 0) == 0, admin.pin_failures
        assert admin.pin_locked_until is None, admin.pin_locked_until
        # And their own code still works afterwards.
        grant = _ask(db, admin, "4729")
        assert grant.approved_by_id == 1
    finally:
        db.close()


def test_a_named_person_is_still_told_it_was_asked_of_them():
    """Where a name WAS chosen, the old sentence is right and stays."""
    db = _world()
    try:
        admin = db.get(models.User, 1)
        try:
            _ask(db, admin, "9999", approver_username="u2")
            assert False, "a wrong code was accepted against a named person"
        except stepup.StepUpError as exc:
            said = str(exc)
        assert "not accepted" in said.lower(), said
        db.refresh(db.get(models.User, 2))
        # The attempt is counted where the naming pointed.
        assert (db.get(models.User, 2).pin_failures or 0) == 1
    finally:
        db.close()


def test_your_own_code_still_works():
    db = _world()
    try:
        admin = db.get(models.User, 1)
        grant = _ask(db, admin, "4729")
        assert grant.approved_by_id == 1, grant.approved_by_id
    finally:
        db.close()


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok    {name}")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"FAIL  {name}\n        {exc}")
    print("all passed" if not failed else f"{failed} failed")
    sys.exit(1 if failed else 0)
