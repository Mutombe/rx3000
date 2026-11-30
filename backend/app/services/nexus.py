"""Talking to NH263 Nexus: the token, the organisation header, and the call.

This is the transport half of the Health 263 integration. The claim itself is
shaped elsewhere; what lives here is everything that has to be right before a
payload can be sent at all.

WHAT THE SPECIFICATION SAYS, AND WHERE IT CONTRADICTS ITSELF

NH263's consolidated specification (v1.4, 18 August 2026) and the JWT guide
that ships with it disagree in four places. Each disagreement is a 401 that
looks like a credential problem, so the resolution is written down here rather
than discovered again later:

* **The scope.** Four different strings across the two documents, and the
  change log for v1.3 claims the scopes were "corrected". The one used here is
  the one from the cURL request that NH263 supplied already working, because a
  request somebody has run beats a table somebody has typed. Overridable with
  NEXUS_SCOPE so a correction does not need a release.

  THAT WAS HALF RIGHT AND THE OTHER HALF COST 38 CLAIMS. The cURL scope works
  for member lookups and claims, and it omits `nexus-profile` and `email`,
  which their 1.2 table requires and their authorisation server hands over for
  the asking. Every document upload this pharmacy has ever attempted - 43 of
  them, from the first day on production - came back 403. All four strings are
  now asked for at once; see `_scope`.

* **The host.** Section 1 prose and section 8.1 both put the token endpoint on
  `nexus.peek…`; the section 1.1 table and the working request put it on
  `iams.peek…`. It is `iams`, a different host from the one the APIs are on,
  which is why there are two base addresses below instead of one.

* **The form.** The JWT guide's pseudocode posts the token request as JSON.
  OAuth2's password grant is form-urlencoded, and so is the working request.
  Sent as a form.

* **The organisation header.** The sample requests put a vendor name in
  `x-nexus-org`; the JWT guide derives it from the `organization` claim in the
  token, taking the code from inside parentheses where there are any, and
  falling back to the literal `nexus_org`. The guide is followed, because it
  needs nothing hardcoded and degrades to a documented default.

TEST CLAIMS ARE THE DEFAULT

There is no separate test host. The same production endpoint adjudicates a test
claim or a real one depending on a one-character flag in the payload, which
means a forgotten environment variable is the difference between a rehearsal
and a filing. So this defaults to test and a deployment has to say
NEXUS_LIVE_CLAIMS=1 to file for real. The expensive mistake is only possible in
one direction.

NOTHING HERE IS LOGGED

Section 8 of their guide asks for it and it is right: an access token in a log
file is a token anybody with the log can use until it expires. The token never
appears in an exception message, a transaction record or a print.
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import jwt

# IMPORTED FOR WHAT IT DOES, NOT FOR WHAT IT EXPORTS.
#
# Every credential below is read from the environment, and on a workstation the
# environment is populated by `config.py`, which reads ~/.rx5000/secrets.env at
# import. The server imports it early and always has. Anything else that
# reaches this module without importing it - a script, a job, a test harness -
# would find every variable empty and report that this pharmacy has not been
# given its credentials, which is a lie in the one direction nobody checks.
from ..config import settings as _settings_loaded_for_its_side_effect  # noqa: F401

#: Where on that host the token lives. Their own, on both estates.
TOKEN_PATH = "/oauth2/token"


def _token_endpoint(configured: str) -> str:
    """Their identity service, with the path on it whether or not it was typed.

    THE ONE CHARACTER THAT COST TWO DAYS OF GO-LIVE.

    `NEXUS_API_BASE` is a base: paths are appended to it, so it is written as
    a bare host and `rstrip("/")` is all it needs. `NEXUS_TOKEN_URL` is a
    whole endpoint, path included - and the two sit next to each other in the
    settings looking like the same kind of thing. Somebody moving the pair
    from rehearsal to production wrote the host for both, which is right for
    one of them.

    A POST to the bare host is answered by their gateway with a 401 and
    "Authorization information was invalid or missing", which reads exactly
    like a refused password. CareXpress spent two days being told its
    credentials had been rejected by a service that had never been asked for a
    token at all; the same credentials signed in first time with these
    nineteen characters restored.

    So the path is put back where it is missing rather than demanded. A value
    that already names a path is left alone, because the day they move it is
    the day this would otherwise be the fault.
    """
    url = (configured or "").strip().rstrip("/")
    if not url:
        return "https://iams.peek.health263.co.zw" + TOKEN_PATH
    # Everything after the host. "" or "/" means a host and nothing else.
    tail = url.split("//", 1)[-1]
    if "/" not in tail:
        return url + TOKEN_PATH
    return url


#: Their identity service. A different host from the APIs, deliberately.
TOKEN_URL = _token_endpoint(os.getenv("NEXUS_TOKEN_URL", ""))
#: Everything else.
API_BASE = os.getenv("NEXUS_API_BASE",
                     "https://nexus.peek.health263.co.zw").rstrip("/")

#: Their 1.2: the scope "Must include 'openid' 'profile email nexus-web
#: nexus-profile'". Asked for in addition to whatever is configured, never
#: instead of it - see `_scope`.
REQUIRED_SCOPES = ("openid", "profile", "email", "nexus-web", "nexus-profile",
                   # `address`, ADDED 30 NOVEMBER 2026 AND NOT OPTIONAL.
                   #
                   # At 06:31 that morning every member lookup from production
                   # began coming back HTTP 403 with
                   # `{"error":"tenant_not_resolved","error_description":"No
                   # country present on the access token"}`, after twelve days
                   # and 795 answered lookups with no such refusal at all.
                   # NH263 asked for this scope to be added and it restored
                   # the call the same morning: the identical request that was
                   # refused at 07:16 answered 200 at 07:30 with `address` in
                   # the grant.
                   #
                   # AND THE CLAIM NEVER APPEARS ON THE TOKEN, which is the
                   # part worth writing down. The access token carries the
                   # same fourteen claims either way - aud, aut, azp,
                   # client_id, exp, iat, iss, jti, nbf, org_handle, org_id,
                   # org_name, scope, sub - and `country` is not among them
                   # before or after. Their gateway resolves the tenant from
                   # the GRANT, not from a claim it hands back. So this was
                   # first judged not to help, on the evidence of a decoded
                   # token, without the call being made. A scope is tested by
                   # making the call.
                   "address")

#: From the request NH263 supplied working. See the note above.
SCOPE = os.getenv("NEXUS_SCOPE", "openid nexus-access profile groups nexus-web")


def _scope(configured: str = "") -> str:
    """Everything their authorisation server will grant, asked for together.

    THE NOTE AT THE TOP OF THIS FILE WAS HALF RIGHT, AND THE HALF IT GOT
    WRONG COST 38 CLAIMS.

    Four scope strings across their two documents. This file picked the one
    from the cURL request NH263 supplied already working, on the reasoning
    that "a request somebody has run beats a table somebody has typed". That
    is sound, and it is why member lookups and claims have worked since the
    first day. It is also how `nexus-profile` and `email` - which their 1.2
    table requires and the cURL sample omits - were never asked for at all.

    MEASURED AGAINST THEIR PRODUCTION AUTHORISATION SERVER, 19 NOVEMBER 2026.
    Five scope strings, one sign-in each:

        asked  openid nexus-access profile groups nexus-web   (what we sent)
        got    groups nexus-web openid profile                nexus-access DROPPED

        asked  openid profile email nexus-web nexus-profile   (their 1.2)
        got    email nexus-profile nexus-web openid profile   nothing dropped

        asked  openid nexus-access                            nexus-access DROPPED
        asked  everything named                               nexus-access DROPPED

    So `nexus-access` is refused to this client in every combination - that
    one is theirs to grant, and it is their documented 403 "insufficient_scope
    - Requested scope is not permitted for this client". Everything else they
    hand over for the asking, and two of those we were not asking for.

    WHY A UNION RATHER THAN A NEW DEFAULT. The scope is an environment
    variable so a correction needs no release, and production's copy of it
    predates this. A new default would be ignored there and the fault would
    survive the fix. Asking for a scope they refuse costs nothing - it is
    dropped from the grant, not an error - so the safe request is everything,
    and a stale variable can no longer take a required scope away.

    WHAT THIS DOES NOT PROMISE. It is not proof that `nexus-profile` is what
    the documents endpoint wanted; only an upload can show that, and the next
    real one will. It is that we are now asking for everything they will give,
    which we were not.
    """
    want = list(REQUIRED_SCOPES)
    for word in (configured or SCOPE).split():
        if word not in want:
            want.append(word)
    return " ".join(want)

#: Clause 6.2: under ten seconds normally, up to thirty, hold for sixty.
CALL_TIMEOUT = 60
#: A token call is not an adjudication and should not take this long.
TOKEN_TIMEOUT = 30

#: Ask for a new token this long before the old one expires.
#:
#: Not at expiry. A token that is valid when the request is built and expired
#: when the switch reads it fails as a 401, at a counter, with a patient
#: waiting, and the retry succeeds — which is the signature of a fault nobody
#: can reproduce. Sixty seconds of margin costs one extra token call an hour.
EXPIRY_MARGIN = 60

#: What the JWT guide falls back to when the token carries no organisation.
DEFAULT_ORG = "nexus_org"

#: "Some Pharmacy Group (SPG001)" -> "SPG001". No parentheses, use as-is.
_ORG_CODE = re.compile(r"\(([^)]+)\)")


class NexusError(RuntimeError):
    """A failure to talk to Nexus, carrying a gateway error code.

    The code is one of the keys in `gateway.ERRORS`, as a string rather than an
    import: the adapter that raises `GatewayError` lives in `gateway`, and
    `gateway` is what imports this module. Coupling by vocabulary instead of by
    import keeps the dependency pointing one way.
    """

    def __init__(self, code: str, detail: str, *, answered: bool = False,
                 body: dict | None = None):
        self.code = code
        self.detail = detail
        #: WHAT THEY ACTUALLY SENT BACK, where they sent anything.
        #:
        #: `detail` is one sentence, written to be read at a counter by
        #: somebody holding a patient's medicine. It is the right thing to
        #: show there and the wrong thing to KEEP: their refusal carries a
        #: code, the line it is about and their own description, and all of
        #: it was being thrown away the moment the sentence was made. The
        #: pharmacy then had to sign in to NH263's own portal to find out why
        #: a claim failed.
        self.body = body or {}
        #: True when NH263 themselves refused this in words, as opposed to the
        #: call never arriving, the credentials being refused, or this software
        #: deciding it was not worth sending. It is the difference between "the
        #: switch said no" and "the switch was never reached", which read the
        #: same in a message and mean opposite things to whoever is on call.
        self.answered = answered
        super().__init__(detail)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

class Credentials:
    """What NH263 issues, and what to say when a pharmacy has not got it yet.

    Read on every use rather than captured once at import, so a deployment that
    sets a variable and restarts the worker does not also need a release, and
    so the tests can set them.

    WHERE THEY LIVE. In the environment, and on a workstation that means
    `~/.rx5000/secrets.env`, which is outside every checkout: see the note at
    the top of `app/config.py`. `tools/nexus_credentials.py` puts NH263's own
    onboarding request there without printing any of it, and `--check` says
    which are still missing without saying what the others are.
    """

    #: The variable, and what to call it when asking somebody to find it.
    WANTED = (
        ("NEXUS_CLIENT_ID", "the client id from the Nexus onboarding pack"),
        ("NEXUS_CLIENT_SECRET", "the client secret from the same pack"),
        ("NEXUS_USERNAME", "the provider user account NH263 issued"),
        ("NEXUS_PASSWORD", "that account's password"),
        ("NEXUS_SYSTEM_IDENTIFIER", "the systemIdentifier NH263 assigned to RX5000"),
        ("NEXUS_AUTH_KEY",
         "the authKey NH263 issued for the systemIdentifier RX5000 - a key of "
         "their own, and not any value in the onboarding pack"),
    )

    # THE AUTHKEY, AND THE GUESS THAT WAS NOT MADE.
    #
    # Their section 2.2 field 9: S 64, compulsory, "Key for the System
    # Identifier". NH263 confirmed on 17 October 2026 that the systemIdentifier
    # is RX5000, and said of the authKey "Its in the curl request txt".
    #
    # It was not in the curl request txt. That file holds seven values, two of
    # them eliminated by the field's own length - the Basic blob is 100
    # characters and the id:secret pair it decodes to is 73, against a limit of
    # 64 - leaving exactly one value that is a key at all: the client secret,
    # at 44 characters. Every reading of their answer pointed at it.
    #
    # On 18 October 2026 they issued the real one, and it is 43 characters that
    # appear nowhere in that file, raw or inside the base64 blob. So the
    # obvious inference was wrong, and had it been acted on, every claim and
    # every member lookup would have carried this software's OAuth client
    # secret in its body - to their platform, their load balancer and their
    # support logs, permanently, in a field that would still have been wrong.
    # A client secret belongs in the Authorization header over TLS and nowhere
    # else. `qa/the-client-secret-is-not-the-auth-key.py` keeps it there.
    #
    # Their platform does not check this yet. Sent one at a time on an
    # otherwise identical lookup, the issued key, the client secret, the
    # cookie, the client id, the username, the password, an empty string and 64
    # characters of nonsense all came back as the same bytes: the soft-launch
    # refusal, which fires ahead of any key check. The right value is held here
    # for the day they start reading it, which is the only reason it is needed
    # today.

    #: WHAT A MEMBER LOOKUP NEEDS, established by making one.
    #:
    #: Section 2.2 marks the systemIdentifier (field 8) and the authKey (field
    #: 9) both compulsory on a lookup. A lookup sent with both of them empty,
    #: on 17 October 2026, was not refused for either: it reached their
    #: provider and fund checks and failed there. Sent again with the
    #: systemIdentifier filled in, the answer was identical.
    #:
    #: Asked again the same afternoon with seven different authKeys, one of
    #: them 64 characters of nonsense, the answer was the same bytes every
    #: time. The field is not read on this call.
    #:
    #: So neither is enforced on this call, or both are checked after the
    #: provider is. Requiring the authKey here would mean refusing, in this
    #: software, a call their platform is willing to answer - and the authKey
    #: is the thing NH263 have not issued. If they do enforce it later the
    #: refusal will say so in their own words, which is a better way to find
    #: out than never asking.
    FOR_LOOKUP = ("NEXUS_CLIENT_ID", "NEXUS_CLIENT_SECRET",
                  "NEXUS_USERNAME", "NEXUS_PASSWORD")

    #: WHAT SIGNING IN ACTUALLY NEEDS, which is four of the six.
    #:
    #: The systemIdentifier and the authKey are carried inside a claim or a
    #: member lookup, not in the token request: section 2.2 fields 8 and 9 and
    #: the `request.authToken` on a claim. Demanding them before a token can be
    #: minted blocks the one thing a vendor can prove before NH263 have issued
    #: them - that the client id, the secret, the user account and the scope are
    #: right and that the identity service accepts this software at all. That
    #: test is worth having on its own, so it is not held hostage to the half of
    #: the pack that arrives later.
    FOR_TOKEN = ("NEXUS_CLIENT_ID", "NEXUS_CLIENT_SECRET",
                 "NEXUS_USERNAME", "NEXUS_PASSWORD")

    def __init__(self):
        for name, _ in self.WANTED:
            setattr(self, name.lower(), os.getenv(name, "").strip())
        #: Record 01 field 5. Theirs to issue; falls back to the product name,
        #: which is what it would be called anyway.
        self.software_identifier = os.getenv("NEXUS_SOFTWARE_IDENTIFIER", "RX5000").strip()
        # THE SYSTEM IDENTIFIER, WHERE NH263 HAVE NOT SAID WHAT IT IS.
        #
        # Their section 2.2 field 8 is "unique ID for the integrated system, S
        # 20" and nothing says how to obtain one. Three things say it is the
        # vendor name: their own section 9.13 sample puts `{{VENDOR_NAME}}` in
        # this very field while three other samples call it
        # `{{SYSTEM_IDENTIFIER}}`; the vendor name is what `x-nexus-org`
        # carries; and the token NH263 themselves issue to this software says
        # its organisation is RX5000.
        #
        # So where it is unset this falls back to the vendor name rather than
        # refusing every call for want of it. If that is wrong their platform
        # refuses the call and says so, which is a cheap way to be wrong - and
        # NEXUS_SYSTEM_IDENTIFIER still wins the moment they issue something
        # else.
        if not self.nexus_system_identifier:
            self.nexus_system_identifier = self.software_identifier
        #: Record 01 field 4, "predefined code provided by NH263". Where it is
        #: unset the fund's own code is used, which is what their own pharmacy
        #: sample does.
        self.destination_code = os.getenv("NEXUS_DESTINATION_CODE", "").strip()

    def missing_from(self, names) -> list[str]:
        return [name for name, _ in self.WANTED
                if name in names and not getattr(self, name.lower())]

    @property
    def missing(self) -> list[str]:
        return self.missing_from([name for name, _ in self.WANTED])

    @property
    def complete(self) -> bool:
        return not self.missing

    def require(self, only=None) -> None:
        """Refuse clearly, naming what to go and find.

        `only` names the subset this particular call needs, so a token request
        is not refused for want of a key that belongs in a claim.
        """
        absent = self.missing_from(only) if only else self.missing
        if not absent:
            return
        wanted = dict(self.WANTED)
        lines = "; ".join(f"{name} ({wanted[name]})" for name in absent)
        raise NexusError(
            "SWITCH_NOT_CONFIGURED",
            "This pharmacy has not been given its Nexus credentials yet, so no "
            f"claim can be sent. Still needed: {lines}.")


def live_claims() -> bool:
    """Whether claims are filed for real. Off unless a deployment says so."""
    return os.getenv("NEXUS_LIVE_CLAIMS", "0") not in ("0", "false", "False", "")


def test_indicator() -> str:
    """The one character that decides whether a claim is a rehearsal."""
    return "N" if live_claims() else "Y"


def on_rehearsal() -> bool:
    """Whether the estate answering us invents the people it describes.

    `peek` IS NH263'S PREVIEW ESTATE AND IT GENERATES ITS MEMBERS. Asked
    about a real membership number it answers with a real-looking record
    built out of a word list: 13532331 · 00 came back as CHERRIES VOLLEYBALL
    KIWI on 25 October 2026, and the same number answered SUSPENDED, then
    ELIGIBLE, then SUSPENDED again inside 38 minutes.

    This matters far beyond a curiosity, because the product compares those
    names against the patient in front of the counter and tells a pharmacist
    what it concludes. On this estate every comparison fails, so the sentence
    "this membership number is not this patient's" is said about a correct
    card, in a product whose whole claim is that its data is sound. Read
    `member_standing._which_of_them` with this.

    Separate from `live_claims`, which is about what we SEND. A pharmacy can
    be pointed at the rehearsal estate with the live flag off, which is the
    ordinary case and the one this is for.
    """
    return "peek" in API_BASE.lower()


def estate() -> str:
    """Which of NH263's services is answering, by its own host name.

    AND WHY THE TEST INDICATOR ON ITS OWN WAS NOT ENOUGH TO READ OFF A SCREEN.

    There are two settings here and four combinations of them, and the two
    that matter are not symmetrical. The rehearsal estate with the live flag
    on refuses every claim in their own words - loud, immediate, and already
    carried to the counter. The production estate with the live flag OFF is
    the dangerous one: a real funder accepts the claim, answers it with a
    transaction number, files it as a test and pays none of them, and every
    screen in the pharmacy reads exactly as it does on a claim that will be
    paid. Nothing distinguished those two until the host was said out loud.
    """
    return API_BASE.split("//", 1)[-1].split("/", 1)[0] or API_BASE


def _which_estate(url: str) -> str:
    """The label in the middle of one of their host names: peek, prd.

    `iams.peek.health263.co.zw` and `nexus.prd.health263.co.zw` differ in one
    label and in nothing else, which is exactly why this is read rather than
    matched against a list. A host of theirs that one day carries no such
    label falls back to the whole name, so two halves of the same estate still
    agree and two halves of different ones still do not.
    """
    host = url.split("//", 1)[-1].split("/", 1)[0].lower()
    parts = host.split(".")
    return parts[1] if len(parts) > 3 else host


def halves_agree() -> bool:
    """Whether the identity service and the API are the same estate of theirs.

    THE ONE MISCONFIGURATION THAT LOOKS LIKE A BROKEN PASSWORD.

    Going live is two variables, not one: their identity service issues the
    token and their API spends it, and they are different hosts on purpose.
    Set the API to production and leave the token URL on the rehearsal one and
    every call fails as a bare 401 - which is what an expired password, a
    revoked client and a locked account all look like too. A pharmacy would be
    told its credentials had been refused, on the day it went live, by the one
    fault that is neither.
    """
    return _which_estate(TOKEN_URL) == _which_estate(API_BASE)


def conformance() -> bool:
    """Whether to put NH263's questions to them exactly as they were typed.

    WHY A SWITCH AND NOT AN EDIT

    Four of NH263's member checks are negative ones: an unregistered member, a
    wrong dependant code, a wrong fund, and a membership number with a space
    in it. This client answers three of them correctly before their platform
    is ever asked - it trims the number, it asks under 01 and 00 when the
    filed code draws a blank, and it reads the roster back off their refusal
    to find the beneficiary by name. Every one of those is right at a counter
    and every one of them makes their negative test come back positive.

    Turning them off by editing the file and putting it back afterwards is how
    a product ends up half-reverted. This is the switch instead: a tester
    turns it on, takes the four screenshots, and turns it off.

    IT CANNOT BE ON AGAINST A REAL FUNDER. `on_rehearsal` is required as well
    as the variable, so the worst this can do is ask a question badly of a
    service that invents its answers. A live pharmacy that set the variable by
    accident gets the ordinary behaviour and no warning it does not need.

    Set NH263_CONFORMANCE=1 in the API's environment and restart it.
    """
    want = str(os.environ.get("NH263_CONFORMANCE") or "").strip().lower()
    return want in ("1", "true", "yes", "on") and on_rehearsal()


# ---------------------------------------------------------------------------
# The token
# ---------------------------------------------------------------------------

class _Session:
    """One access token, shared by every pharmacy this server serves.

    The credentials are the VENDOR'S, not a pharmacy's: NH263 issues one
    provider user account to RX5000, and which pharmacy a call is about is
    carried by the practice number in the payload. So one token serves them
    all, and minting one per claim would be a round trip bought for nothing.

    Locked because the server is threaded and the first claim of the morning is
    not the only one: without it, six tills opening at once mint six tokens and
    five of them are thrown away.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._access = ""
        self._refresh = ""
        self._expires_at = 0.0
        self._org = ""

    def forget(self) -> None:
        """Drop what is held. Used by the tests, and after a 401."""
        with self._lock:
            self._access = ""
            self._refresh = ""
            self._expires_at = 0.0
            self._org = ""

    def headers(self) -> dict:
        """A bearer token and an organisation, both current."""
        token, org = self._token()
        return {
            "Authorization": "Bearer " + token,
            "x-nexus-org": org or DEFAULT_ORG,
            "Content-Type": "application/json",
        }

    def _token(self) -> tuple[str, str]:
        with self._lock:
            if self._access and time.time() < self._expires_at - EXPIRY_MARGIN:
                return self._access, self._org
            # A refresh grant is cheaper than a password grant and is what
            # their section 1.4 note asks for. Where it fails, fall through to
            # the password grant rather than surfacing it: a refresh token that
            # has itself expired is an ordinary event, not a fault.
            if self._refresh:
                try:
                    self._mint({"grant_type": "refresh_token",
                                "refresh_token": self._refresh})
                    return self._access, self._org
                except NexusError:
                    self._refresh = ""
            creds = Credentials()
            # Only what signing in needs. See Credentials.FOR_TOKEN.
            creds.require(Credentials.FOR_TOKEN)
            # BEFORE SPENDING A PASSWORD ON IT. See `halves_agree`: a token
            # from one of their estates is refused by the other as a 401, and
            # a 401 is also what a locked account looks like. Said here, once,
            # in terms whoever holds the server settings can act on.
            if not halves_agree():
                raise NexusError(
                    "SWITCH_NOT_CONFIGURED",
                    "This pharmacy's NH263 settings name one of their "
                    "services for signing in and a different one for "
                    "claiming, so a token issued for the first would be "
                    "refused by the second. Nothing was sent. The two "
                    "addresses, NEXUS_TOKEN_URL and NEXUS_API_BASE, have to "
                    "be the same service of theirs; whoever holds the server "
                    "settings can put them right. Nothing is wrong at the "
                    "counter and no claim has been lost.")
            self._mint({
                "grant_type": "password",
                "username": creds.nexus_username,
                "password": creds.nexus_password,
                # EVERYTHING THEY WILL GRANT, not only what is configured.
                "scope": _scope(),
            })
            return self._access, self._org

    def _mint(self, form: dict) -> None:
        """POST the token endpoint and keep what comes back. Caller holds the lock."""
        creds = Credentials()
        basic = base64.b64encode(
            f"{creds.nexus_client_id}:{creds.nexus_client_secret}".encode()).decode()
        request = urllib.request.Request(TOKEN_URL, method="POST")
        request.add_header("Authorization", "Basic " + basic)
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        body = urllib.parse.urlencode(form).encode()

        try:
            with urllib.request.urlopen(request, data=body,
                                        timeout=TOKEN_TIMEOUT) as response:
                grant = json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            raise _token_refusal(exc) from None
        except OSError as exc:
            raise NexusError(
                "SWITCH_UNAVAILABLE",
                "The Nexus identity service could not be reached, so no claim "
                f"can be sent at the moment: {exc}.") from None

        access = (grant.get("access_token") or "").strip()
        if not access:
            raise NexusError(
                "SWITCH_UNAVAILABLE",
                "Nexus answered the sign-in without an access token, so there "
                "is nothing to send a claim with.")

        payload = decode(access)
        self._access = access
        self._refresh = (grant.get("refresh_token") or "").strip()
        self._org = organisation(payload)
        # Their own expiry if the token carries one, the grant's lifetime if
        # not, and a conservative hour if neither. `expires_in` is relative and
        # `exp` is absolute; preferring `exp` avoids drift on a till whose clock
        # is wrong, which in this country is most of them.
        if payload.get("exp"):
            self._expires_at = float(payload["exp"])
        else:
            self._expires_at = time.time() + float(grant.get("expires_in") or 3600)


