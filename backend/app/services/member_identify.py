"""Which beneficiary is this, worked out instead of guessed at.

THE JOB THE COUNTER WAS DOING BY HAND, FOR MONTHS.

Reported from the dispensary, more than once: a user picks a medical aid,
types a membership number and a dependant code, and the lookup finds nobody -
so they try a different scheme row, and a different suffix, "to see which one
scores". Every one of those attempts is a funder round trip with a person
waiting at a counter, and the user is brute-forcing by hand a search this
software is better placed to run.

TWO THINGS WERE WRONG AND NEITHER WAS THE LOOKUP.

  * THE SCHEME ROW DECIDED WHO WAS ASKED. A pharmacy holds several rows for
    one society - three for Alliance Health, two each for Cimas, First Mutual
    and Generation Health - and the row chosen decided which administrator
    code went out. But every fund of a society shares one
    `switch_funder_code`, so for 9 of the 11 routed schemes the choice
    between sibling rows CANNOT change who answers. The user was agonising
    over a field that does not matter, and the one that does - the fund - is
    the one only NH263 can answer.

  * NOTHING WAS ASKED UNTIL THE PATIENT WAS SAVED. The only lookup wired to a
    screen was `GET /api/gateway/member-standing/{patient_id}`, which needs a
    row in the database. So the whole of the help arrived after the form was
    submitted: save, read a red mark, go back, edit, save again.

WHAT THIS DOES INSTEAD. Sweeps the dependant codes against the funder and
reports WHO each one turned out to be - and where the name being typed into
the form is already known, picks the code whose beneficiary is that person.
The user types a name and a membership number, which they are reading off a
card anyway, and the suffix stops being a question.

WHY A SWEEP AND NOT A ROSTER. Their spec 2.4 makes `dependants` a required
list - "List of dependants on the member's policy" - which would mean one
lookup names the whole family and there is nothing to sweep. Their platform
does not do that. Asked on production for membership 118705931 it answered
suffix by suffix with one person each, 01 CUTHBERT and 02 SHINGAIRAI, and
nothing at all for 00. So the roster is taken where a funder gives one and
the codes are asked where they do not, which is most of the time.

WHAT IT COSTS, AND THE CEILING THAT MATTERS. One funder call per code, each
up to `gateway.LOOKUP_TIMEOUT_SECONDS`. That is why this stops the moment the
name matches and why the whole sweep is bounded by
`gateway.LOOKUP_BUDGET_SECONDS` - a search nobody waits for is worse than a
field they fill in themselves. What is found so far is always returned.

IT WRITES NOTHING. No patient, no scheme, no fund, no record of any kind.
This is asked while somebody is still typing, about a card that may turn out
to be the wrong one, and a form that is abandoned must leave nothing behind.
"""
from __future__ import annotations

import logging
import time

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Funder, MedicalAid
from . import claim_switch, gateway, member_standing, nexus_member

log = logging.getLogger(__name__)

#: The codes to sweep when nobody says which to try.
#:
#: 00 first because it is the principal and the commonest answer, then up in
#: order because that is how a family is numbered. Six is not a guess at
#: family size: it is what fits inside the budget when a funder is answering
#: slowly, and the sweep reports what it reached either way.
#
#: TEN, NOT SIX. Six was never a guess at family size - the comment above
#: said so - it was what fitted inside a twelve-second budget when the codes
#: were asked one at a time. They are asked together now, so the budget is
#: no longer what decides it, and a membership with somebody at 07 is no
#: longer a membership whose seventh beneficiary does not exist. One PSMAS
#: membership has two people out there, at 07 and 08.
DEFAULT_CODES = ("00", "01", "02", "03", "04",
                 "05", "06", "07", "08", "09")


class CannotIdentify(Exception):
    """Asked something that cannot be put to a funder at all."""


