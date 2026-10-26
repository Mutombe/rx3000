"""A pharmacy claim, built as NH263 want it and read back as they answer it.

The claim driven here is THEIR OWN pharmacy example from section 9.10 of the
specification, and the reply is their own expected response from 9.12. Using
their numbers rather than invented ones is the point: if this file's
expectations are wrong, they are wrong in the same way the switch is, and that
is the only kind of wrong worth finding before the first real claim.

Their 9.12 example is not valid JSON as published, missing a brace that nests
`claimHeaderResponse` inside `patient`. The structure here is the one their
field dictionary describes, which is also what their GP example sends.

Runs under pytest, or on its own with `python tests/test_nexus_claim.py`.
"""
import os
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import gateway, nexus, nexus_claim  # noqa: E402


class Fund:
    """One row of their register, without needing a database."""

    funder_id = "NX_FBCUZW"
    name = "FBC Health Insurance USD"
    switch_id = "HEALTH_263"
    currency_code = "USD"
    biometric_required = False
    active = True
    switch_funder_code = "FHI"
    switch_submission_code = "FBCUZWA"
    switch_fund_code = "FBCUZW"


FUND = Fund()

#: Their 9.10 pharmacy claim, in our own flat shape. Sixty Tenoric at $24.00
#: and two hundred and forty Prazosin at $45.00, dispensed on 18 August.
PHARMACY = {
    "transaction_header": {"source_system": "RX5000", "funder_id": "NX_FBCUZW",
                           "switch_destination": "HEALTH_263",
                           "transaction_id": "BQQO4EWF97ZJ0PMAVGIFRV42V",
                           "timestamp": datetime(2026, 8, 18, 16, 15, 23)},
    "provider_details": {"ahfoz_number": "1234567", "practice_type": "Pharmacy",
                         "facility_name": "Chitungwiza Pharmacy"},
    "patient_details": {"policy_number": "2031320863", "dependent_code": "02",
                        "first_name": "JICAMA MUSIC", "last_name": "SUN",
                        "date_of_birth": date(2017, 2, 16), "gender": "F",
                        "id_number": "153852090", "title": "MISS"},
    "clinical_data": {"primary_icd10": "Z76.9", "secondary_icd10": "",
                      "referral_number": ""},
    "claim_lines": [
        {"line_number": 1, "service_date": date(2026, 8, 18),
         "tariff_code": "", "nappi_code": "007286",
         "description": "TENORIC (ATENOLOL+CHLOROTHALIDONE) 50/1.5",
         "quantity": 60, "unit_price": 0.40, "total_price": 24.00,
         "supply_days": 30, "icd10_code": ""},
        {"line_number": 2, "service_date": date(2026, 8, 18),
         "tariff_code": "", "nappi_code": "007250",
         "description": "PRAZOSIN HYDROCHLORIDE TABLETS",
         "quantity": 240, "unit_price": 0.1875, "total_price": 45.00,
         "supply_days": 30, "icd10_code": ""},
    ],
    "totals": {"currency": "USD", "gross_amount": 69.00},
    "claim_number": "CS260818.1828428",
}

