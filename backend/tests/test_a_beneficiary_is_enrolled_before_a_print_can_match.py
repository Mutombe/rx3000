"""Their section 4, in the order it actually happens.

"Order of operations: ENROL once per beneficiary, then for every claim event
call VERIFY." Only the second half of that existed, and it is why every
verification this product ever sent came back "Biometric VERIFY Failed" - the
vault had nothing to compare against, because nothing here had ever put
anything in it.

WHAT THESE TESTS HOLD ON TO

  the minimum        their 4.1 wants six records per person, and a
                     part-enrolment is worse than none: the vault would hold
                     prints that cannot satisfy their own rule and every
                     later verification would fail for a reason invisible
                     from this end
  the finger         an enrolment record carries `indicator`; a verification
                     does not, because the vault is being asked to find the
                     finger rather than told which one it is
  one fund code      the enrolment sample carries `funderCode` alone, and
                     sending both identifiers is the fault
                     `qa/the-print-is-matched-before-the-medicine-goes`
                     exists to catch
  no print is kept   a template lives for the length of one request
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import nexus_biometric                        # noqa: E402

MEMBER = {"policy_number": "118705931", "dependent_code": "02",
          "national_id": ""}

#: Six captures, which is their minimum, each from a different finger.
TAKEN = [{"finger": finger, "template": f"Rk1SACAyMA{finger.upper()}",
          "format": "ISO_19794_2"}
         for finger in ("right_thumb", "right_index", "right_middle",
                        "left_thumb", "left_index", "left_middle")]

SENT = dict(reference="UAT1", practice_number="270822",
            fund_code="BONVZW", funder_code="BONVMA",
            system_identifier="RX5000", auth_key="key", test_indicator="Y")


def _body(prints=None):
    return nexus_biometric.enrol_request(MEMBER, prints or TAKEN, **SENT)


def test_an_enrolment_names_the_operation_and_counts_its_records():
    body = _body()
    assert body["operation"] == "BIOMETRIC_ENROLL", body["operation"]
    assert body["member"]["numberOfBioRecords"] == 6
    assert len(body["member"]["biometricPayload"]) == 6


def test_every_record_says_which_finger_it_came_from():
    """A verification leaves the indicator off; an enrolment cannot.

    Six prints enrolled under one indicator is one finger enrolled six times
    as far as their vault is concerned.
    """
    sent = [row["indicator"]
            for row in _body()["member"]["biometricPayload"]]
    assert sent == ["RIGHT_THUMB", "RIGHT_INDEX", "RIGHT_MIDDLE",
                    "LEFT_THUMB", "LEFT_INDEX", "LEFT_MIDDLE"], sent
    assert len(set(sent)) == 6, "two records claim the same finger"


def test_five_prints_are_refused_here_rather_than_at_their_vault():
    """Their 4.1 minimum, checked before anybody is half enrolled."""
    try:
        _body(TAKEN[:5])
    except ValueError as exc:
        assert "at least 6" in str(exc), str(exc)
        assert "reader" in str(exc), "the message does not say what to do"
    else:
        raise AssertionError("five prints were accepted as an enrolment")


def test_a_capture_with_no_template_does_not_count_towards_the_six():
    """A reader that failed to extract returns an empty template.

    Counting it would send five prints with a declared count of six, and the
    count is the field their vault reads.
    """
    with_a_gap = TAKEN[:5] + [{"finger": "left_ring", "template": "  ",
                               "format": "ISO_19794_2"}]
    try:
        _body(with_a_gap)
    except ValueError as exc:
        assert "at least 6" in str(exc), str(exc)
    else:
        raise AssertionError("an empty capture was counted as a record")


def test_an_enrolment_carries_one_fund_identifier_and_it_is_the_fund():
    """Their platform asked for the one their own sample leaves out.

    9.5 shows `funderCode` alone. Sent that way on 25 October 2026 the
    enrolment came back FAILED, "Fund with code null not found", so the fund
    code is what goes - and never both, which is the fault
    `qa/the-print-is-matched-before-the-medicine-goes` plants and catches.
    """
    member = _body()["member"]
    assert member.get("fundCode") == "BONVZW", member.get("fundCode")
    assert "funderCode" not in member, "an enrolment sent both identifiers"


def test_an_enrolment_falls_back_to_the_administrator_with_no_fund_code():
    """A funder row with no fund code recorded still has somewhere to go."""
    body = nexus_biometric.enrol_request(
        MEMBER, TAKEN, **{**SENT, "fund_code": ""})
    assert body["member"].get("funderCode") == "BONVMA"
    assert "fundCode" not in body["member"]


def test_the_envelope_is_the_one_their_platform_has_already_accepted():
    """Both spellings of the provider number and of the time zone.

    Their platform refused a verification carrying only `timeZone` once, and
    only `practiceNumber` another time. The enrolment goes through the same
    builder so a lesson learned on one call cannot be missing from the other.
    """
    body = _body()
    assert body["practiceNumber"] == body["ahfozNumber"] == "270822"
    assert body["timeZone"] == body["timezone"] == "Africa/Harare"
    assert body["testIndicator"] == "Y"
    assert body["bypassIndicator"] == "N", (
        "a bypass on an enrolment asks the vault to store a print while "
        "telling it not to look at one")


def test_the_suffix_is_sent_and_never_blank():
    """A blank suffix enrols against the wrong beneficiary on a family policy."""
    body = nexus_biometric.enrol_request(
        {**MEMBER, "dependent_code": ""}, TAKEN, **SENT)
    assert body["member"]["beneficiarySuffix"] == "00"


def test_the_address_is_theirs_and_spelled_their_way():
    assert nexus_biometric.ENROL_PATH == "/api/biometric/enroll"
    assert nexus_biometric.ENROL_PATH != nexus_biometric.VERIFY_PATH


# ---------------------------------------------------------------------------
# WHAT COMES BACK, which is read the opposite way round from a verification.
#
# A verification that cannot be read is reported as "not checked", because the
# conservative half of that question is to ask for the print again. An
# enrolment's conservative half is the other one: a pharmacy told somebody is
# enrolled will never enrol them again, and every claim from then on goes out
# expecting a print the funder has never held.
# ---------------------------------------------------------------------------

def test_their_success_is_the_only_thing_read_as_enrolled():
    got = nexus_biometric.read_enrol({"data": {
        "operation": "BIOMETRIC_ENROLL",
        "status": "SUCCESS",
        "message": "Biometric enrolled successfully",
        "reference": "1783524843989",
        "member": {"numberOfBioRecords": 6, "biometricSignatureResponse": [
            {"status": "SUCCESS", "message": "stored"} for _ in range(6)]},
    }})
    assert got["enrolled"] is True, got
    assert got["records"] == 6, got["records"]
    assert got["their_message"] == "Biometric enrolled successfully"


def test_a_status_nobody_has_seen_before_is_not_an_enrolment():
    """Anything but their SUCCESS is a refusal, including a new word.

    The expensive failure here is silent: read as enrolled, nobody enrols the
    member again and every later claim expects a print the vault never took.
    """
    try:
        nexus_biometric.read_enrol({"data": {"status": "PENDING",
                                             "message": "Queued for review"}})
    except nexus_biometric.NotEnrolled as exc:
        assert "Queued for review" in exc.said, exc.said
        assert exc.detail["enrolled"] is False
    else:
        raise AssertionError("a status of PENDING was read as enrolled")


def test_the_missing_fund_code_is_said_as_this_pharmacy_s_to_fix():
    """Their answer of 25 October 2026, and whose problem it is.

    "Fund with code null not found" is this pharmacy's routing, not the
    member and not their prints - and a sentence that leaves that open has a
    dispenser asking the patient to come back another day.
    """
    try:
        nexus_biometric.read_enrol({"data": {
            "operation": "BIOMETRIC_ENROLL", "status": "FAILED",
            "message": "Enroll operation failed: Fund with code null not found",
        }})
    except nexus_biometric.NotEnrolled as exc:
        assert exc.detail.get("code") == "OUR_FUND", exc.detail
        assert "routing" in exc.said, exc.said
        assert "prints" in exc.said, "it does not clear the member of it"
    else:
        raise AssertionError("a refused enrolment read as enrolled")


def test_a_refusal_with_no_words_still_says_what_to_do():
    try:
        nexus_biometric.read_enrol({"data": {"status": "FAILED"}})
    except nexus_biometric.NotEnrolled as exc:
        assert "nothing was stored" in exc.said, exc.said
        assert "again" in exc.said, exc.said
    else:
        raise AssertionError("an empty refusal read as enrolled")


def test_their_own_answer_is_kept_beside_the_sentence_a_counter_reads():
    """The evidence and the instruction are two fields, not one.

    Improving their sentence in place destroyed the only record of what they
    actually said, which is what anybody debugging this a fortnight later has
    to work from.
    """
    try:
        nexus_biometric.read_enrol({"data": {
            "status": "FAILED", "reference": "17835248",
            "message": "Enroll operation failed: Member not found with "
                       "package code: BonVie and member number: 00000000"}})
    except nexus_biometric.NotEnrolled as exc:
        assert "Member not found" in exc.detail["their_message"]
        assert exc.detail["their_status"] == "FAILED"
        assert exc.detail["reference"] == "17835248"
        assert exc.said != exc.detail["their_message"], (
            "the counter is reading their log line verbatim")
    else:
        raise AssertionError("a membership that does not exist was enrolled")


def test_no_template_reaches_the_switch_log_from_an_enrolment():
    """Six templates in one request, and the audit row keeps none of them.

    `redact` handled one `biometric` block and an enrolment carries a list, so
    handling only the first shape would have written six templates per
    enrolment into the one row that is kept for years.
    """
    import json

    from app.services import gateway

    kept = gateway.redact({
        "member": {"policy_number": "118705931"},
        "prints": [{"template": item["template"], "finger": item["finger"]}
                   for item in TAKEN],
    })
    assert "Rk1SACAyMA" not in json.dumps(kept), (
        "a fingerprint template survives into the switch log")
    assert len(kept["prints"]) == 6, "the fact of the six is gone as well"
    assert kept["prints"][0]["finger"] == "right_thumb"
    assert kept["prints"][0]["template"] == "[redacted]"


def test_the_counter_s_enrolment_never_signs_the_pharmacist_out():
    """It answers 200 with a sentence, like the verify beside it.

    BIOMETRIC_FAILED maps to HTTP 401 and the browser treats a 401 as a dead
    session - it drops the token and navigates to /login. A refusal over a
    fund code would have ended the dispensing, the sale and the session in one
    go, which is why an enrolment that did not take has its own code.
    """
    import inspect

    from app.routers import claiming_router
    from app.services import gateway

    assert gateway.ERRORS["ENROLMENT_FAILED"][0] == 422, (
        gateway.ERRORS["ENROLMENT_FAILED"])
    src = inspect.getsource(claiming_router.enrol_prints)
    after = src.split("except gateway.GatewayError")[-1]
    assert not [line for line in after.splitlines()
                if line.strip().startswith("raise ")], (
        "the counter's enrolment re-raises the gateway's error")
    for state in ('"enrolled"', '"refused"', '"unavailable"'):
        assert state in src, f"the enrolment no longer answers {state}"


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
          "\nall passed - a beneficiary is enrolled before a print can match")
    sys.exit(1 if failures else 0)