def _administrator_for(db: Session, scheme) -> tuple[str, str]:
    """The administrator code that answers for this scheme, and its name.

    THE ROW'S OWN FUND FIRST, THEN A SIBLING SCHEME'S, THEN THE NAME.

    `switch_funder_code` is shared by every fund a society runs, so ANY fund
    of theirs answers the question "who do we ask". That is why a wrong fund
    link still routes correctly and why the user's choice between sibling
    rows does not matter.

    The order is deliberate. A linked fund is a fact somebody entered against
    this scheme. A sibling scheme's fund, found by name, is a weaker fact but
    a far better one than nothing: 27 of 38 schemes carry no fund row at all,
    and that is exactly the population where users are hunting for a row that
    scores. Name matching is last because it is the only step that can pick
    the wrong society.
    """
    linked = (db.query(Funder)
                .filter(Funder.medical_aid_id == scheme.id,
                        Funder.active.is_(True))
                .order_by(Funder.id).all())
    for fund in linked:
        code = str(getattr(fund, "switch_funder_code", "") or "").strip()
        if code:
            return code.upper(), str(getattr(fund, "name", "") or "")

    # THE SOCIETY THIS ROW WAS GROUPED INTO, which is the same question the
    # prefix match below is guessing at, already answered and corrected by a
    # person. Every fund a society runs shares one `switch_funder_code`, so
    # any routed row of the society answers for all of them.
    #
    # WHY IT IS NEEDED ON TOP OF THE PREFIX MATCH. That rung takes the first
    # word and requires four letters of it, so "FMH MAIN BIOMETRIC" is
    # skipped before it starts - "FMH" is three - while its own siblings
    # "FMH USD MANUAL" and "FMH ZWL MANUAL" resolve perfectly. Measured on
    # production: 15 patients could not be asked about for that reason
    # alone, and the name of their administrator was sitting on the row next
    # to them. The other 17 that could not be asked are HMMAS, which is
    # genuinely not in NH263's register of 61 funds - a true answer, and one
    # no amount of matching should manufacture a route for.
    society = str(getattr(scheme, "society", "") or "").strip()
    if society:
        kin = (db.query(Funder)
                 .join(MedicalAid, Funder.medical_aid_id == MedicalAid.id)
                 .filter(Funder.active.is_(True),
                         MedicalAid.society == society)
                 .order_by(Funder.id).all())
        for fund in kin:
            code = str(getattr(fund, "switch_funder_code", "") or "").strip()
            if code:
                return code.upper(), str(getattr(fund, "name", "") or "")

    # A SIBLING SCHEME OF THE SAME SOCIETY, BY NAME. Two rows called "Cimas"
    # and "Cimas Private" are one administrator; where only one of them was
    # ever routed, the other can borrow the answer. Matched on the scheme's
    # own name so this cannot reach across societies. Kept behind the
    # society column because a row whose society was never seeded still has
    # a name.
    name = str(getattr(scheme, "name", "") or "").strip()
    if name:
        first = name.split()[0].lower()
        if len(first) >= 4:
            siblings = (db.query(Funder)
                          .join(MedicalAid, Funder.medical_aid_id == MedicalAid.id)
                          .filter(Funder.active.is_(True))
                          .filter(MedicalAid.name.ilike(f"{first}%"))
                          .order_by(Funder.id).all())
            for fund in siblings:
                code = str(getattr(fund, "switch_funder_code", "") or "").strip()
                if code:
                    return code.upper(), str(getattr(fund, "name", "") or "")

    # AND FAILING BOTH, THE SHIPPED REGISTER BY NAME. `fund_discovery` owns
    # this and refuses on a tie rather than guess, which is the behaviour
    # wanted here too - a sweep against the wrong society answers about
    # strangers.
    from . import fund_discovery
    try:
        return fund_discovery._administrator(scheme)
    except Exception as cannot:                                # noqa: BLE001
        raise CannotIdentify(
            f"There is no way to tell which medical aid administrator answers "
            f"for {name or 'this scheme'}. Link it to a fund under "
            f"Admin, Claims routing, and this will work for every patient on "
            f"it.") from cannot


def _tidy(text) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalpha())


def _apart(a: str, b: str) -> int:
    """How many single-letter edits turn one name into the other."""
    if a == b:
        return 0
    row = list(range(len(b) + 1))
    for i, one in enumerate(a, start=1):
        nxt = [i]
        for j, two in enumerate(b, start=1):
            nxt.append(min(row[j] + 1, nxt[j - 1] + 1,
                           row[j - 1] + (one != two)))
        row = nxt
    return row[-1]


def _near(mine: str, theirs: str) -> bool:
    """Whether two tidied names are the same name, written imperfectly.

    THE COUNTER TYPES WHAT IT HEARS, and one doubled letter cost a whole
    evening. The administrator named the right beneficiary on every one of
    four enquiries, and every answer was thrown away here because a given
    name was spelt with a doubled letter in our record - two edits, so the
    exact test said no, and the screen then said the funder had nobody on
    that membership. An accusation against their data for a typo in ours.

    Both allowances are deliberately narrow, because this decides WHICH
    MEMBER OF A FAMILY is at the counter and a false yes dispenses against
    the wrong beneficiary:

      * AN EXTRA GIVEN NAME. Their "melissagrace" against our "melissa" -
        a middle name is not another person. Four letters minimum, so an
        initial cannot stand in for a name.
      * TWO EDITS IN A NAME OF SIX LETTERS OR MORE, one in a shorter one,
        none at all in three letters or fewer. On the card that prompted
        this, that reaches the misspelt name at two edits while the two
        relatives on the same membership stay six and seven away.

    NEVER ON ITS OWN. A near miss is returned as a candidate, not as an
    answer: `who_is_on_this_card` accepts one only where exactly one
    beneficiary is near and none is exact, and says that it is approximate.
    """
    if not mine or not theirs:
        return False
    if mine == theirs:
        return True
    longer, shorter = ((mine, theirs) if len(mine) >= len(theirs)
                       else (theirs, mine))
    if len(shorter) >= 4 and longer.startswith(shorter):
        return True
    allowed = 0 if len(longer) <= 3 else (1 if len(longer) <= 5 else 2)
    if not allowed or len(longer) - len(shorter) > allowed:
        return False
    return _apart(longer, shorter) <= allowed


def _is_this_person(theirs: dict, first: str, last: str) -> bool | str | None:
    """Whether the beneficiary they described is the person being typed in.

    Letters only, both names required to agree, and None where either side
    has no name to compare - the same rule as `_which_of_them`, and None is
    not a no. A sweep that treats "could not tell" as "wrong person" walks
    past the right answer and keeps asking.
    """
    mine_last, mine_first = _tidy(last), _tidy(first)
    their_last = _tidy(theirs.get("last_name"))
    their_first = _tidy(theirs.get("first_name"))
    if not (mine_last and mine_first) or not (their_last and their_first):
        return None
    if mine_last == their_last and mine_first == their_first:
        return True
    # THEIR TWO NAMES THE OTHER WAY ROUND. Records on both sides disagree
    # about which field is which far more often than they disagree about the
    # names, and a swept code rejected for that reason sends the counter
    # hunting for a card that is correct.
    if mine_last == their_first and mine_first == their_last:
        return True
    # AND THE SAME TWO TESTS AGAIN, FORGIVING A TYPO. Returned as "near"
    # rather than True so the caller can refuse to act on it where more than
    # one of a family is near; see `_near`.
    if ((_near(mine_last, their_last) and _near(mine_first, their_first))
            or (_near(mine_last, their_first)
                and _near(mine_first, their_last))):
        return "near"
    return False


