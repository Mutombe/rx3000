"""Every fingerprint case NH263 describe, and what each one needs. ONE TABLE.

WHY THIS FILE IS A TABLE AND NOT A LIST OF TESTS

The fingerprint question has two halves and they were decided in different
places. The beneficiary's half - enrolled, not enrolled, no readable prints, a
child, a print taken an hour ago - comes from the member lookup. The funder's
half - whether this provider may send their bypass at all, and whether the
linking rule is approved - comes from the funder row. A claim is refused when
the two halves disagree, and the disagreement is invisible on every screen:
claim CLM261000038 on 25 October 2026 was refused by First Mutual Health for
carrying an override, and their reply had accepted the medicine, the member,
the money and the provider.

So every combination is written out and asserted, because the cases nobody
thought about are exactly the ones that reach a counter with a patient at it.

WHAT THE SPEC SAYS, SECTION BY SECTION

  6.3.1  Biometric signed claim - "the default claim submission process that
         requires a biometric signature on each claim submitted".
  6.3.2  BioBypass - "WRKFW - Workflow due to retrospective billing. Must not
         be allowed by default and should only be enabled for specific
         providers." This product sent it on every print-less claim.
  6.3.3  BioLink, three cases, each "submitted as-is without needing to send a
         biometric object": the funder has approved the 12/24/36 hour linking
         rule and a verification arrived inside it; the beneficiary is
         registered as having no readable fingerprints; the beneficiary is a
         child less than 7 years old - which their own platform contradicts,
         answering NX1230 "under 6 years old" and agreeing with their 4.1
         below rather than with this sentence.
  4      Order of operations: "ENROL once per beneficiary, then for every
         claim event call VERIFY" - so an unenrolled member at a funder that
         refuses the bypass is enrolled, not bypassed and not turned away.
  4.1    Six records minimum; children under 6 are not enrolled and the
         guardian overrides THAT transaction, which is the enrolment call and
         not the claim; adults over 55 may be excluded for worn prints.
  t.14   bioEnrolmentStatus is Y / N / A - enrolled, not enrolled, amputee.
"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile
from datetime import date, datetime, timedelta

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

_SCRATCH = pathlib.Path(tempfile.mkdtemp(prefix="rx5000-modes-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_SCRATCH / 'modes.db').as_posix()}"

from app.database import Base, engine, job_session          # noqa: E402
from app.models import BiometricVerification, Funder        # noqa: E402
from app.services import biometric_mode                     # noqa: E402

Base.metadata.create_all(bind=engine)


class Fund:
    """A funder row's two relevant facts, without a database round trip."""

    def __init__(self, *, accepts_override=True, override_enabled=False,
                 linking_hours=24, name="Testwell Health",
                 funder_id="TESTWELL"):
        self.name = name
        self.funder_id = funder_id
        self.accepts_override = accepts_override
        # NOT ENABLED IS THE DEFAULT HERE TOO, which is the point: their
        # 6.3.2 says the bypass "should only be enabled for specific
        # providers", so a stub funder nobody has said anything about must
        # behave like a fund nobody has said anything about.
        self.override_enabled = override_enabled
        self.linking_hours = linking_hours


def ask(db, *, fund, state="UNKNOWN", born=None, member="MEM1", suffix="01"):
    return biometric_mode.decide(
        db, funder=fund, member_number=member, dependent_code=suffix,
        enrolment={"state": state}, date_of_birth=born)