#: Their 9.12 expected response, braces corrected.
ANSWERED = {
    "data": {"response": {
        "transactionResponse": {"type": "CR", "number": "UL610NEQMT3IKWIXATBXQQ6UM",
                                "dateTime": "20260818161523",
                                "timeZone": "Africa/Harare"},
        "member": {"medicalSchemeNumber": "2031320863",
                   "medicalSchemeName": "FBC Health Insurance"},
        "patient": {"dependantCode": "02", "newBornIndicator": "N"},
        "claimHeaderResponse": {
            "responseCode": "P",
            "authorisationNumber": None,
            "message": [
                {"type": "I", "code": "130",
                 "description": "Biometric matched to beneficiary"},
                {"type": "I", "code": "NX4001",
                 "description": "Please link the prescription and do not submit a "
                                "paper claim to FBC Health Insurance for this claim."},
            ],
            "totalValues": {"grossAmount": 6900, "nettAmount": 6600,
                            "levyAmount": 0, "patientPayAmount": 300,
                            "currency": "USD"},
        },
        "serviceResponse": [{
            "number": 1, "identifier": 1048576,
            "subTotalValues": {"grossAmount": 0, "nettAmount": 0, "currency": "USD"},
            "consumableResponse": [
                {"number": 1, "codeSet": "N", "code": "007286", "quantity": 6000,
                 "benefitCode": "UNK", "referenceNumber": "14256966",
                 "authorisationNumber": "20257409", "whomToPay": "P",
                 "identifier": 1,
                 "message": [{"type": "W", "code": "6",
                              "description": "AMOUNT CLAIMED EXCEEDS TARIFF AMOUNT"}],
                 "totalValues": {"grossAmount": 2400, "nettAmount": 2100,
                                 "levyAmount": 0, "patientPayAmount": 300,
                                 "currency": "USD"}},
                {"number": 2, "codeSet": "N", "code": "007250", "quantity": 24000,
                 "benefitCode": "UNK", "referenceNumber": "14256967",
                 "authorisationNumber": "20257411", "whomToPay": "P",
                 "identifier": 2, "message": [],
                 "totalValues": {"grossAmount": 4500, "nettAmount": 4500,
                                 "levyAmount": 0, "patientPayAmount": 0,
                                 "currency": "USD"}},
            ],
            "totalValues": {"grossAmount": 6900, "nettAmount": 6600,
                            "patientPayAmount": 300, "currency": "USD"},
        }],
        "message": [{"type": "I", "code": "APID",
                     "description": "07EA0812-0E0F-6451-F765-95AAC5BDD666"}],
    }},
    "messages": [],
}

CREDS = {
    "NEXUS_CLIENT_ID": "cid", "NEXUS_CLIENT_SECRET": "secret",
    "NEXUS_USERNAME": "RX5000", "NEXUS_PASSWORD": "pw",
    "NEXUS_SYSTEM_IDENTIFIER": "RX5000", "NEXUS_AUTH_KEY": "the-auth-key",
}

_REAL_CALL = nexus.call


def _built(**over):
    """The request body, without any transport."""
    claim = {**PHARMACY, **over}
    return nexus_claim.build(
        claim, FUND, transaction_number="TXN-1", system_identifier="RX5000",
        software_identifier="RX5000", test_indicator="Y")["request"]


def _sent(reply=None, claim=None, **over):
    """Drive the adapter with the transport stubbed, and keep what it sent."""
    for name, value in CREDS.items():
        os.environ[name] = value
    kept = {}

    def stub(path, body, timeout=None):
        kept["path"] = path
        kept["body"] = body
        kept["timeout"] = timeout
        return reply if reply is not None else ANSWERED

    nexus.call = stub
    try:
        result = gateway.Health263Switch()._send(
            claim or PHARMACY, FUND, kind=over.get("kind", nexus_claim.CLAIM),
            reverses=over.get("reverses", ""))
    finally:
        nexus.call = _REAL_CALL
    kept["result"] = result
    return kept


def teardown_function(*_):
    nexus.call = _REAL_CALL
    for name in CREDS:
        os.environ.pop(name, None)
    os.environ.pop("NEXUS_LIVE_CLAIMS", None)


# --- the numbers, which is where this integration is most easily lost -------

def test_money_is_sent_in_cents_exactly_as_their_sample_does():
    """$24.00 is 2400. Sending 24.0 claims twenty four cents and gets paid it."""
    request = _built()
    consumables = request["service"][0]["consumable"]
    assert consumables[0]["totalValues"]["grossAmount"] == 2400
    assert consumables[1]["totalValues"]["grossAmount"] == 4500
    assert request["claimHeader"]["totalValues"]["grossAmount"] == 6900


