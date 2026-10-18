"""What has to be right before a claim can be sent to NH263 Nexus at all.

Every case here is one of the four places their specification contradicts
itself, or one of the ways a token goes wrong at a counter. None of it touches
the network: the token endpoint is stubbed, which is the whole point, because
the decisions being checked are ours and not theirs.

Runs under pytest, or on its own with `python tests/test_nexus_token.py`.
"""
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jwt  # noqa: E402

from app.services import nexus  # noqa: E402

CREDS = {
    "NEXUS_CLIENT_ID": "client-id",
    "NEXUS_CLIENT_SECRET": "client-secret",
    "NEXUS_USERNAME": "RX5000",
    "NEXUS_PASSWORD": "a-password",
    "NEXUS_SYSTEM_IDENTIFIER": "RX5000",
    "NEXUS_AUTH_KEY": "an-auth-key",
}


class _Stub:
    """Stands in for the token endpoint, and remembers what it was sent."""

    def __init__(self, grants):
        #: Each entry is a dict to return, or an HTTPError to raise.
        self.grants = list(grants)
        self.calls = []

    def __call__(self, request, data=None, timeout=None):
        self.calls.append({
            "url": request.full_url,
            "headers": {k.lower(): v for k, v in request.header_items()},
            "body": (data or b"").decode(),
            "timeout": timeout,
        })
        answer = self.grants.pop(0) if self.grants else {}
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


def _token(organisation="Demo Pharmacy Group (DPG77)", lifetime=3600):
    claims = {"exp": int(time.time()) + lifetime}
    if organisation is not None:
        claims["organization"] = organisation
    return jwt.encode(claims, "not-the-real-key", algorithm="HS256")


def _setup(grants, **extra):
    """Fresh credentials, a fresh token cache and a stubbed endpoint."""
    for name, value in {**CREDS, **extra}.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    nexus.forget_token()
    stub = _Stub(grants)
    urllib.request.urlopen = stub
    return stub


def _http_error(code, body):
    return urllib.error.HTTPError(
        "https://iams.peek.health263.co.zw/oauth2/token", code, "refused", {},
        io.BytesIO(json.dumps(body).encode()))


_REAL_URLOPEN = urllib.request.urlopen


def teardown_function(*_):
    urllib.request.urlopen = _REAL_URLOPEN
    for name in CREDS:
        os.environ.pop(name, None)
    os.environ.pop("NEXUS_LIVE_CLAIMS", None)
    nexus.forget_token()


# --- the organisation header, their guide's steps 4 and 5 ------------------

def test_organisation_comes_out_of_the_parentheses():
    assert nexus.organisation({"organization": "Some Group (SPG001)"}) == "SPG001"


def test_organisation_without_parentheses_is_used_as_it_is():
    assert nexus.organisation({"organization": "SPG001"}) == "SPG001"


def test_no_organisation_falls_back_to_the_vendor_name_their_platform_accepts():
    """Their documented default is refused by their own platform.

    This asserted `nexus_org` until 18 October 2026, when NH263 began
    answering that value with 403 "Access denied for organization: nexus_org"
    - and the tokens they issue carry no `organization` claim to use instead.
    Of every value available, only the vendor name was let through. See the
    table in `nexus.organisation`.
    """
    os.environ["NEXUS_SYSTEM_IDENTIFIER"] = "RX5000"
    try:
        assert nexus.organisation({}) == "RX5000"
        assert nexus.organisation({"organization": ""}) == "RX5000"
        assert nexus.organisation({"organization": "   "}) == "RX5000"
    finally:
        os.environ.pop("NEXUS_SYSTEM_IDENTIFIER", None)


def test_an_organisation_in_the_token_still_wins_over_the_vendor_name():
    """Theirs to say. If they ever issue a token that names one, it is used."""
    os.environ["NEXUS_SYSTEM_IDENTIFIER"] = "RX5000"
    try:
        assert nexus.organisation({"organization": "Some Group (SPG001)"}) == "SPG001"
    finally:
        os.environ.pop("NEXUS_SYSTEM_IDENTIFIER", None)