def _token_refusal(exc: urllib.error.HTTPError) -> NexusError:
    """Turn an OAuth2 error into a sentence naming whose problem it is.

    Their section 1.4 lists five. None of them is anything a dispenser can act
    on, so all five say so rather than reading as something done wrong at the
    counter.
    """
    raw = exc.read().decode(errors="replace")
    try:
        body = json.loads(raw)
    except json.JSONDecodeError:
        body = {}
    oauth = (body.get("error") or "").strip()
    described = (body.get("error_description") or "").strip()

    said = {
        "invalid_client":
            "Nexus did not accept the client id and secret this system signs in "
            "with. The credentials need checking with NH263; nothing is wrong at "
            "the counter.",
        "invalid_grant":
            "Nexus did not accept the user account this system signs in with. It "
            "may have been locked or the password changed. NH263 has to reset it; "
            "nothing is wrong at the counter.",
        "insufficient_scope":
            "The account this system signs in with has not been granted the "
            "permissions claiming needs. NH263 has to widen it.",
        "unsupported_grant_type":
            "Nexus refused the way this system asked for a token, which is a "
            "fault in this software rather than in anything a pharmacy set.",
        "invalid_request":
            "Nexus rejected the sign-in request as malformed, which is a fault in "
            "this software rather than in anything a pharmacy set.",
    }.get(oauth)

    if said:
        return NexusError("SWITCH_REJECTED_CREDENTIALS", said)
    return NexusError(
        "SWITCH_REJECTED_CREDENTIALS",
        f"Nexus refused the sign-in with HTTP {exc.code}"
        + (f": {described}" if described else "")
        + ". The credentials need checking with NH263.")