def test_quantities_are_sent_multiplied_by_a_hundred_as_their_sample_does():
    """Sixty tablets is 6000, two hundred and forty is 24000."""
    consumables = _built()["service"][0]["consumable"]
    assert consumables[0]["quantity"] == 6000
    assert consumables[1]["quantity"] == 24000


def test_a_chargeable_quantity_of_one_is_a_hundred():
    """Their own consultation sample sends 100 for one unit."""
    assert _built()["service"][0]["chargeableQuantity"] == 100


def test_no_amount_is_ever_sent_as_a_decimal():
    """A float anywhere in the money is the fault this whole note is about."""
    def walk(node, path=""):
        if isinstance(node, dict):
            for key, value in node.items():
                if key.endswith("Amount") or key in ("quantity", "chargeableQuantity"):
                    assert not isinstance(value, float), \
                        f"{path}.{key} is a float: {value}"
                walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for i, value in enumerate(node):
                walk(value, f"{path}[{i}]")
    walk(_built())


# --- the shape: one script fill, medicines underneath -----------------------

def test_a_dispensing_is_one_service_with_the_medicines_under_it():
    request = _built()
    assert len(request["service"]) == 1, "the medicines became separate services"
    service = request["service"][0]
    assert service["type"] == "S", "a script fill is type S"
    assert service["numberOfConsumables"] == 2
    assert len(service["consumable"]) == 2
    assert request["claimHeader"]["totalServices"] == 1
    assert request["claimHeader"]["totalConsumables"] == 2


def test_the_script_fill_itself_carries_no_money():
    """Their sample puts it all on the consumables, and the funder adjudicates
    line by line."""
    service = _built()["service"][0]
    assert service["subTotalValues"]["grossAmount"] == 0
    assert service["totalValues"]["grossAmount"] == 6900


def test_each_medicine_carries_what_the_funder_adjudicates_it_on():
    first = _built()["service"][0]["consumable"][0]
    assert first["codeSet"] == "N", "a medicine is claimed on its NAPPI"
    assert first["code"] == "007286"
    assert first["daysSupply"] == 30
    assert first["dispensedDate"] == "20260818"
    assert first["sectionType"] == "D", "a dispensary line"
    assert first["diagnosis"] == [{"stage": "P", "codeSet": "ICD", "code": "Z76.9"}]
    assert first["identifier"] == 1, "nothing to match the funder's answer to"


def test_a_tariff_line_is_a_service_of_its_own_beside_the_script():
    """A dispensing fee is not a medicine and is not claimed as one."""
    claim = {**PHARMACY, "claim_lines": PHARMACY["claim_lines"] + [
        {"line_number": 3, "service_date": date(2026, 8, 18),
         "tariff_code": "0101", "nappi_code": "", "description": "Dispensing fee",
         "quantity": 1, "unit_price": 5.00, "total_price": 5.00}]}
    request = nexus_claim.build(claim, FUND, transaction_number="T", system_identifier="S",
                                software_identifier="S", test_indicator="Y")["request"]
    kinds = [s["type"] for s in request["service"]]
    assert kinds == ["S", "T"], kinds
    assert request["claimHeader"]["totalServices"] == 2
    assert request["claimHeader"]["totalConsumables"] == 2, "the fee was counted as a medicine"
    fee = request["service"][1]
    assert fee["code"] == "0101"
    assert fee["totalValues"]["grossAmount"] == 500


def test_an_empty_string_never_leaves_this_software():
    """Their section 2.1: a blank must not appear in the JSON at all.

    Every string field they document is "S n", which they define as 1 to n
    characters - a minimum of one - so an empty string is outside the type
    and their parser refuses the whole document rather than the field. Null
    is different: their own samples send one for an absent object.
    """
    from app.services import nexus

    body = nexus.no_blanks({
        "practiceNumber": "270822",
        "practiceName": "",
        "groupPracticeNumber": None,
        "patient": {"firstName": "Sonia", "middleName": "   "},
        "service": [{"code": "", "number": 1, "message": []}],
    })
    assert "practiceName" not in body, "a blank string was sent"
    assert "middleName" not in body["patient"], "whitespace is still blank"
    assert "code" not in body["service"][0], "a blank inside a list survived"
    assert body["groupPracticeNumber"] is None, "null is a value they accept"
    assert body["service"][0]["message"] == [], "an empty list is not a blank"
    assert body["practiceNumber"] == "270822"


