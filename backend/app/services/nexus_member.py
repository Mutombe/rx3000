"""Who the member is, what is left, and whether a print can be asked for.

THE QUESTION THIS ANSWERS IS NOT "HOW MUCH IS LEFT"

That is the assumption the gateway was built on, and NH263 do not work that way.
Their member lookup returns a balance PER BENEFIT - acute medicine, chronic
medicine, consultations, each with its own code, its own currency and its own
remaining amount - and no overall ceiling anywhere. Section 2.6 is the whole of
it: code, description, currency, balance, quantityLeft.

So there is no honest way to produce one "global limit, available balance" pair
from it. Summing the balances is arithmetic on numbers that are not addable: a
member with $40 of chronic medicine and $300 of dental cover cannot buy $340 of
anything. Inventing a ceiling is worse, because a screen that shows a limit is
believed.

What this does instead is carry the shape the funder actually publishes, and say
in words that there is no overall figure. `BenefitDetails` now takes either: one
limit and a balance, which is what AHFoZ funders and the simulator publish, or a
list of benefits, which is what Nexus publishes. Nothing invents the other.

WHAT A COUNTER ACTUALLY USES THIS FOR

Three things, and the balance is only one of them:

  is this membership in force     A, L, S or T, and the last three mean the
                                  medicine does not go out on the scheme
  which beneficiary is this       a suffix identifies one of four children on
                                  one policy, and the claim is matched on it
  can a fingerprint be asked for  a member who is not enrolled, or has no
                                  readable prints, cannot give one, and a claim
                                  that demands one from them cannot be made

The third is the one nothing else can answer. Their section 6.3 offers three
claim modes and which are available depends on this call: an unenrolled member
is a BioLink claim whether the pharmacy likes it or not.

WHAT THEIR DOCUMENTS DISAGREE ABOUT

* **The request.** Section 2.2 requires eleven fields; their own sample omits
  three of them (`operation`, `funderCode`, `authKey`) and adds six the
  dictionary never mentions. The documented eleven are all sent, because a
  required field missing is a rejection; the sample's extras are sent where
  their meaning is derivable from the lookup being made, and the one whose
  meaning contradicts section 2.2 is left out. See `request()`.

* **Every enumeration.** The dictionary says `dependantType` is P or D and the
  sample sends PRINCIPAL; the dictionary says `bioEnrolmentStatus` is Y, N or A
  and the sample sends ENROLLED; the dictionary says gender is a fixed list and
  the sample sends MALE; dates are `yyyymmdd` in the dictionary and
  `1982-11-15` in the sample. Both spellings of all four are read, because a
  reader that accepts both costs nothing and a reader that accepts one is a
  coin toss.

* **The quantity.** `balance` is typed M, two implied decimals, and
  `quantityLeft` is typed N with no such note, in the same table. So a balance
  is divided by a hundred and a quantity is not - which is the opposite of the
  claims API, where every quantity IS hundredths. That asymmetry is one
  question for NH263 and the reason `quantity_left` is reported as it arrives.
"""
from __future__ import annotations

import time

import re

from . import nexus


#: A dependant code written onto the END of a membership number.
#:
#: 958 of CareXpress's 3,950 patients carry one - a quarter of the book - and
#: NH263 match nobody on that form. Masimba Chigama is held as
#: "2015582351-00": asked for that under suffix 00 they answer "No
#: beneficary(ies) found for lookup criteria", and asked for "2015582351" they
#: return him at once.
#:
#: IT LIVES HERE because four callers need it - the member lookup, the claim,
#: the fingerprint enrolment and the verification - and three of them were
#: reading the column raw. A second copy of this rule is how the lookup comes
#: to find a patient whose claim is then refused.
#:
#: Narrow on purpose: one or two digits at the very end, after a HYPHEN or a
#: SLASH. Not a space - 274 of these numbers contain one and a space is
#: formatting ("123 456 789"), so splitting on it would turn the last group of
#: a grouped number into a dependant code.
GLUED_SUFFIX = re.compile(r"^(?P<policy>.*\S)\s*[-/]\s*(?P<suffix>\d{1,2})$")


def split_membership(number: str) -> tuple[str, str]:
    """The membership number, and a dependant code glued to the end of it.

    Returns the number with the tail removed and the tail, or the number
    unchanged and "" where there is nothing that looks like a code on it.

    THIS DOES NOT DECIDE THAT THE TAIL IS A SUFFIX. It offers the
    possibility; the funder settles it. Every caller asks for the number as
    written as well, so nothing findable today can stop being found - and the
    record is only rewritten where the funder has answered on the split form.
    """
    hit = GLUED_SUFFIX.match((number or "").strip())
    if not hit:
        return (number or "").strip(), ""
    # TWO DIGITS, BECAUSE THAT IS HOW THEY NUMBER A DEPENDANT. Cards carry
    # both - "97300240638-0" and "30402330N-01" are both in this book - and
    # their platform answers on 00, 01, 02. A bare "4" is dependant 04.
    return hit.group("policy").strip(), hit.group("suffix").zfill(2)

