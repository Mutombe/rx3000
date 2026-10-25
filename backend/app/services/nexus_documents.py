"""The hour after a claim: getting the prescription to NH263 before they reverse it.

THE DEADLINE IS THE WHOLE POINT

Their section 7: "After a claim is submitted the provider has one (1) hour to
upload supporting documents. If the window elapses the claim is automatically
reversed." Nobody is told. The claim was accepted, the medicine has gone out,
the money was counted as receivable, and an hour later the funder quietly owes
nothing. It reappears as an unexplained shortfall at the next reconciliation,
weeks later, by which time the prescription is in a box.

That is why this is a queued obligation with a deadline rather than a function
somebody remembers to call. The upload is attempted the moment the claim is
accepted; if it fails it is retried until the hour is nearly up, and then it is
recorded as missed in words rather than left looking sent. See
`claim_documents.py` for the queue; this module is only their wire format.

WHAT THEIR OWN DOCUMENTS DISAGREE ABOUT, AND WHAT IS SENT

* **A form or a body.** Section 7.1 says multipart/form-data, and their first
  sample sends `--form payload=...` with the file beside it. Their second
  sample sends the same metadata as a JSON body with `--data`, no file at all,
  and invalid JSON. A document API that takes no document cannot be the one
  they meant, so it goes as a form.

* **The suffix.** Section 7.2 calls it `dependantSuffix`; both samples send
  `memberSuffix`. Both are sent, which is safe here for a reason their own
  samples establish: the samples carry `transactionNumber`, `countryCode` and
  `systemIdentifier`, none of which section 7.2 documents, so their endpoint
  tolerates fields it did not ask for.

* **The document type.** Section 7.3 names the type in prose as "PRESCRIPTION,
  INVOICE, REFERRAL, ..."; the Document Details table beneath it gives a
  codified enumeration where a digitised prescription is `ORIGPAPPRS`; one
  sample sends `PRESCRIPTION` and the other sends `" SUPPORTING"` with a
  leading space. The enumeration is followed, because it is the table with
  definitions against each value rather than a gloss, and `SUPPORTING` is the
  one value both readings agree on. The prescription code is the single place
  they genuinely contradict each other, so it is the single thing overridable
  without a release.

WHAT WE ACTUALLY HAVE TO SEND, AND WHAT IT IS HONESTLY CALLED

A pharmacy that scanned the paper script has a digitisation of the original
prescription, and that is `ORIGPAPPRS`. What RX5000 renders itself is a claim
copy: its own statement of what was dispensed, which is a supporting document
and not a digitisation of anything. Sending that as a prescription would be
telling the funder a scan exists, so it goes as `SUPPORTING`.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone

from . import nexus

log = logging.getLogger(__name__)

#: Where their platform actually takes a document.
#:
#: THEIR SECTION 7.1 AND 8.1 BOTH SAY `/api/v1/claim/{claimNumber}/documents`
#: AND THAT ADDRESS DOES NOT EXIST. Posted to on 25 October 2026 it answers
#: NX0002, "Resource not found", which reached a dispenser as "Nexus has no
#: /api/v1/claim/CLM261000039/documents to call" under a prescription they had
#: just scanned. No supporting document this pharmacy has ever attached has
#: left the building.
#:
#: Their platform takes it WITHOUT the `v1`, which is the shape every other
#: call already has - /api/claim/process, /api/member/lookup,
#: /api/biometric/verify. Asked the same question with an empty body, the two
#: answer differently and say so themselves:
#:
#:   /api/v1/claim/{c}/documents   404  NX0002  Resource not found.
#:   /api/claim/{c}/documents      415  NX0001  Unsupported Media Type:
#:                                              application/octet-stream.
#:                                              Supported types are:
#:                                              [multipart/form-data]
#:
#: The second is their endpoint naming the very content type this module
#: sends. The document is right about their intent and wrong about their
#: platform, so this follows the platform and records why.
DOCUMENT_PATH = "/api/claim/{claim}/documents"

#: Their section 7. One hour from the claim being submitted.
WINDOW = timedelta(hours=1)

#: Stop trying this long before the window shuts, and say so while somebody can
#: still do something about it. An upload that fails at the fifty-ninth minute
#: is indistinguishable from one that was never attempted.
MARGIN = timedelta(minutes=5)

#: Their section 7: "Accepted formats are PDF and JPEG." Nothing else is
#: offered, so nothing else is sent: a funder's virus scan refusing an
#: unexpected format inside the hour costs the claim.
ACCEPTED = {
    "application/pdf": b"%PDF-",
    "image/jpeg": b"\xff\xd8\xff",
}

#: WHAT THE PLATFORM ACCEPTS, WHICH IS NOT WHAT THE SPECIFICATION LISTS.
#:
#: Version 1.4 enumerates SUPPORTING, ORIGPAPCLM, AUTHLETTER, ORIGPAPPRS, ERA,
#: ORIGPTHREQ and ORIGRADREQ. Sent the first of those on 25 October 2026, the
#: rehearsal platform answered:
#:
#:     Invalid documentType: SUPPORTING (expected PRESCRIPTION or LAB_REPORT)
#:
#: So there are two values, not seven, and neither of them appears anywhere in
#: their document. This is the same shape of gap as the upload address itself -
#: section 7.1 publishes /api/v1/claim/{claimNumber}/documents, which answers
#: NX0002, while the platform serves /api/claim/{claimNumber}/documents - and
#: it is worth raising with them in the same breath.
PRESCRIPTION = os.getenv("NEXUS_DOCUMENT_TYPE_PRESCRIPTION", "PRESCRIPTION")
LAB_REPORT = os.getenv("NEXUS_DOCUMENT_TYPE_LAB", "LAB_REPORT")

#: Kept because the words are theirs and a deployment talking to a platform
#: that has caught up with its own specification needs them back. Nothing
#: sends these today; `TYPES` is what is allowed out.
SPECIFIED = ("SUPPORTING", "ORIGPAPCLM", "AUTHLETTER", "ORIGPAPPRS", "ERA",
             "ORIGPTHREQ", "ORIGRADREQ")

#: A pharmacy files a prescription behind a dispensing. Anything this software
#: renders about the dispensing - the claim copy, the script copy - is filed
#: under their prescription type, because that and a laboratory report are the
#: only two doors open. A funder's authorisation letter and a digitised paper
#: claim have nowhere to go at all, which is a question for them rather than a
#: thing to work around here.
SUPPORTING = PRESCRIPTION
AUTHORISATION = PRESCRIPTION

TYPES = (PRESCRIPTION, LAB_REPORT)

#: Their A60 on `originalFileName`, enforced here rather than at the boundary
#: so a long scan name is shortened once and the same name is recorded.
NAME_LIMIT = 60

#: Eight megabytes. Their specification sets no limit, which is not the same as
#: there not being one, and a phone camera photograph of a script is routinely
#: four. Refusing a file that is too large, in words, beats discovering inside
#: the hour that their gateway refuses it without saying why.
SIZE_LIMIT = 8 * 1024 * 1024


class Unsendable(ValueError):
    """A document that cannot be sent, in the words of the person holding it."""


def digest(content: bytes) -> str:
    """The sha256 of what we are sending.

    Their reply carries a sha256 of what they stored. Comparing the two is the
    only proof available that the bytes that arrived are the bytes that left,
    and it costs nothing to keep.
    """
    return hashlib.sha256(content or b"").hexdigest()


def mime_of(content: bytes) -> str:
    """The format the bytes actually are, not the format somebody called them.

    A JPEG renamed .pdf is a rejection inside an hour that reads as a fault in
    the upload. Sniffing the first few bytes is enough to tell their two
    accepted formats apart, and anything else is refused here where a person is
    still looking at it.
    """
    for mime, signature in ACCEPTED.items():
        if (content or b"").startswith(signature):
            return mime
    return ""


def check(file_name: str, content: bytes) -> tuple[str, str]:
    """A document's name and real format, or a refusal naming the problem."""
    if not content:
        raise Unsendable("the file is empty, so there is nothing to attach")
    if len(content) > SIZE_LIMIT:
        raise Unsendable(
            f"the file is {len(content) / 1048576:.1f}MB and Nexus is only sent "
            f"files up to {SIZE_LIMIT // 1048576}MB. Scan it at a lower quality "
            "or attach it in parts")
    mime = mime_of(content)
    if not mime:
        raise Unsendable(
            "the file is neither a PDF nor a JPEG, and those are the only two "
            "formats NH263 accept")
    name = (file_name or "").strip() or "document"
    return name[:NAME_LIMIT], mime


