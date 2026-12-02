"""Questions a patient asks, and corrections they propose.

WHAT THIS IS NOT

Not a consultation service and not an emergency line. A message written here
is read by a pharmacy when a pharmacy is open, and the app says that where the
message is written rather than in a paragraph of terms. Nothing in this module
generates advice; it carries words between a person and a shop.

THE RULE FOR A CORRECTION, which is the whole reason `detail` exists

The patient PROPOSES and the pharmacy APPLIES. `Patient.address` and
`Patient.phone` sit on a clinical record, and a handset left on a table is not
where a clinical record gets edited.

The phone number is worse than the rest and is treated as such. It is the
identity the account itself was proved against, so an app that could change it
would be an app that could re-point somebody's account at another handset. It
can be proposed; applying it is a person's decision at a counter, and even
then it changes the PHARMACY'S record and not the account, which still has to
prove its own number the way it always did.

WHY A ONE-OFF DELIVERY ADDRESS DOES NOT COME THROUGH HERE

Because it is not a correction. "Bring it to my mother's this week" belongs on
the request, where `RepeatRequest.deliver_to` already carries it and nothing
on the record changes.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from ..models import Patient, PatientLink, PatientMessage, Prescription

KINDS = ("question", "detail")
#: What a patient may propose a correction to. Deliberately short.
FIELDS = {"address": "Address", "phone": "Mobile number"}


class CannotSay(ValueError):
    """Refused, with the sentence to show the person who wrote it."""


def ask(db: Session, *, link: PatientLink, body: str) -> PatientMessage:
    """A question for the pharmacy."""
    text = (body or "").strip()
    if len(text) < 3:
        raise CannotSay("Write your question first.")
    row = PatientMessage(pharmacy_id=link.pharmacy_id, kind="question",
                         patient_id=link.patient_id,
                         account_id=link.account_id, body=text[:600])
    db.add(row)
    db.commit()
    return row


def propose(db: Session, *, link: PatientLink, field: str, value: str,
            body: str = "") -> PatientMessage:
    """Tell the pharmacy something on the record is wrong.

    Nothing on the record moves here. See the module note.
    """
    field = (field or "").strip().lower()
    if field not in FIELDS:
        raise CannotSay("That is not something you can correct from here.")
    value = (value or "").strip()
    if not value:
        raise CannotSay(f"Say what your {FIELDS[field].lower()} should be.")

    if field == "phone":
        from . import phone_number

        try:
            value = phone_number.normalise(value)
        except phone_number.NotAPhoneNumber as exc:
            raise CannotSay(str(exc)) from None

    open_already = (db.query(PatientMessage)
                    .filter(PatientMessage.patient_id == link.patient_id,
                            PatientMessage.kind == "detail",
                            PatientMessage.field == field,
                            PatientMessage.status == "asked").first())
    if open_already is not None:
        raise CannotSay("You have already asked them to change that.")

    row = PatientMessage(pharmacy_id=link.pharmacy_id, kind="detail",
                         patient_id=link.patient_id,
                         account_id=link.account_id, field=field,
                         proposed=value[:200], body=(body or "").strip()[:600])
    db.add(row)
    db.commit()
    return row


def withdraw(db: Session, *, link: PatientLink, message_id: int) -> bool:
    row = (db.query(PatientMessage)
           .filter(PatientMessage.id == message_id,
                   PatientMessage.patient_id == link.patient_id,
                   PatientMessage.status == "asked").first())
    if row is None:
        return False
    row.status = "withdrawn"
    row.answered_at = datetime.utcnow()
    db.commit()
    return True


def mine(db: Session, *, link: PatientLink, limit: int = 20) -> list[dict]:
    rows = (db.query(PatientMessage)
            .filter(PatientMessage.patient_id == link.patient_id)
            .order_by(PatientMessage.asked_at.desc()).limit(limit).all())
    return [_said(r) for r in rows]


def _said(row: PatientMessage) -> dict:
    return {
        "id": row.id,
        "kind": row.kind,
        "body": row.body or "",
        "field": row.field or "",
        "field_said": FIELDS.get(row.field or "", ""),
        "proposed": row.proposed or "",
        "status": row.status,
        "reply": row.reply or "",
        "asked_at": row.asked_at,
        "answered_at": row.answered_at,
        "says": {
            "asked": "Waiting for the pharmacy.",
            "answered": "The pharmacy replied.",
            "applied": "Changed on their record.",
            "declined": "The pharmacy did not make this change.",
            "withdrawn": "You withdrew this.",
        }.get(row.status, row.status),
    }


# ----------------------------------------------------------- the pharmacy's side
def waiting(db: Session, *, limit: int = 40) -> list[dict]:
    """What patients have asked, oldest first: somebody is waiting on each."""
    rows = (db.query(PatientMessage)
            .options(joinedload(PatientMessage.patient))
            .filter(PatientMessage.status == "asked"))
    # READ BY THE SHOP THAT KNOWS THEM.
    #
    # A message carries a patient and no branch, and the patient deliberately
    # has none either - see the note in `branch_scope`. So the narrowing is by
    # whose scripts they are: the console that has been dispensing to this
    # person is the one that can answer what they asked.
    #
    # A message from somebody with no script anywhere stays visible to every
    # branch rather than to none. A question nobody can see is worse than one
    # two people can.
    from .worklist import started_here

    mine = started_here()
    if mine is not None:
        rows = rows.filter(or_(
            PatientMessage.patient_id.is_(None),
            PatientMessage.patient_id.in_(
                select(Prescription.patient_id).where(mine)),
            ~PatientMessage.patient_id.in_(select(Prescription.patient_id)),
        ))
    rows = rows.order_by(PatientMessage.asked_at.asc()).limit(limit).all()
    out = []
    for row in rows:
        patient = row.patient
        out.append({
            "id": row.id,
            "kind": row.kind,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else "A patient"),
            "patient_id": row.patient_id,
            "phone": (patient.phone or "") if patient else "",
            "body": row.body or "",
            "field": row.field or "",
            "field_said": FIELDS.get(row.field or "", ""),
            "proposed": row.proposed or "",
            # What it would replace, so a pharmacist can see the change rather
            # than only the proposal and go looking for the old one.
            "current": (getattr(patient, row.field, "") or ""
                        if patient and row.field else ""),
            "asked_at": row.asked_at,
        })
    return out


def reply(db: Session, *, message_id: int, user_id: int | None,
          text: str) -> PatientMessage | None:
    """Answer a question. Nothing on the record changes."""
    row = db.get(PatientMessage, message_id)
    if row is None or row.status != "asked":
        return None
    text = (text or "").strip()
    if not text:
        raise ValueError("Write the reply first.")
    row.status = "answered"
    row.reply = text[:600]
    row.answered_at = datetime.utcnow()
    row.answered_by_id = user_id
    _tell(db, row)
    return row


def apply(db: Session, *, message_id: int, user_id: int | None,
          accept: bool, note: str = "") -> PatientMessage | None:
    """Make the correction, or refuse it.

    THE ONLY PLACE A PROPOSAL TOUCHES THE RECORD, and it is reached from a
    staff session with a person behind it. The patient's account is not
    changed either way: it proved its own number and goes on proving it.
    """
    row = db.get(PatientMessage, message_id)
    if row is None or row.status != "asked" or row.kind != "detail":
        return None

    if accept:
        patient = db.get(Patient, row.patient_id)
        if patient is None:
            return None
        if row.field not in FIELDS:
            return None
        setattr(patient, row.field, row.proposed)
        row.status = "applied"
        row.reply = note.strip()[:600] or f"{FIELDS[row.field]} updated."
    else:
        if not (note or "").strip():
            raise ValueError(
                "Say why, so the patient is not left wondering whether it "
                "was done.")
        row.status = "declined"
        row.reply = note.strip()[:600]

    row.answered_at = datetime.utcnow()
    row.answered_by_id = user_id
    _tell(db, row)
    return row


def _tell(db: Session, row: PatientMessage) -> None:
    """The patient is told a reply exists, never what it says.

    A pharmacist's answer is the one thing in this feature that could be
    genuinely private, and a locked screen is where it would be read out.
    """
    db.commit()
    from . import patient_app

    patient_app.tell_the_patient(db, patient_id=row.patient_id,
                                 pharmacy_id=row.pharmacy_id,
                                 notice="answered",
                                 data={"message": row.id})