def membership_stem(number: str) -> str:
    """A membership number reduced to what identifies the MEMBERSHIP.

    Formatting off, dependant code off, lower case: "2015582351-04" and
    "2015 582 351" both come back as "2015582351", so the two sides of a
    reconciliation can be compared on the thing they actually share.

    IT IS A WIDENING, NOT AN ANSWER. Two dependants on one membership
    dispensed on one day collapse to the same stem, and every caller in the
    matcher declines the moment two claims fit - so this finds the claim the
    funder meant where there is only one, and hands the rest to a person. It
    must never be used to decide that two records ARE the same patient.

    Built on `split_membership` rather than a second regular expression,
    because a second copy of this rule is how a lookup comes to find a
    patient whose claim is then refused.
    """
    policy, _dependant = split_membership((number or "").strip())
    return "".join(policy.split()).lower()


#: Their section 3.1.
LOOKUP_PATH = "/api/member/lookup"

#: Their section 2.2 field 1.
OPERATION = "MEMBER_LOOKUP"

#: Their section 3.2.
BY_MEMBER = "MEMBER_NUMBER"
BY_NATIONAL_ID = "NATIONAL_ID"
BY_EMPLOYEE = "EMPLOYEE_NUMBER"

#: Section 2.5 `status`, both spellings, and what each means for a dispensing.
STANDING = {
    "A": ("ACTIVE", "The membership is in force."),
    "ACTIVE": ("ACTIVE", "The membership is in force."),
    "L": ("LAPSED", "The funder reports this membership has lapsed, so the "
                    "scheme will not pay for this dispensing."),
    "LAPSED": ("LAPSED", "The funder reports this membership has lapsed, so the "
                         "scheme will not pay for this dispensing."),
    "S": ("SUSPENDED", "The funder reports this membership is suspended, so the "
                       "scheme will not pay for this dispensing."),
    "SUSPENDED": ("SUSPENDED", "The funder reports this membership is suspended, "
                               "so the scheme will not pay for this dispensing."),
    "T": ("TERMINATED", "The funder reports this membership was terminated, so "
                        "this person is no longer on the scheme."),
    "TERMINATED": ("TERMINATED", "The funder reports this membership was "
                                 "terminated, so this person is no longer on "
                                 "the scheme."),
}

#: Section 2.5 `bioEnrolmentStatus`, both spellings. The third value is the one
#: that matters: a member with no readable prints is not a member who forgot to
#: enrol, and asking them for a fingerprint is asking for something they cannot
#: give.
ENROLMENT = {
    "Y": ("ENROLLED", True, True),
    "ENROLLED": ("ENROLLED", True, True),
    "N": ("NOT_ENROLLED", False, True),
    "NOT_ENROLLED": ("NOT_ENROLLED", False, True),
    "A": ("NO_READABLE_PRINTS", False, False),
    "AMPUTEE": ("NO_READABLE_PRINTS", False, False),
}


def _standing_word(raw) -> str:
    """One of their status letters as the word it stands for.

    Their 2.5 sends A, L, S or T, and `STANDING` has held both
    spellings of each since this file was written. Everything that
    reads a MEMBER's status goes through that table; the roster of
    dependants did not, so the list a counter picks a person from was
    the one place their shorthand reached a screen.

    An unknown letter passes through untouched: a code this table has
    not met is still the funder's answer, and blanking it would say
    nobody asked, which is a different thing and a worse one.
    """
    code = str(raw or "").strip()
    if not code:
        return ""
    said = STANDING.get(code.upper())
    return said[0] if said else code


class NotFound(LookupError):
    """The funder answered, and nobody of that description is on the policy.

    WHEN THE POLICY ITSELF WAS FOUND, IT COMES WITH THE REFUSAL. Their reply
    lists every beneficiary on the membership - suffix, name and date of birth
    - and a refusal that threw that away left a pharmacist reading "check the
    dependant code on the card" while the funder had just said who was on it.
    Carried here so the caller can work out which of them this patient is
    instead of asking somebody to look.

    Empty where the membership itself is unknown, which is the other and
    genuinely dead end.
    """

    def __init__(self, message: str, policy: list | None = None,
                 their_message: str = ""):
        super().__init__(message)
        #: [{"suffix", "first_name", "last_name", "date_of_birth"}], theirs.
        self.policy = policy or []
        #: THEIR OWN TEXT, AS A FIELD AND NOT AS A CLAUSE OF OURS.
        #:
        #: `message` above ends " Nexus said: ..." when they wrote anything,
        #: which put their sentence inside ours - readable at a counter and
        #: useless to anybody who has to quote them. NH263's negative member
        #: checks are answered with this string and nothing else: their 411,
        #: "No beneficary(ies) found for lookup criteria", their spelling.
        self.their_message = (their_message or "").strip()


# ---------------------------------------------------------------------------
# The question
# ---------------------------------------------------------------------------

def lookup_by(member: dict) -> str:
    """Which of their three keys this enquiry actually has."""
    if str(member.get("policy_number") or "").strip():
        return BY_MEMBER
    if str(member.get("national_id") or "").strip():
        return BY_NATIONAL_ID
    return BY_MEMBER