#: (what the case is, the beneficiary's state, the funder's facts, the mode,
#:  and the words that must be in the sentence a counter reads)
#:
#: `born` is a date of birth where the case is about age.
TABLE = [
    # ---- no funder at all -------------------------------------------------
    ("a sale with no funder behind it", None, None, "none", "no print"),

    # ---- 6.3.3, the three as-is cases -------------------------------------
    ("their register says no readable prints", "NO_READABLE_PRINTS",
     {}, "link", "no readable"),
    ("no readable prints, and the funder refuses bypasses too",
     "NO_READABLE_PRINTS", {"accepts_override": False}, "link", "no readable"),
    ("a child under their age bar", "UNKNOWN", {"born": "child"}, "link",
     "child"),
    ("a child under the bar at a funder that refuses bypasses", "NOT_ENROLLED",
     {"born": "child", "accepts_override": False}, "link", "child"),

    # ---- 6.3.1, the default ----------------------------------------------
    ("the member is enrolled", "ENROLLED", {}, "sign", "fingerprint"),
    ("the member is enrolled and the funder refuses bypasses", "ENROLLED",
     {"accepts_override": False}, "sign", "fingerprint"),
    ("the funder said nothing about enrolment", "UNKNOWN", {}, "sign",
     "did not say"),
    ("nothing said, and the funder refuses bypasses", "UNKNOWN",
     {"accepts_override": False}, "sign", "did not say"),

    # ---- 6.3.2, which is not a default -----------------------------------
    # ENROLLING BEATS BYPASSING, AND THIS CASE CHANGED ON 19 NOVEMBER 2026.
    #
    # It expected `bypass`, and that was right while `override_enabled` was
    # false on all 76 funds and the branch was unreachable. The switch is now
    # on for the 74 that record `accepts_override`, and left as it was that
    # would have diverted EVERY not-enrolled member from "enrol them" to "send
    # it without a print" - worse in every direction. WRKFW is retrospective
    # billing by their own 6.3, First Mutual Health refused it outright with
    # code 143, and an enrolled print signs this claim and every later one.
    #
    # The bypass is a route for somebody who CANNOT enrol - their 3.3 `A`,
    # "Amputee (no readable prints)", two cases below - never a shortcut past
    # somebody who simply has not. A counter with no reader is unaffected: the
    # claim works its own `bypass_reason` out in `claim_switch.route`, so it
    # still goes without a print. What changed is the sentence on the screen.
    ("not enrolled, and this provider may bypass", "NOT_ENROLLED",
     {"override_enabled": True}, "enrol", "Enrol the member"),
    ("not enrolled, and the funder refuses bypasses", "NOT_ENROLLED",
     {"accepts_override": False}, "enrol", "Enrol the member"),
    # THE CASE THIS PRODUCT USED TO GET WRONG, AND THE COMMONEST ONE: a fund
    # that has never refused a bypass and has never allowed one either.
    # Silence was read as permission and every print-less claim went out with
    # an override, which is the default their 6.3.2 forbids.
    # The sentence changed with the rule above: a fund that records accepting
    # an override genuinely would take the claim, whether or not our own
    # switch is on, and saying so is the honest half of telling a dispenser to
    # enrol anyway.
    ("not enrolled, and nobody has enabled a bypass here", "NOT_ENROLLED",
     {}, "enrol", "would take a claim without one"),
    ("not enrolled, enabled here, but the funder later refused one",
     "NOT_ENROLLED", {"override_enabled": True, "accepts_override": False},
     "enrol", "do not accept a claim that bypasses one"),
]


def _born(kind):
    if kind == "child":
        return date.today() - timedelta(days=365 * 4)
    return None


def _birthday(bar):
    """The date a beneficiary born today turns `bar`, by the calendar.

    NOT `round(365.25 * bar)` DAYS AGO, which is what the boundary test used
    to do. That expression lands a day short of the seventh birthday and
    exactly ON the sixth, so when the bar moved from seven to six the test
    quietly started asserting the wrong side of its own boundary - it read a
    beneficiary who is exactly six as the one who should still be a child.
    Leap days are not evenly spread and a bar is a birthday, so this counts
    in years and lets the calendar place the day.
    """
    today = date.today()
    try:
        return today.replace(year=today.year - bar)
    except ValueError:
        # 29 February, in a year that has no 29th. Their platform reads a
        # date of birth, so the 28th is the day that beneficiary has.
        return today.replace(year=today.year - bar, day=28)


def test_every_case_resolves_to_one_mode_and_says_why():
    db = job_session()
    failures = []
    try:
        for case, state, facts, mode, words in TABLE:
            if facts is None:
                fund = None
            else:
                facts = dict(facts)
                born = _born(facts.pop("born", None))
                fund = Fund(**facts)
            got = ask(db, fund=fund, state=state or "UNKNOWN",
                      born=born if facts is not None else None)
            if got["mode"] != mode:
                failures.append(f"{case}: wanted {mode}, got {got['mode']}")
            elif words.lower() not in (got["why"] or "").lower():
                failures.append(
                    f"{case}: the sentence does not say {words!r}: "
                    f"{got['why']}")
            else:
                print(f"  ok   {case}  ->  {got['mode']}")
        assert not failures, "\n     " + "\n     ".join(failures)
    finally:
        db.close()


def test_a_bypass_mode_always_carries_a_reason_and_the_others_never_do():
    """Their 4.2 field 4 makes the reason required when bypassing.

    And the converse matters as much: a reason on a claim that is not being
    bypassed is a sentence a funder reads about a verification that was not
    waived.
    """
    db = job_session()
    try:
        for _case, state, facts, mode, _words in TABLE:
            if facts is None:
                continue
            facts = dict(facts)
            born = _born(facts.pop("born", None))
            got = ask(db, fund=Fund(**facts), state=state or "UNKNOWN",
                      born=born)
            if mode == "bypass":
                assert got["bypass_reason"], f"{mode} carried no reason"
                assert len(got["bypass_reason"]) <= 40, got["bypass_reason"]
            else:
                assert not got["bypass_reason"], (
                    f"{mode} carried a bypass reason: {got['bypass_reason']}")
    finally:
        db.close()


