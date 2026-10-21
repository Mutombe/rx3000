# -*- coding: utf-8 -*-
"""The member's print is matched against the funder while the member is here.

WHAT THIS IS FOR

A fingerprint carried on a claim is read after the patient has gone. If it was
the wrong finger, a poor image or the wrong person, the pharmacy learns about
it from a rejection weeks later, with the medicine off the shelf and the money
to chase. NH263's section 4 says what to do instead, in one line: "ENROL once
per beneficiary, then for every claim event call VERIFY to confirm identity."

So RX5000 asks, between the scan and the dispensing. This guards the three
things about that call which are invisible to a typecheck:

    WHAT GOES ON THE WIRE matches their section 4.2 and their own sample in
    9.6, including the two places the two disagree.

    WHAT COMES BACK IS READ CONSERVATIVELY. "SUCCESS" and "matched" are two
    different answers, and a till must not hand over medicine on a pair of
    them that nobody can explain.

    IT NEVER SIGNS THE PHARMACIST OUT. `BIOMETRIC_FAILED` maps to HTTP 401 on
    the gateway's own API, and the browser treats a 401 as a dead session:
    it drops the token and navigates to /login. A print that the funder
    disowns would have ended the dispensing, the sale and the session in one
    go. The counter's endpoint answers 200 with a sentence instead.

    python qa/the-print-is-matched-before-the-medicine-goes.py
    python qa/the-print-is-matched-before-the-medicine-goes.py --plant
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

#: A template, as far as this guard is concerned: a string that must appear in
#: exactly one place in the request and nowhere at all in anything recorded.
TEMPLATE = "Rk1SACAyMAAAAAECAAABLAGQAMUAxQEAAAAo"

#: Their own section 9.7, reproduced as published - including every score
#: coming back null, which is what their sample actually returns.
THEIR_SAMPLE = {
    "data": {
        "operation": "BIOMETRIC_VERIFY",
        "reference": "1783524843989",
        "member": {
            "numberOfBioRecords": 1,
            "memberCode": "100151",
            "beneficiarySuffix": "00",
            "biometricSignatureResponse": [{
                "status": "SUCCESS",
                "message": "Biometric verified successfully",
                "livenessProb": None, "qualityScore": None, "matchScore": None,
            }],
        },
        "status": "SUCCESS",
        "matched": True,
        "validated": False,
        "presignToken": None,
        "message": "All biometrics verified successfully",
    },
    "messages": [],
}


def a_request():
    from app.services import nexus_biometric as nb
    return nb.request(
        {"policy_number": "14305110", "dependent_code": "01"},
        {"template": TEMPLATE, "format": "ISO", "finger": "left_thumb",
         "quality": 72},
        reference="RX-1", practice_number="270822",
        fund_code="FMH01", funder_code="FM",
        system_identifier="RX5000", auth_key="", test_indicator="Y")


def faults() -> list[str]:
    import inspect
    import re
    import json

    from app.services import gateway, nexus_biometric as nb

    bad: list[str] = []

    # ---- what goes on the wire -------------------------------------------
    body = a_request()
    for field in ("operation", "reference", "bypassIndicator", "member",
                  "systemIdentifier", "countryCode", "timeZone",
                  "testIndicator"):
        if field not in body:
            bad.append(f"their section 4.2 field {field!r} is not being sent")
    if body.get("operation") != "BIOMETRIC_VERIFY":
        bad.append("the operation is not BIOMETRIC_VERIFY, so this is not a "
                   "verify whatever else it is")

    # BOTH SPELLINGS OF THE PROVIDER'S NUMBER. Their dictionary says
    # practiceNumber and their own working sample sends ahfozNumber. They are
    # the same number and neither can be the wrong one.
    if body.get("practiceNumber") != "270822" or body.get("ahfozNumber") != "270822":
        bad.append("the provider's number is not sent under both the name "
                   "their dictionary uses and the one their sample uses")

    member = body.get("member") or {}
    if member.get("memberCodeType") != "MEMBER_NUMBER":
        bad.append("the member is not being looked up by membership number")
    if member.get("memberCode") != "14305110":
        bad.append("the membership number is not reaching the vault")
    # THE DEPENDANT, which is the failure here that looks like success: a
    # blank suffix matches the principal member on a family policy, so a
    # child's print 'matches' their parent and the claim is refused later.
    if member.get("beneficiarySuffix") != "01":
        bad.append("the dependant code is not sent, so a family policy is "
                   "matched against whoever the funder picks")
    # EXACTLY ONE FUND IDENTIFIER. Their validator refused both together on
    # the member lookup - NX0001 - and nothing says this call is different.
    # THE TIME ZONE, UNDER BOTH NAMES. Their 4.2 field 11 spells it one way
    # and their platform answered a request carrying exactly that spelling
    # with "Time Zone is a required field".
    if not body.get("timeZone") or not body.get("timezone"):
        bad.append("the time zone is not sent under both spellings; their "
                   "platform refused the one their own dictionary uses")
    if ("fundCode" in member) == ("funderCode" in member):
        bad.append("the request sends both fund identifiers or neither; "
                   "their validator answers NX0001 to both")

    payload = member.get("biometricPayload")
    entry = payload[0] if isinstance(payload, list) and payload else {}
    for field in ("type", "indicator", "biometricStandard", "biometricSignature"):
        if not entry.get(field):
            bad.append(f"their section 4.5 field {field!r} is missing from the "
                       "print being sent")
    if entry.get("type") != "FIM":
        bad.append("the print is not typed as minutiae for the BIOMETRIC api; "
                   "FPI is the CLAIM's code for the same thing and the two "
                   "documents do not share a vocabulary")
    if entry.get("indicator") != "LEFT_THUMB":
        bad.append("the finger the print was taken from is not reaching them, "
                   "so a right-hand enrolment refuses a left-hand scan and "
                   "the counter reads it as a wrong card")
    if entry.get("biometricStandard") != "ISO_19794_2":
        bad.append("the template format is not translated into one of their "
                   "standards")
    if entry.get("biometricSignature") != TEMPLATE:
        bad.append("the template is not the thing being sent")

    # THE TEMPLATE GOES IN ONE PLACE AND NOWHERE ELSE.
    if json.dumps(body).count(TEMPLATE) != 1:
        bad.append("the template appears more than once in the request")

    # ---- the two maps, which are the whole of the translation -------------
    if nb.standard_for("ANSI") != "ANSI378" or nb.standard_for("") != "ISO_19794_2":
        bad.append("the reader's own format names no longer map onto theirs")
    if nb.finger_for("right_index") != "RIGHT_INDEX" or nb.finger_for("") != "RIGHT_INDEX":
        bad.append("the finger names no longer map onto their indicators")

    # ---- what comes back --------------------------------------------------
    said = None
    try:
        said = nb.read(THEIR_SAMPLE)
    except nb.NotVerified as exc:
        bad.append("their own published sample response is read as a refusal: "
                   + exc.said)
    if said is not None and not said.get("matched"):
        bad.append("their own sample response does not read as a match")
    if said is not None and not said.get("said"):
        bad.append("a match comes back with nothing to say to the dispenser")

    def refuses(reply, why: str, kind):
        try:
            nb.read(reply)
        except kind as exc:
            if not exc.said:
                bad.append(f"{why}: refused with no sentence for the counter")
            return
        except (nb.NotVerified, nb.NotChecked) as exc:
            bad.append(f"{why}: refused as {type(exc).__name__}, which is the "
                       "other of the two and means the opposite thing to a "
                       "dispenser")
            return
        bad.append(why)

    # A VAULT THAT COMPARED SOMETHING SAYS WHAT IT SCORED, which is how a
    # refusal of the person is told from a refusal of the request.
    def compared(message: str) -> dict:
        return {"data": {"status": "FAILED", "matched": False,
                         "message": message,
                         "member": {"biometricSignatureResponse": [
                             {"status": "FAILED", "message": message}]}}}

    refuses(compared("Biometric did not match"),
            "a funder that compared the print and says it is not this "
            "member's is read as a match", nb.NotVerified)
    # THEIR TWO ANSWERS DISAGREEING. Undocumented, and the only safe reading
    # is the conservative half.
    refuses({"data": {"status": "FAILED", "matched": True, "member": {
                "biometricSignatureResponse": [{"status": "FAILED"}]}}},
            "a FAILED call with matched true is read as a match, which is a "
            "guess in the one place this product cannot guess", nb.NotVerified)
    # AND THE ONE THAT COST A PATIENT THEIR GOOD NAME. Their request
    # validation refuses in the vault's own shape, with nothing compared.
    refuses({"data": {"status": "FAILED", "matched": False,
                      "message": "Time Zone is a required field",
                      "member": {"biometricSignatureResponse": []}}},
            "a field WE left out is reported as the print not being this "
            "member's", nb.NotChecked)
    refuses({"data": {}}, "an empty answer is read as a match", nb.NotChecked)

    scored = {"data": {"status": "SUCCESS", "matched": True, "member": {
        "biometricSignatureResponse": [{"matchScore": "0.86",
                                        "qualityScore": "1.4",
                                        "message": "ok"}]}}}
    try:
        out = nb.read(scored)
        if out["match_score"] != 0.86:
            bad.append("a score they send as a string is not read as a number")
        if out["quality_score"] is not None:
            bad.append("a score outside 0-1 is being reported rather than "
                       "dropped; their 4.8 types all three as 0-1")
    except nb.NotVerified:
        bad.append("a scored match is read as a refusal")

    # ---- the counter never signs anybody out ------------------------------
    status, _ = gateway.ERRORS.get("BIOMETRIC_FAILED", (0, ""))
    if status != 401:
        # Not a fault in itself - but then this guard is proving nothing, and
        # silence would be worse than a failure.
        bad.append("BIOMETRIC_FAILED no longer maps to 401, so the check "
                   "below has stopped meaning anything. Read it and decide "
                   "what it should now assert")
    from app.routers import claiming_router
    src = inspect.getsource(claiming_router.verify_print)
    # A STATEMENT, NOT THE WORD. Matching "raise" anywhere caught the comment
    # explaining where BIOMETRIC_FAILED is raised, which is the kind of pass
    # that turns into a failure nobody can act on.
    after = src.split("except gateway.GatewayError")[-1]
    if re.search(r"^\s*raise\b", after, re.M):
        bad.append("the counter's verify re-raises the gateway's error. A "
                   "401 reaching the browser drops the token and navigates "
                   "to /login, so a print the funder disowns would end the "
                   "dispensing, the sale and the session at once")
    for state in ('"unavailable"', '"not_matched"', '"matched"'):
        if state not in src:
            bad.append(f"the counter's verify no longer answers {state}")
    if "exc.answered" not in src:
        bad.append("the counter no longer separates a funder's refusal from a "
                   "switch it could not reach. One is evidence about the "
                   "patient and the other is a fact about the network")

    # ---- and nothing writes the print down --------------------------------
    recorded = gateway.redact({"biometric": {"template": TEMPLATE,
                                             "quality": 72}})
    if TEMPLATE in json.dumps(recorded):
        bad.append("the template survives into the audit row")

    # ---- the claim still speaks the claim's vocabulary --------------------
    from app.services import nexus_claim
    claim_block = nexus_claim._biometric({"biometric": {"template": TEMPLATE}})
    if (claim_block or {}).get("type") != "FPI":
        bad.append("the claim has stopped sending FPI. The two NH263 "
                   "documents use different codes for one fingerprint and "
                   "each call follows the document that describes it")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("\nThe print is matched while the member is still at the counter\n")
        print("  the request is their 4.2, with 9.6's spellings where they differ")
        print("  the dependant code and the finger both travel")
        print("  their own sample response reads as a match")
        print("  a refusal of the person and a refusal of the request are "
              "two different sentences")
        print("  a funder's refusal does not sign the pharmacist out")
        print("  nothing writes the template down\n")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about matching a print\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Send both fund identifiers, which is what their validator refuses."""
    import importlib

    target = ROOT / "backend" / "app" / "services" / "nexus_biometric.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        '    identifier = ({"fundCode": fund_code} if str(fund_code or "").strip()\n'
        '                  else {"funderCode": funder_code})',
        '    identifier = {"fundCode": fund_code, "funderCode": funder_code}', 1)
    if broken == src:
        print("FAIL  could not plant: the fund identifier line has moved")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        from app.services import nexus_biometric
        importlib.reload(nexus_biometric)
        bad = faults()
    finally:
        target.write_text(src, encoding="utf-8")
        from app.services import nexus_biometric
        importlib.reload(nexus_biometric)
    if not any("fund identifier" in line for line in bad):
        print("FAIL  both fund codes were sent and this said nothing")
        return 1
    print("ok  planted fault caught: both fund identifiers in one request")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