def request(member: dict, *, practice_number: str, funder_code: str,
            fund_code: str, system_identifier: str, auth_key: str,
            test_indicator: str, include_benefits: bool = True) -> dict:
    """Their section 2.2, with the sample's extras where they can be derived."""
    key = lookup_by(member)
    suffix = str(member.get("dependent_code") or "").strip()

    # EXACTLY ONE OF THE TWO FUND CODES, WHICH THREE SOURCES DISAGREE ABOUT.
    #
    # Section 2.2 marks funderCode (field 2) and fundCode (field 3) both
    # compulsory. NH263 said in writing on 17 October 2026 that they "are
    # needed together". Their live validator, asked three times that same
    # morning, refuses both:
    #
    #   both codes, no flag          400  NX0001  Provide exactly one of
    #   both codes, flag true        400  NX0001    fundCode or funderCode
    #   fundCode alone               past validation, on to the fund checks
    #   funderCode alone             200, and their platform chose a fund
    #
    # So the deployed validator contradicts both their dictionary and their
    # own answer, and the undocumented `exactlyOneFundIdentifierProvided` flag
    # changes nothing either way. What is running is what claims have to
    # satisfy, so exactly one goes, and the contradiction is theirs to resolve.
    #
    # THE FUND CODE IS THE ONE SENT, and the funder code is a fallback rather
    # than an equal. Asked with a funder code alone they answered for a fund of
    # their own choosing - `fundCode` came back in the reply naming one we did
    # not ask for. An administrator like Alliance Health has four funds under
    # it in two currencies; letting their platform pick which of them a patient
    # is on is how a claim goes to the wrong fund and is paid in the wrong
    # currency. Their own sample sends fundCode and no funderCode.
    identifier = ({"fundCode": fund_code} if str(fund_code or "").strip()
                  else {"funderCode": funder_code})

    body = {
        "operation": OPERATION,
        **identifier,
        "lookupBy": key,
        "includeBenefits": include_benefits,
        "member": {
            # THE LAST GATE BEFORE THE WIRE, AND THE SECOND PLACE THE NUMBER
            # WAS TRIMMED. Their fourth negative member check is a membership
            # number with a space in it; trimmed here as well as by the
            # caller, the question they asked for could not be put at all.
            # See `nexus.conformance`, which is only ever on against their
            # rehearsal estate.
            "memberNumber": (str(member.get("policy_number") or "")
                             if nexus.conformance()
                             else str(member.get("policy_number") or "").strip())
                            or None,
            "memberSuffix": suffix or None,
            # Their note on 2.3: the member number and the national id are
            # mutually exclusive, so the one that is not being looked up by is
            # sent as null rather than as a second key to match on.
            "nationalId": (str(member.get("national_id") or "").strip() or None
                           if key == BY_NATIONAL_ID else None),
            # THE NAME IS NOT A LOOKUP KEY AND MUST NOT BE SENT AS ONE.
            #
            # Their section 2.3 marks `firstName` and `lastName` Required: N,
            # their section 3.2 defines MEMBER_NUMBER as "match against funder
            # membership number + suffix", and their own canonical sample for
            # this call sends `"firstName": null, "lastName": null` beside a
            # populated number and suffix. The key is the number. The name was
            # going out anyway, as this pharmacy had spelled it.
            #
            # WHAT THAT COST. A lookup that should turn on a number the
            # counter is reading off a card became a lookup that also had to
            # agree with however the patient's name was typed into this
            # product - months or years earlier, by somebody else, possibly
            # with the given names in the other order. Their platform answers
            # that with "no beneficiary", which reads at the counter as a dead
            # card, and the dispenser retypes the name until something works.
            # It was reported as exactly that: a lookup failing over letter
            # case.
            #
            # THE NAME CHECK HAS NOT GONE - IT HAS MOVED TO WHERE IT BELONGS.
            # `is_the_same_person` compares what they ANSWER against what this
            # pharmacy holds, upper-cased and word by word, and that is the
            # only comparison that is safe to make: it cannot turn a right
            # answer into no answer, and it still catches the thing it was
            # written for, which is a wrong suffix answering truthfully about
            # somebody else (`a-name-match-is-the-only-safe-confirmation`).
            # Sending the name as a criterion gave none of that protection and
            # all of the failure - a mismatch came back as "nobody", with no
            # name to compare and nothing to tell the counter.
            "firstName": None,
            "lastName": None,
            "dob": None,
        },
        "practiceNumber": practice_number,
        "systemIdentifier": system_identifier,
        "authKey": auth_key,
        "countryCode": "ZW",
        "timezone": "Africa/Harare",
        "testIndicator": test_indicator,
        # Their sample's own flags, derived from the enquiry rather than
        # hardcoded true as the sample has them. The last one was left out
        # until their validator explained it: see the note on the fund code
        # above. It is now sent, and it is true, because exactly one is sent.
        "exactlyOneFundIdentifierProvided": True,
        "criteriaValidForLookupType": True,
        "nationalIdLookup": key == BY_NATIONAL_ID,
        "membershipLookup": key == BY_MEMBER,
        "memberDetailsLookup": True,
    }
    return body


#: How long the same question gets the same answer without being asked
#: again. `member_standing` already holds a composed answer for 120s; this
#: is lower because it sits under everything, including paths that hold
#: nothing of their own.
ASK_AGAIN_AFTER = 45.0
#: Bounded, because this is process memory and a busy counter would
#: otherwise grow it all day.
_MOST_HELD = 512
_HELD: dict[tuple, tuple] = {}


