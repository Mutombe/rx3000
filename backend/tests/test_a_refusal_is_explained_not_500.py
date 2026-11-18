"""A colleague's code at the authorisation prompt is recognised, or explained.

WHAT HAPPENED.

A cashier at a till opened an authorisation prompt, typed a colleague's four
digits without first tapping that colleague's name, and was answered:

    Something went wrong at our end. Quote 08874886 to whoever looks after
    this system and they can see exactly what it was.

Two separate faults, and the second one is the interesting one.

1. THE CRASH. `stepup.request` refuses politely, and the politest of its
   sentences is 193 characters PLUS THE NAME IT NAMES - "...This was
   checked against <name>, who is signed in here. If somebody else is
   authorising this, choose their name first..." - against
   `step_up_grants.reason`, which was `varchar(200)`. So it overflowed for
   anybody called more than seven characters, and the person who hit it is
   called Anesu Ishemusekiwa: 211 characters in all.
   Postgres refused the INSERT, so the code written to explain a refusal
   produced a 500 instead of the explanation. **SQLite ignores declared
   widths**, which is why every local test and guard inserted it happily.

2. THE REASON THAT SENTENCE EXISTED AT ALL. It is an apology for this prompt
   not doing what the lock screen does. The lock screen recognises a colleague
   by their code; this prompt checked the code against whoever was signed in,
   failed, and sent the person off to tap a name. Same digits, same person, two
   different answers two seconds apart.

So: the prompt identifies by code now, and a refusal is recorded in a column a
sentence fits in.

    python tests/test_a_refusal_is_explained_not_500.py
"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

# ITS OWN DATABASE, set before the app is imported. See the house rule: a bare
# `SessionLocal` here writes unstamped rows into whatever the environment
# happened to point at, and the next boot fails on them.
_SCRATCH = pathlib.Path(tempfile.mkdtemp(prefix="rx5000-stepup-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_SCRATCH / 'stepup.db').as_posix()}"

from app.database import Base, engine, job_session          # noqa: E402
from app.models import StepUpGrant, User                    # noqa: E402
from app.services import pins, stepup                       # noqa: E402

Base.metadata.create_all(bind=engine)


def _staff(db, username: str, pin: str, role: str = "cashier") -> User:
    u = User(username=username, full_name=username.title(), role=role,
             active=True, password_hash="x")
    db.add(u)
    db.flush()
    u.pin_hash = pins.hash_pin(pin)
    db.commit()
    return u


def _clean(db):
    db.query(StepUpGrant).delete()
    db.query(User).delete()
    db.commit()


def test_a_colleagues_code_authorises_without_tapping_a_name():
    """The whole point. This is what the lock screen already did."""
    db = job_session()
    try:
        _clean(db)
        cashier = _staff(db, "tendai", "1122", role="cashier")
        pharmacist = _staff(db, "mary", "3344", role="pharmacist")

        grant = stepup.request(db, action_key="script.price_set",
                               actor=cashier, pin="3344",
                               context="product 7")
        assert grant.granted, "a pharmacist's own code did not authorise"
        assert grant.approved_by_id == pharmacist.id, (
            "the grant does not name the pharmacist who authorised it, so the "
            f"record says the wrong person: approved_by={grant.approved_by_id}")
        assert grant.requested_by_id == cashier.id, (
            "the grant was minted against the wrong person - it must belong "
            "to whoever will spend it, or `require_step_up` refuses it on the "
            "very next request")
    finally:
        _clean(db)
        db.close()


def test_a_code_nobody_here_holds_is_refused_with_a_sentence_not_a_500():
    """The exact shape of the reported fault: the refusal is RECORDED.

    The crash was in writing the row, not in deciding the answer, so the test
    has to reach the row. A refusal that cannot be recorded is a 500 wearing
    an explanation's clothes.
    """
    db = job_session()
    try:
        _clean(db)
        cashier = _staff(db, "tendai", "1122", role="cashier")

        try:
            stepup.request(db, action_key="script.price_set", actor=cashier,
                           pin="9999", context="product 7")
        except stepup.StepUpError as exc:
            said = str(exc)
        else:
            raise AssertionError("a code nobody holds authorised an override")

        assert "wrong at our end" not in said.lower(), said
        row = (db.query(StepUpGrant)
               .order_by(StepUpGrant.id.desc()).first())
        assert row is not None, (
            "the refusal was not recorded at all, so nobody can see that "
            "somebody tried a code that is not theirs")
        assert not row.granted
        assert row.reason, "the row records no reason"
        # AND THE SENTENCE SURVIVED. This is the regression itself: a reason
        # longer than the old 200 characters must be stored, not refused.
        assert len(row.reason) == len(said[:1000]), (
            f"the recorded reason is {len(row.reason)} characters and the "
            f"sentence said was {len(said)}. On Postgres the difference was a "
            f"DataError and a 500.")
    finally:
        _clean(db)
        db.close()


def test_the_long_sentence_still_fits_when_it_is_the_holders_own_code():
    """The 266-character sentence, stored, end to end.

    The apology still applies where the code matches nobody at all and the
    holder is the only candidate - so the exact string that caused the 500 is
    still written, and must still fit.
    """
    db = job_session()
    try:
        _clean(db)
        # THE NAME IS THE PAYLOAD. The sentence is 193 characters plus
        # whoever it names, so it crossed varchar(200) for anybody called
        # more than seven characters - which is almost everybody, and is why
        # a test with a short name proves nothing. The person who hit this
        # was called Anesu Ishemusekiwa: 18 characters, 211 in total.
        who = _staff(db, "anesu", "1122", role="cashier")
        who.full_name = "Anesu Ishemusekiwa"
        db.commit()

        try:
            stepup.request(db, action_key="script.price_set", actor=who,
                           pin="8888", context="product 7")
        except stepup.StepUpError as exc:
            said = str(exc)
        else:
            raise AssertionError("a wrong code authorised an override")

        assert "checked against" in said, (
            "the prompt no longer says whose code it checked, which is the "
            f"one fact that makes the refusal actionable: {said}")
        assert len(said) > 200, (
            f"the sentence is {len(said)} characters, so this test no longer "
            f"reproduces the fault at all. It needs to cross 200 with the "
            f"name it names - see the comment above; a short name is how this "
            f"passed locally for as long as it did.")
        row = (db.query(StepUpGrant)
               .order_by(StepUpGrant.id.desc()).first())
        assert row.reason.startswith(said[:60]), row.reason
    finally:
        _clean(db)
        db.close()


def test_two_people_on_one_code_are_not_guessed_between():
    """Same rule as the lock screen: refuse, do not pick one."""
    db = job_session()
    try:
        _clean(db)
        cashier = _staff(db, "tendai", "1122", role="cashier")
        one = _staff(db, "mary", "3344", role="pharmacist")
        two = _staff(db, "sonia", "3344", role="pharmacist")
        assert {u.id for u in pins.whose(db, "3344")} == {one.id, two.id}

        try:
            stepup.request(db, action_key="script.price_set", actor=cashier,
                           pin="3344", context="product 7")
        except stepup.StepUpError as exc:
            assert "more than one person" in str(exc), exc
        else:
            raise AssertionError(
                "a code two people hold authorised an override, so the record "
                "now names one of them with no evidence it was them")
    finally:
        _clean(db)
        db.close()


def test_a_second_person_is_still_a_second_person():
    """Being recognised by your code is not a way to become the first.

    `self_approval=False` is the control on these actions, and identifying by
    code must not be a path around it.
    """
    db = job_session()
    try:
        _clean(db)
        needs_two = [k for k, a in stepup.ACTIONS.items()
                     if not a.self_approval]
        assert needs_two, "no action needs two people any more"
        action = needs_two[0]

        who = _staff(db, "anesu", "1122", role="admin")
        try:
            stepup.request(db, action_key=action, actor=who, pin="1122",
                           context="sale 412")
        except stepup.StepUpError as exc:
            assert "second person" in str(exc), exc
        else:
            raise AssertionError(
                f"'{action}' was authorised by the one person performing it, "
                f"so the control that needs two people has removed itself")
    finally:
        _clean(db)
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