def test_a_medicine_with_no_code_at_all_is_refused_before_it_is_sent():
    """One uncoded line took every other medicine on the claim down with it.

    A medicine with no NAPPI number is built as a tariff, and their schema
    types a tariff code string15 with a minimum length of one. Sent empty,
    their platform does not refuse the line - it fails to parse the document,
    answers NX5000 "minLength '1' for type 'string15'", and the whole claim is
    refused in words that name no medicine. Observed 24 October 2026 on a live
    rejection. It is refused here instead, naming the medicine.
    """
    claim = {**PHARMACY, "claim_lines": PHARMACY["claim_lines"] + [
        {"line_number": 3, "service_date": date(2026, 8, 18),
         "tariff_code": "", "nappi_code": "", "description": "MIRENA",
         "quantity": 1, "unit_price": 375.00, "total_price": 375.00}]}
    try:
        nexus_claim.build(claim, FUND, transaction_number="T",
                          system_identifier="S", software_identifier="S",
                          test_indicator="Y")
    except nexus_claim.Short as refused:
        said = str(refused)
        assert "MIRENA" in said, said
        assert "NAPPI" in said, said
    else:
        raise AssertionError("an uncoded line was built into a claim")


def test_a_line_with_its_own_diagnosis_keeps_it():
    claim = {**PHARMACY}
    claim["claim_lines"] = [{**PHARMACY["claim_lines"][0], "icd10_code": "I10"},
                            PHARMACY["claim_lines"][1]]
    request = nexus_claim.build(claim, FUND, transaction_number="T", system_identifier="S",
                                software_identifier="S", test_indicator="Y")["request"]
    consumables = request["service"][0]["consumable"]
    assert consumables[0]["diagnosis"][0]["code"] == "I10"
    assert consumables[1]["diagnosis"][0]["code"] == "Z76.9", "the claim's own code"


# --- who the patient is -----------------------------------------------------

def test_the_patient_is_identified_the_way_their_record_fifteen_asks():
    personal = _built()["patient"]["personal"]
    assert personal["firstName"] == "JICAMA MUSIC"
    assert personal["gender"] == "F"
    assert personal["dateOfBirth"] == "20170216"
    assert personal["initials"] == "J", "initials were not worked out"


def test_an_undisclosed_gender_is_a_real_answer_and_not_a_gap():
    claim = {**PHARMACY, "patient_details": {**PHARMACY["patient_details"], "gender": ""}}
    request = nexus_claim.build(claim, FUND, transaction_number="T", system_identifier="S",
                                software_identifier="S", test_indicator="Y")["request"]
    assert request["patient"]["personal"]["gender"] == "U"


def test_a_claim_with_no_date_of_birth_is_refused_by_name():
    claim = {**PHARMACY,
             "patient_details": {**PHARMACY["patient_details"], "date_of_birth": None}}
    try:
        nexus_claim.build(claim, FUND, transaction_number="T", system_identifier="S",
                          software_identifier="S", test_indicator="Y")
    except nexus_claim.Short as exc:
        assert "date of birth" in str(exc)
    else:
        raise AssertionError("a claim went without the patient's date of birth")


def test_a_fund_with_no_code_recorded_is_refused_by_name():
    class Unregistered(Fund):
        switch_fund_code = ""
    try:
        nexus_claim.build(PHARMACY, Unregistered(), transaction_number="T",
                          system_identifier="S", software_identifier="S",
                          test_indicator="Y")
    except nexus_claim.Short as exc:
        assert "fund code" in str(exc)
    else:
        raise AssertionError("a claim went to a fund with no code")