#: Module-level on purpose: see the note on `_Session`.
_session = _Session()


def forget_token() -> None:
    """Drop the held token. Called by the tests, and after a 401 on a call."""
    _session.forget()


def headers() -> dict:
    """Everything a Nexus request needs on it, token included."""
    return _session.headers()


def decode(token: str) -> dict:
    """The claims inside a JWT, without verifying who signed it.

    DELIBERATELY UNVERIFIED, and safe here for one reason: this is the client,
    and the token came back down a TLS connection to the identity service we
    asked. Nothing is being authorised on the strength of these claims. They
    are read for two facts of our own housekeeping, when to ask for a new token
    and which organisation header to send, and a forged token would simply fail
    at the switch.

    Verifying would mean holding NH263's signing key and tracking its rotation,
    for no gain. The server-side advice in their section 8 is advice to NH263.
    """
    try:
        return jwt.decode(token, options={"verify_signature": False})
    except Exception:
        # Their guide decodes by hand and would raise on the same input. An
        # unreadable token is not fatal: without `exp` the grant's own lifetime
        # is used, and without `organization` the documented default is sent.
        return {}


def organisation(payload: dict) -> str:
    """The `x-nexus-org` value, per their guide's steps 4 and 5.

    WHERE THE TOKEN HAS NO ORGANISATION, WHICH IS THE CASE TODAY.

    Their guide says to read the `organization` claim and to send `nexus_org`
    where there is none. The tokens their identity service actually issues to
    this software carry no `organization` claim at all - what they carry is
    `org_handle: "carbon.super"` and `org_name: "Super"`, which are WSO2's
    own super-tenant defaults and name nobody.

    On 18 October 2026 their platform began answering `nexus_org` with
    403 "Access denied for organization: nexus_org". The same header had been
    accepted an hour earlier, so this was their change and not ours. Asked
    with each value in turn, one was let through:

      nexus_org     403, the documented default, denied
      carbon.super  403, from the token
      Super         403, from the token
      the org id    403, from the token
      omitted       400, "X-Nexus-Org header is required for this request"
      RX5000        200

    So the organisation their platform knows this software by is the vendor
    name - the same answer as the systemIdentifier, and the thing NH263
    confirmed in writing on 17 October. That is what is sent where the token
    says nothing, rather than a default of theirs that nothing accepts.
    """
    claim = payload.get("organization")
    if isinstance(claim, (list, tuple)):
        # Not in their guide, but an identity service that can hold one
        # organisation can hold two, and silently sending `['A', 'B']` as a
        # header value is worse than taking the first.
        claim = claim[0] if claim else ""
    claim = str(claim or "").strip()
    if not claim:
        # The vendor name their platform accepts, and their own documented
        # default only if even that is unset.
        return Credentials().nexus_system_identifier or DEFAULT_ORG
    found = _ORG_CODE.search(claim)
    return (found.group(1).strip() if found else claim) or DEFAULT_ORG