def test_their_documented_default_is_the_last_resort_and_not_the_first():
    """With no identifier of any kind, their default is still better than none."""
    os.environ["NEXUS_SYSTEM_IDENTIFIER"] = ""
    os.environ["NEXUS_SOFTWARE_IDENTIFIER"] = ""
    try:
        assert nexus.organisation({}) == "nexus_org"
    finally:
        os.environ.pop("NEXUS_SYSTEM_IDENTIFIER", None)
        os.environ.pop("NEXUS_SOFTWARE_IDENTIFIER", None)


def test_two_organisations_send_one_header_rather_than_a_list():
    """Not in their guide. A header value of "['A', 'B']" is worse than 'A'."""
    assert nexus.organisation({"organization": ["First (F1)", "Second (S2)"]}) == "F1"


# --- the token itself ------------------------------------------------------

def test_the_token_request_is_a_form_and_not_json():
    """Their JWT guide posts JSON here. OAuth2 does not, and nor does their
    own working request."""
    stub = _setup([{"access_token": _token(), "expires_in": 3600}])
    nexus.headers()
    sent = stub.calls[0]
    assert sent["headers"]["content-type"] == "application/x-www-form-urlencoded"
    assert "grant_type=password" in sent["body"]
    assert sent["body"].startswith("grant_type=") or "&grant_type=" in sent["body"]
    assert not sent["body"].startswith("{")


def test_the_token_goes_to_the_identity_host_not_the_api_host():
    stub = _setup([{"access_token": _token()}])
    nexus.headers()
    assert "iams.peek.health263.co.zw" in stub.calls[0]["url"]


def test_the_scope_is_the_one_from_the_request_they_supplied_working():
    stub = _setup([{"access_token": _token()}])
    nexus.headers()
    body = stub.calls[0]["body"]
    for wanted in ("openid", "nexus-access", "profile", "groups", "nexus-web"):
        assert wanted in body, f"the scope is missing {wanted}"


def test_the_client_credentials_go_in_a_basic_header():
    stub = _setup([{"access_token": _token()}])
    nexus.headers()
    auth = stub.calls[0]["headers"]["authorization"]
    assert auth.startswith("Basic ")
    import base64
    assert base64.b64decode(auth[6:]).decode() == "client-id:client-secret"


def test_the_organisation_header_is_derived_from_the_token():
    _setup([{"access_token": _token("Demo Pharmacy Group (DPG77)")}])
    assert nexus.headers()["x-nexus-org"] == "DPG77"


def test_one_token_serves_many_calls():
    """Six tills opening at once must not mint six tokens."""
    stub = _setup([{"access_token": _token()}])
    for _ in range(6):
        nexus.headers()
    assert len(stub.calls) == 1, f"minted {len(stub.calls)} tokens"


def test_a_token_near_expiry_is_replaced_before_it_expires():
    """Thirty seconds of life left is inside the margin, so it is not used."""
    stub = _setup([{"access_token": _token(lifetime=30)},
                   {"access_token": _token(lifetime=3600)}])
    nexus.headers()
    nexus.headers()
    assert len(stub.calls) == 2


def test_the_absolute_expiry_in_the_token_beats_the_grants_lifetime():
    """A till with a wrong clock still gets this right, because `exp` is
    absolute and `expires_in` is relative to a moment nobody agrees on."""
    stub = _setup([{"access_token": _token(lifetime=30), "expires_in": 86400},
                   {"access_token": _token(lifetime=3600)}])
    nexus.headers()
    nexus.headers()
    assert len(stub.calls) == 2, "the grant's hour was trusted over the token's exp"


def test_a_refresh_token_is_used_before_the_password_again():
    stub = _setup([{"access_token": _token(lifetime=30), "refresh_token": "r1"},
                   {"access_token": _token(lifetime=3600)}])
    nexus.headers()
    nexus.headers()
    assert "grant_type=refresh_token" in stub.calls[1]["body"]
    assert "refresh_token=r1" in stub.calls[1]["body"]