# --- their three claim modes, section 6.3 -----------------------------------

def test_a_print_makes_it_a_biometric_claim():
    claim = {**PHARMACY, "biometric": {"template": "Rk1SACAyMA==", "format": "ISO_19794_2",
                                       "quality": 88, "finger": "right_thumb"}}
    request = nexus_claim.build(claim, FUND, transaction_number="T", system_identifier="S",
                                software_identifier="S", test_indicator="Y")["request"]
    block = request["patient"]["biometricData"]
    assert block["type"] == "FPI"
    assert block["data"] == "Rk1SACAyMA=="
    assert block["overrideIndicator"] == "N"


def test_a_stated_reason_makes_it_a_bypass_carrying_their_literal_token():
    claim = {**PHARMACY, "bypass_reason": "Retrospective billing, approved by FBC"}
    request = nexus_claim.build(claim, FUND, transaction_number="T", system_identifier="S",
                                software_identifier="S", test_indicator="Y")["request"]
    block = request["patient"]["biometricData"]
    assert block["type"] == "BR"
    assert block["data"] == "WRKFW", "the token their switch recognises"
    assert block["overrideIndicator"] == "Y"
    assert "Retrospective" in block["overrideReason"]


def test_neither_sends_no_biometric_object_at_all():
    """Their linking rule: the funder resolves it against a recent verification."""
    assert "biometricData" not in _built()["patient"]


def test_a_bypass_is_never_the_default():
    """It has to be asked for. A bypass that happens by itself is a bypass
    nobody can account for."""
    assert _built()["patient"].get("biometricData") is None


# --- the transaction, and whether it is real --------------------------------

def test_a_claim_is_a_rehearsal_unless_a_deployment_says_otherwise():
    os.environ.pop("NEXUS_LIVE_CLAIMS", None)
    sent = _sent()
    assert sent["body"]["request"]["transaction"]["testClaimIndicator"] == "Y"


def test_a_deployment_that_means_it_files_for_real():
    os.environ["NEXUS_LIVE_CLAIMS"] = "1"
    try:
        sent = _sent()
        assert sent["body"]["request"]["transaction"]["testClaimIndicator"] == "N"
    finally:
        os.environ.pop("NEXUS_LIVE_CLAIMS", None)


def test_the_claim_carries_the_pharmacys_own_script_number():
    assert _built()["claimHeader"]["claimNumber"] == "CS260818.1828428"


def test_without_a_script_number_the_gateways_reference_is_sent():
    claim = {k: v for k, v in PHARMACY.items() if k != "claim_number"}
    request = nexus_claim.build(claim, FUND, transaction_number="TXN-9",
                                system_identifier="S", software_identifier="S",
                                test_indicator="Y")["request"]
    assert request["claimHeader"]["claimNumber"] == "TXN-9"


def test_the_submission_code_is_the_destination_where_they_have_issued_no_code():
    """Their field 4 is the route, and this asserted the fund code until today.

    Their pharmacy sample puts the fund code in destinationCode, and their
    switch refuses it: NX0102 "Invalid destination code: 'ALHUZW'". Of every
    code held for one fund, and of the obvious names for the switch itself,
    only the submission code was accepted, and with it the claim pended. The
    sample is wrong and this test was asserting the sample.
    """
    assert _built()["transaction"]["destinationCode"] == "FBCUZWA"


def test_a_code_nh263_issued_still_beats_the_submission_code():
    request = nexus_claim.build(PHARMACY, FUND, transaction_number="TXN-9",
                                system_identifier="S", software_identifier="S",
                                test_indicator="Y",
                                destination_code="ISSUED1")["request"]
    assert request["transaction"]["destinationCode"] == "ISSUED1"