# ---------------------------------------------------------------------------
# The call
# ---------------------------------------------------------------------------

def no_blanks(value):
    """Their JSON rule, applied once for every call this software makes.

    Their field conventions, section 2.1: "Non-required fields must be left
    blank in pipe-delimited messages but SHOULD NOT APPEAR AS EMPTY/BLANK IN
    THE JSON OBJECT" - and every string field they document carries a length
    like "S 64", which they define as "a string of 1-64 chars". A minimum of
    one. An empty string is not a short value to them, it is a value outside
    the type.

    WHAT IT COSTS TO IGNORE, which is how this came to be written. A claim
    carrying one empty string - a medicine with no NAPPI number, sent as a
    tariff with an empty code - was answered NX5000 "Unable to parse the
    request message ... cvc-minLength-valid: Value '' with length = '0' is
    not facet-valid with respect to minLength '1' for type 'string15'". Not
    that line refused: the whole document refused, every other medicine with
    it, in words naming no field a dispenser could act on.

    A key is dropped, not nulled. Their own samples send an explicit null for
    an absent object - "groupPracticeNumber": null - so null is a value they
    accept and "" is not. Lists keep their shape; an empty list is a list,
    not a blank.
    """
    if isinstance(value, dict):
        return {k: no_blanks(v) for k, v in value.items()
                if not (isinstance(v, str) and not v.strip())}
    if isinstance(value, list):
        return [no_blanks(v) for v in value]
    return value


