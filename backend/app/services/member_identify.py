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
DEFAULT_CODES = ("00", "01", "02", "03", "04", "05")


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

    # A SIBLING SCHEME OF THE SAME SOCIETY. Two rows called "Cimas" and
    # "Cimas Private" are one administrator; where only one of them was ever
    # routed, the other can borrow the answer. Matched on the scheme's own
    # name so this cannot reach across societies.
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


def _is_this_person(theirs: dict, first: str, last: str) -> bool | None:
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
    return False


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
                        last_name: str = "", codes=None) -> dict:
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
    from types import SimpleNamespace

    def ask(number: str, code: str) -> dict:
        return member_standing.look_up(
            db,
            SimpleNamespace(
                id=None, pharmacy_id=getattr(scheme, "pharmacy_id", None),
                # THE ROW THAT CAN REACH THE SWITCH, which is usually the
                # one chosen and occasionally a sibling of the same
                # administrator. `look_up` routes off this, so passing the
                # unroutable row is what made six enquiries never leave.
                medical_aid_id=asking_through.id,
                medical_aid=asking_through,
                medical_aid_number=number, dependent_code=code,
                first_name=mine["first_name"], last_name=mine["last_name"],
                date_of_birth=None, national_id="", id_number="",
                biometric_enrolment="", funder_fund_code="",
                funder_fund_seen_at=None),
            provider, fresh=True)

    bare, glued = nexus_member.split_membership(policy)
    number = bare if (glued and bare and bare != policy) else policy
    to_try = _codes_to_try(glued or dependent_code, codes)

    found: list[dict] = []
    blanks: list[str] = []
    roster: list[dict] = []
    fund_code = ""
    matched = ""
    complete = True
    started = time.monotonic()
    seen: set[str] = set()

    for code in to_try:
        if time.monotonic() - started >= gateway.LOOKUP_BUDGET_SECONDS:
            complete = False
            break
        try:
            answer = ask(number, code)
        except Exception:                                      # noqa: BLE001
            log.exception("sweep: %s/%s could not be asked", number, code)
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
        })
        # AND STOP THE MOMENT IT IS THIS PERSON. Every remaining code is a
        # relative, and asking after them is a funder call about somebody who
        # is not standing at the counter.
        if looking_for_a_name and theirs is True:
            matched = at
            break

    # THEIR OWN ROSTER SETTLES ANY CODE THE SWEEP NEVER REACHED. Some
    # administrators answer a wrong suffix with the whole policy and no
    # message at all, and one of those replies is worth more than six calls.
    if not matched and looking_for_a_name and roster:
        for one in roster:
            if _is_this_person(one, mine["first_name"],
                               mine["last_name"]) is True:
                matched = str(one.get("suffix") or "").strip()
                break

    return {
        "administrator": administrator,
        "administrator_name": admin_name,
        "fund_code": fund_code.upper(),
        "found": found,
        "blanks": blanks,
        "policy": roster,
        "matched": matched,
        "complete": complete,
        "said": _in_words(scheme, found, blanks, matched, complete,
                          looking_for_a_name),
    }


def _in_words(scheme, found: list, blanks: list, matched: str,
              complete: bool, by_name: bool) -> str:
    """One sentence, naming people rather than codes wherever it can."""
    whose = str(getattr(scheme, "name", "") or "").strip() or "The medical aid"
    if matched:
        who = next((f for f in found if f["code"] == matched), {})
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