#: What of a funder's answer about a person is worth keeping: who they are,
#: never what they are owed. A balance read now is stale by the next claim,
#: and `member_standing` is where a balance belongs.
#: EVERY FIELD THE PATIENT FORM ASKS FOR THAT A FUNDER ACTUALLY HOLDS.
#:
#: The form has twelve boxes. Their reply carries eleven of them - spec 2.5,
#: the dependant object - and the twelfth is ALLERGIES, which is a clinical
#: fact no medical aid keeps. So "how much of the modal can we fill from a
#: lookup" has a number: all of it except the one nobody could send.
THEIRS_TO_KEEP = ("first_name", "last_name", "initials", "title", "gender",
                  "date_of_birth", "id_number", "id_type", "phone", "email",
                  "address",
                  "joined_on", "benefits_from", "is_principal")


def _fund_called(db: Session, code: str) -> str:
    """The register's name for a fund code, or "" where it holds none.

    Deliberately not a guess. A code the register does not carry is a code
    this pharmacy cannot route on, and inventing a name for it would hide
    exactly the case worth seeing.
    """
    wanted = str(code or "").strip().upper()
    if not wanted:
        return ""
    row = (db.query(Funder)
           .filter(func.upper(Funder.switch_fund_code) == wanted)
           .order_by(Funder.active.desc()).first())
    return str(getattr(row, "name", "") or "") if row is not None else ""


def aids_carrying(db: Session, code: str) -> list:
    """The medical-aid rows whose own funder row carries this fund code.

    WHY A LIST AND NOT AN ANSWER. A fund can sit on more than one row of
    this register - `a-second-row-can-share-a-fund-code` - so "which row
    should this patient be on" has one answer, several, or none, and the
    three want different handling:

      one      file them there. The funder named the fund; the row that
               carries it is where that card belongs, and the row somebody
               tapped is a guess made before anybody asked.
      several  ask. Choosing between two rows that both carry the fund is
               a decision about how this pharmacy keeps its register, and
               a script picking one silently is how a patient ends up
               somewhere nobody expects.
      none     leave it. A fund this register does not carry on any row is
               not a reason to move anybody.

    Ordered by id so the answer is stable between calls.
    """
    wanted = str(code or "").strip().upper()
    if not wanted:
        return []
    rows = (db.query(Funder)
            .filter(func.upper(Funder.switch_fund_code) == wanted,
                    Funder.active.is_(True))
            .order_by(Funder.id).all())
    seen: dict[int, object] = {}
    for row in rows:
        aid = db.get(MedicalAid, row.medical_aid_id) if row.medical_aid_id \
            else None
        if aid is not None and aid.id not in seen:
            seen[aid.id] = aid
    return list(seen.values())


def _theirs_to_keep(person: dict) -> dict:
    """The identity fields out of a funder's answer, blanks dropped."""
    out: dict = {}
    for key in THEIRS_TO_KEEP:
        value = (person or {}).get(key)
        if value in (None, "", []):
            continue
        out[key] = value
    return out


def _settle_a_near_miss(nearly, roster, first: str, last: str) -> str:
    """The one dependant code a misspelt name can only mean - or nothing.

    A SINGLE NEAR MISS ON A CARD IS A MISSPELLING; TWO ARE A FAMILY. Two of
    one household can have names a letter apart, and choosing between them
    on a typo would dispense against the wrong beneficiary. So this returns
    a code only where exactly one candidate is near, and the caller must
    present it as approximate.

    `nearly` is what the sweep saw. The roster is the fallback for a card
    whose administrator answered a wrong suffix with the whole policy and
    never let the sweep reach the rest.
    """
    close = [code for code in dict.fromkeys(nearly or []) if code]
    if not close and roster:
        close = [code for code in dict.fromkeys(
            str(one.get("suffix") or "").strip() for one in roster
            if _is_this_person(one, first, last) == "near") if code]
    return close[0] if len(close) == 1 else ""


def _codes_to_try(typed: str, codes) -> list[str]:
    """What to sweep: what was typed first, then the usual ones."""
    out: list[str] = []
    for code in [str(typed or "").strip()] + list(codes or DEFAULT_CODES):
        code = str(code or "").strip()
        if not code or code in out:
            continue
        out.append(code)
        # Their platform answers on two digits - "a bare 4 is dependant 04",
        # per `nexus_member.split_membership`. A one-digit code typed off a
        # card is asked both ways round, in that order, for the same reason
        # the lookup does it.
        if len(code) == 1 and code.isdigit() and code.zfill(2) not in out:
            out.append(code.zfill(2))
    return out


def _can_reach_the_switch(db: Session, scheme) -> bool:
    """Whether an enquiry raised on this scheme would actually be sent.

    The same test the rest of the product uses: an ACTIVE funder carrying a
    fund code. `member_standing.look_up` routes before it asks, so without
    one it returns without sending and the silence is OURS.
    """
    from ..models import Funder
    row = (db.query(Funder)
             .filter(Funder.medical_aid_id == scheme.id,
                     Funder.active.is_(True))
             .order_by(Funder.id).first())
    return bool(row is not None
                and str(row.switch_fund_code or "").strip())


def _a_row_that_can_ask(db: Session, scheme, administrator: str):
    """The scheme row to raise the enquiry on: this one, or a sibling.

    Prefers the row somebody actually chose, so in the ordinary case nothing
    changes at all. Falls back to another row of the SAME ADMINISTRATOR,
    oldest first, because an enquiry is answered by the administrator and
    every fund of a society shares one - which is the fact this whole
    feature rests on.
    """
    if _can_reach_the_switch(db, scheme):
        return scheme
    code = str(administrator or "").strip().upper()
    if not code:
        return None
    from ..models import Funder
    for row in (db.query(Funder)
                  .filter(Funder.active.is_(True),
                          Funder.medical_aid_id.isnot(None))
                  .order_by(Funder.medical_aid_id).all()):
        if str(row.switch_funder_code or "").strip().upper() != code:
            continue
        if not str(row.switch_fund_code or "").strip():
            continue
        sibling = db.get(MedicalAid, row.medical_aid_id)
        if sibling is not None:
            return sibling
    return None


