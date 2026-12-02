"""The paper behind a claim: taken in at the counter, filed against the claim.

WHAT THIS IS FOR

A prescription comes into a Zimbabwean pharmacy on paper and leaves in a box.
The claim built from it goes to the funder in two seconds; the paper it was
built from goes into a storeroom filed by nothing anybody can search. Eighteen
months later the funder asks to see the doctor's own writing behind a claim it
is holding back, and the pharmacy is turning over boxes for a page it cannot
prove it ever had.

So a dispenser photographs the script, it is kept against the patient and the
script here, and linking it to a claim is one press. The switch is told at the
same moment where the switch takes documents at all.

WHAT IS TAKEN IN AND WHAT IS SENT ARE NOT THE SAME LIST

Anything is taken in. A pharmacy photographs with the phone in its pocket,
scans to PDF on the office machine, and is sent an authorisation as whatever
the funder's office produced that morning. Refusing a file for its type at the
door means the paper does not get uploaded at all, which is the state this
exists to end.

NH263 accept PDF and JPEG and nothing else (`nexus_documents.ACCEPTED`). A PNG
is therefore kept here, counted as filed, and reported as not sent, in those
words - because the document that answers the pharmacy's own query is the one
in its own hands, and the one the funder holds is a separate fact.

NOTHING IS DELETED

A document linked to the wrong claim is unlinked, not erased: "who attached
this to that claim, and when" is exactly the question asked a year later, and
a row that disappears answers it with silence.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..models import (Claim, ClaimDocumentLink, MedicalAid, Patient,
                      Prescription, Sale, ScriptDocument, SwitchDocument, User)
from . import claim_documents, claim_switch, gateway, nexus_documents

log = logging.getLogger("rx5000.claims")

#: What this will hold at all. Larger than the switch's eight, because a
#: photograph of an A4 script from a modern phone is routinely ten and the
#: pharmacy's own copy is worth having whether or not a funder will take it.
MAX_BYTES = 16 * 1024 * 1024

#: What a document can be, in the words a dispenser would use. Free text on
#: the column; this is the list the screen offers.
KINDS = {
    "prescription": "The doctor's prescription",
    "authorisation": "An authorisation from the funder",
    "identity": "The member's card or identity document",
    "other": "Something else",
}

#: Ours to theirs. Their enumeration is in `nexus_documents`; this is the only
#: place the two vocabularies meet.
THEIR_TYPE = {
    "prescription": nexus_documents.PRESCRIPTION,
    "authorisation": nexus_documents.AUTHORISATION,
    "identity": nexus_documents.SUPPORTING,
    "other": nexus_documents.SUPPORTING,
}


#: The first few bytes of the formats a pharmacy actually hands over. The
#: switch's own list is two of these and lives in `nexus_documents`; this one
#: is wider on purpose, because what is SHOWN has to be labelled correctly
#: whether or not it can be sent.
#:
#: Sniffed and not taken on trust: a phone that names a JPEG .png, a scanner
#: that writes .pdf over a PNG, and a browser that reports nothing at all all
#: happen, and a file served under the wrong type is one a reader is simply
#: shown a download prompt for.
SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"%PDF-", "application/pdf"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
)


def mime_of(content: bytes, claimed: str = "") -> str:
    """What the bytes are, falling back to what the sender called them."""
    head = content or b""
    for signature, mime in SIGNATURES:
        if head.startswith(signature):
            return mime
    # RIFF....WEBP, and the same shape for HEIC, which carry their mark a few
    # bytes in rather than at the front.
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1"):
        return "image/heic"
    # NOTHING RECOGNISED. A claimed PDF that is not one would be served as a
    # PDF and fail to open, so a claim this cannot corroborate is not kept.
    claimed = (claimed or "").split(";")[0].strip().lower()
    if claimed in {mime for _, mime in SIGNATURES} | {"image/webp", "image/heic"}:
        return "application/octet-stream"
    return claimed or "application/octet-stream"


class DocumentError(Exception):
    """Something a person did that cannot be done, in their own terms."""

    def __init__(self, said: str, status: int = 400):
        super().__init__(said)
        self.said = said
        self.status = status


# ---------------------------------------------------------------------------
# Taking the paper in
# ---------------------------------------------------------------------------

def take(db: Session, *, content: bytes, file_name: str, mime_type: str,
         kind: str = "prescription", note: str = "",
         prescription_id: int | None = None, patient_id: int | None = None,
         user: User | None = None) -> ScriptDocument:
    """Keep a file, with enough about it to find it again.

    The patient is filled in from the script where one was given, because a
    document that knows its script knows its patient and asking the screen to
    send both is asking it to get them to agree.
    """
    if not content:
        raise DocumentError("That file is empty, so there is nothing to keep.")
    if len(content) > MAX_BYTES:
        raise DocumentError(
            f"That file is {len(content) / 1048576:.1f}MB and the limit is "
            f"{MAX_BYTES // 1048576}MB. Photograph the page rather than the "
            "whole script book, or scan it at a lower quality.")

    script = db.get(Prescription, prescription_id) if prescription_id else None
    if prescription_id and script is None:
        raise DocumentError("That prescription is not on file.", 404)
    if script is not None:
        patient_id = script.patient_id

    row = ScriptDocument(
        prescription_id=script.id if script else None,
        patient_id=patient_id,
        kind=(kind or "prescription").strip()[:20],
        file_name=(file_name or "document").strip()[:200],
        mime_type=mime_of(content, mime_type)[:80],
        byte_count=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        content=content,
        note=(note or "").strip()[:300],
        uploaded_by_id=getattr(user, "id", None),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def sendable(row: ScriptDocument) -> str:
    """Empty where a switch would take this file, or the reason it would not."""
    try:
        nexus_documents.check(row.file_name, row.content or b"")
    except nexus_documents.Unsendable as exc:
        return str(exc)
    return ""


# ---------------------------------------------------------------------------
# Filing it against a claim
# ---------------------------------------------------------------------------

def link(db: Session, document: ScriptDocument, claim: Claim, *,
         user: User | None = None) -> dict:
    """File this document against this claim, and tell the switch where there is one.

    Idempotent: linking the same document to the same claim twice is a
    dispenser pressing a button twice, not a second document.
    """
    already = (db.query(ClaimDocumentLink)
               .filter(ClaimDocumentLink.document_id == document.id,
                       ClaimDocumentLink.claim_id == claim.id,
                       ClaimDocumentLink.removed_at.is_(None))
               .first())
    if already is not None:
        return describe_link(db, already, document)

    row = ClaimDocumentLink(document_id=document.id, claim_id=claim.id,
                            linked_by_id=getattr(user, "id", None))
    db.add(row)
    db.flush()

    said = _tell_the_switch(db, document, claim, row)
    # THEIRS UNDER ITS OWN KEY, OURS UNDER `said`. NH263 answer an upload with
    # four messages per file - their section 9.13 lists them, the virus scan
    # among them - and every other sentence `_tell_the_switch` can return is
    # this software describing its own filing. One field carrying both meant
    # the screen quoted the pharmacy to the pharmacy and attributed it to the
    # funder. Read off the row before the refresh below, where
    # `_tell_the_switch` left them for exactly this.
    theirs = str(getattr(row, "their_message", "") or "")
    whose = str(getattr(row, "their_name", "") or "")
    db.commit()
    db.refresh(row)
    out = describe_link(db, row, document)
    out["said"] = said
    out["their_message"] = theirs
    out["funder_name"] = whose
    return out


def unlink(db: Session, row: ClaimDocumentLink, *, reason: str = "",
           user: User | None = None) -> dict:
    """Take a document off a claim, keeping the fact that it was on it.

    What was already uploaded stays uploaded. We cannot un-send a file from a
    funder's store, and a row here claiming otherwise would be a lie told to
    the next person who reads it.
    """
    if row.removed_at is not None:
        return describe_link(db, row)
    row.removed_at = datetime.utcnow()
    row.removed_by_id = getattr(user, "id", None)
    row.removed_reason = (reason or "").strip()[:200]
    db.commit()
    return describe_link(db, row)


def _tell_the_switch(db: Session, document: ScriptDocument, claim: Claim,
                     row: ClaimDocumentLink) -> str:
    """Queue the upload and try it now. Returns what to say about it.

    NEVER RAISES. The link is the pharmacy's own filing and stands whatever
    the switch does; a funder that cannot be reached is a sentence on the
    screen, not a refusal of the thing the dispenser just did.
    """
    sale = db.get(Sale, claim.sale_id) if claim.sale_id else None
    patient = db.get(Patient, claim.patient_id) if claim.patient_id else None
    if patient is None or sale is None:
        return "This claim has no patient or sale on it, so there was nowhere to send the document."

    way = claim_switch.route(db, patient, sale)
    if not way.usable:
        return (f"{way.said} The document is filed here against the claim.")

    adapter = gateway.ADAPTERS.get((way.funder.switch_id or "").upper())
    if adapter is None or not adapter.DOCUMENT_WINDOW:
        return (f"{way.funder.name} takes no documents through the switch, so "
                "this is filed here against the claim.")

    why = sendable(document)
    if why:
        return (f"Kept here, and not sent: {why}. The funder has nothing new; "
                "re-save the page as a PDF or a JPEG to send it.")

    try:
        sent = claim_documents.owe(
            db, switch_id=adapter.switch_id,
            claim_number=_their_number(db, claim),
            file_name=document.file_name,
            content=document.content or b"",
            document_type=THEIR_TYPE.get(document.kind,
                                         nexus_documents.SUPPORTING),
            funder_code=(way.funder.switch_funder_code
                         or way.funder.switch_fund_code or ""),
            provider_number=claim_switch.provider(db, sale)["ahfoz_number"],
            member_number=(patient.medical_aid_number or ""),
            suffix=(patient.dependent_code or "00"),
            transaction_number=_their_transaction(claim),
            claim_id=claim.id,
            # THE HOUR IS FOR THE AUTOMATIC UPLOAD behind a claim that was
            # submitted two seconds ago. A prescription linked by hand is
            # their own Link Prescription flow, which is used on claims days
            # old, so it is attempted now rather than declared out of time
            # against a deadline that passed before anybody opened the screen.
            submitted_at=datetime.utcnow(),
            commit=False)
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The document for claim %s could not be queued", claim.id)
        return (f"Filed here. The upload could not be queued: {exc}")

    if sent is None:
        return (f"{way.funder.name} takes no documents through the switch, so "
                "this is filed here against the claim.")

    row.switch_document_id = sent.id
    db.flush()

    if sent.state == "unsendable":
        return f"Kept here, and not sent: {sent.last_error}"

    try:
        claim_documents.deliver(db, sent)
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The document for claim %s was not delivered", claim.id)
        return (f"Filed here, and the upload is queued. It has not gone yet: "
                f"{exc}")

    if sent.state == "uploaded":
        # THEIR WORDS WHERE THEY SENT ANY, OURS WHERE THEY DID NOT. NH263
        # answer an upload with their own messages per file - the virus scan,
        # the store, the claim it was filed against - and "Sent and filed
        # here" is this product describing its own call rather than reporting
        # theirs. See `claim_documents.deliver`, which keeps it on the row for
        # the length of this request.
        theirs = str(getattr(sent, "their_said", "") or "").strip()
        # AND KEPT APART FROM OURS ON THE WAY OUT. `link` reads these two off
        # the row and publishes them under their own keys, so the screen can
        # quote the funder as the funder and say its own sentence as its own.
        # On the instance rather than in a column for the same reason
        # `claim_documents.deliver` does it: this lives as long as the screen
        # that asked for the upload is waiting, and a document delivered later
        # by the retry queue has its words in the switch log instead.
        row.their_message = theirs
        row.their_name = way.funder.name or ""
        return theirs or f"Sent to {way.funder.name} and filed here."
    return (f"Filed here. The upload is queued and has not gone yet"
            + (f": {sent.last_error}" if sent.last_error else "."))


def _their_transaction(claim: Claim) -> str:
    """The transaction number the FUNDER filed this claim under.

    NH263 FIND A CLAIM BY ITS TRANSACTION NUMBER, NOT BY ITS CLAIM NUMBER.
    Their upload address carries the claim number - /api/claim/{claimNumber}/
    documents - and their platform still answers "No claim found for
    transactionNumber=...", so the body's number is what actually locates it.

    Two numbers can answer to that name and only one of them is theirs:

      capture_json["transaction_number"]  what came back on the capture, which
                                          is their own echo of the claim they
                                          accepted - and what the result screen
                                          prints as TRANSACTION
      capture_transaction_id              the gateway row for the last call
                                          made about this claim, which is ours

    They agree until the claim is called about again, and then they do not. On
    2 November 2026 a prescription linked by hand to CLM261100002 - a claim
    NH263 had accepted minutes earlier under TXN-20261102-C8133A85C4 - went up
    quoting TXN-20261102-97DEEE9CAC, and was refused with "No claim found". The
    screen said one number and the upload sent another.

    `_their_number` already preferred their claim number over ours for exactly
    this reason; the transaction number was left on ours and this is the same
    correction applied to the second half of the address.
    """
    import json

    if claim.capture_json:
        try:
            said = json.loads(claim.capture_json) or {}
        except ValueError:
            said = {}
        theirs = str(said.get("transaction_number") or "").strip()
        if theirs:
            return theirs[:40]

    # OURS, WHICH IS BETTER THAN NOTHING. A claim with no capture result - one
    # their switch never answered - has no number of theirs to quote, and the
    # gateway row is the only reference either side can look up.
    return (claim.capture_transaction_id or "")[:40]


def _their_number(db: Session, claim: Claim) -> str:
    """The claim number the FUNDER knows, which is not always ours.

    Ours is the number on the shelf copy. Theirs came back on the capture, and
    an upload addressed with the wrong one is filed against nothing.
    """
    import json

    if claim.capture_json:
        try:
            said = json.loads(claim.capture_json) or {}
        except ValueError:
            said = {}
        if said.get("claim_number"):
            return str(said["claim_number"])[:40]

    row = (db.query(SwitchDocument)
           .filter(SwitchDocument.claim_id == claim.id,
                   SwitchDocument.claim_number != "")
           .order_by(SwitchDocument.id.desc()).first())
    if row is not None:
        return row.claim_number
    return (claim.claim_number or "")[:40]


# ---------------------------------------------------------------------------
# Reading it back
# ---------------------------------------------------------------------------

def _utc(value: datetime | None) -> str | None:
    """A stored timestamp said in a way a browser cannot misread.

    EVERY TIME IN THIS MODULE IS `datetime.utcnow()`, AND EVERY ONE OF THEM
    WENT OUT BARE. `datetime.isoformat()` on a naive value produces
    "2026-11-02T17:23:11" with nothing to say which zone that is, and
    `new Date(...)` in the browser reads a string with no zone as LOCAL time.
    In Harare, which is UTC+2, a document filed at 19:23 was drawn as 17:23.

    That is not a cosmetic two hours. The paper dialog prints the claim's time
    beside the document's, and the claim's comes from NH263's own transaction
    record, which their specification stamps in Africa/Harare - so the one
    clock was right and the other was two hours behind it, on the one screen
    where the two are read together. Found on claim CLM261100012: the claim
    said 19:20 and the prescription filed half a minute later said 17:23.

    And there is an hour on it. Their section 7 gives a provider one hour from
    submission to get the supporting document up, after which the claim is
    reversed. A dispenser checking whether the paper went in time was being
    shown it arriving an hour and a half before the claim it belongs to.
    """
    return value.isoformat() + "Z" if value else None


def describe(db: Session, row: ScriptDocument, *,
             with_links: bool = True) -> dict:
    """One document in the words the screen shows."""
    who = db.get(User, row.uploaded_by_id) if row.uploaded_by_id else None
    out = {
        "id": row.id,
        "kind": row.kind,
        "kind_said": KINDS.get(row.kind, "Something else"),
        "file_name": row.file_name,
        "mime_type": row.mime_type,
        "bytes": row.byte_count or 0,
        "sha256": row.sha256,
        "note": row.note or "",
        "at": _utc(row.created_at) or "",
        "by": (who.full_name or who.username) if who else "",
        "prescription_id": row.prescription_id,
        "patient_id": row.patient_id,
        # Shown on the document itself, so nobody discovers at the moment of
        # linking that the format cannot go.
        "cannot_send": sendable(row),
    }
    if with_links:
        out["links"] = [describe_link(db, link_row, row)
                        for link_row in sorted(row.links,
                                               key=lambda r: r.id, reverse=True)]
    return out


def describe_link(db: Session, row: ClaimDocumentLink,
                  document: ScriptDocument | None = None) -> dict:
    """One line of the linking history."""
    claim = db.get(Claim, row.claim_id)
    who = db.get(User, row.linked_by_id) if row.linked_by_id else None
    off = db.get(User, row.removed_by_id) if row.removed_by_id else None
    sent = (db.get(SwitchDocument, row.switch_document_id)
            if row.switch_document_id else None)
    return {
        "id": row.id,
        "claim_id": row.claim_id,
        "claim_number": (claim.claim_number if claim else ""),
        "document_id": row.document_id,
        "file_name": (document.file_name if document else ""),
        "at": _utc(row.created_at) or "",
        "by": (who.full_name or who.username) if who else "",
        "removed_at": _utc(row.removed_at),
        "removed_by": (off.full_name or off.username) if off else "",
        "removed_reason": row.removed_reason or "",
        # What the funder has, said once. "waiting" here means queued with us.
        #
        # The upload's own id travels with it, because a screen that can say
        # "the hour ran out" is the screen somebody will want to offer it
        # again from, and a button cannot name a row it was never told about.
        "upload_id": (sent.id if sent else None),
        "upload_state": (sent.state if sent else ""),
        "upload_said": (sent.last_error or sent.said or "") if sent else "",
        "uploaded_at": _utc(sent.uploaded_at) if sent else None,
    }


def for_claim(db: Session, claim_id: int) -> list[dict]:
    """Every document ever filed against this claim, newest first."""
    rows = (db.query(ClaimDocumentLink)
            .filter(ClaimDocumentLink.claim_id == claim_id)
            .order_by(ClaimDocumentLink.id.desc()).all())
    out = []
    for link_row in rows:
        document = db.get(ScriptDocument, link_row.document_id)
        if document is None:
            continue
        one = describe(db, document, with_links=False)
        one["link"] = describe_link(db, link_row, document)
        out.append(one)
    return out


def counts_for(db: Session, claim_ids: list[int]) -> dict[int, int]:
    """How many documents stand against each of these claims, in one query.

    Public because four lists now carry this column — the claims screen, the
    captured-claims history, the claim itself and the console that has just
    captured one — and a count worked out four ways is four chances for a
    screen to say a claim has paper behind it when it has not.

    REMOVED LINKS DO NOT COUNT. A document taken off a claim is still in the
    linking history, which is where "it was here on Monday" is answered; what
    this reports is what a funder asking today would actually be sent.
    """
    if not claim_ids:
        return {}
    rows = (db.query(ClaimDocumentLink.claim_id,
                     func.count(ClaimDocumentLink.id))
            .filter(ClaimDocumentLink.claim_id.in_(claim_ids),
                    ClaimDocumentLink.removed_at.is_(None))
            .group_by(ClaimDocumentLink.claim_id).all())
    return {claim_id: int(total or 0) for claim_id, total in rows}


def counts_for_scripts(db: Session,
                       prescription_ids: list[int]) -> dict[int, int]:
    """How many pages are filed against each of these SCRIPTS, in one query.

    The cash half of `counts_for`. That one counts `ClaimDocumentLink`, which
    is paper hanging off a claim; this counts `ScriptDocument.prescription_id`,
    which is paper hanging off the script - the only place a cash sale can
    file anything, because it has no claim to hang it from.

    A page can be both: photographed once against the script and then linked
    to a claim raised on it. The two counts are different questions - "what
    would the funder be sent" and "what has this pharmacy got on file" - and
    a row showing one in place of the other is how a cash script reads as
    having nothing behind it when its page has been on file for a year.
    """
    if not prescription_ids:
        return {}
    rows = (db.query(ScriptDocument.prescription_id,
                     func.count(ScriptDocument.id))
            .filter(ScriptDocument.prescription_id.in_(prescription_ids))
            .group_by(ScriptDocument.prescription_id).all())
    return {int(rx): int(total or 0) for rx, total in rows}


def history(db: Session, *, days: int = 30, limit: int = 200) -> list[dict]:
    """Every filing and unfiling, newest first.

    THE LINKING HISTORY, which is read in an argument rather than in a day's
    work: who attached a prescription to the claim a funder says has none, on
    what day, and whether the funder was ever actually sent it. A per-claim
    list cannot answer "what did we do on Tuesday", and that is the question
    asked when a batch comes back queried.
    """
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 400)))
    rows = (db.query(ClaimDocumentLink)
            .filter(ClaimDocumentLink.created_at >= since)
            .order_by(ClaimDocumentLink.id.desc())
            .limit(max(1, min(limit, 500))).all())

    people = {p.id: p for p in db.query(Patient).join(
        Claim, Claim.patient_id == Patient.id).filter(
        Claim.id.in_({r.claim_id for r in rows} or {0}))}
    claims = {c.id: c for c in db.query(Claim).filter(
        Claim.id.in_({r.claim_id for r in rows} or {0}))}

    out = []
    for row in rows:
        document = db.get(ScriptDocument, row.document_id)
        one = describe_link(db, row, document)
        claim = claims.get(row.claim_id)
        patient = people.get(claim.patient_id) if claim else None
        one["patient"] = (f"{patient.first_name} {patient.last_name}".strip()
                          if patient else "")
        one["patient_id"] = claim.patient_id if claim else None
        one["kind_said"] = (KINDS.get(document.kind, "Something else")
                            if document else "")
        out.append(one)
    return out


def shelf(db: Session, *, patient_id: int | None = None,
          prescription_id: int | None = None, limit: int = 50) -> list[dict]:
    """What has already been uploaded for this patient or script.

    The dispenser linking a repeat has usually already photographed the paper
    on the first visit, and the thing that makes that worth having is being
    offered it instead of being asked for it again.
    """
    q = db.query(ScriptDocument)
    if prescription_id:
        q = q.filter(ScriptDocument.prescription_id == prescription_id)
    elif patient_id:
        q = q.filter(ScriptDocument.patient_id == patient_id)
    else:
        return []
    return [describe(db, row) for row in
            q.order_by(ScriptDocument.id.desc()).limit(limit).all()]


def claims_to_link(db: Session, *, days: int = 30, q: str = "",
                   only: str = "", scheme_id: int = 0,
                   limit: int = 200) -> list[dict]:
    """The claim list this screen is built around.

    Their own screen searches by reference number, member number and funder,
    which is what a pharmacy has in front of it: a page from a funder asking
    about a claim by number, or a member on the telephone.

    THE FUNDER IS ITS OWN FILTER and not part of the text search. A funder
    writes about a batch of its own claims, and a free-text match on the
    scheme's name would also catch a patient called Cimas — of whom this
    production database has two.
    """
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 400)))
    rows = (db.query(Claim)
            .filter(func.coalesce(Claim.submitted_at, Claim.created_at) >= since)
            .order_by(Claim.id.desc()))
    if scheme_id:
        rows = rows.filter(Claim.medical_aid_id == scheme_id)

    term = (q or "").strip()
    if term:
        like = f"%{term}%"
        patients = db.query(Patient.id).filter(or_(
            Patient.first_name.ilike(like), Patient.last_name.ilike(like),
            Patient.medical_aid_number.ilike(like)))
        sales = db.query(Sale.id).filter(Sale.sale_number.ilike(like))
        rows = rows.filter(or_(Claim.claim_number.ilike(like),
                               Claim.patient_id.in_(patients),
                               Claim.sale_id.in_(sales)))

    found = rows.limit(max(1, min(limit, 500))).all()
    ids = [c.id for c in found]

    counts = counts_for(db, ids)
    waiting = {r.claim_id: r for r in
               db.query(SwitchDocument)
               .filter(SwitchDocument.claim_id.in_(ids or [0]))
               .order_by(SwitchDocument.id).all()}

    # THREE QUERIES RATHER THAN SIX HUNDRED. Two hundred claims asked one at a
    # time for their patient, their scheme and their sale is six hundred round
    # trips, which is nothing against SQLite on the same machine and is the
    # whole page against a hosted Postgres.
    people = {p.id: p for p in db.query(Patient).filter(
        Patient.id.in_({c.patient_id for c in found if c.patient_id} or {0}))}
    schemes = {s.id: s for s in db.query(MedicalAid).filter(
        MedicalAid.id.in_({c.medical_aid_id for c in found
                           if c.medical_aid_id} or {0}))}
    sales = {s.id: s for s in db.query(Sale).filter(
        Sale.id.in_({c.sale_id for c in found if c.sale_id} or {0}))}

    out = []
    for claim in found:
        patient = people.get(claim.patient_id)
        scheme = schemes.get(claim.medical_aid_id)
        sale = sales.get(claim.sale_id)
        sent = waiting.get(claim.id)
        out.append({
            "claim_id": claim.id,
            "claim_number": claim.claim_number or "",
            "at": _utc(claim.submitted_at or claim.created_at) or "",
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else ""),
            "patient_id": claim.patient_id,
            "member_number": (patient.medical_aid_number or "") if patient else "",
            "scheme": (scheme.name if scheme else ""),
            "sale_number": (sale.sale_number if sale else ""),
            "status": claim.status or "",
            "documents": counts.get(claim.id, 0),
            # What the switch has, where it was ever asked for anything.
            "upload_state": (sent.state if sent else ""),
            "upload_said": (sent.last_error or "") if sent else "",
        })

    if only == "none":
        out = [r for r in out if not r["documents"]]
    elif only == "linked":
        out = [r for r in out if r["documents"]]
    return out


def script_for_claim(db: Session, claim: Claim) -> int | None:
    """The script a claim was dispensed from, where there is one.

    Worked out HERE rather than sent up to the screen and back: the list page
    would have had to walk every claim's sale lines to put it on two hundred
    rows, to use it on the one row somebody then uploads against.
    """
    return _script_of(db, db.get(Sale, claim.sale_id) if claim.sale_id else None)


def _script_of(db: Session, sale: Sale | None) -> int | None:
    """The script behind a sale, so a document files against the paper's script.

    A counter sale has none, which is not a fault: it is a sale with no script,
    and the document is then filed against the patient alone.
    """
    if sale is None:
        return None
    for item in sale.items:
        if item.prescription_item_id:
            line = item.prescription_item
            if line is not None:
                return line.prescription_id
    return None


def for_script(db: Session, prescription_id: int) -> list[dict]:
    """Every document filed against this script, newest first.

    WHY THIS EXISTS BESIDE `for_claim`.

    The paper behind a dispensing was only ever reachable through a claim.
    `ClaimDocumentLink` is what `for_claim` reads, and a cash script has no
    claim to link through - so a prescription paid for in cash, or by card, or
    on an account, had nowhere to keep its own paper even though
    `ScriptDocument.prescription_id` has pointed straight at the script from
    the first day.

    That is the wrong way round. The paper is the pharmacy's own record of
    what it was handed, not the funder's: a cash patient claims it back
    themselves and comes to us for the form eighteen months later, and the
    inspector asking what was dispensed against a doctor's writing does not
    care who paid. A claim is one reason to keep the page, not the reason.

    So this reads the script's own documents directly and takes no view on
    whether a claim exists. A document filed on a script that LATER raises a
    claim is still linked to that claim separately, and both readings are
    true: `for_claim` answers "what would the funder be sent", this answers
    "what is on file for this script".
    """
    rows = (db.query(ScriptDocument)
            .filter(ScriptDocument.prescription_id == prescription_id)
            .order_by(ScriptDocument.id.desc()).all())
    return [describe(db, row) for row in rows]


def attach_to_script(db: Session, document: ScriptDocument,
                     script: Prescription, *, user: User | None = None) -> dict:
    """File a document that is already here against this script.

    The repeat case, and the reason the shelf is offered at all: the paper was
    photographed on the first visit and is sitting against the patient. Asking
    for it again produces a second photograph of the same page, and then two
    documents that a funder's query has to be answered from.
    """
    if document.prescription_id == script.id:
        return describe(db, document)
    if document.patient_id and script.patient_id \
            and document.patient_id != script.patient_id:
        # NOT A PERMISSION, A FACT. The page is about somebody else, and a
        # document filed on the wrong patient's script is worse than one
        # filed nowhere: it is evidence for the wrong person.
        raise DocumentError(
            "That page is on file for a different patient, so it cannot be "
            "the paper behind this script.")
    document.prescription_id = script.id
    document.patient_id = script.patient_id or document.patient_id
    db.commit()
    db.refresh(document)
    return describe(db, document)


def detach_from_script(db: Session, document: ScriptDocument, *,
                       user: User | None = None) -> dict:
    """Take a document off a script without destroying it.

    KEPT, NOT DELETED. A page filed against the wrong script is a filing
    mistake, and the page itself is still the page somebody photographed. It
    goes back to the patient's shelf, where the right script can pick it up -
    and where a claim that already holds it still holds it, because a claim's
    hold is its own row and is removed on its own.
    """
    document.prescription_id = None
    db.commit()
    db.refresh(document)
    return describe(db, document)
