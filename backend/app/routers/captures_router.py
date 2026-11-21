"""What the counter asks about a photograph its phone just sent.

THE OTHER HALF OF THE ASYMMETRY

The phone posts an image and is told "sent". Everything that came out of
reading it is served from here instead, to a signed-in dispenser at the
counter, on their own authority and inside their own pharmacy. That split is
the whole security story of this feature: health data goes UP under a
three-minute pairing token and comes back DOWN only to somebody who signed in.

WHY A POLL AND NOT A PUSH

The counter is already told, over the stream it holds, that a capture
happened. What it then wants is a record with a state, and a record is
fetched. Two seconds of polling a tiny indexed row is not worth a second
transport, and a GET survives a page reload in a way a frame that has already
been delivered does not.
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import (Doctor, Patient, Prescription,
                      PrescriptionCapture, ScannerLink, User)
from ..services import capture_records, prescription_capture

router = APIRouter(prefix="/api/captures", tags=["captures"])


def _mine(db: Session, capture_id: int, user: User) -> PrescriptionCapture:
    """A capture this person is entitled to see.

    The tenant filter already keeps one pharmacy out of another's, which is
    the line that matters. Beyond it, a capture is readable by anybody at the
    counter rather than only by whoever happens to own the pairing: a phone is
    passed between the two people on a till, and a photograph that only the
    person who pressed pair can see is a photograph that gets taken twice.
    """
    row = db.get(PrescriptionCapture, capture_id)
    if row is None:
        raise HTTPException(404, "That capture is not on file. It may have "
                                 "been taken on another pharmacy's counter.")
    return row


@router.get("/latest")
def latest(db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    """The newest capture on any pairing this person holds, if there is one.

    For a console that knows a photograph was taken and has lost the id -
    which is what a reload during a reading looks like, and reloading is the
    first thing anybody does to a screen that seems stuck.
    """
    links = (db.query(ScannerLink.id)
             .filter(ScannerLink.user_id == user.id)
             .order_by(ScannerLink.id.desc()).limit(10).all())
    row = prescription_capture.latest_for(db, [i for (i,) in links])
    if row is None:
        return {"capture": None,
                "message": "No script has been photographed at this counter "
                           "recently."}
    return {"capture": prescription_capture.shape(row)}


@router.get("/{capture_id}")
def one(capture_id: int, db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    """A capture, with its state and whatever the reading proposed.

    Asked repeatedly while `reading` is true. That is the loop the station's
    skeletons are standing in for, and it is also why `shape` turns a reading
    that has been going too long into a plain failure: a console that polls
    for ever is a console that never says anything.
    """
    return prescription_capture.shape(_mine(db, capture_id, user))


@router.post("/{capture_id}/used")
def used(capture_id: int, body: dict = Body(default={}),
         db: Session = Depends(get_db),
         user: User = Depends(get_current_user)):
    """A dispenser took this proposal onto a script.

    Bookkeeping after the fact, not the act: the script was written by the
    dispensing code on the dispenser's own authority. What this adds is the
    link between the paper and the script built from it, which is the thing a
    funder asks for eighteen months later - and which is why nobody has to
    upload the prescription separately afterwards.
    """
    row = _mine(db, capture_id, user)
    prescription_id = body.get("prescription_id")
    if not isinstance(prescription_id, int):
        raise HTTPException(400, "Say which script this photograph was used "
                                 "on.")
    script = db.get(Prescription, prescription_id)
    if script is None:
        raise HTTPException(404, "That script is not on file.")
    prescription_capture.used_on(db, row, script.id)
    return {"ok": True, "capture": prescription_capture.shape(row),
            "message": "The photograph is filed against this script."}


@router.post("/{capture_id}/fill")
def fill(capture_id: int, body: dict = Body(default={}),
         db: Session = Depends(get_db),
         user: User = Depends(get_current_user)):
    """Put what the script says onto the records, where they are blank.

    One endpoint for both the patient and the prescriber because from the
    dispenser's side it is one act - "the paper knows more than we do, write
    it down" - and because the rule it enforces is the same for both and must
    live in one place. See `services/capture_records` for which fields are
    filled, which are never touched, and why a disagreement is reported
    rather than resolved.
    """
    row = _mine(db, capture_id, user)
    out: dict = {"patient": None, "prescriber": None}
    filled: list[str] = []
    differs: list[str] = []

    patient_id = body.get("patient_id")
    if isinstance(patient_id, int):
        who = db.get(Patient, patient_id)
        if who is None:
            raise HTTPException(404, "That patient is not on file.")
        got = capture_records.fill_patient(db, row, who)
        out["patient"] = got
        filled += got["filled"]
        differs += got["differs"]

    doctor_id = body.get("doctor_id")
    if isinstance(doctor_id, int):
        whom = db.get(Doctor, doctor_id)
        if whom is None:
            raise HTTPException(404, "That prescriber is not on file.")
        got = capture_records.fill_prescriber(db, row, whom)
        out["prescriber"] = got
        filled += got["filled"]
        differs += got["differs"]

    if out["patient"] is None and out["prescriber"] is None:
        raise HTTPException(400, "Say which record the script should be "
                                 "written onto.")
    return {"ok": True, "filled": filled, "differs": differs,
            "message": capture_records.said(filled, differs),
            **out}


@router.post("/{capture_id}/discard")
def discard(capture_id: int, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """Throw the proposal away, keeping the photograph.

    The image stays: it is the pharmacy's own record of paper that was handed
    over a counter, and a dispenser deciding not to use a reading is not a
    dispenser saying the photograph never happened.
    """
    row = _mine(db, capture_id, user)
    if row.state in ("reading", "read"):
        row.state = "discarded"
        db.commit()
    return {"ok": True, "capture": prescription_capture.shape(row),
            "message": "That reading was discarded. The photograph is still "
                       "on file."}