def call(path: str, body: dict, *, timeout: int = CALL_TIMEOUT,
         answers_for: str = "") -> dict:
    """POST a JSON payload to Nexus and return what it says.

    `answers_for` names the operation being asked about, where their platform
    is known to put that operation's own answer behind a refusing HTTP status.
    See `_their_answer`.

    Blanks are stripped here rather than in each builder: it is one rule of
    theirs about their JSON, it holds for every operation, and the builders
    are where the next empty string will be introduced. See `no_blanks`.
    """
    return _post(path, json.dumps(no_blanks(body)).encode(),
                 "application/json", timeout, answers_for)


def post_multipart(path: str, parts: list, *, timeout: int = CALL_TIMEOUT) -> dict:
    """POST a multipart/form-data body to Nexus and return what it says.

    One of their five endpoints wants a form rather than a document: the
    supporting-document upload carries the metadata in a JSON part beside the
    files themselves, so there is no way to send it as a body.

    `parts` is a list of (name, filename, content_type, bytes). A filename of
    "" makes it an ordinary field rather than an attachment, which is how the
    JSON metadata travels.
    """
    boundary = "----RX5000" + base64.urlsafe_b64encode(os.urandom(18)).decode().strip("=")
    body = _form(boundary, parts)
    return _post(path, body, f"multipart/form-data; boundary={boundary}", timeout)


def _form(boundary: str, parts: list) -> bytes:
    """Encode a multipart body by hand, because this project has no http library.

    stdlib has no multipart encoder, and the one thing worth being careful
    about is the headers: a filename carrying a quote or a newline would let
    the file's own name rewrite the envelope around it, and a document filename
    comes from whatever a pharmacy scanned the prescription as. So the four
    characters that could do that are removed rather than escaped, and the name
    is cut to the sixty characters their dictionary allows for it.
    """
    out = bytearray()
    for name, filename, content_type, payload in parts:
        safe = re.sub(r'[\r\n"\\]', "", str(filename or ""))[:60]
        out += f"--{boundary}\r\n".encode()
        disposition = f'form-data; name="{name}"'
        if safe:
            disposition += f'; filename="{safe}"'
        out += f"Content-Disposition: {disposition}\r\n".encode()
        out += f"Content-Type: {content_type}\r\n\r\n".encode()
        out += payload if isinstance(payload, bytes) else str(payload).encode()
        out += b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out)


def _their_answer(raw: str, operation: str) -> dict | None:
    """Their own answer to the operation we asked about, at a refusing status.

    OBSERVED 21 OCTOBER 2026, on the first BIOMETRIC_VERIFY RX5000 ever sent
    them. Asked about a membership number that does not exist, their platform
    answered with the complete response their section 4.7 documents -
    operation, reference, member, status FAILED, matched false, an empty
    `biometricSignatureResponse` - and put it behind an HTTP status that says
    the request failed. It did not fail. It was answered, and the answer is
    "no".

    Read as an HTTP failure it became "Nexus rejected the request as it was
    sent", followed by three hundred characters of their JSON, in front of a
    dispenser. So where a caller says which operation it asked about, a body
    that is that operation's own answer is returned as one, whatever status
    carried it. Anything else still raises: a 401 is still a credential
    problem and a 500 with no words of theirs is still an outage.
    """
    try:
        body = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return None
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, dict) and str(data.get("operation") or "") == operation:
        return body
    return None


def _post(path: str, data: bytes, content_type: str, timeout: int,
          answers_for: str = "") -> dict:
    """The request itself, however the body was built.

    Retried once, and only where the call was refused BEFORE it was acted on.
    A token can expire between being chosen and being read, and the switch
    cannot tell us that in advance; everything else is either an answer or a
    failure, and retrying a claim is how a pharmacy ends up having claimed
    twice. A 401 is safe to retry because nothing was filed or stored.

    AND A 403 WITH NOTHING IN IT, which is the same event wearing a different
    number. Measured on their production estate on 30 November 2026, over 917
    calls in two days:

      - 46 of 56 member lookups answered in 2.1-2.9 seconds;
      - 10 were refused with HTTP 403, an EMPTY body, in 620-810ms;
      - the refused and the answered calls were the same shape, to the same
        funders, on the same credentials, minutes apart - PSMAS answered 14
        and refused 4.

    An entitlement refusal is a decision their application makes, and their
    application says why: every refusal this gateway has ever recorded from it
    carries `messages[].description`. A 403 with no words at all, returned in
    a quarter of the time a real answer takes, never reached their application
    at all - it is their edge turning away a bearer it did not like. Nothing
    was filed, so it is exactly as safe to retry as a 401, and the retry mints
    a fresh token first.

    ONLY WHEN IT IS WORDLESS. A 403 that says something is a decision, and
    asking the same question twice a second after being told no is how an
    account gets throttled. Those are reported, once, as before.
    """
    url = f"{API_BASE}{path if path.startswith('/') else '/' + path}"
    for attempt in (1, 2):
        request = urllib.request.Request(url, method="POST")
        for name, value in headers().items():
            # The token and the organisation are the same whatever the body is;
            # only the content type depends on how it was built.
            request.add_header(name, content_type if name == "Content-Type" else value)
        try:
            with urllib.request.urlopen(request, data=data, timeout=timeout) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and attempt == 1:
                forget_token()
                continue
            raw = exc.read().decode(errors="replace")
            # A WORDLESS 403 IS A 401 THAT CAME BACK WEARING THE WRONG NUMBER.
            # Read once and only once - an HTTPError's body cannot be read
            # twice, which is why `raw` is taken above and passed on below.
            if (exc.code == 403 and attempt == 1
                    and not _only_their_words(raw)):
                forget_token()
                continue
            if answers_for and exc.code not in (401, 403):
                answered = _their_answer(raw, answers_for)
                if answered is not None:
                    return answered
            raise _call_refusal(exc, path, raw) from None
        except TimeoutError:
            raise NexusError(
                "SWITCH_TIMEOUT",
                f"Nexus did not answer within {timeout} seconds. What was sent "
                "may still have reached them, so check before sending it again."
            ) from None
        except OSError as exc:
            raise NexusError(
                "SWITCH_UNAVAILABLE",
                f"Nexus could not be reached: {exc}.") from None
    raise NexusError("SWITCH_UNAVAILABLE", "Nexus refused the token twice.")


