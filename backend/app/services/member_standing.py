"""Who the funder says this member is, asked when the patient is chosen.

NH263'S OWN SEQUENCE PUTS THIS FIRST AND WE WERE SKIPPING IT.

Their section 8.2 runs token, member lookup, biometric verify, claim. This
software went straight to the biometric and the claim: opening Pay & dispense
fired one request, `/api/claim-estimate`, which is a reading of this
pharmacy's own tables and never touches their platform. The only member lookup
in the product ran inside claim submission, and only for a patient with no date
of birth on file.

So nobody was asking the one question the funder answers for free and answers
before anything is dispensed: is this membership in force. Tested on 23 October
2026, the membership on the counter's own test script came back TERMINATED -
after the medicine had gone out, under the old order of things, because nothing
had asked.

WHEN IT IS ASKED. The moment a patient is chosen, and again the moment a
private patient is given a card, which is the other way a membership arrives at
a counter. Both are moments where the answer still changes what happens, and
both are before anybody has counted a tablet.

WHAT IT COSTS. One call, against a switch that answers in under ten seconds by
their own section 6.2, while the dispenser is still reading the script. A
failure is never allowed to stop a dispensing: this reports and the counter
carries on, because a funder being unreachable is not a reason to refuse
somebody their medicine.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import nexus_funders
from ..models import Funder, Patient
from . import (biometric_mode, claim_switch, fund_discovery, gateway,
               nexus, nexus_member)

log = logging.getLogger(__name__)

#: Their verdicts ON THE MEMBER, as opposed to a failure to reach them. These
#: are answers, and they are the ones worth stopping for.
THEIR_VERDICT = {"MEMBER_NOT_COVERED", "MEMBER_SUSPENDED"}

#: Refusals that say nothing about the member: the switch was unreachable, the
#: credentials are not in place, this pharmacy is not enabled. A red mark for
#: these would accuse a patient of something their funder never said.
NOT_THE_MEMBER = {"SWITCH_UNAVAILABLE", "SWITCH_NOT_CONFIGURED",
                  "CONFIG_MISSING", "TIMEOUT"}


def _tidy(text) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalpha())


def _which_of_them(patient, roster: list) -> str:
    """Which beneficiary on the policy this patient is, by their own names.

    THE FUNDER HAS ALREADY SAID WHO IS ON THE MEMBERSHIP. A refusal that
    reported only how many left a pharmacist to read a card the funder had just
    described, so this reads it instead.

    Surname and first name must both agree, compared on letters alone, because
    the two sides disagree about punctuation, spacing and case and about
    nothing else that matters. A date of birth settles a tie between relatives
    who share a first name.

    Returns "" unless exactly one beneficiary matches. Two people called
    Moyo on one policy is precisely the case where guessing dispenses against
    the wrong person's benefit, and the sentence naming the codes is the right
    answer there.

    AND IT HAS TO WORK ON A FUNDER THAT SENDS NO SURNAME.

    This demanded that the surname agree AND the first name agree, with a date
    of birth to break a tie. Asked of NH263 on production, one beneficiary
    comes back like this:

        {"suffix": "01", "firstName": "<given name>", "lastName": null,
         "initials": "X", "dateOfBirth": null, "status": "A"}

    `lastName` is null and `dateOfBirth` is null, on every beneficiary of
    every membership. So the first condition could never hold, the tie-break
    could never run, and this returned "" for every patient on every NH263
    membership - which is every membership this product has. A matcher that
    cannot match is why a patient whose dependant code was filed as 00 - the
    PRINCIPAL's code, not hers - was looked up and claimed for as him, until
    the funder refused her script with 161.

    WHAT REPLACES IT IS NOT LOOSER WHERE IT COUNTS. A surname is compared
    whenever they send one; when they send none, the first name alone decides
    AND IT STILL HAS TO BE THE ONLY ONE. Two siblings sharing a first name
    give two matches and therefore no answer, exactly as before - the
    uniqueness rule was always the thing protecting this, not the surname.
    """
    surname = _tidy(getattr(patient, "last_name", ""))
    first = _tidy(getattr(patient, "first_name", ""))
    if not first:
        return ""

    def _same(p) -> bool:
        if _tidy(p.get("first_name")) != first:
            return False
        theirs = _tidy(p.get("last_name"))
        # Only where both sides have one. Theirs is null on NH263 and ours
        # can be blank on an imported record; an absent surname is not a
        # disagreement, and treating it as one is what broke this.
        return not (theirs and surname) or theirs == surname

    close = [p for p in roster if _same(p)]
    if len(close) > 1:
        born = str(getattr(patient, "date_of_birth", "") or "")[:10]
        if born:
            narrowed = [p for p in close
                        if str(p.get("date_of_birth") or "")[:10] == born]
            if len(narrowed) == 1:
                close = narrowed
    if len(close) != 1:
        return ""
    return str(close[0].get("suffix") or "").strip()


#: The dependant codes a sweep puts to a funder. Ten rather than six: the
#: six in `member_identify.DEFAULT_CODES` is a budget, not a family size, and
#: asking them at once removes the reason for the budget.
SWEEP_CODES = tuple(f"{i:02d}" for i in range(10))


def _sweep_for_them(patient, enquire, adapter, way) -> str:
    """Which dependant code on this membership is actually this patient.

    Asked of the funder, one enquiry per code, ALL AT ONCE. Returns the code
    whose beneficiary is uniquely this patient by name, or "" - and "" is the
    honest answer whenever two of a family share a first name, because
    dispensing against the wrong sibling's benefit is the thing this exists
    to prevent.

    WHY `contextvars.copy_context()` AND NOT A BARE SUBMIT. A worker thread
    starts with an EMPTY context, so the tenancy and branch scope set for
    this request would not be there and the call would go out unscoped -
    quoting another pharmacy's AHFoZ number, which every fund answers with
    "provider not launched" (`a-probe-must-run-scoped`). Each task carries
    its own copy of this request's context.

    It records nothing and writes nothing. The code it finds is then asked
    again by the caller through the ordinary path, so the answer that counts
    is a recorded gateway call like any other.
    """
    import concurrent.futures as _cf
    import contextvars as _cv

    def _ask(code: str):
        try:
            got = adapter.eligibility(enquire(code), way.funder) or {}
        except Exception:                                      # noqa: BLE001
            return None
        said = got.get("member_standing") or {}
        who = said.get("member") or {}
        return {"suffix": code,
                "first_name": who.get("first_name") or "",
                "last_name": who.get("last_name") or "",
                "date_of_birth": who.get("date_of_birth") or ""}

    jobs = [(_cv.copy_context(), c) for c in SWEEP_CODES]
    try:
        with _cf.ThreadPoolExecutor(max_workers=5) as pool:
            found = list(pool.map(lambda j: j[0].run(_ask, j[1]), jobs))
    except Exception:                                          # noqa: BLE001
        log.exception("sweeping the dependant codes for patient %s failed",
                      getattr(patient, "id", "?"))
        return ""
    roster = [f for f in found if f and f["first_name"]]
    if not roster:
        return ""
    return _which_of_them(patient, roster)


def theirs_verbatim(exc) -> str:
    """Their own text off a refusal, where their refusal carried any.

    A `NexusError`'s `detail` is this product's sentence and its `body` is
    what they sent. Only the second answers NH263.
    """
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        return str(body.get("their_message") or "").strip()
    if isinstance(body, str):
        return body.strip()
    return ""


def _blank(state: str, said: str, **extra) -> dict:
    return {
        "state": state,
        # WHETHER ASKING AGAIN COULD POSSIBLY ANSWER DIFFERENTLY.
        #
        # Most amber here is not a failed call - it is a call that was never
        # made, because the scheme has no fund code or the patient has no
        # membership number. Pressing a retry on those asks nobody anything
        # and returns the identical sentence, so offering one is an invitation
        # to be told the same thing twice. Default false; the paths that did
        # reach their platform turn it on.
        "retry": False,
        "standing": "",
        "said": said,
        "funder_name": "",
        "product_name": "",
        "fund_code": "",
        "currency": "",
        "benefits_said": "",
        # Nobody was asked, or they answered about nobody, so there is no
        # record of theirs to show. Empty rather than absent: the panel asks
        # whether there is one, and a missing key and an unanswered call are
        # the same thing to it.
        "member": {},
        "biometric": {},
        # NOTHING WAS ASKED, SO NOTHING IS CLAIMED ABOUT THE PRINT EITHER.
        # The branches below that DID reach a funder overwrite this with a
        # real decision; the ones that never got that far leave it, because
        # "no print is needed" and "nobody was asked" are different facts and
        # only one of them is true here. See `biometric_mode`.
        "biometric_mode": {"mode": "none", "why": "", "enrolment": "UNKNOWN",
                           "bypass_reason": "", "linked_at": "",
                           # FALSE AND NOT ABSENT, for the same reason the
                           # rest of this block is written out: the screen
                           # reads it, and a missing key and "not a child"
                           # must not be two different shapes.
                           "child": False,
                           "window_hours": 0},
        "beneficiaries_on_policy": 0,
        "dependant_code_corrected": "",
        "membership_number_corrected": "",
        # NOTHING WAS ASKED, OR THE ASKING NEVER REACHED THEM. Empty rather
        # than absent, for the reason stated where `member` is built: a
        # missing key and "no attempt was made" must not be two shapes, or
        # every reader has to test `in` before it can test `==`.
        "asked_under": "",
        "asked_number": "",
        "codes_asked": [],
        "numbers_asked": [],
        # Nobody was asked, or the asking never reached them, so there are no
        # words of theirs to quote. Empty rather than absent, for the same
        # reason `member` is: the screen asks whether there are any.
        "their_message": "",
        # THE BENEFICIARIES THEY NAMED, WHERE THEY NAMED ANY. Empty rather
        # than absent, like `member`: the panel asks whether there are any.
        # See the refusal paths, where this is the whole of some funders'
        # answer. Never populated from this pharmacy's own records - the
        # value of it is that it is theirs.
        "policy": [],
        # A MODE THAT CHANGES WHAT IS ASKED SAYS SO ON THE SCREEN THAT ASKED.
        # Otherwise a dispensary finds the lookup suddenly worse at its job
        # and has no way to know why. See `nexus.conformance`.
        "conformance": nexus.conformance(),
        "checked_at": datetime.utcnow().isoformat(),
        "transaction_id": "",
    } | extra


#: How long an answer the funder gave is worth showing again without asking.
#:
#: Short on purpose. Their platform answered the same lookup differently
#: minutes apart on 23 October 2026, so this is not a cache of the truth; it is
#: a cache of what they said a moment ago, for the moment in which it was still
#: a moment ago. Two minutes covers a patient being picked, looked at, put down
#: and picked up again, and a second till asking about the same person, without
#: ever standing between a dispenser and a fresh answer they asked for.
HOLD_AN_ANSWER_FOR = max(
    0, int(os.environ.get("MEMBER_STANDING_HOLD_SECONDS") or 120))

#: The most memberships held at once. A dispensary sees a few hundred people a
#: day and this is not storage; it is a desk drawer, and it is emptied from the
#: oldest end so it cannot grow into a leak on a long-running worker.
_HOLD_AT_MOST = 256

_held: "OrderedDict[tuple, tuple[float, dict]]" = OrderedDict()
_hold_lock = threading.Lock()


def _hold_key(patient) -> tuple | None:
    """What makes this the same question. None where it cannot be one.

    The pharmacy is in it because the answer depends on which provider asked:
    the same membership put to the same funder by two pharmacies is two
    questions, and one of them may not be launched for that fund.
    """
    policy = str(getattr(patient, "medical_aid_number", "") or "").strip()
    scheme = getattr(patient, "medical_aid_id", None)
    if not policy or not scheme:
        return None
    return (getattr(patient, "pharmacy_id", None), scheme, policy,
            str(getattr(patient, "dependent_code", "") or "").strip())


def _recall(key: tuple) -> dict | None:
    if not HOLD_AN_ANSWER_FOR:
        return None
    with _hold_lock:
        found = _held.get(key)
        if not found:
            return None
        when, answer = found
        if time.monotonic() - when > HOLD_AN_ANSWER_FOR:
            _held.pop(key, None)
            return None
        return dict(answer)


def _remember(key: tuple, answer: dict) -> None:
    if not HOLD_AN_ANSWER_FOR:
        return
    with _hold_lock:
        _held[key] = (time.monotonic(), dict(answer))
        _held.move_to_end(key)
        while len(_held) > _HOLD_AT_MOST:
            _held.popitem(last=False)


def forget_standing() -> None:
    """Drop every held answer. For the tests, and after a card is changed."""
    with _hold_lock:
        _held.clear()


def look_up(db: Session, patient, provider: dict, *, fresh: bool = False) -> dict:
    """Ask the funder who this member is, or show what they said a moment ago.

    ONLY AN ANSWER IS HELD. "ok" and "bad" are the funder speaking - in force,
    suspended, terminated, no such beneficiary - and showing one of those again
    thirty seconds later is showing the truth as it was last known. "warn" is
    the other thing entirely: nothing was asked, or the asking failed. Holding
    one of those would turn a bad minute on their estate into two minutes of a
    counter being told the same unhelpful thing, when the whole point of the
    mark is that pressing it asks again.

    `fresh` is what the retry beside the mark sends. Somebody pressing it is
    asking a question, and answering it out of a drawer would make the button a
    lie.
    """
    key = None if fresh else _hold_key(patient)
    if key is not None:
        held = _recall(key)
        if held is not None:
            return held

    answer = _ask_the_funder(db, patient, provider)

    remember = _hold_key(patient)
    if remember is not None and answer.get("state") in ("ok", "bad"):
        _remember(remember, answer)
    return answer


#: How long an UNANSWERED question about a member's fund stands before it is
#: worth putting again. Their platform places a membership or it does not, and
#: the reason it does not - a wrong number, a suffix nobody holds, a fund they
#: have not launched this provider on - does not change minute to minute. One
#: call an hour, never one call per fingerprint.
ASK_AGAIN_AFTER = timedelta(hours=1)


def _write_down_the_fund(db: Session, patient, fund: str | None) -> bool:
    """Write the funder's answer where it will still be there next time.

    NOT `_remember`. That name was already taken, forty lines up, by the
    held-answer cache this module keeps so a lookup and the Add that
    follows it do not both pay for the same funder call. Defining a second
    `_remember` REPLACED it - Python rebinds the name and says nothing -
    so every `_remember(remember, answer)` became a call to this function
    with two arguments and raised, which killed the answer cache inside
    the sweep. The sweep then reported that the administrator had nobody
    on the membership at all. It shipped to the counter and that is what
    a dispenser saw: a card that works, declared unknown.

    A private helper is not private enough to skip reading the module for
    the name first.

    THE ANSWER WAS BEING THROWN AWAY ON EVERY REQUEST, and nothing said so.

    Both biometric paths hand this function `asking` - the stand-in that
    `claim_switch.a_member` derives from the record. A `SimpleNamespace`
    takes any attribute you give it without complaint, so
    `patient.funder_fund_code = theirs` SUCCEEDED, `db.commit()` committed a
    session with nothing in it, and the function returned a cheerful dict
    saying which fund had been established. Nothing reached the database.

    So the column stayed empty, the stamp stayed NULL, and the very next
    claim - a different request, with no stand-in carrying the answer -
    routed off the aid row again. One membership at Chinamano had its
    principal on FMGUZW (written by the offline backfill, which holds real
    rows) and its dependant on nothing at all, asked at the counter dozens
    of times. Her claims billed FIRST MUTUAL HEALTH ZWG and her prints were
    refused by a vault that holds them under FMH GOLD USD.

    Every counter fix for this shipped on top of a write that never landed.
    That is why it kept coming back.

    A stand-in is still worth setting - the request it was built for routes
    off it, and that is the fingerprint about to be sent - but it is not
    where the answer LIVES, so the record is found and written too.
    """
    now = datetime.utcnow()
    # The in-flight object first, whatever it is: the print about to go up is
    # matched off this one.
    try:
        if fund:
            patient.funder_fund_code = fund
        patient.funder_fund_seen_at = now
    except Exception:
        pass

    row = patient if isinstance(patient, Patient) else None
    if row is None:
        # A STAND-IN KNOWS WHICH RECORD IT CAME FROM. `a_member` copies `id`
        # across with the rest of the facts, so the row is one get away.
        pid = getattr(patient, "id", None)
        if isinstance(pid, int):
            row = db.get(Patient, pid)
    if row is None:
        # NOT SILENTLY. This used to be the successful path - the only one
        # the counter ever took - and it looked exactly like the working one.
        log.warning(
            "the fund %s was answered for a member this process cannot "
            "write down: no patient record behind %r. It will be asked "
            "again on the next print.", fund or "(none)", type(patient).__name__)
        return False

    if fund:
        row.funder_fund_code = fund
    row.funder_fund_seen_at = now
    db.commit()
    return True


def the_fund_before_we_need_it(db: Session, patient, provider: dict) -> dict | None:
    """Have the funder's own answer in hand before anything depends on it.

    WHAT WENT WRONG, and it is not the walking - that was built and works.
    `_another_fund_of_theirs` asks an administrator which of their funds holds
    a membership, and `look_up` writes the answer onto
    `patient.funder_fund_code`. Everything downstream reads that column:
    `claim_switch.route_in` uses it for the fingerprint, the claim and the
    price, and uses it WITHOUT a call, which is the whole reason it is a
    column.

    But it was only ever filled when a patient was chosen at the dispensing
    counter. So:

      * a patient added at the front desk had an EMPTY column. Nothing had
        asked yet, and the next thing to touch them - a fingerprint - got the
        guess instead: the scheme's linked fund, or where several match, the
        lowest row id.
      * the fingerprint itself never asked. Measured against their production
        estate on 19 November 2026: of prints sent under a fund the funder had
        named, 25 of 39 matched; of prints sent under a different fund of the
        SAME administrator, 0 of 18 did. Their platform answers a wrong-fund
        verify with "Biometric VERIFY Failed" and three null scores, which
        this product read out as a finding about the patient.

    That is the error nobody could act on:

        "IT SHOULD HAPPEN ON add-patient-path, on old patient lookup,
        new-patient adding, and fingerprint too, so that the pharmacist does
        not get errors he/she does not understand, we never want that"

    A pharmacist told "Cimas has rejected this fingerprint" cannot know that
    the print was fine and the fund was ours. So the question is asked at each
    of those moments instead, through this one door.

    CHEAP BY DESIGN, because one of those moments is a fingerprint with a
    person waiting. It returns at once when the column is already filled -
    which is the ordinary case, every time after the first - so the call
    happens once per patient and not once per print. `look_up` holds its own
    answer on top of that.

    NEVER RAISES. Every caller is something a counter is waiting on, and a
    lookup that cannot be put is not a reason to refuse a dispensing. The
    callers keep whatever they would have concluded without it.
    """
    if patient is None:
        return None
    # ALREADY THEIRS. The column now holds only a fund their own platform
    # named - never one of ours echoed back - so when it is set there is
    # nothing to find out and no call to make. This is the ordinary case on
    # every print after the first.
    if str(getattr(patient, "funder_fund_code", "") or "").strip():
        return None
    # AND IF IT WAS ASKED AND THEY DID NOT SAY, THAT IS ALSO AN ANSWER FOR NOW.
    #
    # Without this, a membership their platform cannot place - a wrong number,
    # a suffix nobody holds, a fund they have not launched this provider on -
    # would be asked about again on EVERY print, for ever. The attempt is
    # stamped whether or not it produced a fund, so a question that came back
    # empty costs one call an hour and not one call a finger.
    asked_at = getattr(patient, "funder_fund_seen_at", None)
    if asked_at is not None and (
            datetime.utcnow() - asked_at) < ASK_AGAIN_AFTER:
        return None
    if getattr(patient, "medical_aid_id", None) is None:
        return None
    # Nothing to ask ABOUT. A lookup needs a membership number to match on,
    # and a patient with none is a cash patient until somebody adds a card.
    policy_raw = str(getattr(patient, "medical_aid_number", "") or "").strip()
    if not policy_raw:
        return None

    scheme = getattr(patient, "medical_aid", None)
    if scheme is None:
        return None

    # ONE CALL, NOT A STANDING LOOKUP.
    #
    # `look_up` walks the dependant codes and composes sentences for an icon,
    # which is the right thing when a patient is chosen and the wrong thing
    # with a finger on the reader. All that is needed here is the fund, and
    # their platform answers that in a single question when it is asked with
    # the administrator and no fund code.
    #
    #     "elts be clever, but is should be fast. we dont want to introduce
    #     another time waster"
    #
    # So: one call, only for a patient whose fund nobody has established, and
    # the answer is written down - which is what stops it happening twice.
    ours = str(getattr(_linked_fund_of(db, scheme), "switch_fund_code", "")
               or "").strip().upper()
    known = nexus_funders.by_fund_code(ours) if ours else None
    funder_code = str((known or {}).get("funder_code") or "").strip().upper()
    if not funder_code:
        # AND WHERE THIS SCHEME WAS NEVER ROUTED, THE ADMINISTRATOR IS STILL
        # FINDABLE. THIS USED TO GIVE UP HERE.
        #
        # 27 of 38 schemes carry no fund row at all, and that is exactly the
        # population a counter struggles with. Giving up meant this column
        # stayed empty for every one of their patients - so `route_in` fell
        # through to the scheme's own funds and a FINGERPRINT went out under
        # a fund the funder had never named. Of prints sent that way on 19
        # November 2026, not one of eighteen matched.
        #
        # So the ladder `member_identify` uses is used here too: the scheme's
        # own fund, a sibling scheme's, then the shipped register by name.
        # Same answer, one place, and it is the administrator - which every
        # fund of a society shares - so a weaker source still cannot send the
        # question to the wrong society.
        #
        # WHY IT MATTERS HERE SPECIFICALLY, asked for directly: "if our
        # lookup is correct and has succeeded ... the fingerprint data will
        # use the same route and patient metadata". It does, through this
        # column - but only if something fills it. This is that something.
        try:
            from . import member_identify
            funder_code = member_identify._administrator_for(db, scheme)[0]
        except Exception:                                      # noqa: BLE001
            return None
        if not funder_code:
            return None
    # WITH ONE FUND THERE IS NOTHING TO DISCOVER. The administrator runs a
    # single fund, so ours cannot be the wrong one of theirs, and the call
    # would be pure delay in front of a print.
    family = [f for f in nexus_funders.FUNDS
              if (f[2] or "").upper() == funder_code]
    if len(family) < 2:
        # EXCEPT THAT "NOTHING TO DISCOVER" ASSUMED WE ALREADY HELD A FUND.
        #
        # That was true while this only ran for a routed scheme: `ours` was
        # the fund and the question was only whether it was the right one of
        # several. On an unrouted scheme there is no fund at all, so a
        # single-fund administrator is not a reason to stop - it is the
        # easiest possible answer, and it needs no call. Writing it is what
        # gives `route_in` something to prefer, which is what puts the
        # fingerprint on the same fund as the lookup.
        if not ours and len(family) == 1:
            # INDEX 4, NOT 0. A register row is
            # (name, currency, funder_code, submission_code, fund_code), so
            # [0] is the fund's NAME - which would have been written into
            # `funder_fund_code` and matched no row on earth.
            only = str(family[0][4] or "").strip().upper()
            if only:
                patient.funder_fund_code = only
                patient.funder_fund_seen_at = datetime.utcnow()
                db.commit()
                log.info("fund %s is %s's only fund, so it needs no asking",
                         only, funder_code)
                return {"fund_code": only, "asked": False}
        return None

    # THE DEPENDANT CODE IS OFTEN INSIDE THE MEMBERSHIP NUMBER, and a question
    # put with it still glued on finds nobody - 958 of 3,950 numbers here
    # carry one. `split_membership` offers the split; the funder settles it.
    bare, glued = _as_written_and_split(policy_raw)
    policy, suffix = (bare or policy_raw), (
        glued or str(getattr(patient, "dependent_code", "") or "").strip())
    try:
        theirs = fund_discovery.the_fund_they_answer_on(
            db, funder_code=funder_code,
            # `known` IS None ON EXACTLY THE SCHEMES THIS WAS BUILT FOR.
            # It comes from `by_fund_code(ours)`, and an unrouted scheme has
            # no `ours` - so the ladder above found the administrator, this
            # line then called .get on None, and the AttributeError went
            # into the swallow below as "Asking FMH which fund holds ...
            # failed". Every unrouted scheme, which is 27 of 38 and the
            # whole population the ladder was added to serve, and it looked
            # from the outside exactly like a funder who would not answer.
            administrator=(known or {}).get("administrator") or funder_code,
            policy=policy, suffix=suffix,
            national=str(getattr(patient, "id_number", "") or ""),
            practice=str((provider or {}).get("ahfoz_number") or ""))
    except Exception:                                          # noqa: BLE001
        log.exception("Asking %s which fund holds %s failed",
                      funder_code, policy)
        return None
    if not theirs:
        # STAMPED EVEN THOUGH THERE IS NOTHING TO WRITE. The question was put
        # and they did not place this membership; asking the same thing again
        # on the next print would be a second second nobody has. The stamp is
        # what `ASK_AGAIN_AFTER` reads.
        _write_down_the_fund(db, patient, None)
        return None
    _write_down_the_fund(db, patient, theirs)
    return {"fund_code": theirs, "asked_under": funder_code,
            # SAME REASON AS ABOVE: None on an unrouted scheme, which is the
            # path that reaches here most.
            "administrator": (known or {}).get("administrator") or funder_code,
            "was_ours": ours, "changed": theirs != ours}


def _linked_fund_of(db: Session, scheme):
    """The fund row this scheme points at, whichever one answers for it.

    Only ever used to read the ADMINISTRATOR off, which every fund of a
    society shares - so where a scheme has several, any of them names the
    right society and there is nothing to choose between them.
    """
    return (db.query(Funder)
            .filter(Funder.medical_aid_id == scheme.id,
                    Funder.active.is_(True))
            .order_by(Funder.id).first())


#: THE ONE COPY OF THIS RULE LIVES IN `nexus_member`, because the claim, the
#: fingerprint enrolment and the verification need it too and were reading the
#: column raw. A second copy here is how the lookup comes to find a patient
#: whose claim is then refused. See `nexus_member.split_membership`.
_as_written_and_split = nexus_member.split_membership


def _another_fund_of_theirs(db, patient, scheme, way, provider, exc,
                            *, policy: str, suffix: str):
    """The administrator's OTHER funds, asked about once, as one question.

    THE DEPENDANT CODE WAS WALKED AND THE FUND NEVER WAS.

    `_ask_the_funder` tries every plausible suffix before it reports a
    membership as unfindable - and every one of those tries goes to the SAME
    fund, the one the scheme row happens to point at. An administrator runs
    many funds. Four share the funder code CIMAS. A member on Cimas Tongaat
    Hulett, looked up against a row pointing at Cimas USD, draws "no
    beneficiary" under 00, 01 and the filed code alike, and the counter is
    told their card is not known - about a person their funder knows
    perfectly well.

        "because we the user fails to select the perfect funder ... whatever
        type of medical aid the user select the system is the one that has to
        figure out which funder it is [whichever gives a successful lookup]
        and set that one as the one, users dont have to waste their time
        looking, you are the system has to do that job for them"

    So the fund is now walked too - in ONE call, not one per fund, because
    their platform resolves it itself when asked with the administrator and no
    fund. See `fund_discovery.the_fund_they_answer_on`.

    WHEN IT IS WORTH ASKING, which is narrower than it looks:

      * only on a genuine blank. A refusal that FOUND somebody, or that came
        back with the policy's beneficiaries named, is an answer from the
        right fund about the right membership - the person is simply not on
        it, and asking a second fund the same question wastes a counter's
        time to learn nothing.
      * only where the administrator has more than one fund. With one there
        is nothing to discover and the call is pure delay.
      * only while there is time left. The budget that stops the suffix walk
        stops this for the same reason - a complete answer nobody waits for
        is worth less than the partial one already in hand.
      * never under `nexus.conformance`, where the refusal IS the result
        being tested.

    Returns the `Funder` row to ask instead, or None. Writing the fund onto
    the patient is left to the caller's success path, which already does it.
    """
    if nexus.conformance():
        return None
    if exc.code != "MEMBER_NOT_COVERED":
        return None
    body = exc.body or {}
    if body.get("found") or body.get("policy"):
        return None

    ours = str(getattr(way.funder, "switch_fund_code", "") or "").strip().upper()
    if not ours:
        return None
    # THE ADMINISTRATOR IS READ OFF THE FUND WE JUST TRIED, not guessed from
    # the scheme's name. We know exactly which fund was asked, and their
    # register says who runs it - so there is no name matching in this path
    # and no way for it to pick the wrong society.
    known = nexus_funders.by_fund_code(ours)
    if not known:
        return None
    funder_code = str(known.get("funder_code") or "").strip().upper()
    if not funder_code:
        return None
    family = [f for f in nexus_funders.FUNDS if (f[2] or "").upper() == funder_code]
    if len(family) < 2:
        return None

    theirs = fund_discovery.the_fund_they_answer_on(
        db, funder_code=funder_code,
        administrator=known.get("administrator") or funder_code,
        policy=policy, suffix=suffix,
        national=str(getattr(patient, "id_number", "") or ""),
        practice=str((provider or {}).get("ahfoz_number") or ""))
    if not theirs or theirs == ours:
        return None

    instead = (db.query(Funder)
               .filter(func.upper(Funder.switch_fund_code) == theirs,
                       Funder.active.is_(True))
               .order_by(Funder.id).first())
    if instead is None:
        # THEY NAMED A FUND THIS INSTALLATION HOLDS NO ROW FOR. Their register
        # is shipped whole, so this means the row was never created rather
        # than that the fund is unknown - and inventing one here, mid-lookup,
        # would put a funder on the books that nobody reviewed.
        log.info("NH263 named fund %s, which has no active Funder row", theirs)
        return None
    return instead


def _ask_the_funder(db: Session, patient, provider: dict) -> dict:
    """Ask the funder who this member is. Never raises.

    The four states are what an icon can honestly show:

      "ok"      the funder answered and the membership is in force
      "bad"     the funder answered, and the answer is about this member -
                no such beneficiary, suspended, terminated
      "warn"    nothing was asked, or the asking failed for a reason that is
                not about the member at all
      "none"    there is no card on this patient, so there is no question
    """
    # WHETHER THE FUND IN THE REPLY IS THEIRS OR OURS COMING BACK.
    #
    # An ordinary lookup sends `fundCode` - the fund this scheme row points at
    # - and their platform ECHOES it in the reply. `fund_discovery` says so in
    # as many words: "their reply then echoes it, which is why an ordinary
    # lookup tells us nothing we did not already say."
    #
    # So a lookup that SUCCEEDS is not evidence that the fund is right. A
    # member on a sibling fund of the same administrator can answer perfectly
    # - in force, named, with benefits - against a fund they are not on, and
    # the reply hands our own guess straight back. Writing that into
    # `funder_fund_code` put a guess on the record wearing the authority of
    # their answer, and `route_in` then trusted it for the fingerprint, the
    # claim and the price.
    #
    #     "even the ones that have a loopup thats working they may still be on
    #     the wrong funder so we always have reiterate on the fingerprint,
    #     because the fingerprint always return the unknow reason for rjection
    #     if we get the funder wrong, even of the looup worked"
    #
    # Exactly that. The column means ONE thing - the fund their own platform
    # named when asked with no fund code - and an echo is not it. Only a reply
    # to a funderCode-only question sets this, or a reply naming a fund we did
    # not ask about, which could not have come from us.
    their_own_answer = False
    scheme = getattr(patient, "medical_aid", None)
    if scheme is None or not getattr(patient, "medical_aid_id", None):
        return _blank("none", "This patient has no medical aid on file.")

    # THE NUMBER AS IT IS ON THE RECORD, SPACES AND ALL, WHEN THAT IS THE
    # TEST. Their fourth negative check is a membership number with a space
    # in it, and this client has always trimmed it here and again in
    # `nexus_member.payload` - so the question they asked for was never put.
    policy = str(getattr(patient, "medical_aid_number", "") or "")
    if not nexus.conformance():
        policy = policy.strip()
    national = str(getattr(patient, "id_number", "") or "").strip()
    # A DEPENDANT CODE WRITTEN INTO THE MEMBERSHIP NUMBER. See `GLUED_SUFFIX`:
    # a quarter of this pharmacy's book carries one and not one of them could
    # be looked up. `bare` is the number without it and `glued` is the code,
    # both empty-safe, and under conformance neither is used - their negative
    # check is a membership number with a space in it and tidying it is how
    # the question they asked for stops being put.
    bare, glued = ("", "") if nexus.conformance()         else _as_written_and_split(policy)
    if not (policy or national):
        # AND WHETHER THERE IS A SECOND WALL BEHIND THIS ONE.
        #
        # Typing the number off the card is the obvious fix and on an unrouted
        # scheme it buys nothing: the next screen says the scheme has no fund
        # code and the claim is worked out here anyway. Two walls discovered
        # one at a time, with a patient waiting, is how a counter decides the
        # software is wasting its time. So both are said now.
        from ..models import Funder
        routed = bool(db.query(Funder)
                        .filter(Funder.medical_aid_id == scheme.id).first())
        wall = ("" if routed else
                f" {scheme.name} also has no NH263 fund code yet, so claims "
                f"on it are worked out here until one is set on Claims "
                f"routing.")
        return _blank(
            "warn",
            f"{scheme.name} matches a member on a membership number or a "
            f"national identity number, and this patient has neither on file. "
            f"Nothing was asked. Put the membership number from the card on "
            f"this patient and it will be.{wall}")

    # ROUTING FIRST, because an unrouted scheme is the commonest case by far
    # and the sentence for it is already written, already short, and already
    # names the one press that fixes it.
    way = claim_switch.route_in(db, patient, "")
    if not way.usable:
        # ASK WHICH FUND BEFORE DECIDING THERE IS NOT ONE.
        #
        # THIS IS THE WALL THE WHOLE EXERCISE WAS ABOUT:
        #
        #     "WHAT I MEAN BY AUTOMATIC LOOKUPS IS THAT EVEN IF THERE IS A
        #      PATIENT IN OUR DATABASE WHOSE LOOKUP IS NOT YET SUCCESSFUL, WE
        #      TRY ALL SUFFIXES AND ALL FUNDERS UNDER HIS MEDICAL AID ... if
        #      its rejecting because of the funder you find the funder that
        #      works, and if its rejecting because of the suffix you find the
        #      suffix that works"
        #
        # The suffixes were already walked. The FUND was not, and this line
        # is why: an unroutable scheme returned here having asked nobody.
        # `kin_funder` will not guess between an administrator's several
        # funds - rightly, because the fund decides the verdict and the wrong
        # one bills the wrong benefit - so a society like First Mutual, which
        # publishes several, held every claim with "has no NH263 fund code"
        # while their own platform was willing to say which fund the member
        # is on in a single question.
        #
        # `the_fund_before_we_need_it` is that question, and it already
        # handles a scheme that was never routed. It was reachable only from
        # the two fingerprint paths, so a patient added at a front desk and
        # not yet fingerprinted never had it put at all - which is exactly
        # the patient a counter is stuck on. Their answer is not a guess, and
        # `route_in` prefers it over anything this side can work out.
        #
        # COSTS NOTHING IN THE ORDINARY CASE. It returns at once when the
        # column is filled or was asked recently, and it never raises; the
        # refusal below still stands when they do not place the membership.
        the_fund_before_we_need_it(db, patient, provider)
        way = claim_switch.route_in(db, patient, "")
    if not way.usable:
        return _blank("warn", way.said, funder_name=scheme.name)

    adapter = gateway.ADAPTERS.get((way.funder.switch_id or "").upper())
    if adapter is None or adapter.switch_id == "SIMULATOR":
        return _blank(
            "warn",
            f"{scheme.name} is not on a switch that answers member enquiries, "
            f"so nothing was asked. The claim is worked out here.",
            funder_name=scheme.name)

    def how_the_claim_signs(enrolment: dict | None = None) -> dict:
        """Which of their three modes applies, for the answers that have a
        funder behind them.

        A LOOKUP THAT FAILED IS NOT A REASON TO STOP ASKING FOR A PRINT. Most
        of this pharmacy's memberships come back refused, and if a refusal
        quietly turned the print off, the claims that most need one would be
        the ones that never asked. An unanswered enrolment question falls to
        their 6.3 default, which is a signed claim.
        """
        return biometric_mode.decide(
            db, funder=way.funder, patient=patient, member_number=policy,
            dependent_code=str(getattr(patient, "dependent_code", "") or ""),
            enrolment=enrolment, scheme_name=scheme.name)

    # THE DEPENDANT CODE IS THE QUESTION, NOT A DETAIL OF IT.
    #
    # Their platform answers per membership number AND suffix, and a suffix
    # that does not match returns "No beneficary(ies) found for lookup
    # criteria" - which this software reported as "the funder has no
    # beneficiary on that membership". True about the question asked, and
    # badly misleading about the member.
    #
    # Measured 23 October 2026: one CareXpress membership was asked against all
    # thirteen First Mutual funds under both codes - 26 lookups, one answer,
    # under 00, while the record carried 01. Under 01 every fund said "no
    # beneficiary". So the counter was told she had no membership when her
    # funder knew her perfectly well and would have said TERMINATED, which is
    # a different conversation with the patient entirely.
    #
    # Neither code is a safe default. Of six Cellmed memberships the same day,
    # four answered under 00 and two under both. So ask under what is on file,
    # and where that draws a blank ask under the others before believing it.
    filed = str(getattr(patient, "dependent_code", "") or "").strip()
    # THEIR FORM OF THE SAME CODE, which only one half of this product knew.
    #
    # `nexus_member.split_membership` pads a suffix it lifts off the end of a
    # membership number to two digits, and says why: "their platform answers
    # on 00, 01, 02. A bare 4 is dependant 04." This read the dependant code
    # COLUMN raw, so the same code was padded when it arrived glued to the
    # number and not padded when it arrived in its own field. One product,
    # two rules about one field, and only the other one was right.
    #
    # A record holding "3" was therefore asked under "3", "01" and "00" - and
    # never under "03", which is the one form that is actually the patient's.
    # Three round trips, a blank, and a counter told their funder has no
    # beneficiary on a membership the funder knows perfectly well.
    #
    # ADDED, NOT REORDERED. `filed` is still asked first and the blind
    # guesses still come last, so no lookup that answers today answers any
    # later or any differently; the padded form is inserted only where it
    # differs from what is on file, which is only on a one-digit code. A
    # record already holding 00 or 01 is asked exactly what it was before.
    padded = filed.zfill(2) if len(filed) == 1 and filed.isdigit() else ""
    tries = [filed] + ([padded] if padded and padded != filed else [])
    tries = list(dict.fromkeys(tries + ["01", "00"]))
    # THE CODE OFF THE CARD GOES FIRST, and the two blind guesses after it.
    #
    # Where the membership number carries a dependant code on its end, that
    # code was typed from the card by somebody looking at it, while `filed`
    # is 00 on every one of the 958 patients who have one because that is the
    # importer's default. So it is tried first - on the number with the tail
    # taken off, which is the form their platform answers.
    #
    # `attempts` is (number, suffix) PAIRS rather than suffixes, because the
    # number is now part of what varies. The number AS WRITTEN is still asked
    # under every code, last, so no membership that can be found today can
    # stop being found by this.
    attempts: list[tuple[str, str]] = []
    if glued and bare and bare != policy:
        attempts.append((bare, glued))
        attempts.extend((bare, s) for s in tries if s != glued)
    attempts.extend((policy, s) for s in tries)
    attempts = list(dict.fromkeys(attempts))
    # EXCEPT WHEN THE QUESTION ITSELF IS WHAT IS BEING TESTED. NH263's
    # wrong-suffix check is answered by this loop before their platform's
    # refusal ever reaches a screen: the filed code draws their 411, 01 or 00
    # answers, and the counter is told the member was found. Under
    # `nexus.conformance` the code on the card is the only one asked, so their
    # refusal is the result. See `nexus.conformance`.
    if nexus.conformance():
        tries = [filed]
        attempts = [(policy, filed)]

    def enquire(suffix, number: str | None = None):
        return {"member": {"policy_number": policy if number is None else number,
                           "dependent_code": suffix,
                           "national_id": national},
                "provider": provider,
                # WHO THIS PHARMACY BELIEVES THAT CODE TO BE, so the reply can
                # be checked against it. Outside the member object on purpose:
                # that one is what goes to NH263, and this is a question about
                # what comes back. See `gateway.eligibility`.
                "expect": {"first_name": getattr(patient, "first_name", ""),
                           "last_name": getattr(patient, "last_name", "")}}

    enquiry = enquire(filed)
    txn = gateway.new_transaction_id()
    started = time.monotonic()
    answered_under = filed
    #: AND THE NUMBER THAT ANSWERED, for the same reason the code is tracked.
    #: Where the dependant code was glued to the membership number, what the
    #: funder answered on is the number WITHOUT it - and a record that keeps
    #: the glued form sends the broken number on every claim after this.
    answered_number = policy
    #: WHICH CODES WERE ACTUALLY PUT TO THEM, which is not the same list as
    #: `tries`. The walk stops early on an answer and, since the clock was put
    #: on it, can stop early on time as well - and the sentence at the end of
    #: this names the codes that were asked. Naming one that was not would
    #: send a pharmacist to check a card against work nobody did.
    asked: list[str] = []
    #: And the membership number each code was put under, for the same
    #: reason: where the number was asked two ways, a sentence naming only
    #: the codes describes half the work.
    asked_numbers: list[str] = []
    out_of_time = False
    try:
        last = None
        for attempt, (number, suffix) in enumerate(attempts):
            enquiry = enquire(suffix, number)
            asked.append(suffix)
            asked_numbers.append(number)
            try:
                answer = adapter.eligibility(enquiry, way.funder)
                answered_under = suffix
                answered_number = number
                break
            except gateway.GatewayError as exc:
                last = exc
                # A FUNDER THAT FOUND THE BENEFICIARY HAS SETTLED THE SUFFIX,
                # even when it then refuses them. Terminated and "no such
                # beneficiary" are both MEMBER_NOT_COVERED and mean opposite
                # things: one says this is the right code and the person is off
                # the scheme, the other says the code is wrong. `gateway` marks
                # them apart with `found`.
                # UNLESS THEY FOUND SOMEBODY ELSE. "Found" settles the suffix
                # only when the beneficiary at it is the patient; where their
                # own roster says it is not, the code is not settled at all
                # and the refusal is about a relative. Falling through leaves
                # it to the name-matching below, which already asks again
                # under the right code - the machinery was here and this case
                # walked past it.
                if ((exc.body or {}).get("found")
                        and (exc.body or {}).get("name_agrees") is not False):
                    answered_under = suffix
                    answered_number = number
                    raise
                # THE POLICY CAME BACK WITH THE REFUSAL, SO STOP GUESSING.
                #
                # Where their reply listed the beneficiaries, there is nothing
                # left to try blindly: this patient either is one of them or is
                # not, and their names say which. Matching on the name turns
                # "check the dependant code on the card" into no question at
                # all, which is the whole point of having asked.
                roster = (exc.body or {}).get("policy") or []
                # AND NOT EVEN THIS, WHEN THE QUESTION IS THE TEST. Matching
                # the patient against the roster they returned and asking
                # again under the right code is the most useful thing this
                # module does and the reason their negative check passes.
                hit = "" if nexus.conformance() else _which_of_them(patient, roster)
                if hit and hit != suffix:
                    tries = [hit]
                    # ON THE NUMBER THEY JUST ANSWERED, not the one on file.
                    # Their roster came back from `number`, so the better code
                    # belongs to that same number - asking it against the
                    # other form would be a different question.
                    enquiry = enquire(hit, number)
                    try:
                        answer = adapter.eligibility(enquiry, way.funder)
                        answered_under = hit
                        answered_number = number
                        break
                    except gateway.GatewayError as second:
                        last = second
                        if (second.body or {}).get("found"):
                            answered_under = hit
                            answered_number = number
                        raise
                if roster:
                    # Named, and none of them is this patient. Another blind
                    # suffix would be asking the same answered question again.
                    raise
                # Only a genuine blank is worth another code. A switch that is
                # down is down for every suffix, and hammering it three times
                # at a counter helps nobody.
                if exc.code != "MEMBER_NOT_COVERED"                         or attempt == len(attempts) - 1:
                    raise
                # AND ONLY WHILE THERE IS TIME LEFT TO ASK IT IN.
                #
                # Each call already has its own ceiling, and three calls that
                # each come back inside it still add up past what anybody will
                # stand at a till for. Measured against NH263's rehearsal
                # estate on 2 November 2026, a single lookup was taking tens of
                # seconds, so the second and third codes were being asked long
                # after the person had given up on the icon. What is known so
                # far is worth more than a complete answer nobody waits for.
                if time.monotonic() - started >= gateway.LOOKUP_BUDGET_SECONDS:
                    out_of_time = True
                    raise
        else:                                                  # pragma: no cover
            raise last
    except gateway.GatewayError as exc:
        # WHAT WAS PUT TO THEM, carried on every refusal below. The sentence
        # names the codes in prose already; a screen or a script reading this
        # should not have to parse English to find out which beneficiary was
        # asked about.
        trail = {"asked_under": answered_under, "asked_number": answered_number,
                 "codes_asked": list(asked), "numbers_asked": list(asked_numbers)}
        gateway.record(db, transaction_id=txn, kind="eligibility",
                       funder_id=way.funder.funder_id,
                       switch_id=way.funder.switch_id or "",
                       status="REJECTED" if exc.answered else "FAILED",
                       http_status=getattr(exc, "http_status", 0),
                       error_code=exc.code, request=enquiry,
                       # AND THEIR WORDS IN THE LOG, NOT ONLY OURS. The switch
                       # log is where a refusal is read back from afterwards,
                       # and it was recording this product's sentence under
                       # the heading of their response. An evidence pack
                       # assembled from it quoted us to them.
                       response={"error": exc.detail,
                                 "their_message": theirs_verbatim(exc)},
                       started=started)
        db.commit()

        # BEFORE GIVING UP: THE SAME QUESTION, PUT TO THE RIGHT FUND.
        #
        # Every suffix above went to one fund. Where that fund's administrator
        # runs others, their own platform will say which of them holds this
        # membership - and until it was asked, a member on a sibling fund was
        # reported as a member nobody could find. See `_another_fund_of_theirs`.
        #
        # Falling out of this handler WITHOUT returning is deliberate: the
        # success path below records the call, writes `funder_fund_code` from
        # their reply and builds the ordinary answer. There is no second copy
        # of any of that here.
        elsewhere = None
        if time.monotonic() - started < gateway.LOOKUP_BUDGET_SECONDS:
            try:
                elsewhere = _another_fund_of_theirs(
                    db, patient, scheme, way, provider, exc,
                    policy=policy, suffix=answered_under or filed)
            except Exception:                                  # noqa: BLE001
                log.exception("Asking %s which fund holds %s failed",
                              scheme.name, policy)
                elsewhere = None
        if elsewhere is not None:
            instead = gateway.ADAPTERS.get((elsewhere.switch_id or "").upper())
            if instead is not None and instead.switch_id != "SIMULATOR":
                try:
                    enquiry = enquire(answered_under or filed)
                    started = time.monotonic()
                    answer = instead.eligibility(enquiry, elsewhere)
                    way = claim_switch.Route(funder=elsewhere, linked=True)
                    adapter = instead
                    txn = gateway.new_transaction_id()
                    # THIS fund came from a funderCode-only question, so it is
                    # genuinely theirs. See `_their_own_answer` below for why
                    # that has to be recorded rather than assumed.
                    their_own_answer = True
                except gateway.GatewayError:
                    # THEIR FUND, THEIR REFUSAL, AND THE FIRST ONE STILL
                    # STANDS. A second blank is not a better sentence than the
                    # one already composed below, and composing a different
                    # one would describe a fund the dispenser never chose.
                    elsewhere = None
                except Exception:                              # noqa: BLE001
                    log.exception("The lookup on fund %s failed",
                                  elsewhere.switch_fund_code)
                    elsewhere = None
            else:
                elsewhere = None

        # A CALL WAS MADE AND IT CAME BACK, so asking again is a real
        # question. Not because their platform equivocates - measured on 23
        # October 2026 it does not, three identical asks give three identical
        # answers - but because the thing between here and it does: a timeout
        # or a dropped connection is exactly the case a second press settles.
        if elsewhere is None and exc.code in THEIR_VERDICT:
            detail = exc.detail
            fixed = ""
            wrong_person = (exc.body or {}).get("name_agrees") is False
            if wrong_person:
                # THEY REFUSED SOMEBODY ELSE.
                #
                # This is the shape the fault takes at CareXpress, where
                # almost every membership a funder recognises comes back
                # TERMINATED: a true refusal about a relative, read as a
                # refusal about the patient. Vanessa Tokonyai's number has one
                # person on it, Arnold Kunaka, terminated - and the counter
                # was told her card was dead for weeks.
                #
                # Nothing is written to the record here. The code on file is
                # not this patient's, but neither is the refusal evidence of
                # what is, and `_which_of_them` above has already tried the
                # one their own roster points at.
                roster = (exc.body or {}).get("policy") or []
                theirs = (exc.body or {}).get("member") or {}
                other = " ".join(
                    part for part in (theirs.get("first_name"),
                                      theirs.get("last_name")) if part).strip()
                mine = (f"{getattr(patient, 'first_name', '')} "
                        f"{getattr(patient, 'last_name', '')}").strip()
                at = answered_under or "the blank one"
                if roster and not _which_of_them(patient, roster):
                    whose = (f" - dependant code {at} is {other}, and what "
                             f"the funder said is about them." if other
                             else ".")
                    detail = (
                        f"This membership number is not this patient's. "
                        f"{scheme.name} place "
                        + ("one person" if len(roster) == 1
                           else f"{len(roster)} people")
                        + f" on {policy} and none of them is {mine}"
                        + whose
                        + " The membership number needs re-reading from the "
                          "card; the dependant code is not what is wrong.")
                    # EXCEPT THAT ON THE REHEARSAL ESTATE THE NAMES ARE MADE
                    # UP, so the comparison above cannot fail any other way.
                    # Said as it stands, it sends a pharmacist to re-read a
                    # card that is correct, about a patient whose record is
                    # correct, and it is said about nearly every patient
                    # because peek generates a person per enquiry. See
                    # `nexus.on_rehearsal`.
                    if nexus.on_rehearsal():
                        detail = (
                            f"{scheme.name} answered with a name that is not "
                            f"{mine}, but this pharmacy is connected to "
                            f"NH263's rehearsal service, which makes up the "
                            f"people it describes. Nothing here says anything "
                            f"about this patient's membership number, and the "
                            f"card does not need re-reading on account of it. "
                            f"Live answers need NH263's production address, "
                            f"which they issue.")
                else:
                    detail = (
                        f"{scheme.name} answered about somebody else: "
                        f"dependant code {at} on {policy} is "
                        + (other if other else "a different beneficiary")
                        + f", not {mine}. Nothing the funder said is about "
                          f"this patient's cover, so none of it has been "
                          f"recorded as theirs. Asking again may settle it.")
            elif (exc.body or {}).get("found"):
                # THEY FOUND HER, AND UNDER A CODE THE RECORD DID NOT HOLD.
                # A refusal is still an answer about this beneficiary, so the
                # suffix is settled and worth keeping - otherwise the claim
                # that follows asks the question that already drew a blank.
                if answered_under != filed:
                    patient.dependent_code = answered_under
                    db.commit()
                    fixed = answered_under
                    detail = (f"{detail} {scheme.name} knows this member under "
                              f"dependant code {answered_under or 'none'}, not "
                              f"the {filed or 'blank one'} on file, so the "
                              f"record has been corrected to match.")
            elif (exc.body or {}).get("policy"):
                # THEY NAMED EVERYBODY ON IT AND THIS PATIENT IS NOT THERE.
                #
                # The sentence is REPLACED rather than added to. The one
                # underneath says "check the dependant code on the card", and
                # appending to it leaves a pharmacist reading an instruction
                # and then its contradiction in the same breath. The code was
                # never the problem: the number belongs to another family.
                roster = (exc.body or {}).get("policy") or []
                detail = (f"{scheme.name} has {len(roster)} people on this "
                          f"membership and none of them is this patient, so "
                          f"the number on file is somebody else's. The "
                          f"dependant code is not what is wrong.")
            elif out_of_time:
                # THE CODES THAT WERE NOT ASKED ARE THE POINT OF THIS SENTENCE.
                #
                # A blank under one code and silence about the rest reads as a
                # finished answer, and it is not one: the next code along may
                # be the patient's. So what was asked, what was not, and the
                # reason - and a press that carries on from here.
                left = [s for s in tries if s not in asked]
                shown = ", ".join(s or "blank" for s in asked)
                rest = ", ".join(s or "blank" for s in left)
                detail = (f"{detail} Asked under dependant code {shown}, which "
                          f"drew a blank. {scheme.name} are answering slowly "
                          f"today, so {rest} "
                          + ("was" if len(left) == 1 else "were")
                          + " not asked rather than keep the counter waiting. "
                            "Asking again carries on from here.")
            elif len(asked) > 1:
                # AND WHERE EVERY CODE DREW A BLANK, say so, so that "check the
                # dependant code on the card" is not advice to repeat work this
                # has already done three times.
                shown = ", ".join(dict.fromkeys(s or "blank" for s in asked))
                # AND BOTH FORMS OF THE NUMBER, where it was asked two ways.
                # Without this the sentence says "the membership number is
                # what to check" about a number already tried with and
                # without the dependant code on its end - which reads as
                # advice to do the thing that just failed twice.
                forms = list(dict.fromkeys(asked_numbers))
                how = ""
                if len(forms) > 1:
                    how = (f" The number was tried both as it is written and "
                           f"as {forms[0]}, with the dependant code taken off "
                           f"the end of it.")
                detail = (f"{detail} Asked under dependant code {shown}; none "
                          f"of them matched, so the membership number itself "
                          f"is what to check.{how}")
            return _blank("bad", detail, funder_name=scheme.name,
                          transaction_id=txn, retry=True,
                          biometric_mode=how_the_claim_signs(), **trail,
                          their_message=theirs_verbatim(exc),
                          # AND THE BENEFICIARIES THEY NAMED, WHICH ARE THEIRS.
                          #
                          # Not every administrator refuses in words. Asked a
                          # suffix their policy does not hold, First Mutual
                          # answer with nobody and a 411; Generation Health and
                          # Alliance answer with the whole policy and no
                          # message at all. On those, this roster IS their
                          # answer - and it was being read, turned into a
                          # sentence of ours about it, and dropped. A screen
                          # that has to show what the funder said has nothing
                          # else of theirs to show.
                          policy=(exc.body or {}).get("policy") or [],
                          dependant_code_corrected=fixed)
        if elsewhere is None and exc.code in NOT_THE_MEMBER:
            return _blank("warn", exc.detail, funder_name=scheme.name,
                          transaction_id=txn, retry=True,
                          their_message=theirs_verbatim(exc),
                          policy=(exc.body or {}).get("policy") or [],
                          biometric_mode=how_the_claim_signs(), **trail)
        # ANYTHING ELSE IS AMBER, NOT RED. A refusal this software has not met
        # before might be about the member and might be about the request, and
        # a red mark beside somebody's name is an accusation to be sure of.
        if elsewhere is None:
            return _blank("warn", exc.detail, funder_name=scheme.name,
                          transaction_id=txn, retry=True,
                          their_message=theirs_verbatim(exc),
                          biometric_mode=how_the_claim_signs(), **trail)
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The member lookup for patient %s failed", patient.id)
        return _blank(
            "warn",
            f"{scheme.name} could not be asked about this membership just now, "
            f"so nothing is known either way. Dispensing is not affected.",
            funder_name=scheme.name, retry=True,
            biometric_mode=how_the_claim_signs())

    gateway.record(db, transaction_id=txn, kind="eligibility",
                   funder_id=way.funder.funder_id,
                   switch_id=adapter.switch_id, status=answer.get("status", ""),
                   http_status=200, request=enquiry, response=answer,
                   started=started)
    db.commit()

    said_by_them = answer.get("member_standing") or {}

    # THEY ANSWERED. BUT ABOUT WHOM?
    #
    # This is the hole every other branch in this function covers and this one
    # did not. A dependant code that is wrong is not refused: the funder
    # answers truthfully about whoever that code belongs to, and the reply is
    # a perfectly good answer about a different human being. Emmah Muzvidziwa
    # was held as dependant 00 and 00 is her husband, off benefit. Her
    # standing read UNKNOWN for weeks, nothing anywhere said it was not hers,
    # and her claim went to Generation Health carrying his title, initials,
    # gender, date of birth and identity number under her name.
    #
    # The roster to settle it arrived in this same reply and was discarded.
    #
    # SO THE FUNDER IS ASKED AGAIN, rather than the record being quietly
    # rewritten from a name match. `_which_of_them` says which beneficiary
    # this patient is and will only say it when exactly one agrees; the
    # funder's answer under that code is what makes it true. That is the same
    # order the refusal branch above already works in, and it is the
    # difference between a lookup that is right and one that is merely
    # plausible. It costs one extra call, in the one case that needs it.
    if said_by_them.get("name_agrees") is False and not nexus.conformance():
        instead = _which_of_them(patient, said_by_them.get("policy") or [])
        # THE ROSTER IS EMPTY ON THE FUNDER THIS MATTERS MOST ON.
        #
        # The branch above was written against Generation Health and
        # Alliance, who answer a wrong code with the whole policy. First
        # Mutual, PSMAS, CIMAS, FLIMAS and Nyaradzo answer with ONE
        # beneficiary - the one asked about - so `policy` holds the wrong
        # person and nobody else, and the code that would have been right is
        # not in it to be found. Proved on production: every NH263 lookup
        # returns exactly one beneficiary.
        #
        # So where the roster cannot settle it, THE CODES ARE ASKED. That is
        # the only way to learn a code the funder was never asked about.
        #
        # ALL TEN AT ONCE, WHICH IS WHY THIS IS AFFORDABLE. Serially it is
        # ten round trips at 0.9s for an answer and 2.6-2.8s for a refusal -
        # up to half a minute with a patient at the counter, which is why
        # `member_identify` caps its own sweep at six codes inside a twelve
        # second budget and still runs out. Concurrently the whole sweep
        # costs the slowest single call. Measured against production over 60
        # memberships: 600 enquiries in 32 seconds, about 2s a membership.
        #
        # AND IT RUNS ONLY WHERE THE NAME ALREADY DISAGREES. 51 of those 60
        # memberships name the patient we hold at the code on file and never
        # reach this line. It is the exception's cost, not the counter's.
        if not instead:
            instead = _sweep_for_them(patient, enquire, adapter, way)
        if instead and instead != answered_under:
            try:
                second = adapter.eligibility(enquire(instead), way.funder)
            except gateway.GatewayError:
                # Their refusal of the better code is not worth losing the
                # answer we already have over. The mismatch is still reported
                # below, which is the part that matters.
                second = None
            if second is not None:
                txn = gateway.new_transaction_id()
                gateway.record(db, transaction_id=txn, kind="eligibility",
                               funder_id=way.funder.funder_id,
                               switch_id=adapter.switch_id,
                               status=second.get("status", ""),
                               http_status=200, request=enquire(instead),
                               response=second, started=time.monotonic())
                db.commit()
                answer = second
                answered_under = instead
                said_by_them = answer.get("member_standing") or {}

    benefits = answer.get("benefit_details") or {}
    standing = said_by_them.get("standing") or ""
    state = "ok" if standing == "ACTIVE" else "warn"

    name = said_by_them.get("funder_name") or scheme.name
    product = (said_by_them.get("product_name") or "").strip()
    says = said_by_them.get("said") or ""
    if state == "ok":
        says = (f"{name} confirms this membership is in force"
                + (f", on {product}" if product else "") + ".")

    # STILL NOT THIS PATIENT? THEN NO STANDING IS REPORTED AS THEIRS.
    #
    # Either the funder refused the code this patient's name points at, or no
    # single beneficiary on the policy is them. Both end the same way: the
    # only answer in hand is about somebody else, and passing it off as this
    # patient's is worse than having asked nothing. `standing` is emptied
    # rather than left at the other person's ACTIVE or TERMINATED, because
    # every screen downstream reads that word as a fact about the patient on
    # the record.
    #
    # Red rather than amber. A dispensing against a card the funder places
    # under another person's name is not a thing to go ahead with and look at
    # afterwards, and the biometric decision below is about them too.
    # EXCEPT WHEN THE FUNDER'S ANSWER IS THE THING BEING PHOTOGRAPHED.
    #
    # Their rehearsal estate generates a person per enquiry, so this comparison
    # fails on nearly every lookup there - Alliance answered an ACTIVE
    # membership as "Pebble Lagoon" with their own message "Member found.", and
    # this emptied the standing and reddened the mark, which at a counter reads
    # as the member not being found at all. Their answer was ACTIVE and ours
    # was the only thing on the screen.
    #
    # `nexus.conformance` already stands down the trimming, the suffix retry
    # and the roster matching so that their answer is the result. This is the
    # last piece of this product's reading that was still overriding it. The
    # mode cannot engage against a real funder, so no live dispensing loses
    # the check. See `nexus.conformance`.
    if said_by_them.get("name_agrees") is False and not nexus.conformance():
        roster = said_by_them.get("policy") or []
        who = said_by_them.get("member") or {}
        other = " ".join(part for part in (who.get("first_name"),
                                           who.get("last_name")) if part).strip()
        state = "bad"
        standing = ""
        at = answered_under or "the blank one"
        if roster and not _which_of_them(patient, roster):
            # THE NUMBER BELONGS TO ANOTHER FAMILY, which no dependant code
            # fixes. Said as the whole sentence: "check the dependant code"
            # would send a pharmacist to the one field that is not wrong.
            whose = (f"{getattr(patient, 'first_name', '')} "
                     f"{getattr(patient, 'last_name', '')}").strip()
            says = (
                f"This membership number is not this patient's. {name} place "
                f"{len(roster)} "
                + ("person" if len(roster) == 1 else "people")
                + f" on {policy} and none of them is {whose}"
                + (f" - dependant code {at} is {other}." if other else ".")
                + " The number on this patient's record needs re-reading from"
                  " their card; the dependant code is not what is wrong.")
            # AND THE SAME ON THE REHEARSAL ESTATE, where no roster can ever
            # match because the people on it are generated per enquiry. The
            # standing mark is where a pharmacist looks FIRST, so this is the
            # copy that does the damage. See `nexus.on_rehearsal`.
            if nexus.on_rehearsal():
                says = (
                    f"{name} answered with a name that is not {whose}, but "
                    f"this pharmacy is connected to NH263's rehearsal "
                    f"service, which makes up the people it describes. That "
                    f"says nothing about this membership number and the card "
                    f"does not need re-reading on account of it. Live "
                    f"answers need NH263's production address, which they "
                    f"issue.")
        else:
            says = (
                f"{name} answered about somebody else. Dependant code {at} on "
                f"{policy} is "
                + (f"{other}" if other else "a different beneficiary")
                + f", not {getattr(patient, 'first_name', '')} "
                f"{getattr(patient, 'last_name', '')}".rstrip()
                + ". Their own code on this policy could not be confirmed just"
                  " now, so nothing about this patient's cover has been"
                  " established. Asking again may settle it.")

    # AND IF ANOTHER CODE IS WHAT ANSWERED, THE RECORD IS CORRECTED HERE.
    #
    # The funder is the authority on their own dependant codes, and this is
    # their answer about this membership, not a guess from a name. Leaving the
    # wrong code on the patient would mean the claim that follows asks the
    # question that already failed - the lookup would look fixed and the money
    # would still not move.
    #
    # It is said out loud rather than done quietly, because a dispenser who
    # sees the card should know the two disagree.
    # THE MEMBERSHIP NUMBER THE FUNDER ANSWERED ON, FIRST.
    #
    # 958 of this pharmacy's 3,950 patients are held with the dependant code
    # written onto the end of the number - "2015582351-00" - and their
    # platform matches nobody on that form. The lookup now asks on the number
    # without it, so the LOOKUP is fixed; a record that keeps the glued form
    # still sends the broken number on every claim, enrolment and fingerprint
    # verification after this one, because those read the column.
    #
    # So the column is corrected, and ONLY by an answer: this runs where the
    # funder has just returned this beneficiary on this number. That is the
    # difference between fixing 958 records and guessing at 958 records - a
    # regex over the column would have written an inferred dependant code onto
    # 614 of them, where the glued code and the filed one disagree, and
    # collapsed five patients of one family onto a single identity. The code
    # below has always taken the funder's word for the dependant code. The
    # number is the same kind of fact and is now taken the same way.
    renumbered = ""
    if answered_number and answered_number != policy:
        patient.medical_aid_number = answered_number
        db.commit()
        renumbered = answered_number
        says = (f"{says} {name} answered on membership number "
                f"{answered_number}, so the dependant code that was written "
                f"onto the end of it has been taken off the record.").strip()

    corrected = ""
    if answered_under != filed:
        patient.dependent_code = answered_under
        db.commit()
        corrected = answered_under
        says = (f"{says} {name} knows this member under dependant code "
                f"{answered_under or 'none'}, not the "
                f"{filed or 'blank one'} on file, so the record has been "
                f"corrected to match their answer.").strip()

    # AND IF THE TWO NAMES ARE IN THE WRONG TWO BOXES, SO IS THAT.
    #
    # A card printed MUZVIDZIWA EMMAH gets typed in the order it is printed,
    # and the record then holds the right two names the wrong way round. The
    # lookup no longer calls that a different person - see
    # `nexus_member.names_are_swapped` - but a record left that way goes on
    # being wrong everywhere else it is read: on the label, on the claim, in
    # next month's search for the patient, and in the funder's own matching
    # the next time anybody looks them up by name.
    #
    # NOTHING OF THEIRS IS COPIED IN. The two values already on the record
    # change places and that is all, so their spelling cannot overwrite ours
    # and no name can be invented - which also means a rehearsal estate
    # answering with a generated person cannot touch a real patient's name,
    # because a generated name does not agree with ours either way round.
    if not nexus.conformance() and nexus_member.names_are_swapped(
            said_by_them.get("member") or {},
            {"first_name": getattr(patient, "first_name", ""),
             "last_name": getattr(patient, "last_name", "")}):
        patient.first_name, patient.last_name = (
            patient.last_name, patient.first_name)
        db.commit()
        # Said out loud, like the dependant code above: somebody holding the
        # card should know the record has been changed, and which way round it
        # now reads.
        says = (f"{says} This record had the two names the other way round, "
                f"which is why {name} looked like an answer about somebody "
                f"else. It now reads "
                f"{patient.first_name} {patient.last_name}.").strip()

    # AND THEIR DATE OF BIRTH, WHICH IS WHAT DECIDES THE AGE BAR.
    #
    # Their 6.3 lets a claim for a child under the bar travel with no
    # biometric object at all, and their platform says so in as many words -
    # NX1230, "Claim has been allowed without biometrics because the
    # beneficiary is under 6 years old". Two places in this product read an
    # age to decide that: `biometric_mode.decide` and
    # `claim_switch.bypass_reason`. BOTH read it off the patient record, and a
    # dependant captured at a counter routinely has no date of birth on file -
    # "ID not on file" is printed on the screen beside the ones that failed.
    #
    # So the age was unknown, the claim fell through to the NOT_ENROLLED
    # branch, the counter was offered "Enrol this member" for a baby who
    # cannot give a fingerprint, and the claim went out carrying a bypass.
    # Alliance answered NX1225, "Not authorised to submit biometric bypass",
    # in the same reply as NX1230, and rejected it: USD 10.00 claimed,
    # USD 0.00 paid, the whole of it left on a patient whose scheme covers it.
    #
    # Their answer has carried this date all along. Writing it here fixes both
    # readers at once and the `dateOfBirth` the claim itself sends.
    #
    # ONLY WHERE OURS IS BLANK. A date somebody typed off a card is not
    # overwritten by a lookup - that is the same rule the names follow two
    # blocks above, and it keeps a rehearsal estate's generated person from
    # stamping a birthday onto a real patient.
    theirs = str((said_by_them.get("member") or {}).get("date_of_birth")
                 or "").strip()[:10]
    if theirs and not getattr(patient, "date_of_birth", None):
        try:
            patient.date_of_birth = date.fromisoformat(theirs)
            db.commit()
            says = (f"{says} {name} gave this beneficiary's date of birth as "
                    f"{theirs}, which was not on file, so the record now has "
                    f"it.").strip()
        except (ValueError, TypeError):
            # Unreadable is left alone rather than guessed at. The claim's own
            # age bar then stays unknown, which is the honest answer.
            pass

    # THEIR WORD ON THE PRINTS, KEPT, BECAUSE THE CLAIM CANNOT ASK FOR IT.
    #
    # Their 6.3 lets a claim travel with no biometric object for a beneficiary
    # they register as having no readable fingerprints - but that registration
    # is their answer to THIS call, made when a patient is chosen, and the
    # claim is built later when the sale is settled. Without this the counter
    # said "no print is needed, they have no readable prints" and the claim
    # then went out with a bypass reason anyway: two statements about one
    # dispensing that did not agree.
    #
    # Written the same way the dependant code is corrected from their answer,
    # and it is a word about a membership rather than anything biometric.
    told = str((said_by_them.get("biometric") or {}).get("state") or "").strip()
    if told and told != "UNKNOWN" and \
            str(getattr(patient, "biometric_enrolment", "") or "") != told:
        patient.biometric_enrolment = told
        db.commit()

    # AND THEIR FUND, FOR THE SAME REASON AND AT THE SAME COST: none.
    #
    # One administrator runs many funds and this reply says which of them
    # this membership is on. The fund decides the vault a fingerprint is
    # matched against and the account a claim settles into, and nothing on
    # this side can work it out - a scheme is linked to whichever fund
    # somebody set up, and `claim_switch.decide` then picks between a
    # society's funds by currency and, where several share one, by row id.
    #
    # That guess is why Care Xpress saw "Cimas has rejected this fingerprint
    # without saying a reason" on patients whose prints were fine: on 19
    # November 2026, of every print sent under a fund the funder had not
    # named, NOT ONE matched. The same wrong fund priced their claim in ZWG.
    #
    # This is the answer that was already in hand. It is written here rather
    # than fetched later precisely so `route_in` - which the sidebar badge
    # asks on every navigation - stays network-free.
    their_fund = str(said_by_them.get("fund_code") or "").strip().upper()
    # AND ONLY IF IT IS THEIR ANSWER AND NOT OURS ECHOED BACK. An ordinary
    # lookup sends the fund code and gets it returned; see `their_own_answer`
    # at the top of this function. A fund we asked under proves nothing, so it
    # does not get written down as something they said.
    asked_under = str(getattr(way.funder, "switch_fund_code", "")
                      or "").strip().upper()
    if their_fund and (their_own_answer or their_fund != asked_under) and str(
            getattr(patient, "funder_fund_code", "") or "") != their_fund:
        patient.funder_fund_code = their_fund
        patient.funder_fund_seen_at = datetime.utcnow()
        db.commit()

    log.info("member standing: %s answered on %s/%s after asking %s (txn %s)",
             name, answered_number, answered_under or "blank",
             ", ".join(f"{n}/{c or 'blank'}"
                       for n, c in zip(asked_numbers, asked)) or "nothing",
             txn)

    return {
        "state": state,
        # Their platform answered the same lookup differently minutes apart on
        # 23 October 2026, so even a good answer is worth being able to repeat.
        "retry": True,
        "standing": standing,
        "said": says,
        "funder_name": name,
        "product_name": product,
        # THEIR FUND AND THEIR CURRENCY, which `gateway.eligibility` now
        # passes through rather than discarding. On this screen it is how a
        # dispenser sees that the scheme on file and the fund the funder
        # answered on are two different pockets.
        "fund_code": said_by_them.get("fund_code") or "",
        "currency": said_by_them.get("currency") or "",
        "benefits_said": benefits.get("said") or "",
        # WHAT THEIR PLATFORM ITSELF SAID, UNEDITED.
        #
        # `said` above is this product's sentence about their answer, and it
        # is the one a dispenser should read. It is not the one NH263 should
        # read: their conformance tests are answered with their own
        # `messages[].description`, and this screen could not show a single
        # word of it - every lookup parsed their messages, used them to decide
        # a colour, and dropped them.
        "their_message": said_by_them.get("their_message") or "",
        "policy": said_by_them.get("policy") or [],
        "conformance": nexus.conformance(),
        # THE RECORD THEY HOLD, WHICH WAS READ AND THEN THROWN AWAY.
        #
        # Every one of these fields already came back in this reply and was
        # parsed by `nexus_member._person`. Two things were done with them -
        # the name was compared against the patient, and the dependant code
        # was corrected - and then the screen was handed a coloured shield and
        # a sentence. So the one check a counter actually performs, that the
        # card belongs to the person holding it, was being done silently by
        # software and could not be done at all by the person standing there.
        #
        # ONLY THE BENEFICIARY THAT WAS ASKED ABOUT. The rest of a family's
        # birth dates and identity numbers are not what was asked for and not
        # this pharmacy's to show; `policy` above stays the only exception and
        # only when a wrong code makes the roster the answer.
        #
        # The contact details are not here either. They came back, nobody at a
        # till needs them to check a card, and a screen that shows somebody's
        # telephone number because it happened to arrive is how a record turns
        # into a liability.
        "member": {k: v for k, v in (said_by_them.get("member") or {}).items()
                   if k not in ("phone", "email")},
        "biometric": said_by_them.get("biometric") or {},
        # WHICH OF THEIR THREE CLAIM MODES THIS MEMBER IS GOING TO USE.
        #
        # Decided here because this is where their answer about the member
        # already is: the enrolment status came back with this lookup, the
        # beneficiary's date of birth came back with it too, and the funder
        # is in hand. Deciding it anywhere else would mean asking them twice,
        # and the counter already waits once.
        #
        # THAT COMMENT USED TO SAY "the beneficiary's date of birth is on the
        # patient", and that was the bug: on a dependant it routinely is not.
        # See `biometric_mode`.
        # THEIR DATE OF BIRTH, NOT OURS, and said explicitly rather than
        # left to the patient record. The block above writes it onto the
        # record where ours was blank, but the age bar is THEIR rule about
        # THEIR beneficiary and their answer is the authority on it - and
        # passing it means this reply is right even on the run that wrote it.
        "biometric_mode": biometric_mode.decide(
            db, funder=way.funder, patient=patient,
            member_number=policy, dependent_code=answered_under,
            enrolment=said_by_them.get("biometric") or {},
            date_of_birth=(said_by_them.get("member") or {})
                          .get("date_of_birth") or None,
            scheme_name=name),
        "beneficiaries_on_policy": said_by_them.get("beneficiaries_on_policy") or 0,
        #: The dependant code their platform actually answered under, where it
        #: differed from the one on file and the record was corrected to it.
        "dependant_code_corrected": corrected,
        #: THE NUMBER THEY ANSWERED ON, where it differed from the one on file
        #: and the record was corrected to it - the glued dependant code taken
        #: off "2015582351-00", which 958 of this pharmacy's patients carry.
        #:
        #: Computed here since the renumbering was written and then DROPPED on
        #: the way out, so the column changed underneath a console that went
        #: on sending the old number on every claim, enrolment and fingerprint
        #: verification afterwards. A correction nobody is told about is a
        #: correction that only fixes the database.
        "membership_number_corrected": renumbered,
        #: WHAT WAS ACTUALLY PUT TO THEM, AND WHICH QUESTION ANSWERED.
        #:
        #: This walk asks per (membership number, dependant code) pair and
        #: tries up to four codes against up to two forms of the number. It
        #: narrated that work in the sentence on a FAILURE and said nothing at
        #: all on a success - so a green mark could not be told apart from a
        #: green mark that answered on the third blind guess, and the one
        #: question worth asking when a fingerprint is then refused - "which
        #: beneficiary did we actually ask about?" - had no answer anywhere in
        #: the product. It had to be asked of NH263's own switch log.
        #:
        #: `asked_under` and `asked_number` are stated even when nothing was
        #: corrected. The two `_corrected` fields above report only a
        #: DIFFERENCE, which means the ordinary case - the record was right -
        #: left the console with no record of what was sent at all.
        "asked_under": answered_under,
        "asked_number": answered_number,
        "codes_asked": list(asked),
        "numbers_asked": list(asked_numbers),
        "checked_at": datetime.utcnow().isoformat(),
        "transaction_id": txn,
    }
