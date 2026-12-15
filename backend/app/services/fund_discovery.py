"""Ask the funder which of their funds a member is actually on.

THE PHARMACY WAS BEING ASKED A QUESTION ONLY THE FUNDER CAN ANSWER.

`nexus_funders` ships NH263's whole register, so no code has to be obtained
from anybody. What nobody here can know is which of an administrator's funds a
given patient is on: thirteen of this installation's unlinked schemes are
ambiguous, and every one of them is ambiguous between funds of a SINGLE
administrator - "Cimas Usd Manual" is either Cimas Tongaat Hulett or Cimas
Healthguard International, "Fmh Usd Manual" either FMH ZAOGA or FMH MSU
Student. That is on the member's card, not in this database, and
`nexus_funders.load` refuses to guess it from a name for good reason.

But the funder knows, and their own platform will say so.

HOW, which turns on a quirk of their validator rather than on their document.

Their section 2.2 marks funderCode and fundCode both compulsory and their live
validator refuses both together: "Provide exactly one of fundCode or
funderCode". Exactly one goes. Every ordinary lookup this software makes sends
the FUND code, because that is the fund the claim will be filed under - and
their reply then echoes it, which is why an ordinary lookup tells us nothing we
did not already say.

Sent the FUNDER code instead - the administrator, which a scheme's name does
identify - their platform resolves the member to one of that administrator's
funds itself and names it in the reply. Observed 17 October 2026: "asked with a
funder code alone they answered for a fund of their own choosing, and fundCode
came back in the reply naming one we did not ask for."

That reply is the answer to the question the pharmacy was being asked to guess.

PROVEN, AND THEIR ANSWER IS DETERMINISTIC. Tested against their live platform
on 23 October 2026, practice 270822, test indicator Y: First Mutual Health
answered `fundCode: FMHZW`, `productName: First Mutual Health`, currency ZWG.
Asked three times over against each of six memberships, their platform returned
the identical fund, standing and product every single time, eighteen for
eighteen. An earlier reading of this file claimed they equivocated - the same
lookup answering twice in five - and that was wrong: what varied between those
five attempts was the dependant code, which this software was changing without
noticing it had.

WHICH MAKES THE DEPENDANT CODE THE WHOLE GAME. It is what decides whether
there is a beneficiary to find at all, and it is per member, not per scheme:
of six Cellmed memberships, four answered under suffix 00 and two answered
under both, while 01 drew "no beneficiary" for the other four. Records imported
into this installation carry 00 by default, which is the importer's choice and
not any funder's convention - NH263 number a principal 01 - so a single "no
beneficiary" is far more likely to be the suffix than the membership.

So the screen offers "Ask again" rather than retrying by itself. A retry hidden
inside the call would hide a membership number that is genuinely wrong, which
is the fault a pharmacist can actually fix, and it would hide the suffix
question too - which is theirs to explain and worth putting to them.

WHY THIS IS A SEPARATE CALL AND NOT THE ORDINARY ONE

Because what is safe for discovery is not safe for a claim. Letting their
platform choose the fund on a claim means an administrator with four funds in
two currencies has one picked for it, and a claim paid into the wrong currency
is found a month later on a remittance. So the fund a claim goes under stays
the fund the pharmacy pointed the scheme at, deliberately, and this call exists
only to tell a human which fund that ought to be.

NOTHING IS LINKED AUTOMATICALLY, AND ONE SCHEME ROW IS NOT ONE FUND.

This file used to say a pharmacy "may" hold two funds' members under one scheme
row. It does. "Cellmed Usd Manual" carries 166 members at CareXpress and their
own administrator puts them on at least two different funds - three memberships
on Cellmed Diaspora Plan, two on Cellmed Premium USD, answered stably and
repeatedly. There is no single correct fund code to write against that row.

So this reports, with the membership it asked about, and a person decides. The
fund a claim is filed under is settled per dispensing by the member lookup that
`member_standing` now performs before anything is counted, and the link on the
scheme row is the fallback for when nobody could be asked - not the other way
round.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from .. import nexus_funders
from . import gateway, nexus, nexus_member

log = logging.getLogger(__name__)


class CannotAsk(Exception):
    """There is no question to put, and the sentence says what is missing."""


def _administrator(scheme) -> tuple[str, str]:
    """The funder code to ask under, and who that is in words.

    Taken from the candidate funds their register offers for this scheme's
    name. Where the candidates disagree about the administrator the name is
    not even that much evidence, and asking under a guessed administrator
    would produce a confident answer about the wrong society.
    """
    likely = nexus_funders.suggest(scheme.name, scheme.currency_code or "",
                                   limit=99)

    # NO FUND NAME MATCHES, AND THE ADMINISTRATOR STILL MIGHT.
    #
    # Every one of Maisha Health Fund's five funds is branded "Ecosure Health
    # Fund", so a scheme called "Maisha Health Manual" shares no word with any
    # fund in their register and scored nothing - while sharing the obvious
    # word with the administrator that holds all five. This call needs only the
    # administrator, so matching their name is enough to put the question, and
    # their platform then picks which Ecosure fund the member is on. Which is
    # the entire point of asking them.
    if not likely:
        theirs = _by_administrator_name(scheme.name)
        if theirs:
            return theirs

    if not likely:
        raise CannotAsk(
            f"Nothing in NH263's register ({nexus_funders.PUBLISHED}) resembles "
            f"{scheme.name}"
            + (f" among their {scheme.currency_code} funds"
               if scheme.currency_code else "")
            + ", so there is no administrator to put the question to. This is "
              "the case to ask NH263 about.")

    # `suggest` does not return the funder code, so it is read back off the
    # register by the fund code it did return.
    codes = {}
    for item in likely:
        fund = nexus_funders.by_fund_code(item["fund_code"])
        if fund:
            codes.setdefault(fund["funder_code"], fund["administrator"]
                             or fund["funder_code"])
    if len(codes) != 1:
        named = ", ".join(sorted(codes.values()))
        raise CannotAsk(
            f"{scheme.name} resembles funds at more than one administrator "
            f"({named}), so there is no single one to ask. Point it at a fund "
            f"by hand instead.")
    code, who = next(iter(codes.items()))
    return code, who


def _by_administrator_name(name: str) -> tuple[str, str] | None:
    """The administrator whose own name a scheme's name resembles.

    Scored on words in common, the same test `nexus_funders.suggest` uses on
    fund names, and refused on a tie: two administrators sharing a word with
    one scheme is not evidence, and asking the wrong society produces a
    confident answer about somebody else's member.
    """
    def words(text: str) -> set:
        cleaned = text or ""
        for mark in "():,;.-/&'\"":
            cleaned = cleaned.replace(mark, " ")
        return {part.lower() for part in cleaned.split()
                if len(part) > 2 and part.lower() not in {
                    "manual", "medical", "aid", "society", "health", "fund",
                    "scheme", "the", "and", "usd", "zwl", "zwg", "administrator"}}

    wanted = words(name)
    if not wanted:
        return None
    best = []
    for code, who in nexus_funders.ADMINISTRATORS.items():
        shared = wanted & (words(who) | {code.lower()})
        if shared:
            best.append((len(shared), code, who))
    best.sort(reverse=True)
    if not best or (len(best) > 1 and best[0][0] == best[1][0]):
        return None
    return best[0][1], best[0][2]


def ask_the_funder(db: Session, scheme, patient, provider: dict) -> dict:
    """Which fund this funder says this member is on.

    Raises `CannotAsk` where the question cannot be put, and `GatewayError`
    where it was put and refused - their refusals are the useful part of this
    and are passed through in their own words, because "Provider not launched
    for soft-launch fund/funder: X" is a different problem from "no beneficiary
    found" and the two need different people.
    """
    funder_code, administrator = _administrator(scheme)

    policy = str(getattr(patient, "medical_aid_number", "") or "").strip()
    national = str(getattr(patient, "id_number", "") or "").strip()
    if not (policy or national):
        raise CannotAsk(
            "A funder matches a member on a membership number or a national "
            "identity number, and this patient has neither on file, so there "
            "is nobody for them to look up.")

    practice = str(provider.get("ahfoz_number") or "").strip()
    if not practice:
        raise CannotAsk(
            "NH263 will not answer an enquiry that does not say which pharmacy "
            "is asking, and this pharmacy has no AHFoZ number recorded.")

    creds = nexus.Credentials()
    creds.require(nexus.Credentials.FOR_LOOKUP)

    member = {
        "policy_number": policy,
        "dependent_code": str(getattr(patient, "dependent_code", "") or "").strip(),
        "national_id": national,
    }
    body = nexus_member.request(
        member,
        practice_number=practice,
        # THE WHOLE POINT OF THIS CALL: the administrator and no fund, so that
        # the fund in the reply is theirs rather than ours echoed back.
        funder_code=funder_code,
        fund_code="",
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator(),
    )

    txn = gateway.new_transaction_id()
    started = time.monotonic()
    try:
        reply = nexus_member.ask(body, timeout=gateway.LOOKUP_TIMEOUT_SECONDS)
    except nexus.NexusError as exc:
        gateway.record(db, transaction_id=txn, kind="eligibility",
                       funder_id=f"NX_{funder_code}", switch_id="HEALTH_263",
                       request=body,
                       response=getattr(exc, "body", None) or {"said": exc.detail},
                       status="REJECTED" if exc.answered else "FAILED",
                       error_code=exc.code, http_status=0, started=started)
        db.commit()
        raise gateway.GatewayError(exc.code, exc.detail, answered=exc.answered,
                                   body=getattr(exc, "body", None)) from None

    gateway.record(db, transaction_id=txn, kind="eligibility",
                   funder_id=f"NX_{funder_code}", switch_id="HEALTH_263",
                   request=body, response=reply,
                   status="PROCESSED", error_code="", http_status=200,
                   started=started)
    db.commit()

    try:
        said = nexus_member.read(
            reply, suffix=str(getattr(patient, "dependent_code", "") or "").strip())
    except nexus_member.NotFound as exc:
        # THEIR REFUSAL IS STILL AN ANSWER ABOUT LAUNCH. A lookup that reaches
        # their platform and finds no beneficiary proves this pharmacy IS
        # launched for that administrator, which is worth saying - the two
        # failures read identically on a screen and are weeks apart in effort.
        raise gateway.GatewayError(
            "MEMBER_NOT_COVERED",
            f"{administrator} answered, so this pharmacy can reach them, but "
            f"they have no beneficiary on that membership. {exc}",
            answered=True) from None

    theirs = (said.get("fund_code") or "").strip().upper()
    fund = nexus_funders.by_fund_code(theirs) if theirs else None
    return {
        "scheme_id": scheme.id,
        "scheme": scheme.name,
        "asked_under": funder_code,
        "administrator": administrator,
        # The membership the answer is about, so nobody treats one member's
        # fund as the whole scheme's without knowing whose it was.
        "membership": policy or f"national ID on file for {patient.id}",
        "fund_code": theirs,
        "fund": (fund or {}).get("name", ""),
        "fund_currency": (fund or {}).get("currency", ""),
        "product_name": said.get("product_name") or "",
        "standing": said.get("standing") or "",
        "transaction_id": txn,
        "said": _in_words(scheme, administrator, said, fund, theirs),
    }


def _in_words(scheme, administrator: str, said: dict, fund: dict | None,
              theirs: str) -> str:
    """What was learned, for somebody deciding whether to act on it."""
    product = (said.get("product_name") or "").strip()
    named = f" They call the member's product {product}." if product else ""

    if not theirs:
        return (f"{administrator} recognised this member but did not name a "
                f"fund in their reply, so there is nothing here to point "
                f"{scheme.name} at.{named}")
    if fund is None:
        return (f"{administrator} answered on fund {theirs}, which is not in "
                f"NH263's register as this software holds it "
                f"({nexus_funders.PUBLISHED}). Their register has been "
                f"reissued, or this code is one to ask them about.{named}")

    wrong_currency = (scheme.currency_code
                      and fund["currency"].upper()
                      != scheme.currency_code.strip().upper())
    warn = ""
    if wrong_currency:
        # THE ONE ANSWER NOT TO ACT ON. Their funds settle per currency, so
        # pointing a USD scheme at a ZWG fund is a claim paid in the other
        # currency - and this is the shape of that mistake arriving with a
        # funder's authority behind it.
        warn = (f" This scheme is recorded in {scheme.currency_code} and that "
                f"fund settles in {fund['currency']}, so this member is "
                f"probably on a different scheme from the one they are filed "
                f"under here. Check the card before pointing anything at it.")

    return (f"{administrator} says this member is on {fund['name']}, which is "
            f"fund {fund['fund_code']} settling in {fund['currency']}.{named}"
            f" That is their answer about one member of {scheme.name}, not "
            f"about all of them.{warn}")


#: Returned by the fund walk when it never got to ask - no credentials, or an
#: administrator with nothing to choose between. DIFFERENT FROM "", which
#: means they were asked by name and hold this membership on none of them.
#: Collapsing the two is what let a failure to ask look like an answer.
#: Not a control character: `no-control-character-hides-in-source` forbids
#: one in this repo, and an exclamation mark cannot begin a fund code.
_COULD_NOT_ASK = "!could-not-ask"


def the_fund_they_answer_on(db: Session, *, funder_code: str,
                            administrator: str, policy: str, suffix: str,
                            national: str = "", practice: str = "") -> str:
    """Which of ONE administrator's funds a membership is actually on.

    THE SAME TRICK AS `ask_the_funder`, WITH NOTHING HUMAN IN THE WAY.

    That call exists to tell a person which fund a scheme row ought to point
    at, and it takes a scheme and a patient and answers in sentences. This one
    takes a membership number and a dependant code and answers with a fund
    code or nothing at all, because its caller is the member lookup itself and
    there is a patient at the counter.

    WHY IT IS NEEDED AT THE COUNTER AND NOT ONLY IN A SETTINGS SCREEN.

        "because we the user fails to select the perfect funder ... whatever
        type of medical aid the user select the system is the one that has to
        figure out which funder it is [whichever gives a successful lookup]
        and set that one as the one, users dont have to waste their time
        looking"

    Exactly right, and the machinery was all here. `member_standing` walks
    every plausible DEPENDANT CODE before it gives up, and it never walked the
    FUND - so a Cimas member on Cimas Tongaat Hulett, looked up against a
    scheme row pointing at Cimas USD, drew "no beneficiary" under every suffix
    and was reported as a membership nobody could find. Four funds share the
    funder code CIMAS and only one of them holds that person.

    ONE CALL, NOT FOUR. Their platform resolves the fund itself when asked
    with the administrator and no fund - their validator insists on exactly
    one of the two - so this does not probe the family a fund at a time. That
    is both faster and the thing NH263 actually offer; walking the register
    would be four lookups to learn what one asks.

    IT NEVER RAISES. Every caller is already handling a refusal and is in the
    middle of composing one for a screen; a failure to improve on that refusal
    is not an event, it is the ordinary case. An empty string means "no better
    answer", and the refusal the caller already had stands.
    """
    policy = (policy or "").strip()
    funder_code = (funder_code or "").strip().upper()
    practice = (practice or "").strip()
    if not (policy and funder_code and practice):
        return ""

    # NAMED FIRST, BECAUSE THE ADMINISTRATOR-ONLY CALL IS A LOTTERY.
    #
    # THE FAULT THIS FIXES, reported by the dispensary on 15 December 2026 and
    # measured against production the day before. Their platform is documented
    # to resolve the fund when asked with the administrator and no fund code.
    # It does not. The measurement is in `_each_fund_by_name` below: one
    # membership, one afternoon, sixteen identical asks, three different
    # answers - and the fund it names is whichever one it happened to pick.
    #
    # That answer was then written into `patients.funder_fund_code`, a column
    # whose whole meaning is "the fund their own platform named", and
    # `named_fund` hands it to BOTH the routing and the money. So the fund a
    # claim went to, and the currency it was denominated in, were decided by a
    # coin toss. At Care Xpress 404 of 754 patients carrying a discovered fund
    # had its currency contradict their own scheme: CELLMED USD MANUAL members
    # claimed in ZiG, FMH USD MANUAL members sent to FIRST MUTUAL HEALTH ZWG.
    # A dispensary reported it as "we are billing ZWL on USD and USD on ZWL".
    #
    # It is also both halves of the other report. A 411 "no beneficiary" whose
    # body still names the member is this: they were asked about a fund the
    # member is not on, and answered about that fund. The counter read it as a
    # verdict on the person.
    #
    # THE NAMED WALK WAS ALREADY HERE AND ALREADY RIGHT - "asked with each
    # fund code NAMED, the same three calls answer the same way every time" -
    # and it was wired into the failure branch, where it could only help
    # somebody whose lookup had already failed. Everyone whose lookup WORKED
    # got the lottery. See `a-fix-that-covers-the-fallback-path-is-not-the-fix`.
    #
    # So it runs first. The administrator-only call is kept for the one thing
    # it can still do honestly: answer when there is nothing to walk.
    walked = _each_fund_by_name(
        db, funder_code=funder_code,
        administrator=administrator or funder_code,
        policy=policy, suffix=(suffix or "").strip(),
        national=(national or "").strip(), practice=practice,
        deadline=time.monotonic() + gateway.LOOKUP_TIMEOUT_SECONDS)
    if walked != _COULD_NOT_ASK:
        # Including "": they were asked by fund and hold nobody. The
        # administrator-only call cannot improve on that, and asking it would
        # put a fund on the record that nothing confirmed.
        return walked

    try:
        creds = nexus.Credentials()
        creds.require(nexus.Credentials.FOR_LOOKUP)
        body = nexus_member.request(
            {"policy_number": policy,
             "dependent_code": (suffix or "").strip(),
             "national_id": (national or "").strip()},
            practice_number=practice,
            # The administrator alone. See this module's docstring: with a
            # fund code in it their reply only echoes the fund we named, and
            # the fund we named is the thing in doubt.
            funder_code=funder_code,
            fund_code="",
            system_identifier=creds.nexus_system_identifier,
            auth_key=creds.nexus_auth_key,
            test_indicator=nexus.test_indicator(),
        )
    except Exception:                                          # noqa: BLE001
        return ""

    txn = gateway.new_transaction_id()
    started = time.monotonic()
    try:
        reply = nexus_member.ask(body, timeout=gateway.LOOKUP_TIMEOUT_SECONDS)
    except Exception as exc:                                   # noqa: BLE001
        # RECORDED EVEN THOUGH IT IS SWALLOWED. This call is invisible on the
        # screen by design, and an invisible call that leaves no trace is one
        # nobody can account for afterwards when a funder asks why their
        # platform was asked twice about one person.
        try:
            gateway.record(db, transaction_id=txn, kind="eligibility",
                           funder_id=f"NX_{funder_code}", switch_id="HEALTH_263",
                           request=body,
                           response=getattr(exc, "body", None)
                           or {"said": str(exc)},
                           status="FAILED",
                           error_code=getattr(exc, "code", "") or "",
                           http_status=0, started=started)
            db.commit()
        except Exception:                                      # noqa: BLE001
            db.rollback()
        return ""

    try:
        gateway.record(db, transaction_id=txn, kind="eligibility",
                       funder_id=f"NX_{funder_code}", switch_id="HEALTH_263",
                       request=body, response=reply, status="PROCESSED",
                       error_code="", http_status=200, started=started)
        db.commit()
    except Exception:                                          # noqa: BLE001
        db.rollback()

    try:
        said = nexus_member.read(reply, suffix=(suffix or "").strip())
    except Exception:                                          # noqa: BLE001
        # THEY ANSWERED ABOUT ONE FUND, NOT ABOUT THE ADMINISTRATOR.
        #
        # This read "they hold nobody on it, which is the answer the caller
        # already has" - and that was true only while their platform really
        # did resolve the fund itself. It does not: it picks one of the
        # administrator's funds, differently from session to session. So a
        # blank here means "nobody on whichever fund they happened to pick",
        # which is not an answer about the membership at all.
        # The walk already ran above and said it could not ask, so there is
        # nothing to retry here. Mapped rather than returned: the sentinel is
        # this module's private business and must never reach a caller, who
        # would write it into `funder_fund_code` and route a claim at a fund
        # named "!could-not-ask".
        again = _each_fund_by_name(
            db, funder_code=funder_code,
            administrator=administrator or funder_code,
            policy=policy, suffix=(suffix or "").strip(),
            national=(national or "").strip(), practice=practice,
            deadline=started + gateway.LOOKUP_TIMEOUT_SECONDS)
        return "" if again == _COULD_NOT_ASK else again

    theirs = str(said.get("fund_code") or "").strip().upper()
    if not theirs:
        return ""
    log.info("NH263 put membership on fund %s at %s", theirs,
             administrator or funder_code)
    return theirs


def _each_fund_by_name(db: Session, *, funder_code: str, administrator: str,
                       policy: str, suffix: str, national: str,
                       practice: str, deadline: float) -> str:
    """Ask each of one administrator's funds BY NAME, and stop at the holder.

    WHY THIS EXISTS, AND WHY "ONE CALL, NOT FOUR" WAS NOT ENOUGH.

    The call above asks with the administrator and no fund code, because their
    platform is documented to resolve the fund itself. Measured against their
    PRODUCTION service on 14 December 2026, FLIMAS membership a membership this pharmacy holds under
    01, asked that way sixteen times in one afternoon:

        FMFUZW  thirteen times   no beneficiary at all
        FLMUZW  twice            the patient on our record, ACTIVE
        FLMSZW  once             the patient on our record, TERMINATED

    It does not resolve the fund. It picks one, and it picks a different one
    from one session to the next - so the same card, the same minute, answered
    "unknown", "active" and "terminated". A counter was told their patient had
    no beneficiary on a membership the funder holds and calls ACTIVE.

    Asked with each fund code NAMED, the same three calls answer the same way
    every time. So the lottery is the fallback's problem, not the fallback's
    method: name them.

    THE ADMINISTRATOR-ONLY CALL STILL GOES FIRST. It is one round trip and it
    is usually right, and where it answers nothing here runs at all. This only
    opens when it came back with nothing, which is the case that used to end
    as a refusal.

    BOUNDED BY THE CLOCK, not by a count. There is a patient at the counter,
    and a complete answer nobody waits for is worth less than the partial one
    already in hand - the same rule that stops the suffix walk.

    AND IT DOES NOT STOP AT THE FIRST FUND THAT HOLDS THEM.

    A person can be on two of one administrator's funds, and the same
    membership a membership this pharmacy holds is exactly that: FLMSZW holds the patient on our record
    TERMINATED and FLMUZW holds him ACTIVE. Taking the first hit in register
    order reported TERMINATED about a patient whose funder will pay - which is
    the counter turning away somebody with cover. So a fund that holds them IN
    FORCE wins, and a fund that merely holds them is kept only as the answer of
    last resort.
    """
    family = [f for f in nexus_funders.FUNDS
              if (f[2] or "").upper() == funder_code]
    if len(family) < 2:
        return _COULD_NOT_ASK
    try:
        creds = nexus.Credentials()
        creds.require(nexus.Credentials.FOR_LOOKUP)
    except Exception:                                          # noqa: BLE001
        return _COULD_NOT_ASK

    # BOUNDED BY THE CLOCK, STILL. Asking together made the walk affordable;
    # it did not buy the right to start one with the budget already gone.
    # There is a patient at the counter, and a complete answer nobody waits
    # for is worth less than the partial one already in hand. Returned as ""
    # rather than `_COULD_NOT_ASK` deliberately: the time is spent, so the
    # caller must not go and spend more of it on the administrator-only call.
    if time.monotonic() >= deadline:
        log.info("fund walk for %s stopped on the clock before it began",
                 administrator or funder_code)
        return ""

    asks = []
    for name, _currency, _funder, _submission, fund in family:
        code = (fund or "").strip().upper()
        if not code:
            continue
        try:
            body = nexus_member.request(
                {"policy_number": policy,
                 "dependent_code": (suffix or "").strip(),
                 "national_id": (national or "").strip()},
                practice_number=practice,
                funder_code=funder_code,
                #: NAMED, which is the whole point of this function.
                fund_code=code,
                system_identifier=creds.nexus_system_identifier,
                auth_key=creds.nexus_auth_key,
                test_indicator=nexus.test_indicator(),
            )
        except Exception:                                      # noqa: BLE001
            continue
        asks.append((code, name, body))
    if not asks:
        return _COULD_NOT_ASK

    # ALL OF THEM AT ONCE, BECAUSE A COUNTER CANNOT WAIT FOR THEM IN TURN.
    #
    # This is what kept the reliable method in a fallback. An enquiry answers
    # in 0.9s and a refusal takes 2.6-2.8s, and First Mutual alone has 13
    # funds: asked one after another that is half a minute against a
    # LOOKUP_CEILING of ten seconds, so the walk would stop on the clock and
    # report nothing for the largest administrator on the estate. Asked
    # together it is one round trip of waiting - the slowest of them - and
    # 13 enquiries is a small number for their platform, not a sweep.
    #
    # NO DATABASE WORK INSIDE A THREAD. A Session belongs to one thread, and
    # `gateway.record` commits. The threads do the HTTP and nothing else; the
    # recording happens below on the caller's own session, in register order,
    # so the trail reads the way it always did.
    spent = max(1.0, deadline - time.monotonic())

    def _put(one):
        code, name, body = one
        started = time.monotonic()
        try:
            return code, name, body, nexus_member.ask(
                body, timeout=gateway.LOOKUP_TIMEOUT_SECONDS), None, started
        except Exception as exc:                               # noqa: BLE001
            return code, name, body, None, exc, started

    # THE CLOCK CANNOT BE ALLOWED TO THROW.
    #
    # `pool.map(..., timeout=)` raises TimeoutError out of the iteration, and
    # leaving the `with` block then waits for every call still in flight - so
    # the one thing the deadline exists to prevent, a counter standing still,
    # is what an expired deadline would cause. Worse, the exception would
    # leave this function by a path that returns no answer rather than the
    # honest "could not ask", and callers tell those two apart.
    #
    # So the result is collected without a deadline on the collection itself
    # - every call already carries its own LOOKUP_TIMEOUT_SECONDS, which is
    # what actually bounds this - and an overrun is reported as not having
    # asked.
    try:
        with ThreadPoolExecutor(max_workers=min(len(asks), 8)) as pool:
            answers = list(pool.map(_put, asks))
    except Exception:                                          # noqa: BLE001
        log.exception("the fund walk for %s could not be completed",
                      administrator or funder_code)
        return _COULD_NOT_ASK
    if time.monotonic() > deadline + spent:
        log.info("fund walk for %s came back past its budget; its answer is "
                 "not used", administrator or funder_code)
        return ""

    #: EVERY fund that answered, not the first. Which one wins is decided
    #: after they have all spoken - see the test below on discrimination.
    held_but_not_in_force: list[str] = []
    in_force: list[str] = []
    #: A fund we did not get a usable answer from - a timeout, a dropped
    #: connection, a refusal from their gate. NOT a clean "nobody on this
    #: fund", which IS an answer about that fund.
    never_answered: list[str] = []
    for code, name, body, reply, failed, started in answers:
        txn = gateway.new_transaction_id()
        try:
            gateway.record(
                db, transaction_id=txn, kind="eligibility",
                funder_id=f"NX_{code}", switch_id="HEALTH_263",
                request=body,
                response=(reply if failed is None
                          else (getattr(failed, "body", None)
                                or {"said": str(failed)})),
                status="PROCESSED" if failed is None else "FAILED",
                error_code="" if failed is None
                           else (getattr(failed, "code", "") or ""),
                http_status=200 if failed is None else 0, started=started)
            db.commit()
        except Exception:                                      # noqa: BLE001
            db.rollback()
        if failed is not None:
            never_answered.append(code)
            continue
        try:
            said = nexus_member.read(reply, suffix=(suffix or "").strip())
        except Exception:                                      # noqa: BLE001
            continue
        # THE FUND IS THE ONE WE NAMED, not the one echoed back. Their reply
        # carries the fund we sent, so reading it off the answer would only
        # tell us what we just said - see `a-lookup-echoes-the-fund-we-sent`.
        standing = str(said.get("standing") or "").strip().upper()
        log.info("NH263 hold this membership on %s (%s) as %s, found by "
                 "naming each of %s's funds", code, name, standing or "?",
                 administrator or funder_code)
        if standing == "ACTIVE":
            in_force.append(code)
        else:
            # Held, but not in force. Another of their funds may hold the
            # same person with cover, and that is the one a dispenser needs.
            held_but_not_in_force.append(code)

    # AN INCOMPLETE WALK NEVER NAMES A FUND.
    #
    # The test below counts how many funds hold this member. A fund that
    # never answered is missing from that count, so the count is wrong, and
    # the conclusion drawn from it is wrong in the dangerous direction:
    # measured against their production service, one Cimas membership
    # answered "-", "CTHUZW", "-" on three consecutive walks, because when
    # the other holders happened to fail the one that got through looked
    # like the single discriminating answer.
    #
    # So a walk that could not reach every fund of the family reports
    # nothing, and the pharmacy's own record of the fund stands. Coverage
    # loses to correctness here: an answer we are not sure of is written into
    # a column that decides which vault a claim reaches and what money it is
    # denominated in.
    if never_answered:
        log.info("%d of %s's funds did not answer, so this walk cannot say "
                 "which fund holds the membership", len(never_answered),
                 administrator or funder_code)
        return ""

    # AN ANSWER THAT DOES NOT TELL THE FUNDS APART IS NOT AN ANSWER.
    #
    # MEASURED AGAINST THEIR PRODUCTION SERVICE, 15 December 2026. First
    # Mutual has 13 funds. Asked about ONE membership with each fund NAMED,
    # all thirteen answered ACTIVE - twice over, identically, in 0.7-3.1s
    # each. Their eligibility endpoint does not discriminate by fund for this
    # administrator: the membership answers for the whole family.
    #
    # So "take the fund that holds them in force" cannot resolve First Mutual,
    # and taking the first of thirteen in register order is the SAME GUESS the
    # administrator-only call was making, wearing the authority of a walk.
    # It picked FMHZW - First Mutual Health, ZiG - for a member of FMH USD
    # MANUAL, which is the dispensary's report word for word: "a USD FMH
    # member whom the system matched a ZWG FMH".
    #
    # One answer means they told us something. Several means they did not,
    # and the honest reply is nothing at all - the pharmacy's own record of
    # the fund then stands, which is what the card says and what the counter
    # already has on screen. A lookup is allowed to fail to improve on it.
    if len(in_force) == 1:
        return in_force[0]
    if in_force:
        log.info("%s answered ACTIVE on %d of their funds for one membership, "
                 "so this lookup does not say which fund it is; leaving the "
                 "pharmacy's own record to stand", administrator or funder_code,
                 len(in_force))
        return ""
    if len(held_but_not_in_force) == 1:
        log.info("no fund of %s holds this membership in force; reporting %s, "
                 "which holds it", administrator or funder_code,
                 held_but_not_in_force[0])
        return held_but_not_in_force[0]
    if held_but_not_in_force:
        return ""
    # ASKED, AND THEY HOLD THIS MEMBERSHIP ON NONE OF THEM. That is an answer,
    # and a different one from "could not ask" - nothing else is going to
    # improve on it, least of all a call that picks a fund at random.
    return ""