def _only_their_words(raw: str) -> str:
    """Their answer, or nothing where what came back is a web server's page.

    A PROXY IN FRONT OF THEIR PLATFORM IS NOT THEIR PLATFORM. Observed at the
    counter on 26 October 2026: a verification ran for sixty seconds and came
    back with nginx's own 504 page, which this quoted whole - eight lines of
    HTML markup, title tag and horizontal rule, in a tooltip over the till.
    The sentence beside it already said what had happened and what to do; the
    markup said nothing about the member, the claim or the print, and it was
    the only thing on the screen a dispenser could not make sense of.

    So a body that is a web page is not quoted at all. Their own refusals are
    JSON and come back through `_said`; this is only ever the fallback for a
    body nobody parsed, and a page from a proxy is not an answer.
    """
    text = (raw or "").strip()
    if not text:
        return ""
    if text.lstrip()[:1] == "<":
        return ""
    return text[:300]


def _call_refusal(exc: urllib.error.HTTPError, path: str,
                  raw: str = "") -> NexusError:
    """What to tell a counter when Nexus answers with a status rather than a claim.

    `raw` is read by the caller, because an HTTPError's body can only be read
    once and `_post` has to look at it first - see `_their_answer`.
    """
    try:
        body = json.loads(raw)
    except json.JSONDecodeError:
        body = {}
    said = _said(body) or _only_their_words(raw)
    # Attached to every refusal made below, so whoever catches it can keep it.
    keep = body if isinstance(body, dict) else {}

    # THEIR HTTP STATUS DOES NOT SAY WHOSE PROBLEM IT IS. Observed against
    # their platform on 17 October 2026, from two member lookups that differed
    # only in the fund code:
    #
    #   400  {"data":null,"messages":[{"type":"R","code":"NX5000",
    #         "description":"Provider not launched for soft-launch fund/funder: ALHUZWA"}]}
    #   500  {"data":null,"messages":[{"type":"R","code":"NX5000",
    #         "description":"Fund with code NOTAFUND not found"}]}
    #
    # The same message code, one refusal each, and a 500 for the one that is
    # purely a bad request. Reported as a 5xx is reported, the second reads as
    # "the switch is broken, wait and try again", and a pharmacy waits for a
    # morning over a fund code somebody typed wrong.
    #
    # `type` is the field that is honest: R is a rejection they have decided,
    # which is a thing to fix rather than a thing to wait out. So a 5xx
    # carrying a rejection is reported as a rejection, and a 5xx carrying no
    # words of theirs stays what it looks like.
    refusal = _rejection(body)
    if refusal and exc.code >= 500:
        return _by_their_words(refusal, keep)
    if refusal and 400 <= exc.code < 500 and exc.code not in (401, 403, 404):
        return _by_their_words(refusal, keep)

    if exc.code == 401:
        return NexusError(
            "SWITCH_REJECTED_CREDENTIALS",
            "Nexus would not accept this system's sign-in for that request. The "
            "credentials need checking with NH263.",
            body=keep)
    if exc.code == 403:
        # SAY WHICH OF THE TWO IT IS, because they need different people.
        #
        # With words of theirs, it is a decision their application made and
        # the words are the actionable part - the counter can read them to
        # whoever they telephone. Wordless, it is their edge, it has already
        # been tried a second time on a freshly minted token (see `_post`),
        # and the useful thing to say is that trying again may simply work -
        # which is true: half the lookups refused this way on 30 November
        # succeeded minutes later, unchanged.
        if said:
            return NexusError(
                "SWITCH_REJECTED_CREDENTIALS",
                f"Nexus accepted the sign-in but not the permission to do "
                f"that: {said} NH263 has to widen what this account may do.",
                body=keep)
        return NexusError(
            "SWITCH_REJECTED_CREDENTIALS",
            "Nexus turned the request away without saying why, twice, on two "
            "separate sign-ins. That is their gateway rather than the funder, "
            "so try once more; if it keeps happening, NH263 need to be told "
            "the account is being refused at the edge.",
            body=keep)
    if exc.code == 404:
        return NexusError(
            "SWITCH_UNAVAILABLE",
            f"Nexus has no {path} to call. Either the address has moved or this "
            "software is older than their platform.",
            body=keep)
    if exc.code in (408, 504):
        return NexusError(
            "SWITCH_TIMEOUT",
            "Nexus timed out while the funder was deciding. The claim may still "
            "have reached them, so check before sending it again."
            + (f" It said: {said}" if said else ""))
    if exc.code >= 500:
        return NexusError(
            "SWITCH_UNAVAILABLE",
            "Nexus had a fault of its own and could not answer"
            + (f": {said}" if said else "") + ".")
    return NexusError(
        "VALIDATION_FAILED",
        "Nexus rejected the request as it was sent"
        + (f": {said}" if said else f" with HTTP {exc.code}") + ".")