def who_is_on_this_card(db: Session, *, scheme_id: int, member_number: str,
                        dependent_code: str = "", first_name: str = "",
                        last_name: str = "", codes=None,
                        fresh: bool = False) -> dict:
    """Sweep the dependant codes and say who each one is.

    Needs no patient and writes nothing. Returns:

      administrator   the code that was asked, and their name
      fund_code       the fund THEY named, where they named one
      found           one entry per code that answered: code, name, standing,
                      enrolment, and whether the name is the one being typed
      blanks          the codes that answered about nobody
      matched         the code whose beneficiary is this person, or ""
      complete        False where the budget ran out with codes unasked
      said            one sentence for the counter
    """
    scheme = db.get(MedicalAid, scheme_id) if scheme_id else None
    if scheme is None:
        raise CannotIdentify("That medical aid is not on file.")

    policy = str(member_number or "").strip()
    if not policy:
        raise CannotIdentify(
            "Put the membership number from the card in first, and the "
            "dependant code will be worked out from it.")

    provider = claim_switch.provider_at(db) or {}
    practice = str(provider.get("ahfoz_number") or "").strip()
    if not practice:
        raise CannotIdentify(
            "This pharmacy has no AHFoZ number on file, so no funder will "
            "answer a membership enquiry. Admin, Pharmacy details.")

    administrator, admin_name = _administrator_for(db, scheme)

    # ASK THROUGH A ROW THAT CAN ACTUALLY REACH THE SWITCH.
    #
    # `member_standing.look_up` routes before it asks, and on a scheme with
    # no funder row `claim_switch.route_in` returns unusable - so it comes
    # straight back without sending anything. The sweep read six of those as
    # six silences and said:
    #
    #   "FIRST MUTUAL HEALTH have nobody on this membership number under
    #    00, 01, 02, 03, 04, 05. The number itself is what to re-read from
    #    the card."
    #
    # Nothing had been asked. There was no gateway transaction for any of
    # the six. That sentence is an accusation about a real patient's card,
    # invented by our own silence, and the same card had answered ELIGIBLE
    # on suffix 01 three hours earlier.
    #
    # An enquiry needs the ADMINISTRATOR, the membership number and this
    # pharmacy's AHFoZ number - and every scheme row of a society shares one
    # administrator. So where the row somebody picked cannot route, a
    # sibling row of the same administrator is asked through instead. That
    # is the whole of "pick the medical aid and the system finds the funder
    # beneath it", and it is why picking the tidy name must not be a dead
    # end: on this register the tidy name is usually the row with no funder.
    #
    # NOTHING IS WRITTEN AND NOTHING IS RE-ROUTED. This chooses who to ASK
    # through; what a claim does is `claim_switch`'s business and is
    # untouched.
    asking_through = _a_row_that_can_ask(db, scheme, administrator)
    if asking_through is None:
        raise CannotIdentify(
            f"{scheme.name} has no NH263 route, and neither has any other "
            f"{admin_name or administrator} row on file, so nobody can be "
            f"asked about this card. Set a fund on Claims routing for one "
            f"of them. NOTHING WAS ASKED - this is not an answer about the "
            f"patient.")

    mine = {"first_name": str(first_name or "").strip(),
            "last_name": str(last_name or "").strip()}
    #: WHETHER THERE IS A NAME TO AIM AT. With one, this finishes by itself
    #: the moment the funder names that person. Without one it can only
    #: report who each code turned out to be and let the counter choose,
    #: which is still far better than a number with nobody attached to it.
    looking_for_a_name = bool(mine["first_name"] and mine["last_name"])

    # THE SAME MACHINERY THE DISPENSARY USES, NOT A SECOND COPY OF IT.
    #
    # `member_standing.look_up` already routes the scheme, splits a glued
    # number, walks the dependant codes, matches a returned roster against a
    # name and asks NH263 which fund they answer on. Rebuilding any of that
    # here would be a second implementation of the one thing in this product
    # that has been got wrong most often, and the two would drift.
    #
    # It takes a `patient`, and this is asked before there is one - so it is
    # handed an object with the fields it reads and none of the identity of a
    # real person. `_hold_key` keys on the pharmacy, scheme, number and code
    # rather than on a patient id, which is why that works at all, and
    # `fresh=True` goes past the held answer because a sweep asking the same
    # question twice would answer itself.
    #
    # IT WRITES THROUGH THE OBJECT IT IS GIVEN - `patient.dependent_code`,
    # `funder_fund_code` - and commits. Against this stand-in those are
    # attribute sets on a throwaway, so nothing of the patient's is touched;
    # the commits flush only what this request already had open.
    #: THE FUND IS A FACT ABOUT THE MEMBERSHIP, NOT ABOUT THE DEPENDANT CODE.
    #:
    #: `look_up` skips fund discovery when the member it is given already
    #: carries a fund - that gate is what keeps a counter to one discovery an
    #: hour. The stand-in below is built FRESH for every code in the sweep, so
    #: it never carried one, so the gate never fired and the fund was
    #: discovered again for every code walked.
    #:
    #: That was survivable while discovery was a single administrator-only
    #: call. It is not now: discovery names every fund of the administrator,
    #: and First Mutual has thirteen. A six-code sweep became up to
    #: SEVENTY-EIGHT enquiries inside a twelve-second budget, so the walk
    #: ran out of time and reported a PARTIAL roster - which is how the same
    #: card answered "nobody" on one search and named five people on the
    #: next, minutes apart, and how a member the search had just listed was
    #: refused by the Add button.
    #:
    #: One membership, one fund: the first code that learns it tells the rest.
    fund_so_far = ""

    def ask(number: str, code: str, db=db) -> dict:
        """One code, on the session given.

        `db` IS A PARAMETER BECAUSE THE CODES ARE ASKED AT ONCE. A
        SQLAlchemy Session is not thread-safe and `look_up` writes through
        it - a `gateway_transactions` row and a commit per enquiry - so ten
        workers sharing this function's session put ten inserts down one
        connection. One of them fails, the transaction is poisoned, and
        every other code reports `InFailedSqlTransaction` and comes back as
        a blank: a sweep that is FASTER AND FINDS FEWER PEOPLE, which is
        worse than the slowness it replaced. Each worker opens its own.
        """
        nonlocal fund_so_far
        said = member_standing.look_up(
            db,
            claim_switch.a_member(
                None,
                funder_fund_code=fund_so_far,
                pharmacy_id=getattr(scheme, "pharmacy_id", None),
                # THE ROW THAT CAN REACH THE SWITCH, which is usually the
                # one chosen and occasionally a sibling of the same
                # administrator. `look_up` routes off this, so passing the
                # unroutable row is what made six enquiries never leave.
                medical_aid_id=asking_through.id,
                medical_aid=asking_through,
                medical_aid_number=number, dependent_code=code,
                first_name=mine["first_name"], last_name=mine["last_name"]),
            # THE SAME CARD ASKED TWICE IN A MINUTE IS ONE QUESTION.
            #
            # This sent `fresh=True`, which walks past the held answer and
            # puts every enquiry on the wire again. The hold is keyed on
            # exactly what makes this the same question - the pharmacy, the
            # aid, the number and the dependant code - and holds for two
            # minutes.
            #
            # It costs a counter a second full round of funder calls for:
            # searching the same card twice, which is what somebody does
            # when the first answer was not what they expected; and PRESSING
            # ADD, because the server deliberately re-asks rather than trust
            # the browser with a name and a date of birth. That re-ask is a
            # correctness decision and stays - but it can be answered out of
            # OUR record of THEIR reply, which is not the browser's word for
            # anything.
            #
            # ONLY ANSWERS ARE HELD. `look_up` holds "ok" and "bad" - the
            # funder speaking - and never "warn", which is the failure case,
            # so a bad minute on their estate is never served again from a
            # drawer. The retry beside the standing mark still passes
            # `fresh=True` and still reaches them, which is what that button
            # is for.
            provider, fresh=fresh)
        # Set once, by whichever worker answers first. Every enquiry on
        # one membership is answered with the same fund, so a race here
        # picks between identical values; the guard is only against writing
        # a blank over a good one.
        got = str(said.get("fund_code") or "").strip().upper()
        if got and not fund_so_far:
            fund_so_far = got
        return said

    bare, glued = nexus_member.split_membership(policy)
    number = bare if (glued and bare and bare != policy) else policy
    to_try = _codes_to_try(glued or dependent_code, codes)

    found: list[dict] = []
    blanks: list[str] = []
    roster: list[dict] = []
    #: HOW MANY TIMES THE FUNDER WAS ACTUALLY ASKED.
    #
    #: The cost of a lookup is this number times their latency, and nothing
    #: reported it - so "the lookup is slow" could not be told apart from
    #: "the funder is slow", and a fix that cut the calls could not be shown
    #: to have worked. Measured at a counter, not inferred from a timer.
    calls = 0
    fund_code = ""
    matched = ""
    complete = True
    started = time.monotonic()
    seen: set[str] = set()
    #: Codes whose name is one typo off the one typed. Acted on only where
    #: there is exactly one and no exact match; see `_near`.
    nearly: list[str] = []
    approximate = False

    # EVERY CODE AT ONCE, AND THEN READ IN ORDER.
    #
    # This asked them one after another and gave up when
    # `LOOKUP_BUDGET_SECONDS` ran out. An answer takes 0.9s and a refusal
    # 2.6-2.8s, so twelve seconds buys about four codes - and the roster a
    # counter picks a person from was whatever four happened to fit.
    #
    # Measured on production, 17 December 2026. One PSMAS membership has
    # SEVEN beneficiaries, at codes 01-05 and 07 and 08. The console offered
    # THREE. 00 is blank and costs a 2.8s refusal, 01-03 answered, and the
    # budget was gone - and 07 and 08 were outside `DEFAULT_CODES` besides.
    # The complaint was "some are 10 or 6 but you're just putting 3 or 4".
    #
    # Asked together, the whole sweep costs the slowest single call rather
    # than the sum of all of them. The budget stops being what decides how
    # much of a family a pharmacist can see.
    #
    # THE ORDER AND EVERY DECISION BELOW ARE UNTOUCHED. The results are read
    # in the order the codes were going to be asked in, so "stop the moment
    # it is this person" still picks the same beneficiary it always did - it
    # simply no longer saves a round trip, because there was no queue to
    # save it from.
    #
    # `copy_context()` per task because a worker thread starts with an EMPTY
    # context: the tenancy and branch scope set for this request would not be
    # there, and the enquiry would go out quoting another pharmacy's AHFoZ
    # number, which every fund answers with "provider not launched".
    import concurrent.futures as _cf
    import contextvars as _cv

    _answers: dict[str, object] = {}
    _jobs = [(_cv.copy_context(), c) for c in to_try]

    def _fetch(ctx, code):
        from ..database import SessionLocal as _Session
        from .. import branch_scope as _bs, tenancy as _tn

        def _run():
            own = _Session()
            try:
                # Inside the copied context, so these read the pharmacy and
                # the branches this request is scoped to rather than none.
                _tn.stamp(own)
                _bs.stamp(own)
                return ask(number, code, own)
            finally:
                own.close()

        try:
            return code, ctx.run(_run)
        except Exception as exc:                               # noqa: BLE001
            return code, exc

    if to_try:
    # ONE WAVE, NOT TWO. Capped at five, the ten codes went in two rounds
    # and the whole sweep took LONGER than the budget it replaced - the
    # worker count multiplies the wall clock directly. Each worker holds a
    # connection only for the length of its enquiry, the pool is 10 deep
    # with 40 of overflow behind it, and overflow is there for exactly this.
        with _cf.ThreadPoolExecutor(max_workers=min(10, len(to_try))) as _pool:
            for code, got in _pool.map(lambda j: _fetch(*j), _jobs):
                _answers[code] = got
        calls += len(to_try)

    # AND NOTHING ALREADY PAID FOR IS THROWN AWAY.
    #
    # The budget check stood here, where it belonged while this loop was
    # also what put the enquiries on the wire. Left here after the asking
    # moved above it, it measured the fetch and then discarded answers that
    # were already in hand - the sweep came back with SEVEN beneficiaries
    # fetched and offered NONE, which is worse than either version of it.
    #
    # Reading a dict costs nothing, so there is nothing here to bound. What
    # the budget protected - a counter standing still - is now bounded by
    # the one wave above and by `LOOKUP_TIMEOUT_SECONDS` on each call in it.
    for code in to_try:
        answer = _answers.get(code)
        if isinstance(answer, Exception) or answer is None:
            log.warning("sweep: %s/%s could not be asked", number, code)
            blanks.append(code)
            continue

        for one in (answer.get("policy") or []):
            if one not in roster:
                roster.append(one)
        fund_code = fund_code or str(answer.get("fund_code") or "").strip()

        # WHICH CODE ACTUALLY ANSWERED, not which one was asked. The walk
        # inside `look_up` tries several, so a sweep that recorded its own
        # `code` would put the wrong number on a right answer.
        at = str(answer.get("asked_under") or code).strip()
        person = answer.get("member") or {}
        name = " ".join(str(person.get(k) or "").strip()
                        for k in ("first_name", "last_name")).strip()
        if not name and not str(answer.get("standing") or "").strip():
            blanks.append(code)
            continue
        if at in seen:
            continue
        seen.add(at)
        theirs = _is_this_person(person, mine["first_name"], mine["last_name"])
        found.append({
            "code": at,
            "number": number,
            "name": name,
            "standing": str(answer.get("standing") or ""),
            "state": str(answer.get("state") or ""),
            "enrolment": str((answer.get("biometric_mode") or {})
                             .get("enrolment") or "UNKNOWN"),
            "is_this_person": theirs is True,
            "nearly_this_person": theirs == "near",
            # WHAT THEY KNOW ABOUT THIS PERSON, CARRIED RATHER THAN DROPPED.
            # The funder's reply holds the date of birth, the national id,
            # the phone and the gender, and this used to keep the name and
            # throw the rest away - so a counter read them off the screen
            # and typed them in again, which is the work being complained
            # about. `_theirs_to_keep` takes only identity, never money.
            "they_know": _theirs_to_keep(person),
        })
        if looking_for_a_name and theirs == "near":
            nearly.append(at)
        # AND STOP THE MOMENT IT IS THIS PERSON. Every remaining code is a
        # relative, and asking after them is a funder call about somebody who
        # is not standing at the counter. A NEAR MISS DOES NOT STOP IT: the
        # sweep has to see every beneficiary before one typo can be trusted,
        # because two of a family may both be near.
        if looking_for_a_name and theirs is True:
            matched = at
            break

        # AND STOP THE MOMENT THEY HAVE NAMED THE WHOLE FAMILY.
        #
        # `nexus_member` says what a roster is: "lists every beneficiary on
        # the membership - suffix, name and date of birth". Once one reply
        # carries that, every remaining code is a question whose answer is
        # already in hand, and the sweep was asking all six anyway.
        #
        # THIS IS THE TIMEOUT. Reported as "why is it only working
        # sometimes": the sweep is six calls, one after another, under one
        # twelve-second budget, and at roughly two seconds a call that is
        # the whole budget. Whether it finished came down to how fast the
        # funder answered that minute - which is the definition of
        # intermittent, and nothing to do with the card. The counter saw
        # "FLIMAS MANUAL are answering slowly, so the search stopped before
        # it had asked every dependant code."
        #
        # It only bit where NO NAME had been typed. With a name the loop
        # already stopped at the right person, two lines above; the New
        # Patient form asks for the aid and the number first, so the
        # commonest case was the one with no early exit at all.
        # ONLY WHERE IT IS ACTUALLY A FAMILY, WHICH IS THE CORRECTION.
        #
        # This read `if roster: break`, on the premise that one reply names
        # every beneficiary. IT DOES NOT. Read back off the wire for
        # membership 14305110 on 11 December 2026: asked under 00 their
        # reply carries a `dependants` list holding ONE person, the
        # principal; asked under 01 it carries one person, VANESSA
        # TOKONYAI. The list echoes the beneficiary that answered.
        #
        # So breaking on it stopped the sweep dead at the first code that
        # answered, and every dependant after it went unasked. Reported
        # within the hour: "ONE MEMEBER APPEARS AFTER THE SEARCH". The
        # premise was mine and so was the fault.
        #
        # A roster of more than one IS a family list - some administrators
        # do answer a wrong suffix with the whole policy, which is what
        # `_settle_a_near_miss` has always relied on. That case still stops
        # early, because there is nothing left to ask. A roster of one is
        # the member we just asked about, wearing a list, and tells us
        # nothing about who else is on the card.
        # ONE REPLY NAMING SEVERAL, NOT SEVERAL REPLIES NAMING ONE EACH.
        #
        # `roster` ACCUMULATES: every answer's policy is appended to it. So
        # `len(roster) > 1` becomes true as soon as a second code answers,
        # and the sweep stopped at two - which on a family of four is the
        # same fault as before, one dependant later. Measured: 00 and 01
        # came back and 02 to 05 were never asked.
        #
        # The question is whether THIS reply named more than the
        # beneficiary it was asked about. That is the only thing that makes
        # the remaining codes redundant.
        if len(answer.get("policy") or []) > 1:
            break

    # COMPLETE MEANS EVERY CODE WAS ACTUALLY PUT TO THEM. It used to mean
    # "the budget did not run out", which was the same thing while the
    # budget was what stopped the asking. Every code is asked now, so the
    # only way to be incomplete is for one to have failed on the wire - and
    # telling a counter the family may be longer than this is the honest
    # answer there.
    complete = not any(isinstance(v, Exception) for v in _answers.values())

    # AND EVERYBODY ON IT IS OFFERED, NOT ONLY THE ONE BEING LOOKED FOR.
    #
    # The break above stops the sweep as soon as the funder names the
    # family, which is only an improvement if the family then reaches the
    # screen - otherwise it would trade a slow answer for a short one, and
    # a counter would be offered two dependants where six calls used to
    # offer four.
    #
    # Added under the codes the sweep did ask, and only for suffixes it has
    # not already seen, so a real reply always wins over a line of a
    # roster: the reply carries standing and enrolment and a roster entry
    # carries identity.
    for one in roster:
        at = str(one.get("suffix") or "").strip()
        if not at or at in seen:
            continue
        seen.add(at)
        name = " ".join(str(one.get(k) or "").strip()
                        for k in ("first_name", "last_name")).strip()
        if not name:
            continue
        theirs = _is_this_person(one, mine["first_name"], mine["last_name"])
        found.append({
            "code": at, "number": number, "name": name,
            # SAID BY THE ROSTER, NOT ASKED ABOUT. A policy line names who
            # is on the membership; it does not say whether their
            # subscription is paid or whether they have given a print. An
            # empty standing reads as "not asked", which is the truth, and
            # the mark beside them asks it when somebody picks them.
            "standing": "", "state": "",
            "enrolment": "UNKNOWN",
            "is_this_person": theirs is True,
            "nearly_this_person": theirs == "near",
            "they_know": _theirs_to_keep(one),
        })
        if looking_for_a_name and theirs == "near":
            nearly.append(at)

    # AND IF NOTHING ANSWERED, THE LAST TWO DIGITS MAY BE THE CODE.
    #
    # `split_membership` takes a dependant code off the end of a number, and
    # it needs a HYPHEN OR SLASH to do it - deliberately, because a space is
    # formatting and splitting on one would turn the last group of
    # "123 456 789" into a dependant code.
    #
    # Cards are not that tidy. A code written on with no separator at all -
    # 23129001 and 02 typed as 2312900102 - is never split, so the sweep
    # asks a number two digits too long six times and the funder correctly
    # has nobody. The counter is then told "the number itself is what to
    # re-read from the card", about a card that is perfectly good.
    #
    # ONE EXTRA CALL, ON THE FAILURE PATH ONLY, and only where the tail
    # could be a code at all. Nothing was found, so there is nothing to
    # lose; and if this finds somebody, the number that found them is the
    # one carried back, so the record can be corrected to it.
    if not found and complete and len(number) > 2:
        tail, stem = number[-2:], number[:-2]
        could_be = (tail.isdigit() and stem and stem[-1:].isdigit()
                    and tail in DEFAULT_CODES)
        if could_be and time.monotonic() - started < gateway.LOOKUP_BUDGET_SECONDS:
            log.info("sweep: nothing on %s, trying %s under %s",
                     number, stem, tail)
            try:
                answer = ask(stem, tail)
            except Exception:                                  # noqa: BLE001
                log.exception("sweep: %s/%s could not be asked", stem, tail)
                answer = {}
            person = answer.get("member") or {}
            name = " ".join(str(person.get(k) or "").strip()
                            for k in ("first_name", "last_name")).strip()
            if name or str(answer.get("standing") or "").strip():
                at = str(answer.get("asked_under") or tail).strip()
                theirs = _is_this_person(person, mine["first_name"],
                                         mine["last_name"])
                # THE SHORTER NUMBER IS CARRIED, not the one that was typed.
                # It is the one the funder answered on, and every claim
                # after this is raised against it.
                number = stem
                seen.add(at)
                found.append({
                    "code": at, "number": stem, "name": name,
                    "standing": str(answer.get("standing") or ""),
                    "state": str(answer.get("state") or ""),
                    "enrolment": str((answer.get("biometric_mode") or {})
                                     .get("enrolment") or "UNKNOWN"),
                    "is_this_person": theirs is True,
                    "nearly_this_person": theirs == "near",
                    "they_know": _theirs_to_keep(person),
                })
                if looking_for_a_name and theirs is True:
                    matched = at

    # THEIR OWN ROSTER SETTLES ANY CODE THE SWEEP NEVER REACHED. Some
    # administrators answer a wrong suffix with the whole policy and no
    # message at all, and one of those replies is worth more than six calls.
    if not matched and looking_for_a_name and roster:
        for one in roster:
            if _is_this_person(one, mine["first_name"],
                               mine["last_name"]) is True:
                matched = str(one.get("suffix") or "").strip()
                break

    # ONE TYPO, BUT ONLY WHERE IT CAN BE NOBODY ELSE. A single near miss on a
    # card is a misspelling; two near misses on a card are a family, and
    # picking between them is the counter's to do, not ours.
    if not matched and looking_for_a_name:
        matched = _settle_a_near_miss(nearly, roster, mine["first_name"],
                                      mine["last_name"])
        approximate = bool(matched)

    # THE PERSON THEY NAMED, for whichever code answered as her. This is the
    # whole point of asking: the form can fill its own blanks from it instead
    # of a dispenser copying a screen.
    person_said: dict = {}
    for one in found:
        if matched and str(one.get("code") or "") == matched:
            person_said = dict(one.get("they_know") or {})
            break

    return {
        "administrator": administrator,
        "administrator_name": admin_name,
        "fund_code": fund_code.upper(),
        # AND WHAT THAT FUND IS CALLED, BECAUSE THE ROW SOMEBODY PICKED IS
        # OFTEN NOT IT.
        #
        # Reported as "the USD Vanessa is still using ZWG funder and all
        # people in her medical aid when i search them". The record sits on
        # FIRST MUTUAL HEALTH ZWG; the funder names FMGUZW for that
        # membership, which is FMH GOLD (USD). Routing has preferred the
        # funder's answer for a while, so the claim went to the right fund
        # and was paid in US dollars - but every word on the screen came
        # off the aid row, so it read as the system picking ZWG.
        #
        # A code is not an answer to that. FMGUZW tells a dispenser
        # nothing; "FMH GOLD (USD)" tells them the card in their hand is a
        # US dollar one and the row beside it is misleading.
        "fund_name": _fund_called(db, fund_code),
        # WHERE THIS CARD ACTUALLY BELONGS ON OUR REGISTER.
        #
        # The row somebody taps is a guess made before the funder was
        # asked. Once they name a fund, the rows carrying it are the
        # candidates - one of them and the patient is filed there, several
        # and the counter is asked. Sent so the screen can do either
        # without a second round trip.
        "fund_aids": [{"id": a.id, "name": a.name or "",
                       "currency_code": a.currency_code or ""}
                      for a in aids_carrying(db, fund_code)],
        "found": found,
        "blanks": blanks,
        "policy": roster,
        "matched": matched,
        #: True where the code was settled on a name one typo off the typed
        #: one. The caller must say so rather than present it as their word.
        "approximate": approximate,
        "person": person_said,
        "complete": complete,
        #: What the answer COST: how many times the funder was asked, and
        #: whether they named the family. One call with a roster is the good
        #: case; six without one is the case that times out.
        "calls": calls,
        "said": _still_asking(
            _in_words(scheme, found, blanks, matched, complete,
                      looking_for_a_name, approximate), complete, found),
    }


