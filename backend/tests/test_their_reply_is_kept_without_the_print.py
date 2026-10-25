"""The funder's own words are kept; the fingerprint in them is not.

WHY

A funder's answer was summarised into a status, a figure and a sentence, and
the reply itself was dropped. When the per-line verdict turned out to be wrong
- three medicines stored as PAID on a claim BonVie rejected whole, 25 October
2026 - the claims already answered could not be read again, because what
survived was our reading and not their words. A dispute with a funder is
argued from what the funder said.

A print is the one part that is not kept. It lives for the length of one
request and is never written down, which is why there is nowhere to fetch one
from. Their reply echoes the print we sent and our own request carries it, so
both go through `without_prints` before anything is stored.

AND THE BYPASS TOKEN IS NOT A PRINT. `biometricData.data` carries the literal
"WRKFW" on a bypass claim, which is the evidence that an override was sent -
First Mutual refuse claims over exactly that. Scrubbing it would delete the
record of the thing being argued about.

Pure: no database, no network.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.services import nexus_claim                             # noqa: E402

#: Long enough to be a template and not one of their tokens.
TEMPLATE = "Rk1SACAyMAAAAACEAAABBAEsAMUAxQEAAAAoI" * 6


def test_a_template_in_their_reply_is_not_kept():
    reply = {"data": {"response": {
        "patient": {"dependantCode": "00",
                    "biometricData": {"type": "FPI", "data": TEMPLATE,
                                      "overrideIndicator": "N",
                                      "overrideReason": ""}},
        "claimHeaderResponse": {"responseCode": "A"},
    }}}
    kept = nexus_claim.without_prints(reply)
    block = kept["data"]["response"]["patient"]["biometricData"]

    assert block["data"] == nexus_claim.TAKEN_OUT, block
    assert TEMPLATE not in repr(kept), "the template survived somewhere"
    # EVERYTHING ELSE SURVIVES, which is the point of keeping the reply.
    assert block["type"] == "FPI", block
    assert block["overrideIndicator"] == "N", block
    assert kept["data"]["response"]["claimHeaderResponse"]["responseCode"] == "A"
    assert kept["data"]["response"]["patient"]["dependantCode"] == "00"


def test_the_bypass_token_is_kept_because_it_is_not_a_print():
    """WRKFW is five characters and it is what a funder refuses us over."""
    body = {"request": {"patient": {"biometricData": {
        "type": "BR", "data": "WRKFW", "overrideIndicator": "Y",
        "overrideReason": "No fingerprint enrolled for this member"}}}}
    kept = nexus_claim.without_prints(body)
    block = kept["request"]["patient"]["biometricData"]

    assert block["data"] == "WRKFW", block
    assert block["overrideIndicator"] == "Y", block
    assert block["overrideReason"].startswith("No fingerprint"), block


def test_their_own_signature_field_is_taken_out_wherever_it_sits():
    """Their 4.5 calls it `biometricSignature`, base64 biometric data."""
    reply = {"data": {"response": {"member": {"biometricSignatureResponse": [
        {"status": "SUCCESS", "message": "Matched", "matchScore": "0.98",
         "biometricSignature": TEMPLATE},
    ]}}}}
    kept = nexus_claim.without_prints(reply)
    entry = kept["data"]["response"]["member"]["biometricSignatureResponse"][0]

    assert entry["biometricSignature"] == nexus_claim.TAKEN_OUT, entry
    assert TEMPLATE not in repr(kept), "the template survived somewhere"
    # The scores are what makes a match arguable later, so they stay.
    assert entry["matchScore"] == "0.98", entry
    assert entry["status"] == "SUCCESS", entry


def test_a_reply_with_no_biometrics_comes_back_unchanged():
    reply = {"data": {"response": {
        "claimHeaderResponse": {"responseCode": "R", "message": [
            {"type": "R", "code": "100",
             "description": "Claim has been rejected, suspected for "
                            "duplicate request."}]},
        "serviceResponse": [{"number": 1, "totalValues": {}}],
    }}}
    assert nexus_claim.without_prints(reply) == reply


def test_nothing_is_changed_in_place():
    """The caller's own structure is left alone, because it is still in use."""
    block = {"type": "FPI", "data": TEMPLATE}
    body = {"request": {"patient": {"biometricData": block}}}
    nexus_claim.without_prints(body)

    assert block["data"] == TEMPLATE, "the original was modified"


def test_a_short_value_is_never_mistaken_for_a_template():
    """Their tokens are short; a template runs to hundreds of characters."""
    for token in ("WRKFW", "N", "", "FPI"):
        kept = nexus_claim.without_prints(
            {"biometricData": {"type": "XX", "data": token}})
        assert kept["biometricData"]["data"] == token, token


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"PASS  {name}")
        except Exception as exc:                   # noqa: BLE001
            failures += 1
            print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
    print()
    print("all passed" if not failures else f"{failures} failed")
    raise SystemExit(1 if failures else 0)