def test_a_dead_refresh_token_falls_back_to_signing_in_again():
    """An expired refresh token is ordinary, not a fault to surface."""
    stub = _setup([
        {"access_token": _token(lifetime=30), "refresh_token": "r1"},
        _http_error(400, {"error": "invalid_grant"}),
        {"access_token": _token(lifetime=3600)},
    ])
    nexus.headers()
    assert nexus.headers()["Authorization"].startswith("Bearer ")
    assert "grant_type=password" in stub.calls[2]["body"]


# --- what a counter is told when it goes wrong -----------------------------

def test_missing_credentials_name_what_to_go_and_find():
    _setup([], NEXUS_CLIENT_SECRET=None)
    try:
        nexus.headers()
    except nexus.NexusError as exc:
        assert exc.code == "SWITCH_NOT_CONFIGURED"
        assert "NEXUS_CLIENT_SECRET" in exc.detail
        assert "NEXUS_USERNAME" not in exc.detail, "named a variable that is set"
    else:
        raise AssertionError("signed in with no client secret")


def test_signing_in_does_not_wait_for_the_half_of_the_pack_a_claim_needs():
    """The one test a vendor can run before NH263 issue the rest.

    The systemIdentifier and the authKey travel inside a claim, not in the
    token request. Demanding them to sign in made the only provable thing
    unprovable, which is how this was found: against their real identity
    service, with four of the six in hand.
    """
    stub = _setup([{"access_token": _token(), "expires_in": 3600}],
                  NEXUS_SYSTEM_IDENTIFIER=None, NEXUS_AUTH_KEY=None)
    headers = nexus.headers()
    assert headers["Authorization"].startswith("Bearer "), headers
    assert len(stub.calls) == 1, "it did not reach the token endpoint"


def test_a_claim_still_wants_all_six():
    _setup([{"access_token": _token(), "expires_in": 3600}],
           NEXUS_AUTH_KEY=None)
    creds = nexus.Credentials()
    assert creds.missing == ["NEXUS_AUTH_KEY"], creds.missing
    try:
        creds.require()
    except nexus.NexusError as exc:
        assert "NEXUS_AUTH_KEY" in exc.detail, exc.detail
        return
    raise AssertionError("a claim was allowed without the authKey it carries")


def test_a_wrong_client_secret_does_not_read_as_the_counters_fault():
    _setup([_http_error(401, {"error": "invalid_client"})])
    try:
        nexus.headers()
    except nexus.NexusError as exc:
        assert exc.code == "SWITCH_REJECTED_CREDENTIALS"
        assert "nothing is wrong at the counter" in exc.detail
        assert "NH263" in exc.detail
    else:
        raise AssertionError("a refused sign-in was treated as success")


def test_a_locked_account_says_who_has_to_unlock_it():
    _setup([_http_error(401, {"error": "invalid_grant"})])
    try:
        nexus.headers()
    except nexus.NexusError as exc:
        assert "locked" in exc.detail
        assert "NH263" in exc.detail
    else:
        raise AssertionError("a locked account was treated as success")


def test_an_unreachable_identity_service_is_not_a_credential_problem():
    _setup([OSError("getaddrinfo failed")])
    try:
        nexus.headers()
    except nexus.NexusError as exc:
        assert exc.code == "SWITCH_UNAVAILABLE"
    else:
        raise AssertionError("an unreachable service was treated as success")


def test_the_token_never_appears_in_what_is_shown():
    """Their section 8, and ours: a token in a message is a token in a log."""
    secret = _token()
    _setup([{"access_token": secret},
            _http_error(500, {"messages": [{"description": "funder is down"}]})])
    nexus.headers()
    try:
        nexus.call("/api/claim/process", {"request": {}})
    except nexus.NexusError as exc:
        assert secret not in exc.detail
        assert secret not in str(exc)
    else:
        raise AssertionError("a 500 was treated as an adjudication")