def test_a_fund_with_no_submission_code_falls_back_to_the_fund_code():
    """Only four of their register's rows could ever hit this, and a claim with
    a plausible destination refused by them beats one refused here."""
    class NoRoute(Fund):
        switch_submission_code = ""
    request = nexus_claim.build(PHARMACY, NoRoute(), transaction_number="TXN-9",
                                system_identifier="S", software_identifier="S",
                                test_indicator="Y")["request"]
    assert request["transaction"]["destinationCode"] == "FBCUZW"


def test_an_ordinary_claim_links_to_nothing():
    request = _built()
    assert request["transaction"]["type"] == "CL"
    assert request["transaction"]["transactionLink"] is None


def test_a_reversal_names_the_claim_it_reverses():
    sent = _sent(kind=nexus_claim.REVERSAL, reverses="CS260818.1828428")
    transaction = sent["body"]["request"]["transaction"]
    assert transaction["type"] == "RV"
    assert transaction["transactionLink"] == "CS260818.1828428"


def test_a_reversal_with_no_claim_to_reverse_is_refused():
    for name, value in CREDS.items():
        os.environ[name] = value
    try:
        gateway.Health263Switch().reverse(PHARMACY, FUND, claim_number="")
    except gateway.GatewayError as exc:
        assert exc.code == "VALIDATION_FAILED"
    else:
        raise AssertionError("a reversal went without naming a claim")


# --- the auth key, which must not travel in a fixture -----------------------

def test_the_shaped_payload_holds_no_credential():
    """`build` is what the tests and the records see. A key in there is a key
    in a fixture and then in a repository."""
    import json
    assert "the-auth-key" not in json.dumps(_built())


def test_the_adapter_adds_the_key_on_the_way_out():
    sent = _sent()
    assert sent["body"]["request"]["authToken"] == "the-auth-key"


def test_a_claim_with_no_credentials_says_what_to_find():
    for name in CREDS:
        os.environ.pop(name, None)
    try:
        gateway.Health263Switch().claim(PHARMACY, FUND)
    except gateway.GatewayError as exc:
        assert exc.code == "SWITCH_NOT_CONFIGURED"
        assert "NEXUS_CLIENT_ID" in exc.detail
    else:
        raise AssertionError("a claim went with no credentials")


# --- reading their answer ---------------------------------------------------

def test_their_own_sample_answer_is_read_the_way_they_meant_it():
    sent = _sent()
    result = sent["result"]
    assert result.status == "PARTIAL"
    assert result.approved == 66.00, result.approved
    assert result.reference == "UL610NEQMT3IKWIXATBXQQ6UM"
    assert "Biometric matched" in result.message


def test_the_money_lands_on_the_right_medicine():
    lines = _sent()["result"].lines
    assert len(lines) == 2
    first = next(ln for ln in lines if ln["line_number"] == 1)
    second = next(ln for ln in lines if ln["line_number"] == 2)
    assert first["approved_amount"] == 21.00
    assert first["status"] == "PART_PAID"
    assert "EXCEEDS TARIFF" in first["msg"]
    assert first["patient_pays"] == 3.00
    assert first["funder_reference"] == "14256966"
    assert second["approved_amount"] == 45.00
    assert second["status"] == "PAID"


def test_the_lines_sum_to_what_the_claim_was_paid():
    result = _sent()["result"]
    assert abs(sum(ln["approved_amount"] for ln in result.lines)
               - result.approved) < 0.02


def test_a_pended_claim_is_not_a_rejection():
    """Their D. The money is nought today and is still coming; calling it
    rejected writes it off."""
    reply = _reply_with("D", nett=0)
    result = _sent(reply=reply)["result"]
    assert result.status == "PENDED"
    assert result.rejection_reason is None, "a pended claim was written off"


def test_a_settled_claim_says_settled():
    result = _sent(reply=_reply_with("S", nett=6900))["result"]
    assert result.status == "SETTLED"


def test_a_successful_reversal_says_so():
    result = _sent(reply=_reply_with("Z", nett=0))["result"]
    assert result.status == "REVERSED"
    assert result.rejection_reason is None


