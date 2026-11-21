"""Reading the words off a photograph of a prescription.

ONE SIGNED POST, NOT A CLIENT LIBRARY

`google-cloud-vision` is not installed and is not wanted: the whole of this is
one authenticated `POST` to `images:annotate`, and `google.oauth2` plus
`requests` - both already here - do it. Fewer dependencies, and one less thing
between a photograph and an answer, which is what "fast" is actually made of.

DOCUMENT_TEXT_DETECTION, NOT TEXT_DETECTION

The dense-document model. It keeps blocks, paragraphs and words with their
boxes, which is what lets a line of a prescription stay a line - and a
prescription IS lines: a medicine, then its dose underneath it, then the next
medicine. `TEXT_DETECTION` returns the same words with the layout dissolved,
and a dose that has floated away from its medicine is worse than no dose.

THE TOKEN IS CACHED

Minting one takes about a second, against a round trip of about the same, so
minting one per capture would double the wait for nothing: the credential is
good for an hour. Cached in the process and re-minted a minute before it
expires, because a token that expires mid-flight fails the capture a dispenser
is standing in front of.

WHAT IT NEVER DOES

Raise somebody else's exception. A photograph that could not be read is an
ordinary outcome at a counter - a thumb over the lens, a script in a plastic
sleeve under a strip light - and the station has to say so in words rather
than show a stack trace. So every failure in here arrives as `Unreadable`
carrying a sentence a pharmacist can act on.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import threading
import time

#: NOT A PLAIN IMPORT, AND THIS TOOK THE WHOLE API DOWN TO LEARN.
#:
#: `import requests` at module scope, with `requests` not in
#: requirements.txt, is a `ModuleNotFoundError` inside
#: `routers/captures_router` inside `main.py` - so uvicorn could not load the
#: application at all and every till, claim and report answered nothing. It
#: worked on the machine it was written on, which has `requests` by way of
#: something else, and the hosted deployment installs requirements.txt and
#: nothing more. Same shape as the undeclared `openpyxl` below it in that
#: file, and worse: that one broke a download, this one broke the pharmacy.
#:
#: Declared in requirements.txt now. Guarded here as well, because the
#: declaration is what makes it work and the guard is what stops a missing
#: optional library ever being able to stop a dispensing again. Reading a
#: photograph is a convenience on top of typing a script in; it may fail, and
#: it may not take the product with it.
try:
    import requests
except ModuleNotFoundError:                                    # pragma: no cover
    requests = None

log = logging.getLogger(__name__)

ENDPOINT = "https://vision.googleapis.com/v1/images:annotate"
SCOPE = ["https://www.googleapis.com/auth/cloud-platform"]

#: How long to wait for Google. Generous against a slow link and short enough
#: that a dispenser is told something rather than left watching a skeleton:
#: the measured round trip is about a second.
TIMEOUT_SECONDS = 25

#: Re-mint a token this long before it actually expires.
TOKEN_MARGIN_SECONDS = 60


class Unreadable(Exception):
    """This photograph produced no usable text, and here is why in words."""


_lock = threading.Lock()
_creds = None


def configured() -> bool:
    """Whether a credential is on disk to read with.

    Checked before a capture is accepted, so a deployment with no key says so
    at the counter instead of quietly taking photographs that can never be
    read.
    """
    if requests is None:
        # Says no rather than offering a shutter that cannot work. The phone
        # reads this as "this pharmacy cannot read photographs" and stays the
        # barcode scanner it always was.
        log.warning("`requests` is not installed, so photographs cannot be "
                    "read on this deployment")
        return False
    path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    return bool(path) and os.path.exists(path)


def _token() -> str:
    """A live access token, minted at most once an hour per process."""
    global _creds
    if requests is None:
        raise Unreadable(
            "This deployment cannot reach Google, so a photograph cannot be "
            "read. Type the script in.")
    path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if not path:
        raise Unreadable(
            "This pharmacy has no Google credential set up, so a photograph "
            "cannot be read yet.")
    if not os.path.exists(path):
        raise Unreadable(
            "The Google credential this deployment points at is not on disk, "
            "so a photograph cannot be read.")
    with _lock:
        if _creds is None:
            try:
                from google.oauth2 import service_account
                _creds = service_account.Credentials.from_service_account_file(
                    path, scopes=SCOPE)
            except Exception as exc:                           # noqa: BLE001
                raise Unreadable(
                    "The Google credential could not be loaded, so a "
                    "photograph cannot be read.") from exc
        expiry = getattr(_creds, "expiry", None)
        stale = (not getattr(_creds, "token", None)
                 or expiry is None
                 or (expiry.timestamp() - time.time()) < TOKEN_MARGIN_SECONDS)
        if stale:
            try:
                # Inside the try with the refresh it enables: a missing
                # `google-auth` is the same event as a credential Google will
                # not accept, and both are a photograph that cannot be read -
                # never a traceback out of a background task.
                from google.auth.transport.requests import Request
                _creds.refresh(Request())
            except Exception as exc:                            # noqa: BLE001
                raise Unreadable(
                    "Google would not accept this pharmacy's credential, so "
                    "the photograph could not be read.") from exc
        return _creds.token


def _why(status: int, body: str) -> str:
    """Google's refusal, in a sentence somebody at a counter can act on.

    The raw body is a nested JSON error with a reason code a pharmacist has no
    use for. Two are worth naming on sight, because they are the two that
    happen to an installation that was working yesterday: billing, and a key
    that has been withdrawn.
    """
    if "BILLING_DISABLED" in body or "billing" in body.lower():
        return ("Google has not enabled billing for this project, so it will "
                "not read images yet. Nothing is wrong with the photograph.")
    if status in (401, 403):
        return ("Google refused this pharmacy's credential, so the photograph "
                "could not be read.")
    if status == 429:
        return ("Google is rate limiting this project. Try the photograph "
                "again in a moment.")
    return (f"Google could not read the photograph (HTTP {status}). Try "
            "again, or type the script in.")


def read(content: bytes, *, language: str = "en") -> tuple[str, int]:
    """The text on this image, and how many milliseconds it took.

    The timing comes back rather than only going to the log, because the claim
    this whole feature rests on - that a dispenser waits about two seconds -
    is one somebody should be able to check against real scripts on a real
    link rather than take on trust.
    """
    if not content:
        raise Unreadable("There is no image to read.")
    token = _token()
    body = {"requests": [{
        "image": {"content": base64.b64encode(content).decode()},
        "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
        "imageContext": {"languageHints": [language]},
    }]}
    began = time.monotonic()
    try:
        answered = requests.post(
            ENDPOINT,
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json"},
            data=json.dumps(body), timeout=TIMEOUT_SECONDS)
    except requests.Timeout as exc:
        raise Unreadable(
            "Google did not answer in time, so the photograph was not read. "
            "Try again.") from exc
    except requests.RequestException as exc:
        raise Unreadable(
            "This machine could not reach Google, so the photograph was not "
            "read.") from exc
    took = int((time.monotonic() - began) * 1000)

    if answered.status_code != 200:
        why = _why(answered.status_code, answered.text[:2000])
        log.warning("Vision refused a capture: HTTP %s %s",
                    answered.status_code, answered.text[:400])
        raise Unreadable(why)

    try:
        said = answered.json()["responses"][0]
    except Exception as exc:                                   # noqa: BLE001
        raise Unreadable(
            "Google answered with something this version does not "
            "understand, so the photograph was not read.") from exc
    if said.get("error"):
        log.warning("Vision returned an error for a capture: %s",
                    json.dumps(said["error"])[:400])
        raise Unreadable(
            "Google could not read this photograph. Try it again in better "
            "light, or type the script in.")

    text = ((said.get("fullTextAnnotation") or {}).get("text") or "").strip()
    if not text:
        raise Unreadable(
            "No words could be found on that photograph. Hold the script flat "
            "and fill the frame, then capture it again.")
    return text, took
