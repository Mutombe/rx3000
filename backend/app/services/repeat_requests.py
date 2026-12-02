"""Asking for a repeat, and what the pharmacy does with the asking.

WHY THE PATIENT APP NEEDED THIS AT ALL

Without it the app tells somebody a repeat is due and gives them nothing to do
about it, which teaches people to ignore the telling. A notification that
cannot be acted on is a notification that gets turned off.

WHAT ASKING DOES AND DOES NOT DO

It writes a row. Nothing comes off a shelf, no repeat is counted, no stock
moves, and no script is created. A pharmacist reads the request on the
dispensary worklist, decides, and dispenses in the ordinary way. The whole
clinical judgement stays where it was.

THE RULES, AND WHY EACH ONE

  THE SCRIPT MUST HAVE A REPEAT LEFT. Asking for a repeat that does not exist
  is a patient being told "yes" by an app and "no" by a counter, which is
  worse than not asking.

  ONE OPEN REQUEST PER LINE. Tapping twice because the first tap seemed to do
  nothing is the commonest thing anybody does on a slow connection, and two
  requests is two jobs in a queue for one box of tablets.

  ONLY AT A PHARMACY THE ACCOUNT IS LINKED TO. Enforced by the caller passing
  a link, not by trusting an id off a phone.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from ..models import (Patient, PatientLink, Prescription, PrescriptionItem,
                      RepeatRequest)

#: What a patient may ask for.
WANTS = ("collect", "deliver")


class CannotAsk(ValueError):
    """Refused, with the sentence to show the person who asked."""


def repeats_left(item: PrescriptionItem) -> int:
    return max(0, (item.repeats_allowed or 0) - (item.repeats_used or 0))


def ask(db: Session, *, link: PatientLink, item_id: int, want: str = "collect",
        deliver_to: str = "", note: str = "") -> RepeatRequest:
    """Record that this patient has asked for this line again.

    `link` rather than a pharmacy id: the only thing that may decide which
    pharmacy's books a request lands on is a link the account has proved, and
    taking it as the argument means a caller cannot forget to check one.
    """
    want = (want or "collect").strip().lower()
    if want not in WANTS:
        raise CannotAsk("Say whether you will collect it or want it brought.")

    item = (db.query(PrescriptionItem)
            .options(joinedload(PrescriptionItem.prescription))
            .filter(PrescriptionItem.id == item_id).first())
    if item is None:
        raise CannotAsk("That medicine is no longer on your script.")

    # The line must belong to the patient this link proves, at this pharmacy.
    # Checked rather than assumed: the id came off a handset.
    script = item.prescription
    if script is None or script.patient_id != link.patient_id:
        raise CannotAsk("That medicine is not on your script.")
    if item.pharmacy_id != link.pharmacy_id:
        raise CannotAsk("That medicine is not on this pharmacy's books.")

    if repeats_left(item) <= 0:
        raise CannotAsk(
            "There are no repeats left on this one. Your doctor will need to "
            "write a new script.")

    already = (db.query(RepeatRequest)
               .filter(RepeatRequest.prescription_item_id == item.id,
                       RepeatRequest.patient_id == link.patient_id,
                       RepeatRequest.status.in_(("asked", "ready"))).first())
    if already is not None:
        # A request the pharmacy has already made ready, which the patient has
        # since collected, must not block the next one. Nothing in this system
        # closes a request when the medicine is handed over, so the line would
        # be blocked for that patient FOREVER, which is a worse failure than
        # the duplicate the rule exists to prevent.
        if already.status == "ready" and _collected_since(db, already, item):
            already.status = "collected"
            db.commit()
        else:
            raise CannotAsk(
                "You have already asked for this one."
                if already.status == "asked"
                else "That one is ready for you already.")

    if want == "deliver" and not (deliver_to or "").strip():
        patient = db.get(Patient, link.patient_id)
        deliver_to = (patient.address or "") if patient else ""

    row = RepeatRequest(
        pharmacy_id=link.pharmacy_id,
        prescription_item_id=item.id,
        patient_id=link.patient_id,
        account_id=link.account_id,
        want=want,
        deliver_to=(deliver_to or "").strip()[:400],
        note=(note or "").strip()[:200],
    )
    db.add(row)
    db.commit()
    return row


def _collected_since(db: Session, row: RepeatRequest,
                     item: PrescriptionItem) -> bool:
    """Whether this line went out after the pharmacy said it was ready.

    The dispensing is the only record that the medicine actually changed
    hands, so it is what closes a request. Asked here rather than written by
    the dispensing path, because a dispensing knows nothing about the app and
    should not have to.
    """
    from ..models import Dispensing

    when = row.answered_at or row.asked_at
    return bool(
        db.query(Dispensing.id)
        .filter(Dispensing.prescription_item_id == item.id,
                Dispensing.dispensed_at >= when).first())


def cancel(db: Session, *, link: PatientLink, request_id: int) -> bool:
    """The patient changing their mind, which they are allowed to do."""
    row = (db.query(RepeatRequest)
           .filter(RepeatRequest.id == request_id,
                   RepeatRequest.patient_id == link.patient_id,
                   RepeatRequest.status == "asked").first())
    if row is None:
        return False
    row.status = "cancelled"
    row.answered_at = datetime.utcnow()
    db.commit()
    return True


def mine(db: Session, *, link: PatientLink, limit: int = 20) -> list[dict]:
    """This patient's requests at this pharmacy, newest first."""
    rows = (db.query(RepeatRequest)
            .options(joinedload(RepeatRequest.item)
                     .joinedload(PrescriptionItem.product))
            .filter(RepeatRequest.patient_id == link.patient_id)
            .order_by(RepeatRequest.asked_at.desc()).limit(limit).all())
    return [_said(r) for r in rows]