def test_a_failed_reversal_is_not_silence():
    result = _sent(reply=_reply_with("Y", nett=0))["result"]
    assert result.status == "REVERSAL_FAILED"
    assert result.rejection_reason


def test_a_rejection_carries_the_funders_own_sentence():
    reply = _reply_with("R", nett=0, said="Item not on the formulary")
    result = _sent(reply=reply)["result"]
    assert result.status == "REJECTED"
    assert "formulary" in result.rejection_reason


def test_a_response_code_nobody_documented_is_treated_as_a_rejection():
    result = _sent(reply=_reply_with("Q", nett=0))["result"]
    assert result.status == "REJECTED"
    assert "Q" in result.rejection_reason


def test_a_suspended_member_becomes_the_gateways_own_code():
    reply = _reply_with("R", nett=0, said="Member premiums are in arrears")
    try:
        _sent(reply=reply)
    except gateway.GatewayError as exc:
        assert exc.code == "MEMBER_SUSPENDED"
    else:
        raise AssertionError("a suspended member read as an ordinary rejection")


def test_a_failed_fingerprint_becomes_the_gateways_own_code():
    reply = _reply_with("R", nett=0, said="Biometric did not match the beneficiary")
    try:
        _sent(reply=reply)
    except gateway.GatewayError as exc:
        assert exc.code == "BIOMETRIC_FAILED"
    else:
        raise AssertionError("a fingerprint mismatch read as an ordinary rejection")


def test_their_three_envelopes_are_all_unwrapped():
    """Bare, inside data, and inside body.data: all three appear in their own
    examples, and a pharmacy must not see "no response code" because of one."""
    inner = ANSWERED["data"]
    for wrapped in (inner,
                    {"data": inner},
                    {"body": {"data": inner}, "statusCode": "OK"}):
        answer = nexus_claim.read(wrapped, PHARMACY)
        assert answer["response_code"] == "P", wrapped.keys()
        assert answer["approved"] == 66.00


def test_an_answer_with_nothing_in_it_is_a_rejection_and_not_a_crash():
    result = _sent(reply={})["result"]
    assert result.status == "REJECTED"
    assert result.rejection_reason


def test_a_refusal_in_their_words_is_marked_as_having_been_answered():
    """The flag that separates "the funder said no" from "nobody answered".

    The two read almost the same in a message and mean opposite things: one is
    a decision, the other is an outage you retry. The conformance harness tells
    them apart by this flag, and before it existed the harness called NH263's
    finished adapter "declared but not implemented" on the strength of a
    refusal.
    """
    for name, value in CREDS.items():
        os.environ[name] = value

    def refuses(path, body, timeout=None):
        raise nexus._by_their_words(
            {"type": "R", "code": "NX5000",
             "description": "There was a problem processing the request on Nexus"})

    nexus.call = refuses
    try:
        gateway.Health263Switch()._send(PHARMACY, FUND,
                                        kind=nexus_claim.CLAIM, reverses="")
    except gateway.GatewayError as exc:
        assert exc.answered is True, "their own refusal was not marked answered"
        assert "Nexus said" in exc.detail
    else:
        raise AssertionError("a type R refusal did not raise")
    finally:
        nexus.call = _REAL_CALL


def test_a_switch_that_never_answered_is_not_marked_as_having_answered():
    for name, value in CREDS.items():
        os.environ[name] = value

    def unreachable(path, body, timeout=None):
        raise nexus.NexusError("SWITCH_UNAVAILABLE",
                               "The Nexus identity service could not be reached.")

    nexus.call = unreachable
    try:
        gateway.Health263Switch()._send(PHARMACY, FUND,
                                        kind=nexus_claim.CLAIM, reverses="")
    except gateway.GatewayError as exc:
        assert exc.answered is False, "an outage was reported as a decision"
    else:
        raise AssertionError("an unreachable switch did not raise")
    finally:
        nexus.call = _REAL_CALL


