"""A code typed with no name chosen says who is standing at the till.

WHY THIS EXISTS

The till lock asked two questions for one answer: tap your name out of a staff
grid, then type the four digits that identify you anyway. `pins.set_pin` has
refused digits an active colleague already uses since the uniqueness rule went
in, and its own docstring says what that buys - "four digits that belong to
exactly one person can answer 'who is this' as well as 'is this them'" - but
nothing had ever read it.

WHAT MATTERS HERE IS WHAT IS GIVEN UP. The per-account lockout cannot apply to
a code typed with no name: there is no account to count against until it has
matched. So the thing that must be true is that trying a code against the
staff punishes NOBODY - otherwise one mistyped PIN walks down the list and
locks the shop out five keystrokes at a time.
"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

_SCRATCH = pathlib.Path(tempfile.mkdtemp(prefix="rx5000-codes-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_SCRATCH / 'codes.db').as_posix()}"

from app.database import Base, engine, job_session          # noqa: E402
from app.models import User                                 # noqa: E402
from app.services import pins                               # noqa: E402

Base.metadata.create_all(bind=engine)


def _staff(db, username, pin, role="cashier", active=True):
    row = User(username=username, full_name=username.title(), role=role,
               password_hash="x", active=active)
    db.add(row)
    db.commit()
    if pin:
        row.pin_hash = pins.hash_pin(pin)
        db.commit()
    return row


def test_a_code_belonging_to_one_person_names_them():
    db = job_session()
    try:
        jane = _staff(db, "jane", "4817")
        _staff(db, "mary", "5926", role="pharmacist")

        found = pins.whose(db, "4817")
        assert [u.id for u in found] == [jane.id], (
            f"four digits held by one person did not name her: {found}")

        assert pins.whose(db, "0000") == [], (
            "a code nobody holds named somebody")
    finally:
        db.query(User).delete()
        db.commit()
        db.close()


def test_trying_a_code_against_the_staff_punishes_nobody():
    """The whole safety of the identify path.

    A wrong code is not evidence against any particular person, because
    nobody has been named. If this counted, one cashier mistyping their own
    code would spend an attempt off every colleague at once - and five tries
    would lock out the entire shop. The failure belongs to the machine, which
    `terminals.code_refused` already counts.
    """
    db = job_session()
    try:
        jane = _staff(db, "jane", "4817")
        mary = _staff(db, "mary", "5926", role="pharmacist")

        for _ in range(pins.MAX_FAILURES * 3):
            assert pins.whose(db, "1234") == []

        db.refresh(jane)
        db.refresh(mary)
        for who in (jane, mary):
            assert not (who.pin_failures or 0), (
                f"{who.username} was charged "
                f"{who.pin_failures} failure(s) for somebody else's typing")
            assert who.pin_locked_until is None, (
                f"{who.username} was locked out by a code nobody attributed "
                f"to her")
        # And her own code still works, which is the point of the above.
        assert pins.check(db, jane, "4817") is jane
    finally:
        db.query(User).delete()
        db.commit()
        db.close()


def test_two_people_on_the_same_digits_name_neither():
    """Seeded data can do what `set_pin` will not.

    The demonstration tenant issues every visitor the same code on purpose.
    A code held by two people proves somebody is staff and cannot say which,
    so it must return both and let the caller refuse - picking one writes a
    confident wrong name onto every record that follows, which is worse than
    no record because nobody doubts it.
    """
    db = job_session()
    try:
        a = _staff(db, "visitor_one", "2468")
        b = _staff(db, "visitor_two", "2468")
        found = {u.id for u in pins.whose(db, "2468")}
        assert found == {a.id, b.id}, (
            f"shared digits did not come back as an ambiguity: {found}")
    finally:
        db.query(User).delete()
        db.commit()
        db.close()


def test_somebody_who_has_left_is_not_named_by_their_old_code():
    db = job_session()
    try:
        _staff(db, "gone", "7391", active=False)
        assert pins.whose(db, "7391") == [], (
            "a deactivated account was named by its old code")
    finally:
        db.query(User).delete()
        db.commit()
        db.close()


def test_set_pin_still_refuses_digits_a_colleague_uses():
    """The rule that makes a code an identifier at all."""
    db = job_session()
    try:
        _staff(db, "jane", "4817")
        mary = _staff(db, "mary", "", role="pharmacist")
        try:
            pins.set_pin(db, mary, "4817")
        except pins.PinError as exc:
            assert "already uses those four digits" in str(exc), exc
        else:
            raise AssertionError(
                "two people were allowed the same code, so a code can no "
                "longer say who used it")
    finally:
        db.query(User).delete()
        db.commit()
        db.close()


def test_a_demonstration_visitor_is_not_somebody_a_code_can_name():
    """The roster excludes demo visitors, so identifying must too.

    And it is what makes this affordable. On production, 18 November 2026,
    152 accounts held a code at one pharmacy and 72 at another, every one of
    them a demonstration visitor; real staff holding a code were 7, 1 and 1.
    A comparison costs about 35 ms by design, so scanning the raw list would
    have been five seconds of CPU per attempt with a patient waiting - and a
    free way to burn the server's CPU by typing wrong codes.
    """
    db = job_session()
    try:
        jane = _staff(db, "jane", "4817")
        visitor = _staff(db, "visitor", "4817")
        visitor.is_demo = True
        db.commit()

        found = pins.whose(db, "4817")
        assert [u.id for u in found] == [jane.id], (
            "a demonstration visitor was treated as somebody a code could "
            f"name, which the staff list itself would never offer: {found}")
    finally:
        db.query(User).delete()
        db.commit()
        db.close()


def test_a_code_is_not_tried_against_a_crowd():
    """Past the ceiling the question is not asked at all.

    `TooManyToIdentify` rather than a refusal, because nothing was refused
    and no attempt was spent - a till waiting seconds for a code is itself a
    reason people start sharing codes.
    """
    db = job_session()
    try:
        for i in range(pins.MAX_IDENTIFY + 1):
            _staff(db, f"staff{i:03d}", f"{1000 + i:04d}")
        try:
            pins.whose(db, "1000")
        except pins.TooManyToIdentify as exc:
            assert "Tap the name" in str(exc), exc
        else:
            raise AssertionError(
                "a code was tried against more than "
                f"{pins.MAX_IDENTIFY} people, which is seconds of CPU per "
                "attempt and a way to burn the server's")

        # And it is not a PinError, so no caller treats it as a refusal.
        assert not issubclass(pins.TooManyToIdentify, pins.PinError)
    finally:
        db.query(User).delete()
        db.commit()
        db.close()


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"PASS  {name}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL  {name}  {e or 'assertion failed'}")
        except Exception as e:                             # noqa: BLE001
            failures += 1
            print(f"ERROR {name}  {type(e).__name__}: {e}")
    print(f"\n{failures} failed" if failures else
          "\nall passed - a code names its owner and charges nobody else")
    sys.exit(1 if failures else 0)