def _said(row: RepeatRequest) -> dict:
    product = getattr(getattr(row, "item", None), "product", None)
    return {
        "id": row.id,
        "product": getattr(product, "name", "") or "A medicine",
        "want": row.want,
        "status": row.status,
        "asked_at": row.asked_at,
        "answered_at": row.answered_at,
        "reason": row.reason or "",
        # One sentence saying where it has got to, so a screen does not have
        # to turn a status word into English in four places.
        "says": {
            "asked": "Asked for. The pharmacy will let you know.",
            "ready": ("On its way to you." if row.want == "deliver"
                      else "Ready to collect."),
            "declined": row.reason or "The pharmacy could not do this one.",
            "cancelled": "You cancelled this.",
            "collected": "Done.",
        }.get(row.status, row.status),
    }


# ----------------------------------------------------------- the pharmacy's side
def waiting(db: Session, *, limit: int = 40) -> list[dict]:
    """Requests this pharmacy has not answered, oldest first.

    Oldest first, like the driver's round and for the same reason: the one
    somebody is wondering about is the one they asked for two days ago. Every
    other list in this product is newest first because it is read as a record;
    this one is worked down.
    """
    rows = (db.query(RepeatRequest)
            .options(joinedload(RepeatRequest.patient),
                     joinedload(RepeatRequest.item)
                     .joinedload(PrescriptionItem.product))
            .filter(RepeatRequest.status == "asked"))
    # ANSWERED BY THE SHOP THAT HOLDS THE SCRIPT.
    #
    # `RepeatRequest` has no branch and should not grow one: the patient asked
    # the pharmacy, from an app, and did not choose a counter. But somebody has
    # to answer it, and a request sitting on three consoles is one that either
    # gets answered three times or gets left for the other two. The script it
    # is about has a shop - see `worklist.started_here` - so that shop answers.
    #
    # A request whose item cannot be traced to a script stays visible to
    # everybody rather than to nobody, for the reason given there: an
    # unanswerable request is a patient who is never told.
    from .worklist import started_here

    mine = started_here()
    if mine is not None:
        rows = rows.filter(or_(
            RepeatRequest.prescription_item_id.is_(None),
            RepeatRequest.prescription_item_id.in_(
                select(PrescriptionItem.id)
                .join(Prescription,
                      PrescriptionItem.prescription_id == Prescription.id)
                .where(mine)),
        ))
    rows = rows.order_by(RepeatRequest.asked_at.asc()).limit(limit).all()
    out = []
    for row in rows:
        patient = row.patient
        product = getattr(row.item, "product", None)
        out.append({
            "id": row.id,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else "A patient"),
            "patient_id": row.patient_id,
            "product": getattr(product, "name", "") or "A medicine",
            "quantity": getattr(row.item, "quantity", None),
            "repeats_left": repeats_left(row.item) if row.item else 0,
            "want": row.want,
            "deliver_to": row.deliver_to or "",
            "note": row.note or "",
            "asked_at": row.asked_at,
            "phone": (patient.phone or "") if patient else "",
        })
    return out


def answer(db: Session, *, request_id: int, status: str, user_id: int | None,
           reason: str = "") -> RepeatRequest | None:
    """The pharmacy's reply, and the patient is told.

    Telling them is the point of the whole feature, so it happens here rather
    than at a call site that might forget. What they are told never names the
    medicine; see services/push.py.
    """
    if status not in ("ready", "declined"):
        raise ValueError("A request is answered ready or declined.")
    row = db.get(RepeatRequest, request_id)
    if row is None or row.status != "asked":
        return None
    if status == "declined" and not (reason or "").strip():
        raise ValueError(
            "Say why, so the patient is not left ringing to find out.")

    row.status = status
    row.answered_at = datetime.utcnow()
    row.answered_by_id = user_id
    row.reason = (reason or "").strip()[:200]
    db.commit()

    from . import patient_app

    patient_app.tell_the_patient(
        db, patient_id=row.patient_id, pharmacy_id=row.pharmacy_id,
        notice="ready" if status == "ready" else "answered",
        data={"repeat_request": row.id})
    return row