def _reply_with(code, *, nett, said=""):
    """Their answer with one response code swapped, everything else theirs."""
    import copy
    reply = copy.deepcopy(ANSWERED)
    head = reply["data"]["response"]["claimHeaderResponse"]
    head["responseCode"] = code
    head["totalValues"]["nettAmount"] = nett
    if said:
        head["message"] = [{"type": "R", "code": "99", "description": said}]
    return reply


#: BonVie's refusal of CLM261000045, 25 October 2026, verbatim in the two
#: places they put it: in the claim header and in the transaction's own
#: message. Trimmed to the messages, which is what this is about.
SAID_TWICE = {"data": {"response": {
    "transactionResponse": {"type": "CR", "number": "TXN-20261025-A8309728F3"},
    "claimHeaderResponse": {
        "responseCode": "R",
        "message": [
            {"type": "I", "code": "NX0950",
             "description": "Transaction processed in test environment"},
            {"type": "I", "code": "NX1222",
             "description": "Claim has been allowed without biometrics, but "
                            "may be checked by the funder (workflow)"},
            {"type": "R", "code": "100",
             "description": "Claim has been rejected, suspected for duplicate "
                            "request."}],
        "totalValues": {"grossAmount": 996975, "nettAmount": 0},
    },
    "message": [
        {"type": "R", "code": "100",
         "description": "Claim has been rejected, suspected for duplicate "
                        "request."}],
    "serviceResponse": [],
}}}


def test_a_refusal_sent_in_two_places_is_said_once():
    """A pharmacist reading it twice goes looking for a second problem."""
    read = nexus_claim.read(SAID_TWICE, {"claim_lines": []})

    assert read["status"] == "REJECTED", read["status"]
    refusals = [m for m in read["capture"]["messages"]
                if m.get("code") == "100"]
    assert len(refusals) == 1, read["capture"]["messages"]
    # And the sentence on the claim says it once as well.
    assert read["message"].lower().count("suspected for duplicate") == 1, \
        read["message"]
    # And the reason kept against the claim row, which is what the panel reads.
    assert read["rejection_reason"].lower().count("duplicate") == 1, \
        read["rejection_reason"]


def test_the_other_messages_survive_the_repeat_being_dropped():
    """Dropping a repeat must not drop what was only said once."""
    read = nexus_claim.read(SAID_TWICE, {"claim_lines": []})
    codes = [m.get("code") for m in read["capture"]["messages"]]

    assert codes == ["NX0950", "NX1222", "100"], codes


def test_a_funder_that_only_uses_the_transaction_message_is_still_read():
    """The header is empty here, and the refusal is still found.

    Both places are read for a reason: a funder that puts its refusal only in
    the transaction's own message would otherwise be refused silently.
    """
    import copy
    only_outside = copy.deepcopy(SAID_TWICE)
    only_outside["data"]["response"]["claimHeaderResponse"]["message"] = []
    read = nexus_claim.read(only_outside, {"claim_lines": []})

    assert "duplicate" in read["message"].lower(), read["message"]
    assert [m.get("code") for m in read["capture"]["messages"]] == ["100"]


def test_a_proxy_s_error_page_is_not_quoted_at_a_counter():
    """Observed 26 October 2026: nginx answered a verification with its own
    504 page and the whole of it was put in a tooltip over the till.

    It is not NH263's answer and it says nothing about the member, the claim
    or the print. The sentence beside it already said what had happened.
    """
    page = ("<html>\r\n<head><title>504 Gateway Time-out</title></head>\r\n"
            "<body>\r\n<center><h1>504 Gateway Time-out</h1></center>\r\n"
            "<hr><center>nginx</center>\r\n</body>\r\n</html>")

    assert nexus._only_their_words(page) == "", (
        "a web server's page is being quoted as though the funder had said it")
    assert nexus._only_their_words("") == ""
    assert nexus._only_their_words(
        "Biometric VERIFY Failed") == "Biometric VERIFY Failed", (
        "their own words still have to come through")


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