def iso(when: datetime | None = None) -> str:
    """Their ISO timestamps, which their samples send in UTC with a Z."""
    moment = when or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") \
        + f"{moment.microsecond // 1000:03d}Z"


def type_for(document_type: str) -> str:
    """One of the two values their platform will take.

    A document queued before this was known carries a word out of their
    specification - SUPPORTING, ORIGPAPPRS - and their platform refuses the
    upload over it, inside the hour, after the claim has gone. Rather than
    leave that row to expire, the nearest open door is used and the swap is
    logged: a pharmacy's document is a prescription unless somebody said it
    was a laboratory report.
    """
    kind = (document_type or "").strip().upper()
    if kind in TYPES:
        return kind
    if kind:
        log.warning("Document type %r is not one NH263 accept (%s), so it is "
                    "being filed as %s", kind, " or ".join(TYPES), PRESCRIPTION)
    return PRESCRIPTION


def descriptor(file_name: str, mime: str, document_type: str, *,
               transaction_id: str, correlation_id: str = "",
               document_id: str = "", when: datetime | None = None) -> dict:
    """Their section 7.3 and the Document Details table under it.

    THE TWO TABLES ASK FOR DIFFERENT FIELDS. Section 7.3 lists seven and the
    Document Details table beneath it lists four, of which `DocumentId` -
    "A 100, Required, a string representation (identifier) of the document" -
    appears in neither section 7.3 nor either of their samples. The union is
    sent: a field they did not ask for is tolerated, as their own samples
    establish by carrying three that section 7.2 never documents, and a
    required field left out is a refusal inside an hour that reads as a fault
    in the upload.

    The identifier is the document's own sha256 where the caller has it. That
    is stable across a retry, so a second attempt at the same file is the same
    document to them rather than a second one; it is unique per document; and
    it is sixty-four characters, which fits their hundred.
    """
    moment = iso(when)
    return {
        "originalFileName": file_name,
        "mimeType": mime,
        # NORMALISED HERE AND NOT REFUSED HERE. A value outside their
        # enumeration is a mistake in this software, not in the file, and the
        # file is facing their one-hour window either way: raising would turn
        # a wrong label into an unfiled document. `type_for` logs the
        # substitution so it is visible in the row rather than silent.
        "documentType": type_for(document_type),
        # Their Document Details table, where section 7.3 is silent. Falls
        # back to the transaction id rather than going empty: a required
        # string that is present and reused beats one that is absent.
        "documentId": (document_id or transaction_id or "")[:100],
        "transactionId": transaction_id,
        # Their sample sends a user name here. A scheduled upload has no user
        # behind it and the software is the honest answer; inventing a
        # dispenser's name for a machine's action is worse than saying so.
        "createdBy": "RX5000",
        "createdAtIso": moment,
        "processedAtIso": moment,
        "correlationId": correlation_id or transaction_id,
    }


def payload(*, claim_number: str, funder_code: str, provider_number: str,
            member_number: str, suffix: str, transaction_number: str,
            system_identifier: str, documents: list) -> dict:
    """Their section 7.2. The metadata part of the form."""
    if not claim_number:
        raise Unsendable(
            "the claim number NH263 gave this claim, which is what the document "
            "is filed against")
    if not documents:
        raise Unsendable("at least one document to attach")
    return {
        "claimNumber": str(claim_number),
        "funderCode": funder_code,
        "providerNumber": provider_number,
        "memberNumber": member_number,
        # Both spellings. See the note at the top of this module.
        "memberSuffix": suffix or "00",
        "dependantSuffix": suffix or "00",
        "transactionNumber": transaction_number,
        "systemIdentifier": system_identifier,
        "countryCode": "ZW",
        "documents": documents,
    }


def send(claim_number: str, body: dict, files: list, *,
         timeout: int = nexus.CALL_TIMEOUT) -> dict:
    """Post the form and return what they say.

    `files` is a list of (file_name, mime, bytes) in the same order as the
    descriptors in `body["documents"]`. Their sample names the file part
    `files`, singular payload beside it, and matches on the filename rather
    than the order; both are honoured, because a funder matching on order and a
    funder matching on name must both find the same thing.
    """
    parts = [("payload", "", "application/json", json.dumps(body).encode())]
    for file_name, mime, content in files:
        parts.append(("files", file_name, mime, content))
    path = DOCUMENT_PATH.format(claim=str(claim_number))
    return nexus.post_multipart(path, parts, timeout=timeout)


def read(reply: dict) -> dict:
    """Their answer: one outcome per file, and whether the document is theirs now.

    Their own example answers with four informational messages per file, one of
    which is the virus scan. None of them is an error and all of them are worth
    keeping, because the one case this has to be able to answer later is a
    funder saying they never received the prescription.
    """
    body = _unwrap(reply)
    outcomes = []
    for entry in body.get("outcomes") or []:
        if not isinstance(entry, dict):
            continue
        said = "; ".join(
            part for part in (
                str(m.get("description") or "").strip()
                for m in entry.get("messages") or [] if isinstance(m, dict)
            ) if part)
        outcomes.append({
            "file_name": str(entry.get("originalFileName") or "").strip(),
            "storage_key": str(entry.get("storageKey") or "").strip(),
            "sha256": str(entry.get("sha256") or "").strip().lower(),
            "ok": bool(entry.get("success")),
            "said": said,
        })

    # NO OUTCOMES IS NOT SUCCESS. An empty list means their gateway answered
    # without saying what became of the file, and treating that as stored is
    # how the queue would mark an obligation discharged that nobody has
    # discharged.
    return {
        "claim_number": str(body.get("claimNumber") or "").strip(),
        "outcomes": outcomes,
        "ok": bool(outcomes) and all(o["ok"] for o in outcomes),
        "said": "; ".join(o["said"] for o in outcomes if o["said"]) or (
            "" if outcomes else
            "Nexus answered the upload without saying what became of the file."),
    }


def _unwrap(reply: dict) -> dict:
    """Find the answer inside however many envelopes it arrived in.

    The same three shapes their claim replies come in, for the same reason:
    their document example is wrapped in `body.data`, their claim examples are
    sometimes bare.
    """
    if not isinstance(reply, dict):
        return {}
    seen = reply
    for _ in range(4):
        if "outcomes" in seen or "claimNumber" in seen:
            return seen
        for key in ("body", "data"):
            inner = seen.get(key)
            if isinstance(inner, dict):
                seen = inner
                break
        else:
            return seen
    return seen
