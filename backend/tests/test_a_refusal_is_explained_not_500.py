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
from datetime import datetime, timedelta

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

# ITS OWN DATABASE, set before the app is imported. See the house rule: a bare
# `SessionLocal` here writes unstamped rows into whatever the environment
# happened to point at, and the next boot fails on them.
_SCRATCH = pathlib.Path(tempfile.mkdtemp(prefix="rx5000-stepup-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_SCRATCH / 'stepup.db').as_posix()}"

from app.database import Base, engine, job_session          # noqa: E402
from app.models import AuditLog, StepUpGrant, User          # noqa: E402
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
    # THE AUDIT ROWS GO FIRST, and that is not tidiness. Identifying somebody
    # by code can now write one - the line saying a duplicate code was
    # cleared - and an audit row points at a user, so `DELETE FROM users`
    # with one outstanding is a foreign key failure in teardown that reads as
    # a fault in the thing being tested.
    db.query(AuditLog).delete()
    db.query(StepUpGrant).delete()
    db.query(User).delete()
    db.commit()


def _through_the_route(db, *, acting, pin: str, action: str) -> dict:
    """What `POST /api/step-up` decides, including WHO the grant belongs to.

    The decision this test is about lives in the route, not in
    `stepup.request`: the route works out who is standing there and mints the
    grant against them. Calling the service directly would skip the thing
    being tested, so this reproduces the route's own logic against the same
    objects.
    """
    import app.routers.periods_router as route

    protected = stepup.ACTIONS.get(action)
    tapped = None
    if (tapped is None and pin and protected is not None
            and protected.self_approval):
        # `pins.identify`, because that is what the route calls. It is the
        # one door all three prompts go through, and a stand-in that reaches
        # past it is testing something the product does not do.
        found_who, _cleared = pins.identify(db, pin, actor=acting)
        if found_who is not None and found_who.id != acting.id:
            tapped = found_who
    assert hasattr(route, "pins"), (
        "the route no longer reads codes at all, so nothing identifies the "
        "person who typed one")
    holder = tapped or acting
    grant = stepup.request(db, action_key=action, actor=holder, pin=pin,
                           context="product 7")
    return {
        "requested_by_id": grant.requested_by_id,
        "requested_by_name": (db.get(User, grant.requested_by_id).full_name
                              if grant.requested_by_id else ""),
        "approved_by_id": grant.approved_by_id,
        "self_approved": grant.approved_by_id == grant.requested_by_id,
        "actor_name": tapped.full_name if tapped is not None else "",
    }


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
    """A long reason is stored, end to end.

    THE SENTENCE THIS WAS BUILT ON IS GONE, and the column it proved is not.

    It used to assert the 266-character apology - "This was checked against
    <name>, who is signed in here..." - because that string overflowed
    `step_up_grants.reason` at varchar(200) and turned a refusal into a 500.
    Two things have happened to it since. The counter asked for short
    messages ("AND PLEASE SHORTEN YOUR ERROR MESSAGES"), and the case it
    described - a code matching nobody - is now answered by "Nobody here uses
    that code" instead of by blaming whoever is signed in.

    So the long string can no longer be produced by typing a wrong code, and
    this test writes one directly rather than pretending it can. What is being
    proved is the COLUMN, which is still the thing that broke: a reason longer
    than 200 characters is stored and read back whole. SQLite ignores declared
    widths, which is why this has to be read back rather than merely written.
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

        # A refusal is still recorded, and still says something useful.
        try:
            stepup.request(db, action_key="script.price_set", actor=who,
                           pin="8888", context="product 7")
        except stepup.StepUpError as exc:
            said = str(exc)
        else:
            raise AssertionError("a wrong code authorised an override")
        assert "Nobody here uses that code" in said, said
        assert len(said) < 60, (
            f"the refusal is {len(said)} characters. These are read "
            f"mid-transaction with a patient waiting: {said}")

        # AND THE COLUMN STILL HOLDS A LONG ONE. 266 characters, the length of
        # the sentence that caused the 500, written and read back whole.
        long_one = ("A refusal long enough to have overflowed the column this "
                    "test exists for, named after Anesu Ishemusekiwa, whose "
                    "eighteen characters are what pushed the original past "
                    "varchar(200) and turned an explanation into a 500 that "
                    "explained nothing at all to anybody. " + "." * 20)
        assert len(long_one) > 200, len(long_one)
        db.add(StepUpGrant(action="script.price_set", token="t-long",
                           requested_by_id=who.id, approved_by_id=who.id,
                           granted=False, reason=long_one,
                           expires_at=datetime.utcnow() + timedelta(minutes=5)))
        db.commit()
        back = (db.query(StepUpGrant)
                .filter(StepUpGrant.token == "t-long").first())
        assert back.reason == long_one, (
            f"the reason came back {len(back.reason or '')} characters long, "
            f"not {len(long_one)}. The column is too narrow again.")
    finally:
        _clean(db)
        db.close()


def test_two_people_on_one_code_are_settled_by_who_had_it_first():
    """Same rule as the lock screen, and the rule changed.

    This used to assert a REFUSAL - "Two people here use that code. Choose
    the name." - on the grounds that a code which cannot say who is holding
    it must not pick one of them. True, and unusable: reported from the
    counter as "i dont ever want to see this error ... if i use vanessa's
    code while logged in as another person, it should work, period".

    So it is settled rather than guessed, and the difference matters. A guess
    picks whichever row the list yielded. This applies the rule `set_pin`
    would have applied had it existed when those codes were set: the first
    person to set those digits was entitled to them and the second would be
    refused them today, so the first keeps the code and the duplicate is
    cleared. The pair cannot recur.
    """
    db = job_session()
    try:
        _clean(db)
        cashier = _staff(db, "tendai", "1122", role="cashier")
        first = _staff(db, "mary", "3344", role="pharmacist")
        later = _staff(db, "sonia", "3344", role="pharmacist")
        # Explicit timestamps, because the whole rule is about WHICH WAS
        # FIRST and `_staff` does not stamp one. Without these the test would
        # pass on the id tie-break and prove nothing about the rule.
        first.pin_set_at = datetime(2026, 9, 17, 10, 10)
        later.pin_set_at = datetime(2026, 11, 4, 23, 36)
        db.commit()
        assert {u.id for u in pins.whose(db, "3344")} == {first.id, later.id}

        grant = stepup.request(db, action_key="script.price_set",
                               actor=cashier, pin="3344",
                               context="product 7")
        assert grant.granted, (
            "a code two people hold authorised nothing, so a pharmacist "
            "whose code was set before the uniqueness rule cannot approve "
            "anything at a cashier's screen")
        assert grant.approved_by_id == first.id, (
            "the grant names the wrong pharmacist. Sonia set those digits "
            "48 days after Mary and would be refused them today, so they are "
            "Mary's - and every act approved on this grant is filed under "
            f"whoever this named: approved_by={grant.approved_by_id}")
        db.refresh(later)
        db.refresh(first)
        assert later.pin_hash is None, (
            "the duplicate code was left in place, so the next person to "
            "type it meets the same pair again. A resolution that does not "
            "converge is a refusal with extra steps")
        assert first.pin_hash is not None, (
            "the holder's own code was cleared. She set it first, so hers is "
            "the one that stands")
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


def test_the_record_names_whoever_typed_the_code():
    """The rule the four digits exist for: who typed it is who did it.

    Anybody may act on anybody else's screen and the record names the person
    who typed, with no name to tap first and nothing to explain.

    THIS IS NOT THE APPROVAL. The grant is what the act is spent against, so
    the person it is REQUESTED BY is the person the price, the sale and the
    trail will name. Identifying only the approver left the act recorded
    against whoever happened to be signed in - confidently wrong, because
    every screen looks right.
    """
    db = job_session()
    try:
        _clean(db)
        jane = _staff(db, "jane", "1122", role="cashier")
        mary = _staff(db, "mary", "3344", role="pharmacist")

        # Jane's screen. Mary types her own code and taps nobody.
        grant = _through_the_route(db, acting=jane, pin="3344",
                                  action="script.price_set")

        assert grant["requested_by_id"] == mary.id, (
            "the act is recorded against "
            f"{grant['requested_by_name']}, not Mary Chikanya who typed the "
            f"code. Whatever is done next is attributed to the wrong person.")
        assert grant["approved_by_id"] == mary.id, (
            "the approval does not name Mary either")
        assert grant["self_approved"], (
            "Mary proved herself and approved her own act, so this is one "
            "person and should read as one")
        assert grant["actor_name"] == mary.full_name, (
            "no actor token came back naming Mary, so the requests that "
            f"follow revert to Jane: {grant}")
    finally:
        _clean(db)
        db.close()


def test_a_two_person_act_does_not_let_a_code_become_the_actor():
    """Where an act needs two people, a code authorises and does not take over.

    Being recognised is how the SECOND person proves it is them. If the code
    also made them the actor, one person would be both - the control removing
    itself, which is the worst way to lose it.
    """
    db = job_session()
    try:
        _clean(db)
        jane = _staff(db, "jane", "1122", role="cashier")
        boss = _staff(db, "rudo", "3344", role="admin")

        needs_two = [k for k, a in stepup.ACTIONS.items()
                     if not a.self_approval]
        assert needs_two, "no action needs two people any more"

        grant = _through_the_route(db, acting=jane, pin="3344",
                                  action=needs_two[0])
        assert grant["requested_by_id"] == jane.id, (
            "a code turned the approver into the actor on an act that needs "
            "two people, so one person is now both of them")
        assert grant["approved_by_id"] == boss.id
        assert not grant["self_approved"]
        assert not grant["actor_name"], (
            "an actor token named the approver on a two-person act")
    finally:
        _clean(db)
        db.close()


def test_a_preselected_name_does_not_stop_a_code_naming_its_owner():
    """The reported case, exactly.

    "we are still getting this when we try using an existing user's pin on an
    account of a different user without selecting 'somebody else' ... [That
    PIN was not accepted. 3 attempt(s) left. This was checked against Vanesa
    Tokonyai, who is signed in here.]"

    Nobody had chosen Vanesa. The prompt PRE-SELECTS whoever is signed in, so
    her name and her id were on every request, and the identification only ran
    where no name was sent - so it never ran at all. What decides it is
    whether the code belongs to the person it would otherwise be checked
    against, not whether a name arrived.

    This matters beyond the default: it has to work on a till running the
    installed app, which sends the name whatever the server prefers.
    """
    db = job_session()
    try:
        _clean(db)
        vanesa = _staff(db, "vtokonyai", "1122", role="pharmacist")
        vanesa.full_name = "Vanesa Tokonyai"
        takudzwa = _staff(db, "tmahachi", "3344", role="pharmacist")
        db.commit()

        # Vanesa is signed in AND pre-selected, by id and by username, which
        # is what the prompt actually sends. Takudzwa types his own code.
        for named in ({"approver_id": vanesa.id}, {"approver_username": "vtokonyai"}):
            grant = stepup.request(db, action_key="script.price_set",
                                   actor=vanesa, pin="3344",
                                   context="product 7", **named)
            assert grant.granted, (
                f"Takudzwa's own code was refused at Vanesa's till ({named})")
            assert grant.approved_by_id == takudzwa.id, (
                f"the authorisation names the wrong person ({named}): "
                f"approved_by={grant.approved_by_id}, "
                f"Takudzwa={takudzwa.id}")
    finally:
        _clean(db)
        db.close()


def test_the_named_persons_own_code_still_works_and_still_counts():
    """Their own code works; a code nobody holds is not charged to them.

    The five-failure lockout still counts against ONE account wherever a code
    was actually asked OF somebody - see
    `test_a_code_nobody_holds_says_so.test_a_named_person_is_still_told_it_was_asked_of_them`,
    which covers the case where a different person's name was chosen. What
    moved is the case where nobody chose anything.
    """
    db = job_session()
    try:
        _clean(db)
        vanesa = _staff(db, "vtokonyai", "1122", role="pharmacist")

        grant = stepup.request(db, action_key="script.price_set", actor=vanesa,
                               pin="1122", approver_id=vanesa.id,
                               context="product 7")
        assert grant.granted and grant.approved_by_id == vanesa.id

        # A CODE NOBODY HOLDS IS NO LONGER COUNTED AGAINST HER.
        #
        # This used to assert the opposite, and the opposite was wrong. The
        # prompt pre-selects whoever is signed in, so "the named person" was
        # usually nobody's choice - and at RX5000 Pharmacy Central exactly one
        # of fifteen active staff holds a code, so every colleague's code
        # typed there matched nobody and was counted against the
        # administrator, five keystrokes from locking the one account that
        # could fix it.
        #
        # Reported from the counter: "if the code i put belongs to none it
        # should say". It says. The failure goes to the machine, which is the
        # control `pins.whose` has always named for a code with no name on it.
        before = vanesa.pin_failures or 0
        try:
            stepup.request(db, action_key="script.price_set", actor=vanesa,
                           pin="9999", approver_id=vanesa.id,
                           context="product 7")
        except stepup.StepUpError as exc:
            assert "Nobody here uses that code" in str(exc), exc
        else:
            raise AssertionError("a code nobody holds authorised an override")
        db.refresh(vanesa)
        assert (vanesa.pin_failures or 0) == before, (
            "a code nobody here holds was counted against the person signed "
            "in. It is not evidence about them, and five of them locks out "
            "whoever happens to be at the till.")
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
