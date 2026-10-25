"""Who NH263 say the member is, driven against their own section 9.4 answer.

The decision this file is really about is the one in `nexus_member`: Nexus
publish a balance per benefit and no overall limit, and nothing here is allowed
to add those balances together or invent a ceiling. A member with forty dollars
of chronic medicine and three hundred of dental cover cannot buy three hundred
and forty dollars of anything, and a screen that says they can was told so by
code like this.

The rest is their enumerations, each of which they spell two different ways
between the dictionary and the sample, and the three things a counter actually
needs: is the membership in force, which beneficiary is this, and can a
fingerprint be asked for at all.

Nothing here touches the network.

Runs under pytest, or on its own with `python tests/test_nexus_member.py`.
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jwt  # noqa: E402

from app.services import gateway, nexus, nexus_member  # noqa: E402

CREDS = {
    "NEXUS_CLIENT_ID": "client-id",
    "NEXUS_CLIENT_SECRET": "client-secret",
    "NEXUS_USERNAME": "RX5000",
    "NEXUS_PASSWORD": "a-password",
    "NEXUS_SYSTEM_IDENTIFIER": "RX5000",
    "NEXUS_AUTH_KEY": "an-auth-key",
}

#: Their section 9.4 answer, as published. Note what it does NOT carry: a
#: balance, a limit, or a benefit of any kind, even though section 2.4 offers
#: them. That is the case the words have to cover.
THEIR_ANSWER = {
    "memberNo": "3048126789",
    "funderCode": "HPLUZM",
    "funderName": "HealthPlus Medical",
    "productName": "HealthPlus Gold Plan",
    "dependants": [{
        "memberNo": "3048126789", "employeeNumber": "EMP-00987", "suffix": "00",
        "dependantType": "PRINCIPAL", "firstName": "JOHN", "surname": "DOE",
        "idType": "NATIONAL_ID", "idNumber": "45-9876543K11",
        "dob": "1982-11-15", "gender": "MALE", "title": "MR",
        "joinDate": "2024-01-15", "email": "john.doe@example.com",
        "cellPhoneNumber": "263719876543", "benefitStartDate": "2024-01-15",
        "status": "A", "bioEnrolmentStatus": "ENROLLED",
        "mobileEnrolmentStatus": "ENROLLED",
        "address": [{"line1": "123 MAPLE STREET", "suburb": "Mt Pleasant",
                     "city": "HARARE", "country": "Zimbabwe",
                     "addressType": "HOME"}],
    }],
}

#: The same membership as their DICTIONARY spells it: one-letter enumerations,
#: yyyymmdd dates, a family, and the benefits section 2.6 describes.
AS_THE_DICTIONARY_HAS_IT = {
    "data": {
        "funderCode": "CIMAS01",
        "funderName": "CIMAS Medical Aid",
        "productName": "Private Hospital Plan",
        "benefits": [
            {"code": "ACUTE", "description": "Acute medication",
             "currency": "USD", "balance": 4250},
            {"code": "CHRONIC", "description": "Chronic medication",
             "currency": "USD", "balance": 30000, "quantityLeft": 6},
            {"code": "DENTAL", "description": "Dental", "currency": "USD"},
        ],
        "dependants": [
            {"memberNo": "2015548568", "suffix": "00", "dependantType": "P",
             "firstName": "TENDAI", "surname": "MUKWENA", "gender": "M",
             "dob": "19821115", "status": "A", "bioEnrolmentStatus": "Y",
             "mobileEnrolmentStatus": "N", "idNumber": "63-1234567A12",
             "joinDate": "20240115", "benefitStartDate": "20240115",
             "managedCare": "N"},
            {"memberNo": "2015548568", "suffix": "01", "dependantType": "D",
             "firstName": "RUFARO", "surname": "MUKWENA", "gender": "F",
             "dob": "20190304", "status": "A", "bioEnrolmentStatus": "A",
             "mobileEnrolmentStatus": "N"},
            {"memberNo": "2015548568", "suffix": "02", "dependantType": "D",
             "firstName": "FARAI", "surname": "MUKWENA", "gender": "M",
             "dob": "20210712", "status": "S", "bioEnrolmentStatus": "N",
             "mobileEnrolmentStatus": "N"},
        ],
    },
}


class _Stub:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, request, data=None, timeout=None):
        self.calls.append({"url": request.full_url,
                           "body": json.loads(data or b"{}")
                           if (data or b"").startswith(b"{") else (data or b"")})
        answer = self.answers.pop(0) if self.answers else {}
        if isinstance(answer, Exception):
            raise answer
        return _Response(json.dumps(answer).encode())


class _Response:
    def __init__(self, body):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


_REAL_URLOPEN = urllib.request.urlopen


class _Funder:
    funder_id = "CIMAS_ZW"
    name = "CIMAS Medical Aid"
    switch_id = "HEALTH_263"
    switch_funder_code = "CIMAS"
    switch_submission_code = "CIMSUB"
    switch_fund_code = "CIMAS01"
    currency_code = "USD"
    biometric_required = False
    realtime = True
    active = True


def _setup(answers):
    for name, value in CREDS.items():
        os.environ[name] = value
    nexus.forget_token()
    token = jwt.encode({"exp": int(time.time()) + 3600,
                        "organization": "Demo Pharmacy Group (DPG77)"},
                       "not-the-real-key", algorithm="HS256")
    stub = _Stub([{"access_token": token, "expires_in": 3600}] + list(answers))
    urllib.request.urlopen = stub
    return stub


def teardown_function(*_):
    urllib.request.urlopen = _REAL_URLOPEN
    for name in CREDS:
        os.environ.pop(name, None)
    nexus.forget_token()


ENQUIRY = {
    "funder_id": "CIMAS_ZW", "switch_id": "HEALTH_263",
    "provider": {"ahfoz_number": "1234567"},
    "member": {"policy_number": "2015548568", "dependent_code": "00",
               "first_name": "Tendai", "last_name": "Mukwena"},
}


def _ask(answer, enquiry=None):
    stub = _setup([answer])
    adapter = gateway.ADAPTERS["HEALTH_263"]
    return stub, adapter.eligibility(enquiry or ENQUIRY, _Funder())


# --- the question ----------------------------------------------------------

def test_the_enquiry_carries_every_field_their_dictionary_requires():
    stub, _ = _ask(AS_THE_DICTIONARY_HAS_IT)
    sent = stub.calls[-1]["body"]
    for field in ("operation", "lookupBy", "includeBenefits", "member",
                  "practiceNumber", "systemIdentifier", "authKey",
                  "countryCode", "testIndicator"):
        assert field in sent, f"section 2.2 field {field} was not sent"
    assert sent["operation"] == "MEMBER_LOOKUP", sent["operation"]
    assert sent["lookupBy"] == "MEMBER_NUMBER", sent["lookupBy"]
    assert sent["includeBenefits"] is True, "benefits were not asked for"


def test_exactly_one_fund_identifier_goes_because_they_refuse_two():
    """Their live validator, 17 October 2026: "Provide exactly one of
    fundCode or funderCode." Section 2.2 marks both compulsory. The sample
    sends only fundCode, so the sample is right and the table is wrong."""
    stub, _ = _ask(AS_THE_DICTIONARY_HAS_IT)
    sent = stub.calls[-1]["body"]
    assert sent["fundCode"] == "CIMAS01", sent.get("fundCode")
    assert "funderCode" not in sent, "both identifiers were sent and they refuse that"
    assert sent["exactlyOneFundIdentifierProvided"] is True, sent


def test_a_fund_whose_own_code_is_unrecorded_falls_back_to_the_funders():
    class _OnlyFunder(_Funder):
        switch_fund_code = ""
        switch_funder_code = "CIMAS"

    _setup([AS_THE_DICTIONARY_HAS_IT])
    # The adapter refuses without a fund code, so the request builder is asked
    # directly: this is the shape for a funder that has one code and not three.
    sent = nexus_member.request(
        {"policy_number": "2015548568"}, practice_number="1234567",
        funder_code="CIMAS", fund_code="", system_identifier="RX5000",
        auth_key="k", test_indicator="Y")
    assert sent["funderCode"] == "CIMAS", sent.get("funderCode")
    assert "fundCode" not in sent, sent


def test_the_enquiry_goes_to_the_member_lookup():
    stub, _ = _ask(AS_THE_DICTIONARY_HAS_IT)
    assert stub.calls[-1]["url"].endswith("/api/member/lookup"), stub.calls[-1]["url"]


def test_an_enquiry_defaults_to_their_test_environment():
    stub, _ = _ask(AS_THE_DICTIONARY_HAS_IT)
    assert stub.calls[-1]["body"]["testIndicator"] == "Y", \
        "a member enquiry went to their live environment by default"


def test_a_fund_this_pharmacy_is_not_launched_for_is_not_a_broken_switch():
    """Observed: a 400 and a 500 carrying the same code, one refusal each.

    NH263 enable a provider per fund, which they call a soft launch and which
    no section of their specification mentions. Told as a 4xx or a 5xx it reads
    as something to wait out; it is something only they can switch on.
    """
    import io
    import urllib.error

    for status in (400, 500):
        _setup([urllib.error.HTTPError(
            "https://nexus.peek.health263.co.zw/api/member/lookup", status,
            "no", {}, io.BytesIO(json.dumps({"data": None, "messages": [
                {"type": "R", "code": "NX5000",
                 "description": "Provider not launched for soft-launch "
                                "fund/funder: ALHUZWA"}]}).encode()))])
        try:
            gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
        except gateway.GatewayError as exc:
            assert exc.code == "SWITCH_NOT_CONFIGURED", (status, exc.code)
            assert "soft launch" in exc.detail, exc.detail
            assert "nothing is wrong at the counter" in exc.detail.lower(), exc.detail
            continue
        raise AssertionError(f"a {status} refusal was read as an answer")


def test_a_fund_code_they_do_not_know_is_not_reported_as_their_fault():
    """The same NX5000, arriving as a 500, for a fund code typed wrong here."""
    import io
    import urllib.error

    _setup([urllib.error.HTTPError(
        "https://nexus.peek.health263.co.zw/api/member/lookup", 500, "no", {},
        io.BytesIO(json.dumps({"data": None, "messages": [
            {"type": "R", "code": "NX5000",
             "description": "Fund with code NOTAFUND not found"}]}).encode()))])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "VALIDATION_FAILED", exc.code
        assert "NOTAFUND" in exc.detail, exc.detail
        assert "corrected here" in exc.detail, exc.detail
        return
    raise AssertionError("a fund code typed wrong read as the switch being down")


def test_their_generic_refusal_names_what_to_go_and_look_at():
    """Their outer refusal, from ahead of the claim itself.

    This was named "the only thing their claim endpoint ever says" until 18
    October 2026, when a claim finally got past their gate and the same
    endpoint answered `NX0308 ReferralProviderNumber is required for claim.`
    It says plenty; it had nothing to say while every claim was being refused
    before it was read. The generic sentence means the gate, so the message
    names what the gate checks: the provider number and whether NH263 have
    enabled it. A dispenser reading "there was a problem" with a patient
    waiting needs to know what to go and look at.
    """
    import io
    import urllib.error

    _setup([urllib.error.HTTPError(
        "https://nexus.peek.health263.co.zw/api/claim/process", 500, "no", {},
        io.BytesIO(json.dumps({"data": None, "messages": [
            {"type": "R", "code": "NX5000",
             "description": "There was a problem processing the request on "
                            "Nexus"}]}).encode()))])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "VALIDATION_FAILED", exc.code
        assert "before reading it" in exc.detail, exc.detail
        assert "provider number" in exc.detail, exc.detail
        assert "Nothing at the counter" in exc.detail, exc.detail
        return
    raise AssertionError("their gate's refusal was read as an answer")


def test_a_five_hundred_with_nothing_in_it_is_still_the_switch_being_down():
    """The distinction is their `type`, not the status: a fault has no words."""
    import io
    import urllib.error

    _setup([urllib.error.HTTPError(
        "https://nexus.peek.health263.co.zw/api/member/lookup", 502, "no", {},
        io.BytesIO(b"<html>Bad Gateway</html>"))])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "SWITCH_UNAVAILABLE", exc.code
        return
    raise AssertionError("a gateway fault was read as something to fix here")


def test_a_national_identity_number_is_the_other_way_to_ask():
    enquiry = {**ENQUIRY, "member": {"national_id": "63-1234567A12"}}
    stub, _ = _ask(AS_THE_DICTIONARY_HAS_IT, enquiry)
    sent = stub.calls[-1]["body"]
    assert sent["lookupBy"] == "NATIONAL_ID", sent["lookupBy"]
    assert sent["nationalIdLookup"] is True and sent["membershipLookup"] is False
    assert sent["member"]["nationalId"] == "63-1234567A12", sent["member"]
    assert sent["member"]["memberNumber"] is None, \
        "both keys were sent, which their note on 2.3 forbids"


def test_an_enquiry_with_nothing_to_match_on_is_refused_before_it_is_sent():
    stub = _setup([AS_THE_DICTIONARY_HAS_IT])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(
            {**ENQUIRY, "member": {"first_name": "Tendai"}}, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "VALIDATION_FAILED", exc.code
        assert "national identity" in exc.detail, exc.detail
        assert len(stub.calls) == 0, "it was sent anyway"
        return
    raise AssertionError("an enquiry with no member was sent to the switch")


def test_a_funder_with_no_fund_code_says_which_funder_it_is():
    class _Unknown(_Funder):
        switch_fund_code = ""

    _setup([AS_THE_DICTIONARY_HAS_IT])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Unknown())
    except gateway.GatewayError as exc:
        assert "CIMAS Medical Aid" in exc.detail, exc.detail
        return
    raise AssertionError("a member was looked up under no fund at all")


# --- the balances, which are the whole reason this was deferred ------------

def test_the_balances_are_carried_one_per_benefit_and_never_added_up():
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT)
    details = answer["benefit_details"]
    assert details["global_limit"] is None, \
        "a limit was invented for a funder that publishes none"
    assert details["available_balance"] is None, \
        "the per-benefit balances were summed into one figure"
    assert len(details["benefits"]) == 3, details["benefits"]
    acute = details["benefits"][0]
    assert acute["balance"] == 42.50, acute          # 4250 cents
    assert details["benefits"][1]["balance"] == 300.00, details["benefits"][1]


def test_a_benefit_with_no_balance_says_nothing_rather_than_zero():
    """Their 2.6 marks the balance optional, and no cover left is not the same."""
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT)
    dental = answer["benefit_details"]["benefits"][2]
    assert dental["code"] == "DENTAL", dental
    assert dental["balance"] is None, "a benefit with no balance was read as empty"


def test_a_quantity_is_not_divided_by_a_hundred_as_money_is():
    """Their 2.6 types the balance M and the quantity N, in the same table."""
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT)
    chronic = answer["benefit_details"]["benefits"][1]
    assert chronic["quantity_left"] == 6, chronic


def test_where_there_is_no_single_figure_it_is_said_in_words():
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT)
    said = answer["benefit_details"]["said"]
    assert "balance for each benefit" in said, said
    assert "Acute medication" in said and "42.50" in said, said
    assert "-" not in said.replace("per-benefit", ""), \
        "a dash stood in for a figure nobody published"


def test_their_own_sample_carries_no_benefits_and_says_so():
    """9.4 publishes no benefit at all, which the words have to cover."""
    _, answer = _ask(THEIR_ANSWER)
    details = answer["benefit_details"]
    assert details["benefits"] == [], details["benefits"]
    assert "no benefit balances" in details["said"], details["said"]
    assert "claiming" in details["said"], details["said"]


def test_a_co_payment_nobody_published_is_not_reported_as_none_to_pay():
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT)
    details = answer["benefit_details"]
    assert details["co_payment_required"] is None, \
        "the funder was made to say there is no co-payment"
    assert details["co_payment_percentage"] is None


# --- who the beneficiary is ------------------------------------------------

def test_their_own_sample_is_read_as_the_principal_member():
    _, answer = _ask(THEIR_ANSWER)
    standing = answer["member_standing"]
    assert standing["standing"] == "ACTIVE", standing
    assert standing["funder_name"] == "HealthPlus Medical", standing
    assert standing["product_name"] == "HealthPlus Gold Plan", standing
    person = standing["member"]
    assert person["first_name"] == "JOHN" and person["last_name"] == "DOE", person
    assert person["is_principal"] is True, person
    assert person["gender"] == "M", "MALE was not read as M"
    assert person["date_of_birth"] == "1982-11-15", person["date_of_birth"]


def test_both_spellings_of_every_enumeration_are_read():
    """P and PRINCIPAL, Y and ENROLLED, M and MALE, 19821115 and 1982-11-15."""
    _, dictionary = _ask(AS_THE_DICTIONARY_HAS_IT)
    _, sample = _ask(THEIR_ANSWER)
    for answer in (dictionary, sample):
        person = answer["member_standing"]["member"]
        assert person["is_principal"] is True, person
        assert person["gender"] == "M", person
        assert person["date_of_birth"] == "1982-11-15", person["date_of_birth"]
        assert answer["member_standing"]["biometric"]["state"] == "ENROLLED"


def test_the_dependant_asked_about_is_the_one_answered_about():
    enquiry = {**ENQUIRY, "member": {"policy_number": "2015548568",
                                     "dependent_code": "01"}}
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT, enquiry)
    person = answer["member_standing"]["member"]
    assert person["first_name"] == "RUFARO", person
    assert person["is_principal"] is False, person


def test_a_suffix_written_without_its_nought_finds_the_same_person():
    enquiry = {**ENQUIRY, "member": {"policy_number": "2015548568",
                                     "dependent_code": "1"}}
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT, enquiry)
    assert answer["member_standing"]["member"]["first_name"] == "RUFARO"


def test_the_rest_of_the_family_is_counted_and_not_sent_back():
    """A pharmacy asked about one person. The others are not its business."""
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT)
    standing = answer["member_standing"]
    assert standing["beneficiaries_on_policy"] == 3, standing
    flat = json.dumps(answer)
    assert "RUFARO" not in flat and "FARAI" not in flat, \
        "another beneficiary's details came back from an enquiry about one"


#: Generation Health membership 142649, exactly as their service described it
#: on 25 October 2026 - the reply that let a claim go out in the wrong name.
#:
#: The husband is FIRST in the list on purpose. His is the code the patient
#: record carried, and he is not the member: if the principal cannot be
#: recognised, the no-suffix fallback takes the first row and answers about
#: him. Their dictionary documents dependantType as "P - Principal, D -
#: Dependant" and their service sent HOLDER and ADULT, so that fallback was
#: picking by position.
A_RELATIVES_CODE = {
    "data": {
        "funderCode": "GHMA",
        "funderName": "Generation Health Medical Aid",
        "productName": "IVORY VALUE PLAN ZWG",
        "fundCode": "GNHLZW",
        "dependants": [
            {"memberNo": "142649", "suffix": "00", "dependantType": "ADULT",
             "firstName": "GWATIRINGA  C", "surname": "MUZVIDZIWA",
             "gender": "M", "dob": "19440521", "status": "OFF BENEFIT",
             "bioEnrolmentStatus": "N", "idNumber": "63-374448T12"},
            {"memberNo": "142649", "suffix": "01", "dependantType": "HOLDER",
             "firstName": "EMMAH G", "surname": "MUZVIDZIWA", "gender": "F",
             "dob": "19500912", "status": "ACTIVE",
             "bioEnrolmentStatus": "N", "idNumber": "63-317021Y12"},
        ],
    }
}


def test_a_code_that_belongs_to_a_relative_is_not_read_as_the_patient():
    """The fault that sent a claim out wearing another man's identity.

    A wrong dependant code is not refused. The funder answers truthfully about
    whoever that code belongs to, in that person's name, with that person's
    standing, and nothing in the reply says the question was about somebody
    else. Emmah Muzvidziwa's record carried 00; 00 on her policy is her
    husband, off benefit. Her standing read UNKNOWN for weeks and her claim
    reached Generation Health carrying his title, initials, gender, date of
    birth and identity number under her name.

    Their own section 1.3 makes the roster that settles it a REQUIRED field on
    every response - "dependants | O | Y | List of dependants on the member's
    policy" - so this was never a missing piece of information. It arrived
    with every lookup and was thrown away.
    """
    enquiry = {**ENQUIRY,
               "member": {"policy_number": "142649", "dependent_code": "00"},
               "expect": {"first_name": "Emmah", "last_name": "Muzvidziwa"}}
    _, answer = _ask(A_RELATIVES_CODE, enquiry)
    standing = answer["member_standing"]

    # Their answer is about him, and it is a correct answer about him.
    assert standing["member"]["first_name"].startswith("GWATIRINGA"), \
        standing["member"]
    # And the lookup now knows that is not who it was asked about.
    assert standing["name_agrees"] is False, standing
    # With the roster, so the code can be settled without reading a card. The
    # names are released only because they are the answer to something.
    codes = {p["suffix"]: p["first_name"] for p in standing["policy"]}
    assert codes.get("01", "").startswith("EMMAH"), standing["policy"]
    assert "date_of_birth" not in (standing["policy"][0] or {}), \
        "a relative's date of birth left the funder for a code correction"


def test_the_patients_own_code_agrees_and_releases_nobody_elses_name():
    enquiry = {**ENQUIRY,
               "member": {"policy_number": "142649", "dependent_code": "01"},
               "expect": {"first_name": "Emmah", "last_name": "Muzvidziwa"}}
    _, answer = _ask(A_RELATIVES_CODE, enquiry)
    standing = answer["member_standing"]
    assert standing["name_agrees"] is True, standing
    assert standing["standing"] == "ACTIVE", standing
    # HOW MANY, NOT WHO, wherever there is nothing to correct.
    assert standing["policy"] == [], standing["policy"]
    assert "GWATIRINGA" not in json.dumps(answer), \
        "a relative's name came back from an enquiry that was answered"


def test_the_member_themselves_is_found_by_their_word_for_it_not_by_position():
    """HOLDER is their live word for the principal and is not in their spec.

    With no suffix given the lookup reports the principal. Their dictionary
    offers only P and D, so a policy described as HOLDER and ADULT had no
    principal at all and the first row in the list was used - which on this
    membership is the husband who is off benefit.
    """
    enquiry = {**ENQUIRY,
               "member": {"policy_number": "142649", "dependent_code": ""},
               "expect": {"first_name": "Emmah", "last_name": "Muzvidziwa"}}
    _, answer = _ask(A_RELATIVES_CODE, enquiry)
    standing = answer["member_standing"]
    assert standing["member"]["dependent_code"] == "01", standing["member"]
    assert standing["member"]["is_principal"] is True, standing["member"]


def test_a_dependant_code_that_is_not_on_the_policy_says_how_many_are():
    enquiry = {**ENQUIRY, "member": {"policy_number": "2015548568",
                                     "dependent_code": "09"}}
    _setup([AS_THE_DICTIONARY_HAS_IT])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(enquiry, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_NOT_COVERED", exc.code
        assert "3 on the policy" in exc.detail, exc.detail
        assert "dependant code" in exc.detail, exc.detail
        return
    raise AssertionError("a beneficiary who is not on the policy was eligible")


def test_a_membership_with_nobody_on_it_is_not_an_eligible_member():
    _setup([{"funderCode": "CIMAS01", "dependants": []}])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_NOT_COVERED", exc.code
        return
    raise AssertionError("an empty membership was eligible")


def test_a_lookup_that_finds_nobody_arrives_as_a_success_and_says_so():
    """Their own answer, verbatim, spelling included: HTTP 200, no error, an
    empty dependant list and a message. Nothing can be concluded from the
    status code, so the list is what is read."""
    _setup([{"data": {
        "memberNo": "9999999999", "funderCode": None, "fundCode": "ALHUZW",
        "productName": None, "dependants": [], "status": "F",
        "messages": [{"type": "R", "code": "411",
                      "description": "No beneficary(ies) found for lookup "
                                     "criteria"}]}}])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_NOT_COVERED", exc.code
        # Their words travel, because a dispenser holding a card needs to know
        # the funder looked and found nobody rather than that something broke.
        assert "No beneficary(ies) found" in exc.detail, exc.detail
        assert "dependant code on the card" in exc.detail, exc.detail
        return
    raise AssertionError("an empty answer was read as an eligible member")


def test_the_fund_they_answered_for_is_kept_even_where_we_named_a_funder():
    """Asked with a funder code, their platform picks one of its funds. Which
    one it picked is theirs to tell us and ours to record: Alliance Health has
    four, in two currencies."""
    answer = nexus_member.read({"data": {
        "fundCode": "ALHUZW", "funderName": "Alliance Health", "currency": "USD",
        "dependants": [{"suffix": "00", "dependantType": "P",
                        "firstName": "A", "surname": "B", "status": "A",
                        "bioEnrolmentStatus": "Y"}]}}, suffix="00")
    assert answer["fund_code"] == "ALHUZW", answer["fund_code"]
    assert answer["currency"] == "USD", answer["currency"]


# --- whether the medicine goes out on the scheme ---------------------------

def test_a_suspended_member_is_refused_with_the_advice_that_fits():
    enquiry = {**ENQUIRY, "member": {"policy_number": "2015548568",
                                     "dependent_code": "02"}}
    _setup([AS_THE_DICTIONARY_HAS_IT])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(enquiry, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_SUSPENDED", exc.code
        assert "suspended" in exc.detail, exc.detail
        return
    raise AssertionError("a suspended beneficiary was reported as eligible")


def test_a_terminated_member_is_not_told_to_pay_their_subscription():
    answer = json.loads(json.dumps(AS_THE_DICTIONARY_HAS_IT))
    answer["data"]["dependants"][0]["status"] = "T"
    _setup([answer])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_NOT_COVERED", exc.code
        assert "terminated" in exc.detail, exc.detail
        assert "arrears" not in exc.detail, exc.detail
        return
    raise AssertionError("a terminated membership was reported as eligible")


def test_a_lapsed_membership_is_refused_too():
    answer = json.loads(json.dumps(AS_THE_DICTIONARY_HAS_IT))
    answer["data"]["dependants"][0]["status"] = "L"
    _setup([answer])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_SUSPENDED", exc.code
        assert "lapsed" in exc.detail, exc.detail
        return
    raise AssertionError("a lapsed membership was reported as eligible")


def test_a_standing_they_did_not_state_is_not_read_as_in_force():
    answer = json.loads(json.dumps(AS_THE_DICTIONARY_HAS_IT))
    answer["data"]["dependants"][0]["status"] = ""
    _, said = _ask(answer)
    assert said["status"] != "ELIGIBLE", said["status"]
    assert "did not say" in said["member_standing"]["said"], said["member_standing"]


# --- whether a fingerprint can be asked for at all ------------------------

def test_an_enrolled_member_can_be_asked_for_a_print():
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT)
    biometric = answer["member_standing"]["biometric"]
    assert biometric["state"] == "ENROLLED" and biometric["enrolled"] is True
    assert biometric["can_give_a_print"] is True


def test_a_member_with_no_readable_prints_must_never_be_asked():
    """Their A: an amputee. Not somebody who forgot to enrol."""
    enquiry = {**ENQUIRY, "member": {"policy_number": "2015548568",
                                     "dependent_code": "01"}}
    _, answer = _ask(AS_THE_DICTIONARY_HAS_IT, enquiry)
    biometric = answer["member_standing"]["biometric"]
    assert biometric["state"] == "NO_READABLE_PRINTS", biometric
    assert biometric["enrolled"] is False, biometric
    assert biometric["can_give_a_print"] is False, biometric
    assert "never" in biometric["said"], biometric["said"]


def test_an_unenrolled_member_is_told_apart_from_one_who_cannot_enrol():
    answer = json.loads(json.dumps(AS_THE_DICTIONARY_HAS_IT))
    answer["data"]["dependants"][0]["bioEnrolmentStatus"] = "N"
    _, said = _ask(answer)
    biometric = said["member_standing"]["biometric"]
    assert biometric["state"] == "NOT_ENROLLED", biometric
    assert biometric["can_give_a_print"] is True, \
        "somebody who has not enrolled was recorded as unable to"
    assert "enrolled at the counter" in biometric["said"], biometric["said"]


def test_an_enrolment_they_did_not_state_is_not_read_as_enrolled():
    answer = json.loads(json.dumps(AS_THE_DICTIONARY_HAS_IT))
    answer["data"]["dependants"][0].pop("bioEnrolmentStatus")
    _, said = _ask(answer)
    biometric = said["member_standing"]["biometric"]
    assert biometric["state"] == "UNKNOWN", biometric
    assert biometric["enrolled"] is False, biometric


# --- their envelopes, and nonsense -----------------------------------------

def test_an_answer_in_two_envelopes_is_read_like_a_bare_one():
    wrapped = {"body": {"data": THEIR_ANSWER}}
    _, answer = _ask(wrapped)
    assert answer["member_standing"]["member"]["first_name"] == "JOHN"


def test_credentials_nobody_has_been_given_refuse_before_the_call():
    for name in ("NEXUS_CLIENT_SECRET", "NEXUS_PASSWORD"):
        _setup([AS_THE_DICTIONARY_HAS_IT])
        os.environ.pop(name, None)
        try:
            gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
        except gateway.GatewayError as exc:
            assert exc.code == "SWITCH_NOT_CONFIGURED", exc.code
            assert name in exc.detail, exc.detail
            continue
        raise AssertionError(f"a member was looked up without {name}")


def test_a_lookup_does_not_wait_for_the_key_their_platform_does_not_check():
    """Observed: a lookup with no systemIdentifier and no authKey was not
    refused for either, and the authKey is the thing NH263 have not issued.
    Refusing here, in this software, a call their platform will answer is how a
    capability waits months on a credential nobody needs."""
    _setup([AS_THE_DICTIONARY_HAS_IT])
    for name in ("NEXUS_SYSTEM_IDENTIFIER", "NEXUS_AUTH_KEY"):
        os.environ.pop(name, None)
    answer = gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    assert answer["status"] == "ELIGIBLE", answer["status"]


def test_the_system_identifier_falls_back_to_the_vendor_name():
    """Their 9.13 sample puts {{VENDOR_NAME}} in that very field, and the
    token NH263 issue to this software says its organisation is RX5000."""
    stub = _setup([AS_THE_DICTIONARY_HAS_IT])
    os.environ.pop("NEXUS_SYSTEM_IDENTIFIER", None)
    gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    assert stub.calls[-1]["body"]["systemIdentifier"] == "RX5000", \
        stub.calls[-1]["body"].get("systemIdentifier")


def test_a_claim_still_will_not_go_without_the_key_their_record_carries():
    _setup([AS_THE_DICTIONARY_HAS_IT])
    os.environ.pop("NEXUS_AUTH_KEY", None)
    try:
        gateway.ADAPTERS["HEALTH_263"].claim(
            {"transaction_header": {"funder_id": "CIMAS_ZW"},
             "provider_details": {"ahfoz_number": "1234567"},
             "patient_details": {"policy_number": "1", "first_name": "A",
                                 "date_of_birth": "1980-01-01"},
             "clinical_data": {"primary_icd10": "Z76.9"},
             "claim_lines": [{"line_number": 1, "service_date": "2026-10-17",
                              "nappi_code": "007286", "quantity": 1,
                              "unit_price": 1.0, "total_price": 1.0}],
             "totals": {"currency": "USD", "gross_amount": 1.0}},
            _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "SWITCH_NOT_CONFIGURED", exc.code
        assert "NEXUS_AUTH_KEY" in exc.detail, exc.detail
        return
    raise AssertionError("a claim went without the authKey record 01 carries")


def test_a_refusal_about_somebody_else_does_not_speak_about_this_patient():
    """THE CLAIM AND THE MARK MUST NOT SAY DIFFERENT THINGS.

    `name_agrees` has travelled with a refusal since Vanessa Tokonyai, and
    `member_standing` reads it - so the standing mark said "this membership
    number is not this patient's" while the claim built from the same refusal
    said "the funder reports this membership is suspended". Seen side by side
    on Jairos Hlatywayo, 25 October 2026: the mark named the person the answer
    was actually about, and the claim told the counter his cover was not in
    force. The funder never said that about him.
    """
    answer = json.loads(json.dumps(AS_THE_DICTIONARY_HAS_IT))
    answer["data"]["dependants"][0]["status"] = "S"
    enquiry = {**ENQUIRY,
               "member": {"policy_number": "2015548568",
                          "dependent_code": "00"},
               # The key the gateway actually compares on, and the one
               # `claim_switch.beneficiary` now sends with every claim lookup.
               "expect": {"first_name": "Jairos", "last_name": "Hlatywayo"}}
    _setup([answer])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(enquiry, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_SUSPENDED", exc.code
        # The code is unchanged, so nothing that reads it behaves differently.
        assert "somebody else" in exc.detail, exc.detail
        assert "TENDAI" in exc.detail.upper(), exc.detail
        # And it does not assert a thing about the patient that was never said.
        assert "this membership is suspended" not in exc.detail, exc.detail
        # Who it was about still travels with it, for `member_standing`.
        assert exc.body.get("name_agrees") is False, exc.body
        return
    raise AssertionError("a suspended beneficiary was reported as eligible")


def test_a_refusal_about_the_right_person_still_says_what_it_always_said():
    """The sentence only changes where the funder answered about someone else."""
    answer = json.loads(json.dumps(AS_THE_DICTIONARY_HAS_IT))
    answer["data"]["dependants"][0]["status"] = "S"
    _setup([answer])
    try:
        gateway.ADAPTERS["HEALTH_263"].eligibility(ENQUIRY, _Funder())
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_SUSPENDED", exc.code
        assert "suspended" in exc.detail, exc.detail
        assert "somebody else" not in exc.detail, exc.detail
        return
    raise AssertionError("a suspended beneficiary was reported as eligible")


def test_the_rehearsal_estate_is_recognised_from_its_own_address():
    """WHICH ESTATE ANSWERED DECIDES WHETHER ITS NAMES MEAN ANYTHING.

    peek is NH263's preview estate and it generates a member per enquiry, so
    a name that disagrees with the patient is worth nothing there. The
    product used to compare them anyway and tell the counter the card was
    wrong. Read `nexus.on_rehearsal`.
    """
    from app.services import nexus as nx

    was = nx.API_BASE
    try:
        nx.API_BASE = "https://nexus.peek.health263.co.zw"
        assert nx.on_rehearsal() is True, "peek is the rehearsal estate"
        nx.API_BASE = "https://nexus.propharm.health263.co.zw"
        assert nx.on_rehearsal() is False, "propharm is production"
        # Case is theirs to choose, not ours to depend on.
        nx.API_BASE = "https://NEXUS.PEEK.health263.co.zw"
        assert nx.on_rehearsal() is True, "the test is on letters, not case"
    finally:
        nx.API_BASE = was


def test_a_made_up_name_does_not_accuse_the_patients_own_card():
    """THE SENTENCE THAT SENDS A PHARMACIST TO RE-READ A CORRECT CARD.

    `member_standing` says "this membership number is not this patient's" in
    two places, one for the claim path and one for the standing mark, and
    both reach it only when no name on the funder's roster matches. On the
    rehearsal estate no name ever matches, so both were saying it about
    almost every patient on a correct record.

    Structural on purpose: the sentence is chosen inside a function that
    needs a session, a scheme and a funder refusal, and what must not
    regress is that NEITHER site is left ungated.
    """
    import pathlib

    source = (pathlib.Path(__file__).resolve().parent.parent
              / "app" / "services" / "member_standing.py"
              ).read_text(encoding="utf-8")
    accusations = source.count(
        "This membership number is not this patient's")
    gates = source.count("nexus.on_rehearsal()")
    assert accusations == 2, f"{accusations} places say it now, not 2"
    assert gates >= accusations, (
        f"{accusations} places say the card is wrong and only {gates} ask "
        f"which estate said so")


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
        except Exception as e:                         # noqa: BLE001
            failures += 1
            print(f"ERROR {name}  {type(e).__name__}: {e}")
        finally:
            teardown_function()
    print(f"\n{failures} failed" if failures else "\nall passed")
    sys.exit(1 if failures else 0)