def _still_asking(said: str, complete: bool, found: list) -> str:
    """Say that a list is partial, on EVERY path that can produce one.

    `_in_words` had a sentence for an unfinished search, and it was reachable
    only when the search had found NOBODY. The dangerous case is the other
    one: it found three people, ran out of budget with codes unasked, and
    described those three as though they were the family. A counter reads a
    complete-looking list, the person they want is not on it, and pressing
    Add then refuses somebody the funder holds - which is exactly the report:
    "it fails with no beneficiary matched, and that is the member we have
    just been adding".

    So the caveat is attached here, once, to whatever sentence was built,
    rather than written into each branch that might need it.
    """
    if complete or not found:
        return said
    return (said + " This list is not finished - "
            + ("they are" if len(found) != 1 else "they are")
            + " answering slowly and some dependant codes were never asked, "
              "so there may be more people on this card. Search again to see "
              "the rest.")


def _in_words(scheme, found: list, blanks: list, matched: str,
              complete: bool, by_name: bool, approximate: bool = False) -> str:
    """One sentence, naming people rather than codes wherever it can."""
    whose = str(getattr(scheme, "name", "") or "").strip() or "The medical aid"
    if matched:
        who = next((f for f in found if f["code"] == matched), {})
        if approximate:
            # SAID AS A NEAR MISS, NOT AS THEIR WORD. The spelling on the two
            # records differs, and the person reading this is the only one who
            # can say which is right.
            return (f"{whose} have one person on this card whose name is "
                    f"nearly the one typed"
                    + (f" - {who.get('name')}" if who.get("name") else "")
                    + f" - under dependant code {matched}. The code has been "
                      f"filled in, and the spelling is worth checking against "
                      f"the card.")
        return (f"{whose} know this person under dependant code {matched}"
                + (f", as {who.get('name')}" if who.get("name") else "")
                + ". The code has been filled in from their answer.")
    if found:
        people = "; ".join(
            f"{f['code']} is {f['name'] or 'somebody they did not name'}"
            + (f" ({f['standing'].lower()})" if f.get("standing") else "")
            for f in found)
        lead = (f"{whose} answered about {len(found)} "
                + ("person" if len(found) == 1 else "people")
                + f" on this membership: {people}.")
        if by_name:
            return (f"{lead} None of them is the name typed above, so choose "
                    f"the one who is collecting, or check the name.")
        return f"{lead} Choose whoever is collecting."
    if not complete:
        return (f"{whose} are answering slowly, so the search stopped before "
                f"it had asked every dependant code. Nothing is wrong with "
                f"the card; try again, or type the code from it.")
    asked = ", ".join(blanks) if blanks else "any dependant code"
    return (f"{whose} have nobody on this membership number under {asked}. "
            f"The number itself is what to re-read from the card - a "
            f"dependant code cannot fix a number that is not theirs.")