def _the_question(body: dict) -> tuple:
    """What identifies this enquiry, with nothing secret in it."""
    member = (body or {}).get("member") or {}
    return (str(body.get("funderCode") or ""),
            str(body.get("fundCode") or ""),
            str(member.get("memberNumber") or ""),
            str(member.get("memberSuffix") or ""),
            str(member.get("nationalId") or ""),
            str(body.get("practiceNumber") or ""),
            str(body.get("lookupBy") or ""),
            str(body.get("testIndicator") or ""))


def ask(body: dict, *, timeout: int = nexus.CALL_TIMEOUT) -> dict:
    """Put a membership enquiry, or give back the one just put.

    WHY A CACHE LIVES THIS FAR DOWN. `member_identify.who_is_on_this_card`
    sweeps six dependant codes and calls `member_standing.look_up` once per
    code; `look_up` then tries the filed code AND 01 AND 00 on each of
    them. Measured on a membership number with a typo in it: TWELVE
    enquiries where two would do, seventeen seconds end to end, and the
    SAME failing question put to First Mutual six times.

    The walk is right - it is how a dependant code gets found at all - and
    an attempt to prune it broke the lookup outright. So the duplication is
    answered where it is unambiguous: an identical question, within
    seconds, gets the identical answer rather than another round trip. The
    walk is untouched; it simply stops paying twice for one answer.

    THEIR REFUSALS ARE HELD TOO, and they are the point. A refusal takes
    2.6-2.8s against 0.9s for an answer, so the repeated question was also
    the expensive one.

    A TRANSPORT FAILURE IS NEVER HELD. A timeout or a dropped connection is
    about the minute, not about the membership, and holding one would turn
    a blip into forty-five seconds of a counter being told the same lie.
    Only a refusal their platform actually answered with is kept.
    """
    key = _the_question(body)
    now = time.monotonic()
    held = _HELD.get(key)
    if held is not None and (now - held[0]) < ASK_AGAIN_AFTER:
        if held[1]:
            raise held[2]
        return held[2]

    try:
        reply = nexus.call(LOOKUP_PATH, body, timeout=timeout)
    except Exception as refused:                               # noqa: BLE001
        if getattr(refused, "answered", False):
            _remember(key, now, True, refused)
        raise
    _remember(key, now, False, reply)
    return reply