def test_the_linking_rule_is_the_funders_and_zero_means_it_does_not_apply():
    """6.3.3: "if the funder has approved the 12/24/36 Hour Linking Rule".

    A verification two hours old links at a funder with a 24-hour rule, does
    not link at one with no approved rule, and does not link at one whose
    window has passed.
    """
    db = job_session()
    try:
        db.add(BiometricVerification(
            member_number="MEM9", dependant_suffix="01",
            funder_id="TESTWELL", verified_at=datetime.utcnow()
            - timedelta(hours=2)))
        db.commit()

        def mode(hours):
            return ask(db, fund=Fund(linking_hours=hours), state="ENROLLED",
                       member="MEM9")["mode"]

        assert mode(24) == "link", "a two-hour-old print did not link at 24"
        assert mode(36) == "link", "nor at 36"
        assert mode(12) == "link", "nor at 12"
        assert mode(1) == "sign", (
            "a print older than the funder's window linked anyway")
        assert mode(0) == "sign", (
            "a funder with no approved linking rule linked anyway")
        # AND NOTHING RECORDED IS NOT THE MIDDLE WINDOW. A funder whose
        # column was never written is a funder nobody has asked, and this
        # read `LINK_WINDOW_HOURS` for it, which is how sixty-nine routes
        # came to link on nobody's authority.
        assert mode(None) == "sign", (
            "a funder with nothing recorded was given a 24-hour window")
    finally:
        db.query(BiometricVerification).delete()
        db.commit()
        db.close()


def test_the_default_for_a_funder_row_that_predates_these_columns():
    """An old row has neither column, and the safe reading of that is no.

    IT USED TO BE YES. The `getattr` default was True and this test asserted
    the bypass, which made a row that predates the column behave like a fund
    that had granted something it was never asked. Their 6.3.2 says the
    opposite - "must not be allowed by default and should only be enabled for
    specific providers" - so an absent column now reads as not enabled, and a
    fund whose own answer allowed a bypass has that written down.

    THE WINDOW GOES THE SAME WAY, HAVING NOT. This read "24 hours is a
    linking rule that only ever applies where a verification actually exists,
    so defaulting it costs nothing", and that was the mistake stated as the
    reason for it. A verification exists after every signed claim, so the
    default applied constantly: the next dispensing inside a day went up with
    no biometric object, to a funder that had approved no such thing. First
    Mutual answered one NX1233 - "no matching biometric verification on
    record" - forty-six seconds after matching the print themselves.
    """
    class Old:
        name = "Legacy Health"
        funder_id = "LEGACY"

    db = job_session()
    try:
        got = ask(db, fund=Old(), state="NOT_ENROLLED")
        assert got["mode"] == "enrol", got
        assert not got["bypass_reason"], (
            "a row nobody has enabled the bypass for was given a reason to "
            "bypass with")
        assert got["window_hours"] == 0, (
            "a funder row with no window recorded was given one", got)
    finally:
        db.close()


def test_the_bar_itself_is_where_the_decision_turns():
    """A child of four proves the branch; it does not prove the boundary.

    The bar is `CHILD_UNDER` and the comparison is strict, so a beneficiary
    one day short of that birthday is a child and one day past it is not.
    Asserted a day either side because an off-by-one here is either a print
    demanded of a child too young to have been enrolled or an older
    beneficiary's claim sent with no biometric object, and neither is visible
    from the mode name alone.

    Read off the constant on purpose. The bar moved from seven to six once
    their platform said what it was, and a test that wrote the number down
    would have had to be edited to let that correction through - which is how
    a test stops being evidence and starts being a second place to keep the
    same mistake.
    """
    db = job_session()
    try:
        bar = biometric_mode.CHILD_UNDER
        fund = Fund()
        # Born a day after the birthday is a day short of it; born a day
        # before it is a day past.
        a_day_short = _birthday(bar) + timedelta(days=1)
        a_day_past = _birthday(bar) - timedelta(days=1)

        young = ask(db, fund=fund, state="UNKNOWN", born=a_day_short)
        assert young["mode"] == "link", (young["mode"], young["why"])
        assert f"under {bar}" in young["why"], young["why"]

        older = ask(db, fund=fund, state="UNKNOWN", born=a_day_past)
        assert older["mode"] != "link" or "under" not in older["why"], (
            f"a beneficiary past {bar} was still treated as a child: "
            f"{older['mode']}, {older['why']}")
    finally:
        db.close()


