"""The hour after a claim is submitted, kept rather than hoped for.

WHAT THIS IS FOR

A switch that gives a provider one hour to upload the prescription behind a
claim is giving the pharmacy one hour to lose the claim in. NH263 reverse an
undocumented claim automatically when the window shuts and nobody is told: the
medicine has gone out, the receivable is on the books, and the funder owes
nothing. It turns up weeks later as a shortfall with no reason beside it.

So the obligation is written down with its deadline at the moment the claim is
accepted, the upload is attempted straight away, and a row still waiting when
the hour is up says so in words. Nothing here depends on anybody remembering.

ONE UPLOAD PER DOCUMENT, NOT PER CLAIM

Their endpoint takes several files in one form and nothing requires it. A claim
with a prescription and a photographed authorisation sends two uploads, so one
file their virus scanner dislikes does not take the other down with it, and so
a retry retries the file that failed rather than the file that did not.

WHAT IS KEPT AFTERWARDS

The bytes are held until the switch confirms a digest that matches what was
sent, and then dropped: the digest is what answers "you say you sent the
prescription, prove it", and keeping a PDF per claim for ever to say the same
thing grows the table without end. Where their answer carries no digest, or one
that does not match, the bytes stay and the row says why - a document stored at
the funder that is not the document we sent is the one case where having it back
matters.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..models import SwitchDocument
from . import claim_trail, gateway, nexus_documents

log = logging.getLogger("rx5000.claims")

#: How long before a deadline a waiting document is worth shouting about.
#: Borrowed from the Nexus module rather than restated, because it is their
#: window this is measured against.
MARGIN = nexus_documents.MARGIN

#: How many to work in one sweep. A pharmacy sending a few hundred claims a day
#: never reaches this; a backlog after an outage would, and working two hundred
#: and coming back in five minutes beats holding a transaction open over
#: thousands.
BATCH = 200


# ---------------------------------------------------------------------------
# Taking on the obligation
# ---------------------------------------------------------------------------

def owe(db: Session, *, switch_id: str, claim_number: str, file_name: str,
        content: bytes, funder_code: str = "", provider_number: str = "",
        member_number: str = "", suffix: str = "", transaction_number: str = "",
        document_type: str = "", claim_id: int | None = None,
        submitted_at: datetime | None = None,
        commit: bool = True) -> SwitchDocument | None:
    """Record that a switch is owed this document, and by when.

    Returns None where the switch asks for no documents, which is most of them:
    nothing is owed, so nothing is queued.

    NEVER RAISES FOR A DOCUMENT IT CANNOT SEND. A file that is the wrong format
    or too large still leaves the claim facing the same deadline, so the row is
    written in the `unsendable` state carrying the reason, and the caller can
    say so to whoever is holding the file. Raising instead would leave the
    obligation unrecorded, which is the silence this module exists to break.
    """
    adapter = gateway.ADAPTERS.get((switch_id or "").upper())
    if adapter is None or not adapter.DOCUMENT_WINDOW:
        return None

    submitted = submitted_at or datetime.utcnow()
    row = SwitchDocument(
        switch_id=adapter.switch_id,
        transaction_id=(transaction_number or "")[:40],
        claim_id=claim_id,
        claim_number=(claim_number or "")[:40],
        funder_code=(funder_code or "")[:40],
        provider_number=(provider_number or "")[:40],
        member_number=(member_number or "")[:40],
        dependant_suffix=(suffix or "00")[:4],
        document_type=(document_type or nexus_documents.SUPPORTING)[:20],
        file_name=(file_name or "document")[:80],
        byte_count=len(content or b""),
        content=content,
        state="waiting",
        due_at=submitted + adapter.DOCUMENT_WINDOW,
    )

    if not content and not (file_name or "").strip():
        # NOTHING WAS SUPPLIED AT ALL, which is not the same as a file that
        # cannot be sent and must not be reported as one. The claim is facing
        # the same deadline either way, so the obligation is recorded with the
        # consequence spelled out rather than left out because there was
        # nothing to attach.
        row.state = "unsendable"
        row.file_name = ""
        row.last_error = (
            "No supporting document was supplied with this claim, and "
            f"{adapter.switch_id} reverses a claim that is not documented "
            f"within {_window_words(adapter.DOCUMENT_WINDOW)}. Send the "
            "prescription and resubmit, or the claim will not be paid.")
        log.error("Claim %s was submitted with no document at all", claim_number)
    else:
        try:
            name, mime = adapter.check_document(file_name, content)
            row.file_name, row.mime_type = name[:80], mime[:40]
            row.sha256 = nexus_documents.digest(content)
        except gateway.GatewayError as exc:
            row.state = "unsendable"
            row.last_error = exc.detail[:500]
            log.error("Claim %s has no sendable document: %s",
                      claim_number, exc.detail)

    if not (claim_number or "").strip():
        # Without their claim number there is no address to upload to. The row
        # is still written, because the claim is still going to be reversed and
        # the reason has to be somewhere a person can find it.
        row.state = "unsendable"
        row.last_error = ("The switch did not give this claim a number, so there "
                          "is nothing to file the document against.")

    if row.state == "unsendable":
        # Nothing will ever send these bytes, and a file the switch refuses is
        # not evidence of anything. The size and the reason are kept, which is
        # what somebody looking at the row needs.
        row.content = None

    db.add(row)
    # `commit=False` where the caller owns the transaction: a claim queued in
    # the middle of settling a sale must not commit the sale. The row still has
    # an id, so the caller can report where the obligation stands.
    db.commit() if commit else db.flush()

    if row.state == "unsendable":
        # A DOCUMENT REFUSED HERE IS STILL A DOCUMENT THAT DID NOT REACH THEM.
        #
        # The queue row records it, and the queue is not where anybody looks to
        # answer "what passed between us and the funder". Asked from the
        # counter while running their document tests: a file in the wrong
        # format is turned back by this software before any call is made, so
        # there was no row at all and the attempt was invisible on the one
        # screen built to show attempts.
        #
        # NOT_SENT, and that is the honest word: nothing reached a wire, so
        # there is no HTTP status and no answer from anybody. Reported as an
        # error it would read as the funder's refusal, which it is not - we
        # refused it on their behalf, against their published formats, and a
        # pharmacist is entitled to see which of the two happened.
        try:
            gateway.record(
                db, transaction_id=f"DOC-{row.id}-0"[:40],
                kind="document", funder_id=row.funder_code or "",
                switch_id=row.switch_id or "", status="NOT_SENT",
                error_code="VALIDATION_FAILED", http_status=0,
                request={"claim_number": row.claim_number,
                         "transaction_number": row.transaction_id or "",
                         "document": {"file_name": file_name or "",
                                      "bytes": len(content or b""),
                                      "document_type": row.document_type or ""},
                         "due_at": row.due_at},
                response={"said": row.last_error,
                          "refused_by": "this software, before any call"},
                started=time.monotonic(), commit=commit)
        except Exception:                                      # noqa: BLE001
            log.exception("The switch log row for the refused document on "
                          "claim %s could not be written", claim_number)
    return row


def owed_by(switch_id: str) -> timedelta | None:
    """How long that switch gives, for a caller deciding whether to ask at all."""
    adapter = gateway.ADAPTERS.get((switch_id or "").upper())
    return adapter.DOCUMENT_WINDOW if adapter else None


def _window_words(window: timedelta | None) -> str:
    """A deadline in the words somebody would say it in, with no article.

    "one hour", so that it reads both as "within one hour" and as "the one hour
    this switch allows". Two helpers for one phrase is how two screens come to
    describe the same deadline differently.
    """
    if not window:
        return "no stated time"
    minutes = window.total_seconds() / 60.0
    if abs(minutes - 60) < 0.5:
        return "one hour"
    if minutes < 90:
        return f"{minutes:.0f} minutes"
    return f"{minutes / 60.0:.0f} hours"


# ---------------------------------------------------------------------------
# Discharging it
# ---------------------------------------------------------------------------

def _the_funders_transaction(db: Session, row: SwitchDocument) -> str:
    """Their own transaction number for the claim this document belongs to.

    Blank where there is no claim row to read, or where that claim carries no
    capture result - a claim their switch never answered has no number of
    theirs, and the row's own reference is then the only one either side can
    look up.
    """
    if not row.claim_id:
        return ""
    from ..models import Claim

    claim = db.get(Claim, row.claim_id)
    if claim is None or not claim.capture_json:
        return ""
    try:
        said = json.loads(claim.capture_json) or {}
    except ValueError:
        return ""
    return str(said.get("transaction_number") or "").strip()


def deliver(db: Session, row: SwitchDocument, *, now: datetime | None = None) -> bool:
    """One attempt at one document. True where the switch now has it."""
    now = now or datetime.utcnow()
    adapter = gateway.ADAPTERS.get((row.switch_id or "").upper())
    if adapter is None:
        _note(db, row, f"No adapter is registered for {row.switch_id!r}, so this "
                       "document cannot be sent by this software at all.")
        return False
    if row.content is None:
        _note(db, row, "The document itself is no longer held, so there is "
                       "nothing left to send.")
        return False

    # THE NUMBER THE FUNDER FILED THE CLAIM UNDER, READ AGAIN EACH ATTEMPT.
    #
    # NH263 locate a claim by its transaction number, and a row queued before
    # the claim was answered - or queued quoting the gateway's own reference
    # rather than theirs - is refused with "No claim found for
    # transactionNumber=..." every five minutes until the hour shuts. The
    # claim's capture result holds their number; where it does and the row
    # disagrees, the row is wrong and is corrected here rather than retried
    # wrongly. See `script_documents._their_transaction`.
    theirs = _the_funders_transaction(db, row)
    if theirs and theirs != (row.transaction_id or ""):
        log.info("Document %s was quoting %s; the funder filed claim %s under "
                 "%s", row.id, row.transaction_id or "nothing",
                 row.claim_number, theirs)
        row.transaction_id = theirs[:40]

    row.attempts = (row.attempts or 0) + 1
    row.last_attempt_at = now

    claim = {
        "claim_number": row.claim_number,
        "funder_code": row.funder_code,
        "provider_number": row.provider_number,
        "member_number": row.member_number,
        "dependant_suffix": row.dependant_suffix,
        "transaction_number": row.transaction_id,
    }
    document = {
        "file_name": row.file_name,
        "mime_type": row.mime_type,
        "document_type": row.document_type,
        "content": row.content,
        "created_at": row.created_at,
    }

    # WHAT THE SWITCH LOG IS SHOWN, AND WHY IT IS NOT THE FILE.
    #
    # Every other call to a funder leaves a row in the switch log - a claim, a
    # lookup, a fingerprint, an enrolment, a reversal - and this one did not,
    # so a pharmacy asked why uploads were missing from it and was right to.
    # They were never written. The evidence lived only on the SwitchDocument
    # row, which is a queue and reads as one.
    #
    # The bytes are deliberately absent. The log keeps the shape of the call
    # and the digest that identifies the file; a megabyte of PDF per row would
    # fill the column and still answer nothing a digest does not. The digest IS
    # the answer to "you say you sent the prescription, prove it".
    asked = {
        "claim_number": row.claim_number,
        "transaction_number": row.transaction_id or "",
        "funder_code": row.funder_code or "",
        "provider_number": row.provider_number or "",
        "member": {"policy_number": row.member_number or "",
                   "dependent_code": row.dependant_suffix or ""},
        "document": {"file_name": row.file_name or "",
                     "mime_type": row.mime_type or "",
                     "document_type": row.document_type or "",
                     "bytes": len(row.content or b""),
                     "sha256": row.sha256 or ""},
        "attempt": row.attempts,
        "due_at": row.due_at,
    }
    started = time.monotonic()

    def _logged(status: str, response: dict, *, error_code: str = "",
                http_status: int = 0) -> None:
        """One row per attempt, whatever became of it.

        Committed here rather than left to the caller: a refusal is the
        attempt's only trace, and `_note` leaves the queue row dirty for the
        sweep's own commit. An upload nobody can see is the fault this is
        fixing, and losing the row on the failure path would reproduce it for
        exactly the attempts worth reading.

        ITS OWN TRANSACTION ID, AND NOT THE CLAIM'S. `transaction_id` is
        unique on that table and the claim's own row already holds the number
        this document quotes - writing the same value would collide on the
        first upload of every claim, and where it did not collide it would
        overwrite the claim in `funder_calls.for_sale`, which keys what it
        found by transaction id. The claim's number is kept as the funder
        reference, which is what links the two for anybody reading.
        """
        outcome = (response.get("outcomes") or [{}])[0] \
            if isinstance(response, dict) else {}
        try:
            gateway.record(
                db, transaction_id=f"DOC-{row.id}-{row.attempts}"[:40],
                kind="document", funder_id=row.funder_code or "",
                switch_id=row.switch_id or "", status=status,
                error_code=error_code, http_status=http_status,
                request=asked, response=response, started=started,
                switch_ref=str(outcome.get("storage_key") or "")[:60],
                funder_ref=(row.transaction_id or row.claim_number or "")[:60])
        except Exception:                                      # noqa: BLE001
            # The log is evidence, not the act. A failure to write it must not
            # turn a stored document into a failed one.
            log.exception("The switch log row for document %s could not be "
                          "written", row.id)

    try:
        answer = adapter.upload_documents(claim, [document])
    except gateway.GatewayError as exc:
        _logged("REFUSED", {"code": exc.code, "said": exc.detail},
                error_code=exc.code,
                http_status=int(getattr(exc, "http_status", 0) or 0))
        _note(db, row, exc.detail)
        return False
    except Exception as exc:                                   # noqa: BLE001
        # A fault in this software must not stop the sweep: the next row may be
        # a different claim with its own hour running.
        log.exception("The upload for claim %s raised", row.claim_number)
        _logged("FAILED", {"said": f"The upload failed unexpectedly: {exc}"})
        _note(db, row, f"The upload failed unexpectedly: {exc}")
        return False

    if not answer.get("ok"):
        _logged("NOT_STORED", answer)
        _note(db, row, answer.get("said")
              or "The switch did not say the document was stored.")
        return False
    _logged("STORED", answer)

    outcome = (answer.get("outcomes") or [{}])[0]
    theirs = (outcome.get("sha256") or "").lower()
    said = answer.get("said") or ""

    row.state = "uploaded"
    row.uploaded_at = now
    row.storage_key = (outcome.get("storage_key") or "")[:255]
    row.their_sha256 = theirs[:64]
    row.last_error = ""
    # WHAT THEY WROTE ABOUT THE FILE, FOR WHOEVER IS STILL WAITING ON THIS
    # CALL. Their own example answers an upload with four informational
    # messages per file, the virus scan among them, and all of it was read
    # into `said` here and dropped on the floor: `last_error` is cleared on
    # success and there is nowhere else for a sentence to go.
    #
    # NOT A COLUMN, AND NOT PRETENDING TO BE ONE. It lives on the instance for
    # the rest of this request, which is exactly as long as the screen that
    # asked for the upload is waiting for an answer. A document delivered by
    # the retry queue has nobody waiting, and their words for that one are in
    # the switch log under this transaction, where `_logged("STORED", answer)`
    # has just put them.
    row.their_said = said

    if theirs and row.sha256 and theirs != row.sha256:
        # THE DOCUMENT THEY HAVE IS NOT THE DOCUMENT THAT WAS SENT. Still
        # uploaded, because they have accepted something and the claim will not
        # be reversed for want of a document. Said out loud, and the bytes are
        # kept, because this is the one case where producing the original later
        # is the only way to settle what happened.
        said = (f"{said} The funder's digest of what they stored does not match "
                f"what was sent, so the original is kept here.").strip()
        log.error("Claim %s: the funder stored a different document (%s, not %s)",
                  row.claim_number, theirs[:12], (row.sha256 or "")[:12])
    elif theirs:
        row.content = None
    else:
        said = (f"{said} The funder confirmed no digest, so the original is kept "
                f"here.").strip()

    row.said = said[:2000]
    db.commit()

    theirs_said = (getattr(row, "their_said", "") or "").strip()
    if row.claim_id:
        # TWO FACTS, TWO ROWS, AND THE SOURCE SAYS WHICH IS WHICH.
        #
        # This wrote one event, `source="switch"`, carrying the sentence
        # "<file> reached the funder" - which is this software's wording
        # attributed to the switch. The claim trail is what a conformance
        # pack is read out of and what a dispute with a funder is argued
        # from, so a sentence filed under their name has to be theirs.
        #
        # Their own example answers an upload with four informational
        # messages per file, the virus scan among them, and on 5 November
        # 2026 they answered a real one with "Document already attached to
        # claim CLM261100022". None of that reached the claim; what reached
        # it was ours, wearing their attribution.
        #
        # Their section 7 publishes the request and no response, but 9.13
        # publishes a worked one: four informational messages per file -
        # 3200 the claim found, 3565 the virus scan, `apid` the handling
        # number, and 3110 "The document has been successfully uploaded,
        # stored, and linked". That last one is the sentence a conformance
        # pack means by "Document attached successful".
        #
        # NOT ONE OF THE FOUR HAS EVER ARRIVED. Every successful upload to
        # the rehearsal estate - CLM261100022, 25, 28 and 29 - answered with
        # an empty `messages[]`, and the only sentence that platform has ever
        # sent on this endpoint is for a REPEAT: "Document already attached
        # to claim CLM261100029", which their spec does not carry either.
        #
        # So the attachment is proved by their FIELDS and not their prose,
        # and this says exactly that, in our own voice, naming what of it is
        # theirs. `success` and `storageKey` are their statement that the file
        # is stored and linked; the line below used to say only that it had
        # been "sent", which is the weaker fact and not the one being tested.
        proof = "their own storage key" + (" and digest" if theirs else "")
        claim_trail.record(
            db, row.claim_id, "documents_sent", at=now,
            source="us", reference=row.storage_key,
            said=(f"{row.file_name} is attached to the claim. The funder "
                  f"answered success and gave {proof}"
                  + ("." if theirs_said else
                     ", and sent no message with it.")))
        if theirs_said:
            claim_trail.record(db, row.claim_id, "documents_sent", at=now,
                               source="switch", reference=row.storage_key,
                               said=theirs_said)
        db.commit()
    return True


def work(db: Session, *, now: datetime | None = None) -> dict:
    """Send what is due, give up on what is out of time, and say what is close.

    Safe to run as often as the scheduler likes: a row is only ever attempted
    while it is waiting, and the attempt itself is what moves it on.
    """
    now = now or datetime.utcnow()
    rows = (db.query(SwitchDocument)
            .filter(SwitchDocument.state == "waiting")
            .order_by(SwitchDocument.due_at)
            .limit(BATCH).all())

    sent = failed = late = 0
    at_risk: list[SwitchDocument] = []

    for row in rows:
        if row.due_at and now >= row.due_at:
            _out_of_time(db, row, now)
            late += 1
            continue
        if deliver(db, row, now=now):
            sent += 1
            continue
        failed += 1
        if row.due_at and row.due_at - now <= MARGIN:
            at_risk.append(row)

    for row in at_risk:
        # Loud, and while there is still time to do something about it. An
        # upload that fails quietly for fifty-five minutes and then expires is
        # the failure this whole module is here to prevent.
        log.error("Claim %s has %.0f minutes left to be documented and the last "
                  "attempt failed: %s", row.claim_number,
                  (row.due_at - now).total_seconds() / 60.0, row.last_error)

    return {"sent": sent, "failed": failed, "out_of_time": late,
            "at_risk": len(at_risk), "looked_at": len(rows)}


#: WHAT A SWITCH HAS SAID THAT A SECOND ATTEMPT WILL NOT CHANGE.
#:
#: Most upload failures are worth retrying: a timeout, a token that needed
#: minting, a funder's queue being busy. These are not. They are statements
#: about how the far end is set up, and the only thing retrying them buys is
#: the same sentence twelve times an hour until the window shuts - by which
#: point the one person who could have done something about it has gone home.
#:
#: Matched on a fragment because the rest of their message carries a
#: transaction reference that differs every time.
NEVER_CHANGES: list[tuple[str, str]] = [
    # 2 November 2026, BonVie on their rehearsal estate, answering an upload
    # against a claim they had accepted minutes earlier - and whose own NX4001
    # had asked for the prescription to be linked:
    #
    #   "BonVie is not configured to accept Digital Document transactions"
    #
    # Both halves of that are theirs and they contradict each other. Worth
    # raising with NH263; not worth asking again every five minutes.
    # KEPT SHORT ON PURPOSE: `last_error` is 500 characters and their own
    # message is most of it. A sentence that explains the problem and then
    # gets truncated has explained nothing.
    ("not configured to accept digital document",
     "This funder takes no documents through the switch, so there is nothing "
     "to retry. The paper is filed here against the claim."),
]


def _note(db: Session, row: SwitchDocument, said: str) -> None:
    """Record why an attempt did not work.

    The row stays `waiting` so the sweep tries again, unless what came back
    was a statement about the far end that a second attempt cannot alter - see
    `NEVER_CHANGES`. Those stop here and say so while somebody can still act
    on it.
    """
    row.last_error = (said or "")[:500]
    low = (said or "").lower()
    for fragment, sentence in NEVER_CHANGES:
        if fragment in low:
            row.state = "unsendable"
            # THEIRS FIRST, THEN WHAT IT MEANS FOR THIS COUNTER. The reference
            # in their message is what NH263 will ask for, so it is kept whole
            # rather than replaced by a tidier sentence of ours.
            row.last_error = f"{said} — {sentence}"[:500]
            break
    db.commit()


def try_again(db: Session, document_id: int, *,
              now: datetime | None = None) -> dict:
    """One more attempt at a document the hour ran out on, because somebody asked.

    WHY THIS EXISTS. Every document Care Xpress has ever sent NH263 came back
    403 - 43 of them across 38 claims, from the first day on production. The
    cause was a scope the sign-in was never asking for, fixed on 19 November
    2026. Forty-three prescriptions are still held here in full, and until
    this there was no way to offer them again: `work` only ever looks at rows
    that are `waiting`, and the hour had moved all of these to `missed`.

    WHY IT IS NOT AUTOMATIC. Their section 7 says the window shuts after an
    hour and the claim is reversed, so a retry is a question about a claim
    that may no longer exist - and this product cannot tell, because their API
    has no call that reports a claim's state. A person decides, and they are
    told plainly what is and is not known before they do.

    THE RISK IS NOT A DOUBLE CLAIM. This sends the DOCUMENT, not the claim. At
    worst the switch says there is no such claim to attach it to, which is an
    answer worth having: it is the thing nobody can currently find out.

    `deliver` is called directly and deliberately, because it is `work` that
    enforces the deadline and `deliver` that does the sending. Nothing here
    re-opens the window or pretends the row is waiting: the state it moves to
    is whatever their answer earns it.
    """
    now = now or datetime.utcnow()
    row = db.query(SwitchDocument).filter(SwitchDocument.id == document_id).first()
    if row is None:
        return {"sent": False, "said": "There is no such document to send."}
    if row.state == "uploaded":
        return {"sent": True, "state": "uploaded",
                "said": "The funder already has this one."}

    was = row.state
    # The deadline stands as the record of what happened; it is not moved to
    # make this attempt look timely. An honest row says the hour ran out AND
    # that somebody tried anyway.
    sent = deliver(db, row, now=now)
    db.refresh(row)
    if sent:
        log.warning("Claim %s: a document the hour had run out on was accepted "
                    "on a later attempt", row.claim_number)
        if row.claim_id:
            claim_trail.record(db, row.claim_id, "documents_late_accepted",
                               at=now, source="them",
                               said=f"{row.file_name} was accepted after the "
                                    f"window had closed.")
            db.commit()
    elif was == "missed":
        # Put it back where it was. A failed retry must not look like a row
        # that is still working its way through a live deadline.
        row.state = "missed"
        db.commit()
    return {"sent": sent, "state": row.state,
            "attempts": row.attempts or 0,
            "said": row.said or row.last_error or ""}


def _out_of_time(db: Session, row: SwitchDocument, now: datetime) -> None:
    """The window has shut. Say so where somebody will find it."""
    row.state = "missed"
    row.last_error = (
        f"The {_window_words(owed_by(row.switch_id))} this switch allows for "
        f"supporting documents elapsed at {row.due_at:%H:%M on %d %B %Y} after "
        f"{row.attempts or 0} attempt(s). The funder will have reversed this "
        f"claim, so it has to be resubmitted with the document attached. The "
        f"last failure was: {row.last_error or 'nothing was recorded'}")[:500]
    db.commit()
    log.error("Claim %s went undocumented: %s", row.claim_number, row.last_error)
    if row.claim_id:
        claim_trail.record(db, row.claim_id, "documents_late",
                           at=row.due_at or now, source="us",
                           said=row.last_error)
        db.commit()


# ---------------------------------------------------------------------------
# What anybody looking would want to know
# ---------------------------------------------------------------------------

def outstanding(db: Session, *, now: datetime | None = None) -> list[dict]:
    """Every claim whose documents have not got there yet, soonest first."""
    now = now or datetime.utcnow()
    rows = (db.query(SwitchDocument)
            .filter(SwitchDocument.state.in_(("waiting", "unsendable")))
            .order_by(SwitchDocument.due_at).all())
    return [describe(row, now=now) for row in rows]


def unresolved(db: Session, *, since: datetime | None = None,
               now: datetime | None = None) -> list[dict]:
    """Everything that needs a person: out of time, or unsendable, or waiting."""
    now = now or datetime.utcnow()
    query = db.query(SwitchDocument).filter(
        SwitchDocument.state.in_(("waiting", "unsendable", "missed")))
    if since:
        query = query.filter(SwitchDocument.created_at >= since)
    rows = query.order_by(SwitchDocument.due_at).all()
    return [describe(row, now=now) for row in rows]


def describe(row: SwitchDocument, *, now: datetime | None = None) -> dict:
    """One obligation, in the shape a screen or an API answer reads.

    Public because the caller that submitted the claim is told where its
    document stands in the claim's own answer, and two descriptions of one row
    is how two screens come to disagree about a deadline.
    """
    now = now or datetime.utcnow()
    left = (row.due_at - now).total_seconds() / 60.0 if row.due_at else None
    return {
        "id": row.id,
        "switch_id": row.switch_id,
        "claim_number": row.claim_number,
        "transaction_id": row.transaction_id,
        "file_name": row.file_name,
        "state": row.state,
        "attempts": row.attempts or 0,
        "due_at": row.due_at,
        # Minutes, and negative where the window has already shut. Not a dash:
        # a screen showing this needs to be able to say "eleven minutes left"
        # or "forty minutes ago" in words.
        "minutes_left": round(left, 1) if left is not None else None,
        "said": row.said or row.last_error or "",
        "storage_key": row.storage_key,
    }


def run() -> str:
    """The scheduled sweep, one pharmacy at a time.

    Per pharmacy rather than unscoped because these rows belong to one shop and
    the trail written beside them does too: worked with no pharmacy in force,
    the query finds nothing and reports, truthfully and uselessly, that there
    is nothing waiting.
    """
    from ..database import job_session
    from . import scheduler

    db = job_session()
    totals = {"sent": 0, "failed": 0, "out_of_time": 0, "at_risk": 0}
    try:
        for _ in scheduler.each_pharmacy(db):
            done = work(db)
            for key in totals:
                totals[key] += done[key]
        if not any(totals.values()):
            return "nothing was waiting for a document"
        return (f"{totals['sent']} document(s) uploaded, {totals['failed']} "
                f"attempt(s) failed, {totals['at_risk']} close to the deadline, "
                f"{totals['out_of_time']} out of time")
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The supporting-document sweep did not finish")
        return f"the supporting-document sweep failed: {exc}"
    finally:
        db.close()