# --- calls -----------------------------------------------------------------

def test_a_call_carries_the_bearer_token_and_the_organisation():
    stub = _setup([{"access_token": _token("Group (G9)")}, {"data": {"ok": True}}])
    nexus.call("/api/member/lookup", {"lookupBy": "MEMBER_NUMBER"})
    sent = stub.calls[-1]
    assert sent["headers"]["authorization"].startswith("Bearer ")
    assert sent["headers"]["x-nexus-org"] == "G9"
    assert json.loads(sent["body"]) == {"lookupBy": "MEMBER_NUMBER"}


def test_a_call_waits_the_sixty_seconds_the_switch_asks_for():
    stub = _setup([{"access_token": _token()}, {"data": {}}])
    nexus.call("/api/claim/process", {})
    assert stub.calls[-1]["timeout"] == 60


def test_an_expired_token_mid_call_is_retried_once():
    """The one retry that is safe: the switch never saw the claim."""
    stub = _setup([
        {"access_token": _token()},
        _http_error(401, {}),
        {"access_token": _token()},
        {"data": {"responseCode": "A"}},
    ])
    out = nexus.call("/api/claim/process", {})
    assert out["data"]["responseCode"] == "A"
    assert len(stub.calls) == 4


def test_a_rejected_claim_is_not_retried():
    """Sending a claim twice is how one dispensing becomes two."""
    stub = _setup([{"access_token": _token()},
                   _http_error(400, {"messages": [{"description": "bad ICD"}]})])
    try:
        nexus.call("/api/claim/process", {})
    except nexus.NexusError as exc:
        assert exc.code == "VALIDATION_FAILED"
        assert "bad ICD" in exc.detail
    else:
        raise AssertionError("a rejection was treated as an adjudication")
    assert len(stub.calls) == 2, "the claim was sent more than once"


def test_a_timeout_says_the_claim_may_have_landed():
    """Their clause 6.2: on a timeout the switch rolls back, but the pharmacy
    cannot know that happened, so it must not be told the claim did not go."""
    _setup([{"access_token": _token()}, TimeoutError()])
    try:
        nexus.call("/api/claim/process", {})
    except nexus.NexusError as exc:
        assert exc.code == "SWITCH_TIMEOUT"
        assert "may still" in exc.detail
        assert "check before sending it again" in exc.detail
    else:
        raise AssertionError("a timeout was treated as an adjudication")


# --- reading their replies -------------------------------------------------

def test_the_sentence_is_found_in_all_three_shapes_they_use():
    assert "no benefit" in nexus._said({"messages": [{"type": "R", "code": "12",
                                                      "description": "no benefit"}]})
    assert "plain" in nexus._said({"message": "plain"})
    assert "described" in nexus._said({"error_description": "described"})
    assert nexus._said({}) == ""


def test_several_messages_are_all_shown():
    said = nexus._said({"messages": [{"description": "first"},
                                     {"description": "second"}]})
    assert "first" in said and "second" in said


# --- the flag that decides whether a claim is real -------------------------

def test_claims_are_a_rehearsal_unless_a_deployment_says_otherwise():
    os.environ.pop("NEXUS_LIVE_CLAIMS", None)
    assert nexus.test_indicator() == "Y"
    assert not nexus.live_claims()


def test_a_deployment_can_say_it_means_it():
    os.environ["NEXUS_LIVE_CLAIMS"] = "1"
    try:
        assert nexus.test_indicator() == "N"
        assert nexus.live_claims()
    finally:
        os.environ.pop("NEXUS_LIVE_CLAIMS", None)


def test_the_words_that_look_like_yes_but_are_not():
    for value in ("0", "false", "False", ""):
        os.environ["NEXUS_LIVE_CLAIMS"] = value
        try:
            assert nexus.test_indicator() == "Y", f"{value!r} filed a real claim"
        finally:
            os.environ.pop("NEXUS_LIVE_CLAIMS", None)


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