#: Every message code seen from NH263, published or observed, and what it is.
#:
#: WHY THIS EXISTS AS A TABLE. Their section 5.21 publishes the seven claim
#: response codes and nothing documents the message codes that travel beside
#: them, so the gateway reads their English to recognise a suspended member -
#: which is fragile, and is written down as fragile where it happens. This is
#: the list being assembled from their own samples and from what their platform
#: has actually said, so that reading English becomes the fallback rather than
#: the method.
#:
#: The lesson of NX5000 is that the codes are coarser than hoped: one code
#: covers "this fund does not exist" and "this pharmacy is not enabled for that
#: fund", which are a typing mistake and an onboarding step. So the code says
#: whether it is a refusal and their words say which refusal.
MESSAGES = {
    # Observed, 17 October 2026, from four member lookups and three claims.
    #
    # ONE CODE FOR EVERYTHING, AND THE CLAIM ENDPOINT SAYS LESS THAN THE
    # LOOKUP. /api/member/lookup names what it refused: "Fund with code
    # NOTAFUND not found", "Provider not launched for soft-launch fund/funder:
    # ALHUZWA". /api/claim/process, sent the same unknown fund code, answers
    # "There was a problem processing the request on Nexus" and nothing else -
    # so the one call a pharmacy makes at a counter is the one that cannot say
    # what is wrong with it. That is the first thing to raise with them.
    # CORRECTED, 18 OCTOBER 2026. The claim endpoint does explain itself. It
    # had nothing to say because every claim was being refused before it was
    # read - wrong `x-nexus-org`, and a provider number nobody had launched.
    # Through that gate, with the pharmacy's own launched number, the same
    # endpoint answers a specific code and a sentence that names the field.
    # NX5000 is their outer refusal, not their only one.
    "NX5000": ("R", "A refusal from their platform, from ahead of the claim "
                    "itself: an organisation or a provider their gate does not "
                    "accept. On a member lookup it says which."),
    # Observed 18 October 2026, from the first claim they ever read, and
    # SOLVED the same evening after twenty-six attempts.
    #
    # `ReferralProviderNumber` appears nowhere in their consolidated v1.4 - not
    # as a field, not in the pharmacy sample, not in the dictionary - and for
    # twenty attempts it looked unreachable. Twenty field names and placements,
    # five claim shapes and eight different funds all drew this same sentence
    # byte for byte, which is why it read like a flag set against the provider
    # on their side rather than anything we had failed to send.
    #
    # It was ours all along. A Record 02 under the service with role RF is
    # read, and the reason every earlier attempt failed is the attempts
    # themselves: each one carried an extra `ReferralProviderNumber` key inside
    # the provider record, and their deserialiser discards a Record 02 holding
    # a property their schema does not define. The probe was destroying the
    # evidence it was looking for. Sent with their documented fields and
    # nothing else, the code goes away.
    #
    # THE LESSON, which is worth more than the field: an unknown key in one of
    # their records does not raise an error, it silently drops the record. A
    # "required" message from their switch can mean "you sent it with a typo
    # beside it".
    #
    # The header provider stays a single object - as a list their platform
    # answers "Malformed JSON request" - so the referring practitioner goes
    # under the service, which is where their format allows a provider to
    # repeat. See `nexus_claim._referring`.
    "NX0308": ("R", "The claim did not name the practitioner who prescribed "
                    "the medicine. Their switch wants the prescriber's AHFoZ "
                    "number, which is recorded against the doctor on the "
                    "script."),
    # Observed 18 October 2026, with an invented prescriber number: a warning
    # rather than a rejection, so a claim still adjudicates around it. Their
    # register is the authority on prescribers and this is how it says a number
    # is not in it - which is the check `Doctor.ahfoz_number` exists for.
    # AND THE SENTENCE SAYS NOTHING ABOUT THE CLAIM'S FATE, which is not this
    # message's to tell. It read "The claim went on, but the number on the
    # doctor's record should be checked" - true of the claims this code was
    # first seen on, and flatly wrong on a claim the same answer refused for
    # something else, where the page then said the claim went on under a red
    # Rejected. Whether it went on is the status, which is on the screen
    # already; what this message knows is that the number is not in their
    # register.
    "NX0309": ("W", "The prescriber's number on the claim is not one their "
                    "register knows. Their register is the authority on "
                    "prescribers, so the number on the doctor's record is "
                    "what to check."),
    # Observed 18 October 2026, once the referring provider was accepted.
    #
    # Their sentence names three ways out and only two of them work: a
    # fingerprint, or the retrospective-billing bypass, which answers NX1222
    # and lets the claim through. An authorisation number on the claim does NOT
    # satisfy it, though their own wording says it should - asked with
    # authorisationNumber set and nothing else, this code came back unchanged.
    #
    # AND AT SOME FUNDERS THE TWO MESSAGES POINT AT EACH OTHER.
    #
    # This read "no reason was recorded for going without one", which tells the
    # counter to record a reason. At First Mutual that produces code 143,
    # "Biometric overrides not allowed, please resubmit without selecting an
    # override" - and sending it again without one produces this code. Clarah
    # Muzvidziwa's claim CLM261000047 went round that loop twice on 25 October
    # 2026, and the sentence was what sent it round.
    #
    # So it names what actually satisfies them and instructs nothing that
    # cannot work. The third is a business arrangement rather than something
    # at the counter: their own 6.3 says the bypass "must not be allowed by
    # default and should only be enabled for specific providers", so where a
    # dispensary has no reader that is the conversation to have with them.
    "NX1233": ("R", "The claim carried no fingerprint and nothing their funder "
                    "takes in place of one. What they take: a print at the "
                    "counter, a verification for this member inside their "
                    "linking window, or the bypass enabled for this pharmacy "
                    "by their funder."),
    # Observed 18 October 2026, with the biometric rule satisfied: the last
    # thing between this software and a claim their switch adjudicates. Their
    # field 4 had been carrying the fund code, which is what their own pharmacy
    # sample does. See the note in `nexus_claim.build`.
    "NX0102": ("R", "The claim was addressed to a destination their switch "
                    "does not recognise. Their field 4 takes the submission "
                    "code for the fund, not the fund code."),
    # Observed the same morning, from the three fund-code combinations.
    "NX0001": ("R", "The request named both a fundCode and a funderCode. Their "
                    "validator takes exactly one, whatever their dictionary "
                    "and their own answer say."),
    # And from a lookup that found nobody - which arrives as an HTTP 200.
    "411": ("R", "No beneficiary matched the lookup criteria. Their spelling: "
                 "\"No beneficary(ies) found\"."),
    # Observed 18 October 2026, from the first claims filed for real patients
    # of a real pharmacy on a real membership - the rehearsal that ended in an
    # approval. Line-level codes, which arrive on the consumable rather than
    # the claim header, and short ones: their adjudicator's vocabulary is not
    # the NXnnnn one of their gate.
    "A21": ("R", "The funder does not recognise the code on this line. NAPFoZ "
                 "and NAPPI are not the same register: a four-digit catalogue "
                 "code is refused, and a six or seven digit NAPPI is not."),
    "N": ("R", "The funder has this claim already. Their adjudicator answers a "
               "resend with this rather than paying twice."),
    "NX2016": ("R", "This transaction number has been used before. Their "
                    "platform keeps them, so every attempt needs its own."),
    # Published in their sections 9.9, 9.12 and 9.13.
    "NX0950": ("I", "The transaction was processed in their test environment."),
    "NX1222": ("I", "The claim was allowed without biometrics and may be "
                    "checked by the funder."),
    "NX4001": ("I", "Link the prescription and do not send a paper claim."),
    "130": ("I", "The fingerprint matched the beneficiary."),
    "151": ("R", "The fingerprint matched the beneficiary."),
    "6": ("W", "The amount claimed exceeds the tariff amount."),
    "3200": ("I", "The claim the document is being filed against was found."),
    "3565": ("I", "The uploaded document passed their virus scan."),
    "3110": ("I", "The document was uploaded, stored and linked."),
    "APID": ("I", "Their own reference for the request, for a query later."),
    # Observed 25 October 2026, from a claim for a seven-month-old at Alliance
    # Health Options - the first funder on this estate to put money and a
    # reason on each consumable instead of nulls, which is the only reason
    # these were readable at all. Their adjudicator's short vocabulary again,
    # and one of them arrived as " A15", with a leading space in the code.
    "A1": ("R", "This plan does not cover the medicine on this line. There is "
                "no code or quantity to correct: the funder excludes it, so "
                "either the patient pays for it or the prescriber changes it "
                "for something the plan covers."),
    "A15": ("R", "The funder does not pay for a medicine sold over the counter "
                 "on this plan. It goes through the till as a cash sale, not "
                 "as a claim."),
    # Their age bar, stated by their platform and a year off their own 6.3.
    # See `biometric_mode.CHILD_UNDER`, which this answer corrected.
    "NX1230": ("I", "The claim was allowed without a fingerprint because the "
                    "beneficiary is under their age bar for one."),
    # THE OTHER HALF OF THAT SAME REPLY, and the half that rejected it.
    # Alliance Health sent both together for a child on 23 November 2026:
    # the claim needed no biometrics AND the bypass we put on it was not
    # allowed. Their own instruction is to send it without one, which is
    # what this pharmacy now does - see `claim_switch.NO_OVERRIDES`.
    "NX1225": ("R", "This funder does not accept a biometric bypass. The "
                    "claim has to go without one, which is now recorded "
                    "against them, so sending it again will not carry one."),
    # AND WHY THEIR CODE "R" IS DELIBERATELY NOT IN THIS TABLE.
    #
    # "R" is not a code. It is the verdict letter repeated in the code field,
    # and it carries a different sentence at each level of the same reply: on
    # the claim header of CLM261000053 it read "Rejected", and on the service
    # beneath it "One of the Service Not Found". An entry here would rewrite
    # both of them as whichever one got written down, so the only honest thing
    # to show is their own text - which is what an unrecognised code already
    # does. The reasons a pharmacy can act on are on the consumables.
}

