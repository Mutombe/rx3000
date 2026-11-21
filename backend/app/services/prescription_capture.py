"""A photograph taken at the counter, from the shutter to the console.

WHAT THIS MODULE OWNS

The life of a capture. The phone hands it bytes; this keeps them, tells the
counter to go and wait, reads the paper, and leaves a proposal on the row for
the station to pick up. Four small steps, each of which can fail on its own
without taking the others down.

WHY THE READING IS NOT DONE IN THE PHONE'S REQUEST

Because the screen that matters is not the phone's. The dispenser is looking at
a desktop, and the thing they want is for it to go to the dispensing console
and start waiting - immediately, while the reading is still happening. If the
reading happened inside the upload, the phone would hold a connection for two
seconds and the counter would learn nothing until the end of it.

So the row is created in `reading`, the counter is told at once, and the
reading happens behind the response. The station polls the capture until it
stops saying `reading`, which is what its skeletons are standing in for.

WHY THE POLL AND NOT A SECOND STREAM FRAME

The counter is already holding one SSE stream and that stream exists to say
"a phone sent something". It says so. What came back from the reading is a
record with a state, and a record is fetched. One frame type, one GET, and no
new transport for a two second wait.

WHAT A CAPTURE NEVER DOES

Write to a script, a patient or a claim. It is a proposal sitting beside the
console, and the only thing that turns it into a dispensing is a pharmacist
pressing something. `state` goes to `used` when they do, which is bookkeeping
after the fact, not the act itself.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..models import PrescriptionCapture, ScannerLink, ScriptDocument
from ..tenancy import set_current_pharmacy
from . import ocr_vision, prescription_read, script_documents

log = logging.getLogger(__name__)

#: A capture older than this is not what anybody at the counter is waiting
#: for. Used when the station asks "is there a capture for me" without an id.
RECENT_MINUTES = 20

#: Longest a reading may claim to still be going. Past it the station is told
#: it failed rather than left on skeletons for ever - a process restarted
#: mid-read leaves a row saying `reading` that nothing will ever finish.
STUCK_SECONDS = 90


def _the_same_photograph(db: Session, link: ScannerLink,
                         digest: str) -> PrescriptionCapture | None:
    """A capture on this pairing holding these exact bytes, still open.

    THE SAME PHOTOGRAPH SENT TWICE IS ONE PHOTOGRAPH, and it happens for
    ordinary reasons: a thumb on the button twice, a send that looked like it
    failed on a bad line and was pressed again. Left alone it opened two
    captures, kept the image twice, and sent the counter to the console twice
    - the second arriving as an offer on a console the first one had just
    filled, which reads as a second script for the same patient.

    Matched on the digest `script_documents` already records, so this is the
    same bytes and not a guess. TWO SEPARATE PHOTOGRAPHS OF THE SAME SHEET
    ARE NOT CAUGHT HERE AND MUST NOT BE: a patient can bring two scripts for
    the same medicine on the same day, and the console's own duplicate check
    is what stops the lines being added twice.

    A capture already `used` or `discarded` is not reused - the dispenser has
    finished with it, and photographing the same sheet again after that is
    somebody asking for it back.
    """
    if not digest:
        return None
    since = datetime.utcnow() - timedelta(minutes=RECENT_MINUTES)
    return (db.query(PrescriptionCapture)
            .join(ScriptDocument,
                  PrescriptionCapture.document_id == ScriptDocument.id)
            .filter(PrescriptionCapture.link_id == link.id,
                    PrescriptionCapture.taken_at >= since,
                    PrescriptionCapture.state.in_(("reading", "read")),
                    ScriptDocument.sha256 == digest)
            .order_by(PrescriptionCapture.id.desc())
            .first())


def take(db: Session, link: ScannerLink, *, content: bytes,
         file_name: str = "", mime_type: str = "") -> PrescriptionCapture:
    """Keep this photograph and open a capture for it.

    The bytes go through `script_documents.take`, which is where every other
    photograph of paper in this product lives: it enforces the size limit,
    records the digest, and already knows how to be sent to a funder. A second
    home for images would be a second place for the pharmacy's own record of
    the paper to go missing from.
    """
    # THE PHARMACY IS SET HERE, FROM THE PAIRING, AND IT HAS TO BE.
    #
    # There is no signed-in user on the phone's side of this, so nothing has
    # put a tenant in force: `TenancyMiddleware` reads it off a bearer token
    # and the phone holds none. `_paired` does call `set_current_pharmacy`,
    # and that is not enough - a dependency and a sync handler are run in
    # different threadpool threads, so the context variable the dependency
    # set is not the one this code reads. See the audit row whose tenant came
    # from ordering by accident; it is the same mechanism.
    #
    # Left alone, `script_documents.take` wrote the photograph with no
    # pharmacy at all, which makes it invisible to the counter that took it -
    # the fault that hid 1,081 stock findings - and the background reading
    # then could not find its own capture.
    set_current_pharmacy(link.pharmacy_id)
    # Before anything is written, because the answer may be that this
    # photograph is already here. Same digest `script_documents` computes.
    again = _the_same_photograph(db, link,
                                 hashlib.sha256(content).hexdigest())
    if again is not None:
        log.info("Capture %s was sent again and was not opened twice",
                 again.id)
        return again
    stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    document = script_documents.take(
        db, content=content,
        file_name=(file_name or f"script-{stamp}.jpg")[:200],
        mime_type=mime_type, kind="prescription",
        note="Photographed at the counter with the paired phone.")
    if document.pharmacy_id is None:
        document.pharmacy_id = link.pharmacy_id
        db.commit()
    row = PrescriptionCapture(
        # THE OBJECT, NOT THE ID. The tenant stamp inherits a capture's
        # pharmacy from the pairing it hangs off, and it does that by reading
        # the `link` RELATIONSHIP - so `link_id=link.id` alone leaves it with
        # nothing to inherit from and the row lands unstamped.
        link=link,
        pharmacy_id=link.pharmacy_id,
        document_id=document.id,
        state="reading",
        taken_at=datetime.utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _finish(db: Session, row: PrescriptionCapture, *, state: str,
            ocr_text: str = "", parsed: dict | None = None,
            patient_id: int | None = None, read_ms: int | None = None,
            error: str = "") -> None:
    row.state = state
    row.ocr_text = (ocr_text or "")[:20000]
    row.parsed_json = json.dumps(parsed) if parsed else ""
    row.patient_id = patient_id
    row.read_ms = read_ms
    row.error = (error or "")[:300]
    db.commit()


def read(db: Session, row: PrescriptionCapture) -> PrescriptionCapture:
    """Read the paper and leave the proposal on the row.

    Every failure lands on the row in words. A capture that could not be read
    is an ordinary thing at a counter - a thumb over the lens, a script in a
    plastic sleeve under a strip light - and the dispenser needs to be told
    which of "still going", "could not read it" and "read it, here it is" they
    are looking at. Two of those three look identical on a screen that only
    has skeletons.
    """
    document = db.get(ScriptDocument, row.document_id) if row.document_id else None
    if document is None or not document.content:
        _finish(db, row, state="unreadable",
                error="The photograph was not kept, so there is nothing to "
                      "read. Capture it again.")
        return row

    began = time.monotonic()
    try:
        text, vision_ms = ocr_vision.read(document.content)
    except ocr_vision.Unreadable as exc:
        _finish(db, row, state="unreadable", error=str(exc),
                read_ms=int((time.monotonic() - began) * 1000))
        return row
    except Exception as exc:                                   # noqa: BLE001
        log.exception("A capture's reading failed in an unexpected way")
        _finish(db, row, state="unreadable",
                error="Something went wrong reading the photograph. Capture "
                      "it again, or type the script in.",
                read_ms=int((time.monotonic() - began) * 1000))
        return row

    try:
        parsed = prescription_read.parse(db, text)
    except Exception as exc:                                   # noqa: BLE001
        # `parse` promises not to raise, so this is belt and braces - but the
        # belt matters: the words were read, and losing them because the
        # sorting failed would throw away the part that worked.
        log.exception("A capture's parse raised despite promising not to")
        parsed = {"patient": {}, "prescriber": {}, "lines": [],
                  "trouble": "The words on this script were read, but they "
                             "could not be sorted into fields. Check them "
                             "against the picture."}

    took = int((time.monotonic() - began) * 1000)
    patient_id = ((parsed.get("patient") or {}).get("id")) or None
    # The document now knows who it is about, which is what makes it findable
    # beside the patient's other paper before any script exists.
    if patient_id and document.patient_id is None:
        document.patient_id = patient_id
    _finish(db, row, state="read", ocr_text=text, parsed=parsed,
            patient_id=patient_id, read_ms=took,
            error=(parsed.get("trouble") or ""))
    log.info("Capture %s read in %sms (vision %sms, %s line(s))",
             row.id, took, vision_ms, len(parsed.get("lines") or []))
    return row


def read_in_background(capture_id: int, pharmacy_id: int | None) -> None:
    """The reading, on its own session, for a caller that has already replied.

    ITS OWN SESSION, AND THE TENANT SET BY HAND.

    The request's session is handed back to the pool when the handler returns,
    and this runs after that. `job_session` carries the same stamps a request
    session does; the pharmacy is set explicitly rather than inherited, because
    a background task is not guaranteed to be run in the context that queued
    it - and a capture written with no pharmacy is invisible to the counter
    that took it, which is exactly the fault that hid 1,081 stock findings.
    """
    from ..database import job_session
    db = job_session()
    try:
        set_current_pharmacy(pharmacy_id)
        row = db.get(PrescriptionCapture, capture_id)
        if row is None:
            log.warning("Capture %s vanished before it could be read",
                        capture_id)
            return
        # A ROW THAT HAS ALREADY BEEN READ IS NOT READ AGAIN.
        #
        # The phone's endpoint queues this for whatever `take` handed back,
        # and `take` now hands back the existing capture when the same
        # photograph arrives twice. Re-reading it would spend a second Vision
        # call to overwrite a finished answer with the same one - and would
        # put a console that is already showing the proposal back onto
        # skeletons.
        if (row.state or "reading") != "reading":
            log.info("Capture %s was already %s, so it was not read again",
                     capture_id, row.state)
            return
        read(db, row)
    except Exception:                                          # noqa: BLE001
        log.exception("A capture could not be read in the background")
        try:
            if not db.is_active:
                db.rollback()
            row = db.get(PrescriptionCapture, capture_id)
            if row is not None and row.state == "reading":
                row.state = "unreadable"
                row.error = ("Something went wrong reading the photograph. "
                             "Capture it again, or type the script in.")
                db.commit()
        except Exception:                                      # noqa: BLE001
            log.exception("A failed capture could not even be marked failed")
    finally:
        db.close()


def shape(row: PrescriptionCapture) -> dict:
    """What the station is shown. Never the bytes, and never a bare state.

    `state` on its own is not an answer: `reading` that has been reading for
    two minutes is a failure nobody has been told about, so it is reported as
    one here rather than leaving a console on skeletons until somebody
    reloads it.
    """
    state = row.state or "reading"
    error = row.error or ""
    if state == "reading" and row.taken_at:
        waited = (datetime.utcnow() - row.taken_at).total_seconds()
        if waited > STUCK_SECONDS:
            state = "unreadable"
            error = error or ("This photograph stopped being read partway "
                              "through. Capture it again.")
    parsed = {}
    if row.parsed_json:
        try:
            parsed = json.loads(row.parsed_json)
        except ValueError:
            parsed = {}
    return {
        "id": row.id,
        "state": state,
        "reading": state == "reading",
        "error": error,
        "taken_at": row.taken_at.isoformat() if row.taken_at else None,
        "read_ms": row.read_ms,
        "document_id": row.document_id,
        "patient_id": row.patient_id,
        "prescription_id": row.prescription_id,
        "ocr_text": row.ocr_text or "",
        "parsed": parsed,
    }


def undelivered(db: Session, link: ScannerLink) -> list[PrescriptionCapture]:
    """Captures on this pairing no stream has told the counter about yet."""
    return (db.query(PrescriptionCapture)
            .filter(PrescriptionCapture.link_id == link.id,
                    PrescriptionCapture.delivered_at.is_(None))
            .order_by(PrescriptionCapture.id).all())


def latest_for(db: Session, link_ids: list[int]) -> PrescriptionCapture | None:
    """The most recent capture on any of these pairings, if it is recent.

    For a console that has been told a capture happened but does not know its
    id - a page reloaded mid-read, which is a thing a dispenser does when a
    screen looks stuck.
    """
    if not link_ids:
        return None
    since = datetime.utcnow() - timedelta(minutes=RECENT_MINUTES)
    return (db.query(PrescriptionCapture)
            .filter(PrescriptionCapture.link_id.in_(link_ids),
                    PrescriptionCapture.taken_at >= since,
                    PrescriptionCapture.state.in_(("reading", "read")))
            .order_by(PrescriptionCapture.id.desc())
            .first())


def used_on(db: Session, row: PrescriptionCapture, prescription_id: int) -> None:
    """Record that a dispenser took this proposal onto a script.

    This is also what makes the photograph reachable from the claim: the
    document is filed against the script, so the paper the claim was built
    from is beside it without anybody uploading anything.
    """
    row.prescription_id = prescription_id
    row.state = "used"
    document = db.get(ScriptDocument, row.document_id) if row.document_id else None
    if document is not None and document.prescription_id is None:
        document.prescription_id = prescription_id
    db.commit()


def for_prescription(db: Session, prescription_id: int) -> PrescriptionCapture | None:
    """The capture a script was filled from, where it was filled from one."""
    if not prescription_id:
        return None
    return (db.query(PrescriptionCapture)
            .filter(PrescriptionCapture.prescription_id == prescription_id)
            .order_by(PrescriptionCapture.id.desc())
            .first())