def test_a_six_year_old_is_asked_for_a_print_not_claimed_unsigned():
    """The one age their document and their platform disagree about.

    Their 6.3 says a child "less than 7 years old" may be claimed as-is.
    Their platform, answering a claim for a seven-month-old on 25 October
    2026, said "Claim has been allowed without biometrics because the
    beneficiary is under 6 years old" - NX1230, claim CLM261000053. Their own
    4.1 takes the platform's side: an enrolment accepts nobody under six, so a
    six-year-old is a beneficiary they will enrol and will expect a print
    from.

    So a six-year-old must not reach their switch with no biometric object on
    the claim, because that is NX1233 for a child who could have signed it.
    What they get instead is this funder's own answer to an unenrolled member,
    and at a fund nobody has enabled a bypass for that is: enrol them on the
    reader, then take the print.
    """
    db = job_session()
    try:
        born = _birthday(6) - timedelta(days=30)
        got = ask(db, fund=Fund(), state="NOT_ENROLLED", born=born)
        assert got["mode"] == "enrol", (got["mode"], got["why"])
        assert "under" not in got["why"], (
            f"a six-year-old was still read as under their age bar: "
            f"{got['why']}")
    finally:
        db.close()


class Person:
    """A patient row's one relevant fact: what the funder last said about
    their prints. `biometric_enrolment` is written by `member_standing` from
    `bioEnrolmentStatus` in the funder's own reply and by nothing else."""

    def __init__(self, enrolment=""):
        self.biometric_enrolment = enrolment
        self.date_of_birth = None


def test_their_earlier_no_readable_prints_answer_survives_a_silent_lookup():
    """A lookup that says nothing must not un-say what they said before.

    Tasariroona Makasi, 18 November 2026. Her record held
    NO_READABLE_PRINTS, written from First Mutual's own lookup. At the
    counter the lookup came back with nothing, UNKNOWN fell through to the
    6.3.1 default, and the screen asked for a print: two captures at 10:13
    and 10:14, both answered 401 "No match found for biometric" by NH263.

    Honoured only in the silence. A funder who now says ENROLLED has changed
    their mind about this member, and that is theirs to do.
    """
    db = job_session()
    try:
        told = biometric_mode.decide(
            db, funder=Fund(), patient=Person("NO_READABLE_PRINTS"),
            member_number="MEM7", dependent_code="01",
            enrolment={"state": "UNKNOWN"})
        assert told["mode"] == "link", (
            "their own earlier answer about this member's prints was "
            f"ignored, so a print was asked for: {told}")
        assert told["enrolment"] == "NO_READABLE_PRINTS", told

        # Nothing at all on the patient is still the conservative default.
        blank = biometric_mode.decide(
            db, funder=Fund(), patient=Person(""),
            member_number="MEM7", dependent_code="01",
            enrolment={"state": "UNKNOWN"})
        assert blank["mode"] == "sign", blank

        # And a live answer of theirs outranks the stored one, both ways.
        for live in ("ENROLLED", "NOT_ENROLLED"):
            said = biometric_mode.decide(
                db, funder=Fund(), patient=Person("NO_READABLE_PRINTS"),
                member_number="MEM7", dependent_code="01",
                enrolment={"state": live})
            assert said["enrolment"] == live, (
                f"a stored answer overruled their live {live}: {said}")
    finally:
        db.close()


def test_no_readable_prints_at_a_fund_that_can_take_neither_says_so():
    """"The claim goes as it is" is a promise, and it was not always true.

    First Mutual Health (ZWG) is one of two funds of the sixty-one recording
    `accepts_override` false, and its `linking_hours` is nought - as every
    fund's is until somebody records the window that fund approved. So a
    print-less claim has nothing to link to and nothing allowed instead, and
    NH263 answered one 428, code 161, "Claim requires a biometric link".

    The dispenser is owed that BEFORE the supply goes out, because afterwards
    the money is the pharmacy's to chase.
    """
    db = job_session()
    try:
        stuck = biometric_mode.decide(
            db, funder=Fund(accepts_override=False, linking_hours=0),
            patient=Person("NO_READABLE_PRINTS"),
            member_number="MEM8", dependent_code="01",
            enrolment={"state": "NO_READABLE_PRINTS"})
        assert stuck["mode"] == "link", stuck
        assert "likely to be refused" in stuck["why"], (
            "a claim this fund will refuse was described as one that goes "
            f"as it is: {stuck['why']}")
        assert "private sale" in stuck["why"], (
            f"no way out was offered at the counter: {stuck['why']}")

        # A fund that HAS agreed a window keeps the encouraging sentence, so
        # this is read off the fund's own row rather than being a new blanket
        # warning on everybody with unreadable prints.
        fine = biometric_mode.decide(
            db, funder=Fund(accepts_override=False, linking_hours=24),
            patient=Person("NO_READABLE_PRINTS"),
            member_number="MEM8", dependent_code="01",
            enrolment={"state": "NO_READABLE_PRINTS"})
        assert "goes as it is" in fine["why"], fine["why"]
        assert "likely to be refused" not in fine["why"], fine["why"]
    finally:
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
          "\nall passed - every documented case resolves to one mode")
    sys.exit(1 if failures else 0)