#: Their words, and what the gateway should call that refusal. Narrow on
#: purpose: each line is a condition somebody has actually seen, and anything
#: unrecognised stays a validation failure carrying their own sentence.
REFUSALS = (
    # THEIR TEST ENVIRONMENT REFUSING A LIVE CLAIM, which reads at the counter
    # as a dispensing failure and is nothing of the sort.
    #
    # `NEXUS_API_BASE` defaults to nexus.peek.health263.co.zw and `peek` is
    # their preview estate. Turning NEXUS_LIVE_CLAIMS on sends testIndicator=N
    # to it, and it answers "Production transactions are not allowed in
    # test/development environments" - their words, passed straight to a
    # pharmacist holding a bag, naming a setting they have never heard of and
    # cannot reach. Observed on 23 October 2026, the same evening the flag was
    # switched on.
    #
    # The sentence below says what is true without blaming anything at the
    # counter: the connection is to a rehearsal estate, somebody with the
    # server settings can change it, and the medicine is not affected.
    ("production transactions are not allowed", "SWITCH_NOT_CONFIGURED",
     "This pharmacy is connected to NH263's rehearsal service, which will not "
     "accept live claims. The dispensing is unaffected and the claim was "
     "worked out here. Live claiming needs NH263's production address and "
     "credentials, which they issue; whoever holds the server settings can "
     "put them in."),
    ("not launched", "SWITCH_NOT_CONFIGURED",
     "NH263 have not enabled this pharmacy for that fund yet, so nothing can "
     "be sent for it. They call it a soft launch, and only they can switch it "
     "on. Nothing is wrong at the counter."),
    # ORDER MATTERS HERE: the first fragment that matches wins, so the
    # specific sentences come before the general one.
    #
    # "NOT FOUND" WAS SENDING EVERY PHARMACIST TO THE FUND CODE. Observed on
    # 23 October 2026 against Generation Health and Quest Vitality, which
    # phrase an unknown membership as "Member with number 14305110 and suffix
    # 00 not found" - and this software answered that with "where that is a
    # fund code it is recorded against the funder in this system and can be
    # corrected here". So the one sentence a dispenser reads, with a patient
    # at the counter, named the wrong field: the fund code was right, the
    # number on the card was not, and the advice was to go and change the
    # thing that was working. Other administrators phrase the same refusal as
    # "no beneficiary found" and reach the membership sentence instead, so the
    # same fault read as a fund problem at two funders and a card problem at
    # the rest.
    ("member with number", "MEMBER_NOT_COVERED",
     "The funder has no beneficiary on that membership, so there is nobody to "
     "dispense to against it. Check the membership number and the dependant "
     "code on the card. The fund this scheme claims from is not the problem."),
    ("member not found", "MEMBER_NOT_COVERED",
     "The funder has no beneficiary on that membership, so there is nobody to "
     "dispense to against it. Check the membership number and the dependant "
     "code on the card. The fund this scheme claims from is not the problem."),
    # AND GENERATION HEALTH'S OWN WORDING FOR THE SAME THING, which is four
    # words long and names nothing: "Entity does not exist". Observed on all
    # seven of their funds, 24 October 2026.
    #
    # It was reaching the counter as "Nexus refused this request: Entity does
    # not exist", which reads as a rejection of the request rather than an
    # answer about a membership, and leaves a dispenser with nothing to do.
    #
    # That it is the MEMBER and not the request was settled rather than
    # assumed, three ways: a membership number of the right shape that cannot
    # belong to anybody draws the same four words; a real Generation Health
    # membership on the same fund through the same code answers ACTIVE; and a
    # fund code that does not exist draws an entirely different sentence,
    # "Fund with code NOTAFUND not found", which the entry below catches.
    ("entity does not exist", "MEMBER_NOT_COVERED",
     "The funder has no beneficiary on that membership, so there is nobody to "
     "dispense to against it. Check the membership number and the dependant "
     "code on the card. The fund this scheme claims from is not the problem."),
    # Their third wording for it, which arrives on a 200 as an empty dependant
    # list and is answered by `nexus_member.read`. It is caught here as well in
    # case it ever comes back as a rejection instead, and the fragment is the
    # part of the sentence their two spellings share - theirs reads
    # "No beneficary(ies) found for lookup criteria".
    ("found for lookup criteria", "MEMBER_NOT_COVERED",
     "The funder has no beneficiary on that membership, so there is nobody to "
     "dispense to against it. Check the membership number and the dependant "
     "code on the card. The fund this scheme claims from is not the problem."),
    # THE ONE THAT REALLY IS THE FUND CODE, in their own words: "Fund with code
    # NOTAFUND not found", observed 17 October 2026.
    ("fund with code", "VALIDATION_FAILED",
     "Nexus does not know the fund code this claim was sent under. It is "
     "recorded against the funder in this system and can be corrected here, "
     "on the claims routing screen."),
    ("not found", "VALIDATION_FAILED",
     "Nexus does not recognise something this request named, and their "
     "sentence below says which. Nothing at the counter is at fault."),
    # Their claim endpoint's only refusal, whatever the cause. Answering a
    # counter with their sentence alone leaves a dispenser reading "there was a
    # problem" with a patient waiting, so the two things that have to be in
    # place are named - as the things to check, not as a diagnosis, because
    # Nexus has not made one.
    ("problem processing the request", "VALIDATION_FAILED",
     "Nexus refused this claim before reading it, which is what they say when "
     "the pharmacy's AHFoZ provider number has not been enabled for this fund. "
     "Their member lookup names which of the two is missing. Nothing at the "
     "counter can fix either."),
)


def _rejection(body) -> dict | None:
    """Their first message of type R, where their answer carries one."""
    if not isinstance(body, dict):
        return None
    for key in ("messages", "message"):
        block = body.get(key)
        if not isinstance(block, list):
            continue
        for entry in block:
            if isinstance(entry, dict) and str(entry.get("type") or "").upper() == "R":
                return entry
    return None


def _by_their_words(refusal: dict, body: dict | None = None) -> NexusError:
    """One of their rejections, as the nearest thing in the gateway's vocabulary.

    `body` is their whole answer, carried on the error so that what is written
    down afterwards is theirs rather than our one-line reading of it.
    """
    description = str(refusal.get("description") or "").strip()
    code = str(refusal.get("code") or "").strip()
    lower = description.lower()
    for fragment, gateway_code, sentence in REFUSALS:
        if fragment in lower:
            return NexusError(gateway_code,
                              f"{sentence} Nexus said: {description}",
                              answered=True, body=body)
    known = MESSAGES.get(code)
    words = description or (known[1] if known else "") or f"message code {code}"
    return NexusError("VALIDATION_FAILED",
                      f"Nexus refused this request: {words}.",
                      answered=True, body=body)


def _said(body: dict) -> str:
    """The sentence inside a Nexus reply, wherever that reply has put it.

    Their envelope is `{"data": …, "messages": […]}`, their message entries are
    `{"type", "code", "description"}`, and several of their own examples carry
    the explanation in a bare `message` instead. All three are read, because the
    alternative is showing a counter an HTTP status.
    """
    if not isinstance(body, dict):
        return ""
    for key in ("messages", "message"):
        block = body.get(key)
        if isinstance(block, list):
            parts = [str(m.get("description") or m.get("message") or "").strip()
                     if isinstance(m, dict) else str(m).strip()
                     for m in block]
            joined = "; ".join(p for p in parts if p)
            if joined:
                return joined
        elif isinstance(block, str) and block.strip():
            return block.strip()
    for key in ("error_description", "error", "detail", "title"):
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""
