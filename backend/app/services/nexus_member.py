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

from . import nexus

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

    def __init__(self, message: str, policy: list | None = None):
        super().__init__(message)
        #: [{"suffix", "first_name", "last_name", "date_of_birth"}], theirs.
        self.policy = policy or []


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
            "memberNumber": str(member.get("policy_number") or "").strip() or None,
            "memberSuffix": suffix or None,
            # Their note on 2.3: the member number and the national id are
            # mutually exclusive, so the one that is not being looked up by is
            # sent as null rather than as a second key to match on.
            "nationalId": (str(member.get("national_id") or "").strip() or None
                           if key == BY_NATIONAL_ID else None),
            "firstName": str(member.get("first_name") or "").strip() or None,
            "lastName": str(member.get("last_name") or "").strip() or None,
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


def ask(body: dict, *, timeout: int = nexus.CALL_TIMEOUT) -> dict:
    return nexus.call(LOOKUP_PATH, body, timeout=timeout)


# ---------------------------------------------------------------------------
# The answer
# ---------------------------------------------------------------------------

def read(reply: dict, *, suffix: str = "") -> dict:
    """Their membership record, in this product's own vocabulary.

    `suffix` is the beneficiary the enquiry was about. Where it is given, that
    is the one reported; where it is not, the principal is.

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
               "at NH263's production service." if rehearsing else "")
            + (f" Nexus said: {said_by_them}" if said_by_them else ""))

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
                    for d in dependants])

    standing, says = STANDING.get(
        str(person.get("status") or "").strip().upper(),
        ("UNKNOWN", "The funder did not say whether this membership is in "
                    "force, which is not the same as saying it is."))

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
        "member": _person(person),
        # HOW MANY, NOT WHO. A pharmacy asking about one beneficiary is
        # answered about that beneficiary; the rest of a family's names, birth
        # dates and identity numbers are not what was asked for and not the
        # pharmacy's to hold.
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


def _principal(person: dict) -> bool:
    """Their dependantType, both spellings. P in the dictionary, PRINCIPAL in the sample."""
    kind = str(person.get("dependantType") or "").strip().upper()
    return kind.startswith("P")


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
    }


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