def _remember(key: tuple, when: float, refused: bool, what) -> None:
    if len(_HELD) >= _MOST_HELD:
        # Oldest out. Cheap because the cap is small and this is reached
        # only on a very busy counter.
        for stale in sorted(_HELD, key=lambda k: _HELD[k][0])[:_MOST_HELD // 4]:
            _HELD.pop(stale, None)
    _HELD[key] = (when, refused, what)


def forget_what_was_asked() -> None:
    """Drop every held answer. For tests, and for a counter that has just
    been told the funder's record changed."""
    _HELD.clear()


# ---------------------------------------------------------------------------
# The answer
# ---------------------------------------------------------------------------

def read(reply: dict, *, suffix: str = "", expect: dict | None = None) -> dict:
    """Their membership record, in this product's own vocabulary.

    `suffix` is the beneficiary the enquiry was about. Where it is given, that
    is the one reported; where it is not, the principal is.

    `expect` is the patient this pharmacy believes that beneficiary to be, as
    `{"first_name": ..., "last_name": ...}`. Where it is given, the name at
    that suffix is compared against it and the answer carries the verdict -
    because a wrong dependant code does not fail, it answers about somebody
    else. See `is_the_same_person`.

    A LOOKUP THAT FINDS NOBODY IS AN HTTP 200. Observed on 17 October 2026:
    `{"data": {"dependants": [], "status": "F", "messages": [{"code": "411",
    "description": "No beneficary(ies) found for lookup criteria"}]}}` - their
    spelling - with a 200 and no error anywhere. So nothing may be concluded
    from the status code, and an empty dependant list is the answer rather than
    a gap in one.
    """
    body = _unwrap(reply)
    said_by_them = "; ".join(m for m in _said(body.get("messages")) if m)
    dependants = [d for d in (body.get("dependants") or []) if isinstance(d, dict)]
    if not dependants:
        # WHO IS ASKING IS PART OF THE ANSWER. Their rehearsal service stamps
        # every reply "Transaction received in test environment", and it holds a
        # sample of beneficiaries rather than the funder's roster: measured on
        # 24 October 2026, it recognised 23 of 55 memberships asked of their own
        # fund, and three large scheme rows none at all.
        #
        # Without the sentence below, the only thing a dispenser is told is to
        # check a card that is correct, on a membership that is live, because
        # the service answering has never heard of it. Saying which service
        # answered costs one clause and is the difference between a card to
        # re-read and a connection to change.
        rehearsing = "test environment" in said_by_them.lower()
        raise NotFound(
            "The funder has no beneficiary on that membership, so there is "
            "nobody to dispense to against it. Check the membership number and "
            "the dependant code on the card."
            + (" This pharmacy is connected to NH263's rehearsal service, "
               "which holds a sample of members rather than the funder's own "
               "roster, so a membership that is live can still come back "
               "unknown here. Whoever holds the server settings can point it "
               "at NH263's production service." if rehearsing else ""),
            # THEIR TEXT IS NO LONGER APPENDED TO OURS. It used to arrive as
            # a " Nexus said: ..." clause on the end of the sentence above,
            # which is how it reached a screen at all before there was
            # anywhere attributed to put it. It now has one - `TheirWords`,
            # under their name, with the transaction reference - and leaving
            # the clause here printed it twice, once as theirs and once
            # inside a sentence of ours that NH263 did not write.
            their_message=said_by_them)

    person = _who(dependants, suffix)
    if person is None:
        # THE CODES THE POLICY ACTUALLY HAS, because "there are 3 on the
        # policy" does not tell anybody what to type.
        #
        # Every patient imported into this installation carries dependant code
        # 00, which is the importer's default and not a code any funder uses -
        # all 3,917 insured patients at one pharmacy have it, and NH263 number
        # the principal 01. So this refusal is the one a pharmacist will meet
        # most often, and the codes are on the card in their hand: naming them
        # turns a dead end into one field to correct.
        held = [str(d.get("suffix") or "").strip()
                for d in dependants if str(d.get("suffix") or "").strip()]
        codes = (f" The policy has {', '.join(held)}." if held else "")
        raise NotFound(
            f"The funder knows this membership but has no beneficiary {suffix} "
            f"on it. There are {len(dependants)} on the policy, so check the "
            f"dependant code on the card.{codes}",
            # AND WHO THEY ARE, not merely how many. The caller can match this
            # patient against the roster by name and settle the code without
            # anybody reading a card.
            policy=[{"suffix": str(d.get("suffix") or "").strip(),
                     "first_name": str(d.get("firstName") or "").strip(),
                     "last_name": str(d.get("surname") or "").strip(),
                     "initials": str(d.get("initials") or "").strip(),
                     "date_of_birth": _date(d.get("dob"))}
                    for d in dependants],
            # THEIR OWN WORDS ON THE WRONG-SUFFIX REFUSAL, which is one of
            # NH263's four negative member checks and is answered with this
            # string rather than with the sentence above it.
            their_message=said_by_them)

    standing, says = STANDING.get(
        str(person.get("status") or "").strip().upper(),
        ("UNKNOWN", "The funder did not say whether this membership is in "
                    "force, which is not the same as saying it is."))

    # IS THE PERSON AT THAT CODE THE PERSON ON THIS RECORD?
    #
    # The roster came back in the same reply and was thrown away, so the
    # counter was told "2 people on this policy" and never that neither of
    # them was the patient. It costs no extra call to look.
    # DETECTION ONLY, AND THE ROSTER. Which code the patient actually is, is
    # `member_standing._which_of_them`, and it stays the only thing that
    # answers that: one matcher proposing a code is how a proposal stays
    # consistent wherever it is offered. The asymmetry is deliberate rather
    # than duplication - saying "this is certainly not them" and saying "this
    # is certainly them" need different weights of evidence, and the second is
    # the stricter of the two because it ends in a written correction.
    mine = _person(person)
    agrees = is_the_same_person(mine, expect)

    return {
        "funder_code": str(body.get("funderCode") or "").strip(),
        "funder_name": str(body.get("funderName") or "").strip(),
        "product_name": str(body.get("productName") or "").strip(),
        # WHICH FUND THEY DECIDED THIS WAS, which their section 2.4 does not
        # mention returning. It matters when the enquiry named a funder rather
        # than a fund: an administrator with four funds under it has one of
        # them chosen by their platform, and that choice is theirs and not
        # ours. Kept so a claim that follows can be filed against the fund the
        # lookup was actually answered for.
        "fund_code": str(body.get("fundCode") or "").strip(),
        "currency": str(body.get("currency") or "").strip().upper(),
        "standing": standing,
        "said": says,
        # THEIRS, WORD FOR WORD, BESIDE OURS RATHER THAN INSTEAD OF IT.
        #
        # `said` above is this product's sentence, chosen from a table off
        # their one-letter status, and it is the right thing to put in front
        # of somebody at a counter. It is the wrong thing to put in front of
        # NH263: their own `messages[].description` - "Transaction received
        # in test environment", "Beneficiary found" - is what a conformance
        # test is answered with, and it was being read on the NotFound path
        # and thrown away on every other.
        "their_message": said_by_them,
        "member": mine,
        #: True, False or None - whether the beneficiary at the code asked
        #: about is the patient on this record. None means their reply did not
        #: carry enough name to say, which is not a no.
        "name_agrees": agrees,
        #: The code that was asked about, so a caller comparing it against
        #: `member["dependent_code"]` does not have to carry it separately.
        "suffix_asked": str(suffix or "").strip(),
        # WHO, AND NOT MERELY HOW MANY. THIS WITHHELD THE ANSWER TO THE ONE
        # QUESTION THE COUNTER CANNOT WORK OUT FOR ITSELF.
        #
        # This used to go out only where the name disagreed, on the reasoning
        # that a pharmacy asking about one beneficiary is answered about that
        # beneficiary and the rest of a family is not its to hold. That is
        # the right instinct and it was applied to the wrong field. It is
        # true of dates of birth and identity numbers, which are still not
        # here. It is not true of a dependant code and a name, because
        # choosing between beneficiaries IS the counter's job and the only
        # question they cannot answer from the card in their hand.
        #
        # WHAT IT COST, reported from the dispensary over several months:
        # users were picking a scheme, typing a suffix, being told nobody was
        # found, and then trying other schemes and other suffixes "to see
        # which one scores". Every one of those attempts is a round trip to
        # the funder and a person waiting at a counter - and their platform
        # had already named the whole family, in the FIRST reply, every time.
        # We parsed it, counted it, and dropped the names on the floor.
        #
        # Their response makes this list required: spec 2.4 "dependants - O -
        # Y - List of dependants on the member's policy", and 2.5 gives each
        # one a suffix, a first name, a surname and a status. One lookup that
        # answers under ANY suffix therefore names every beneficiary and every
        # code, which turns "iterate the suffixes" into "pick the person".
        #
        # IT WAS FOUR FIELDS, AND THE REASON HAS CHANGED.
        #
        # This deliberately kept only suffix, name and status, because none
        # of the rest helps a counter tell one sibling from another. True
        # while the only thing done with a roster was PICKING somebody.
        #
        # It is now also how a patient gets CREATED - "when i press the 'add
        # it' button ... the patient adding modal should open together with
        # all lookup details including phone number if possible". Creating
        # needs what picking did not: the birth date, the identity number,
        # the telephone number and the address, all of which are in this
        # same reply and were being dropped on the floor two lines from
        # where they were needed.
        #
        # `_person` is reused rather than re-listed, so a field added to one
        # beneficiary's record is a field every sibling gets. `suffix` and
        # `status` are kept under their own names beside it: the sweep, the
        # near-miss settling and `_which_of_them` all read those, and
        # `_person` spells the first one `dependent_code`.
        # AND THE STATUS AS A WORD, NOT AS THEIR LETTER.
        #
        # Their 2.5 sends one character - A, L, S, T - and this kept it
        # exactly as it arrived, so a screen quoting the roster read
        # "03 Tendai Moyo . T" to a dispenser. `STANDING` has expanded
        # those four since the day this file was written, and every other
        # reader of a status goes through it. The roster was the one place
        # that did not - which is also the one place a counter meets a
        # dependant, so the funder's shorthand reached a screen exactly
        # where it would be read as a failure. It was reported as one: the
        # funder had answered, and what it said was TERMINATED.
        "policy": [{**_person(d),
                    "suffix": str(d.get("suffix") or "").strip(),
                    "status": _standing_word(d.get("status"))}
                   for d in dependants],
        "beneficiaries_on_policy": len(dependants),
        "biometric": _enrolment(person),
        "benefits": _benefits(body.get("benefits")),
    }


def _said(block) -> list:
    """Their message descriptions, wherever a reply carries them."""
    if isinstance(block, list):
        return [str(m.get("description") or "").strip() if isinstance(m, dict)
                else str(m).strip() for m in block]
    if isinstance(block, str):
        return [block.strip()]
    return []


def _unwrap(reply: dict) -> dict:
    """Their envelopes, the same three as everywhere else in their API."""
    if not isinstance(reply, dict):
        return {}
    seen = reply
    for _ in range(4):
        if "dependants" in seen or "funderCode" in seen:
            return seen
        for key in ("body", "data"):
            inner = seen.get(key)
            if isinstance(inner, dict):
                seen = inner
                break
        else:
            return seen
    return seen


def _who(dependants: list, suffix: str) -> dict | None:
    """The beneficiary the enquiry was about."""
    wanted = str(suffix or "").strip()
    if wanted:
        for person in dependants:
            if str(person.get("suffix") or "").strip() == wanted:
                return person
        # A suffix of "00" and a suffix of "0" are the same beneficiary, and a
        # card is read by a person. Compared as numbers where both are numbers.
        if wanted.isdigit():
            for person in dependants:
                here = str(person.get("suffix") or "").strip()
                if here.isdigit() and int(here) == int(wanted):
                    return person
        return None
    for person in dependants:
        if _principal(person):
            return person
    return dependants[0]


#: Every word their platform has used for "this is the member themselves".
#:
#: Their dictionary, table 8 field 4, documents exactly two values: "P -
#: Principal, D - Dependant". Their deployed service does not use either. Asked
#: about Generation Health membership 142649 on 25 October 2026 it answered
#: HOLDER for the member and ADULT for her husband, and neither word is in the
#: specification.
#:
#: That matters because `_who` falls back to the principal when no suffix is
#: given, so on a policy described in their live vocabulary nobody was the
#: principal and the first row in the list was used instead - right by luck on
#: that membership and a coin toss on the next. Their sample's PRINCIPAL is
#: here too, which is where the P-prefix test came from.
#: PRIMARY is here because the test it replaces was `startswith("P")`, and
#: narrowing a rule is how a value that used to work stops working quietly.
PRINCIPAL = ("P", "PRINCIPAL", "PRIMARY", "HOLDER", "MAIN", "MEMBER",
             "MAIN MEMBER", "POLICYHOLDER", "POLICY HOLDER")


def _principal(person: dict) -> bool:
    """Whether this beneficiary is the member themselves. See `PRINCIPAL`."""
    kind = str(person.get("dependantType") or "").strip().upper()
    if not kind:
        return False
    return kind in PRINCIPAL or kind.startswith("PRINCIPAL")


def _person(person: dict) -> dict:
    return {
        "policy_number": str(person.get("memberNo") or "").strip(),
        "dependent_code": str(person.get("suffix") or "").strip(),
        "is_principal": _principal(person),
        "first_name": str(person.get("firstName") or "").strip(),
        "last_name": str(person.get("surname") or "").strip(),
        "initials": str(person.get("initials") or "").strip(),
        "title": str(person.get("title") or "").strip(),
        "gender": _gender(person.get("gender")),
        "date_of_birth": _date(person.get("dob")),
        "id_number": str(person.get("idNumber") or "").strip(),
        "id_type": str(person.get("idType") or "").strip(),
        "joined_on": _date(person.get("joinDate")),
        "benefits_from": _date(person.get("benefitStartDate")),
        "terminated_on": _date(person.get("terminationDate")),
        "suspended_from": _date(person.get("suspensionFrom")),
        "suspended_to": _date(person.get("suspensionTo")),
        "phone": str(person.get("cellPhoneNumber") or "").strip(),
        "email": str(person.get("email") or "").strip(),
        "managed_care": _flag(person.get("managedCare")),
        # WHERE THEY LIVE, WHICH CAME BACK ALL ALONG AND WAS DROPPED.
        #
        # Spec 2.5 gives a dependant an `address` list and 2.7 gives each
        # entry line1-3, suburb, city, province, country, postalCode and
        # addressType. Nothing here read it, so a counter retyped an address
        # the funder had already sent - and the patient form has a single
        # address box, which is the shape this flattens to.
        #
        # HOME FIRST, because that is the one a pharmacy posts to; otherwise
        # whatever they sent first. Joined with commas and blanks dropped,
        # so a record with only a city reads as that city rather than as a
        # row of separators.
        "address": _address(person.get("address")),
    }


def _address(entries) -> str:
    """Their address list as the one line a patient record keeps.

    Returns "" where they sent none, which is a fact about the funder's
    record and not a gap to fill in with a dash.
    """
    rows = [e for e in (entries or []) if isinstance(e, dict)]
    if not rows:
        return ""
    home = next((e for e in rows
                 if str(e.get("addressType") or "").strip().upper() == "HOME"),
                rows[0])
    parts = [str(home.get(k) or "").strip() for k in
             ("line1", "line2", "line3", "suburb", "city", "province")]
    return ", ".join(p for p in parts if p)


def _tokens(value) -> list[str]:
    """A name as the words in it, for comparing two spellings of one person.

    Single letters go, because an initial matches everybody: their records
    carry "GWATIRINGA  C" and "EMMAH G" on the same policy, and a comparison
    that accepted the C and the G would find a match on either.
    """
    letters = "".join(c if (c.isalpha() or c.isspace()) else " "
                      for c in str(value or "").upper())
    return [t for t in letters.split() if len(t) > 1]


def is_the_same_person(theirs: dict, ours: dict | None) -> bool | None:
    """Whether the funder's beneficiary is the patient on this pharmacy's record.

    WHY THIS HAS TO EXIST. A dependant code that is wrong does not fail. The
    funder answers truthfully about whoever that code belongs to, in that
    person's name, with that person's standing, and nothing in the reply says
    you asked about somebody else. Emmah Muzvidziwa's record carried dependant
    00; 00 on her policy is her husband, off benefit. Every enquiry this
    pharmacy ever made about her was answered about him - her standing read
    UNKNOWN for weeks - and her claim went to Generation Health carrying his
    title, initials, gender, date of birth and identity number under her name.

    `True`, `False`, or `None` where neither side gives enough to say. None is
    not a soft no: it means do not draw a conclusion, which matters because
    some funders return initials and no given name.

    DELIBERATELY NOT CLEVER. No phonetics, no edit distance, no nicknames. A
    surname or a given name agrees when the two share a word, allowing one to
    be a prefix of the other from four letters up so that EMMA and EMMAH are
    one person. Anything less certain than that is `None` and goes to a human,
    because the cost of a false match here is a claim filed in somebody else's
    name.
    """
    if not ours:
        return None

    def words(mapping, *keys):
        for key in keys:
            found = _tokens(mapping.get(key))
            if found:
                return found
        return []

    our_last = words(ours, "last_name", "surname")
    our_first = words(ours, "first_name", "firstName")
    their_last = words(theirs, "last_name", "surname")
    their_first = words(theirs, "first_name", "firstName")
    if not (our_last or our_first) or not (their_last or their_first):
        return None

    def shares(mine, yours):
        if not mine or not yours:
            return None
        for a in mine:
            for b in yours:
                if a == b or (len(a) >= 4 and len(b) >= 4
                              and (a.startswith(b) or b.startswith(a))):
                    return True
        return False

    last = shares(our_last, their_last)
    first = shares(our_first, their_first)
    # EITHER ONE DISAGREEING IS ENOUGH. A shared surname on a family policy is
    # the normal case and says nothing on its own: Emmah and Gwatiringa are
    # both MUZVIDZIWA. It is the given name that tells them apart.
    if last is False or first is False:
        # UNLESS IT IS THE SAME TWO NAMES IN THE OTHER TWO BOXES.
        #
        # Which box each word was typed into is not a fact about the patient.
        # A counter handed a card reading MUZVIDZIWA EMMAH types it in the
        # order it is printed, and this then compared MUZVIDZIWA against
        # EMMAH, found no agreement, and said the funder had answered about
        # somebody else - naming, as the somebody else, the patient's own two
        # names. It is the loudest refusal this product makes, it stops a
        # claim, and it was triggered by nothing but data entry.
        #
        # BOTH WAYS ROUND MUST AGREE, which is what keeps Emmah safe. Crossed
        # over, GWATIRINGA still does not match MUZVIDZIWA, so a different
        # beneficiary on a shared surname stays a refusal. Only a genuine
        # swap - each of our words agreeing with the other field of theirs -
        # passes, and a swap is the one disagreement that proves the names are
        # the same rather than different.
        if (shares(our_first, their_last) and shares(our_last, their_first)):
            return True
        return False
    if last or first:
        return True
    return None


def names_are_swapped(theirs: dict, ours: dict | None) -> bool:
    """Whether the record holds the right two names in the wrong two boxes.

    Separated from the verdict above so the record can be PUT RIGHT rather
    than merely tolerated. `is_the_same_person` now sees past a swap, which
    stops the false accusation - but a record with the surname in the given
    name box goes on being wrong everywhere else it is read: on a label, on a
    claim, in a search for the patient next month, and in the funder's own
    name-matching the next time somebody looks them up by name.

    True only where each of our two words agrees with the OTHER field of
    theirs, and the straight reading does not work. Which is to say: only
    where their reply is itself the evidence of which way round it goes.
    """
    if is_the_same_person(theirs, ours) is not True:
        return False

    def words(mapping, *keys):
        for key in keys:
            found = _tokens(mapping.get(key))
            if found:
                return found
        return []

    our_last = words(ours, "last_name", "surname")
    our_first = words(ours, "first_name", "firstName")
    their_last = words(theirs, "last_name", "surname")
    their_first = words(theirs, "first_name", "firstName")
    if not (our_last and our_first and their_last and their_first):
        return False

    def shares(mine, yours):
        for a in mine:
            for b in yours:
                if a == b or (len(a) >= 4 and len(b) >= 4
                              and (a.startswith(b) or b.startswith(a))):
                    return True
        return False

    # Straight already works: nothing to put right, whatever else is true.
    if shares(our_last, their_last) or shares(our_first, their_first):
        return False
    return bool(shares(our_first, their_last) and shares(our_last, their_first))


def _gender(value) -> str:
    """M, F or U. Their dictionary sends one letter and their sample sends MALE."""
    first = str(value or "").strip().upper()[:1]
    return first if first in ("M", "F") else "U"


def _date(value) -> str:
    """An ISO date, from either of the two forms they send.

    Returned as a string rather than a date because the one thing this must not
    do is turn an unparseable value into today. Where it cannot be read it comes
    back empty, and the caller says it was not given.
    """
    raw = str(value or "").strip()
    if not raw:
        return ""
    if len(raw) == 8 and raw.isdigit():                 # yyyymmdd
        return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        return raw[:10]
    return ""


def _flag(value) -> bool | None:
    """Y, N, true, false, or nothing said. Nothing said is not false."""
    raw = str(value if value is not None else "").strip().upper()
    if raw in ("Y", "YES", "TRUE", "1"):
        return True
    if raw in ("N", "NO", "FALSE", "0"):
        return False
    return None


def _enrolment(person: dict) -> dict:
    """Whether a fingerprint can be asked for, which decides the claim mode."""
    state, enrolled, readable = ENROLMENT.get(
        str(person.get("bioEnrolmentStatus") or "").strip().upper(),
        ("UNKNOWN", False, True))
    mobile, _, _ = ENROLMENT.get(
        str(person.get("mobileEnrolmentStatus") or "").strip().upper(),
        ("UNKNOWN", False, True))

    said = {
        "ENROLLED": "This member has enrolled a fingerprint, so a claim can "
                    "carry one.",
        "NOT_ENROLLED": "This member has not enrolled a fingerprint yet. Their "
                        "prints can be enrolled at the counter, or the claim "
                        "goes without one under the funder's linking rule.",
        "NO_READABLE_PRINTS": "The funder records that this member has no "
                              "readable fingerprints, so a claim must never "
                              "ask for one.",
        "UNKNOWN": "The funder did not say whether this member has enrolled a "
                   "fingerprint.",
    }[state]

    return {"state": state, "enrolled": enrolled, "can_give_a_print": readable,
            "mobile": mobile, "said": said}


def _benefits(block) -> list:
    """Their section 2.6. One entry per benefit, and the money is in cents."""
    if not isinstance(block, list):
        # Their field 4 is an "Object/list", so a single benefit may arrive on
        # its own rather than in a list of one.
        block = [block] if isinstance(block, dict) else []
    out = []
    for entry in block:
        if not isinstance(entry, dict):
            continue
        out.append({
            "code": str(entry.get("code") or "").strip(),
            "description": str(entry.get("description") or "").strip(),
            "currency": str(entry.get("currency") or "").strip().upper(),
            "balance": _money(entry.get("balance")),
            # Not divided by a hundred: see the note at the top of this module.
            "quantity_left": _count(entry.get("quantityLeft")),
        })
    return out


def _money(value):
    """One of their monetary integers back into money, or nothing said."""
    if value in (None, ""):
        return None
    try:
        return round(float(value) / 100.0, 2)
    except (TypeError, ValueError):
        return None


def _count(value):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
