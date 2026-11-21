"""Putting what the paper says onto the records, and only where it is blank.

WHAT THIS ANSWERS

A photographed script carries facts a pharmacy's own records often do not: a
date of birth, a membership number, a prescriber's AHFoZ number. Before this
module the reading could propose a patient and a prescriber and nothing else -
so a record with an empty date of birth stayed empty for ever, while the paper
that filled the script was sitting in the same photograph with the date of
birth written on it.

THE THREE CASES, AND WHY THEY GET THREE DIFFERENT ANSWERS

1. The record does not exist. That is an ADD, and it is not done here: it goes
   through `POST /api/patients` from the console's own form, prefilled with
   what was read, because that path holds the duplicate check that answers 409
   naming the person already on file. A patient created from an OCR'd name
   with no human looking at it is a register full of near-duplicates, and this
   product already has 172 of those to sort out.

2. The record exists and the field is EMPTY. That is a fill, and it is what
   this module does. Writing a fact into a blank cannot destroy anything, and
   the alternative is a dispensary that re-types the same date of birth every
   visit.

3. The record exists and the field says SOMETHING ELSE. That is a
   disagreement, and it is reported in words and changed by nobody. The paper
   is not automatically right - a surgery's letterhead carries last year's
   membership number as often as a pharmacy's record does - and a camera is
   not evidence enough to overwrite a fact a person typed. The dispenser is
   told the two differ and corrects whichever is wrong, deliberately, on the
   patient's own card.

WHAT IS NEVER FILLED

The name, because the name is what the record was matched ON and a reading
that got the name slightly wrong would rewrite the right person's name into
the wrong one. And the scheme: `the fund decides the verdict` was learned by
billing the wrong society twice, and a scheme name off a camera is a guess
with a claim behind it.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime

from sqlalchemy.orm import Session

from ..models import Doctor, Patient, PrescriptionCapture

log = logging.getLogger(__name__)


def _reading(row: PrescriptionCapture) -> dict:
    if not row.parsed_json:
        return {}
    try:
        got = json.loads(row.parsed_json)
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _a_date(said: str) -> date | None:
    """The one date a written date means, or none.

    Day first, same order as `prescription_read._dates`, and deliberately
    strict: a date this cannot read confidently is left for somebody to type,
    because a date of birth off by a month is a child on the wrong dose band.
    """
    said = (said or "").strip()
    if not said:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d",
                "%d %B %Y", "%d %b %Y"):
        try:
            got = datetime.strptime(said, fmt).date()
        except ValueError:
            continue
        if date(1900, 1, 1) <= got <= date.today():
            return got
    return None


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _put(row, field: str, wants, *, said: str, name: str,
         filled: list[str], differs: list[str]) -> None:
    """Write `wants` onto `row.field` if that field is empty; else report.

    One function for every field on both records, so there is exactly one
    place where a value is compared before it is written. The whole safety of
    this module is that comparison, and a second copy of it is a second place
    for it to be got wrong.
    """
    if wants in (None, ""):
        return
    has = getattr(row, field, None)
    if _blank(has):
        setattr(row, field, wants)
        filled.append(f"{name} {said}")
        return
    same = (has == wants)
    if not same and isinstance(has, str) and isinstance(wants, str):
        same = has.strip().lower() == wants.strip().lower()
    if not same:
        shown = has.isoformat() if isinstance(has, date) else str(has)
        differs.append(f"the script says {name} {said}, and the record says "
                       f"{shown}")


def fill_patient(db: Session, row: PrescriptionCapture,
                 patient: Patient) -> dict:
    """Put the script's own details onto a patient, where they are missing."""
    read = (_reading(row).get("patient") or {})
    filled: list[str] = []
    differs: list[str] = []

    born = _a_date(read.get("dob") or read.get("dob_read") or "")
    _put(patient, "date_of_birth", born,
         said=born.isoformat() if born else "", name="a date of birth of",
         filled=filled, differs=differs)
    member = (read.get("membership_read") or "").strip()
    _put(patient, "medical_aid_number", member, said=member,
         name="a membership number of", filled=filled, differs=differs)

    if filled:
        db.commit()
        log.info("Capture %s filled %s on patient %s", row.id,
                 ", ".join(filled), patient.id)
    return {"filled": filled, "differs": differs}


def fill_prescriber(db: Session, row: PrescriptionCapture,
                    doctor: Doctor) -> dict:
    """Put the script's own numbers onto a prescriber, where they are missing.

    The AHFoZ number earns this on its own: it is the number a claim is
    adjudicated against, `a refusal is the administrator's choice` was learned
    the hard way, and a prescriber taken off the national register arrives
    with no number at all - which the register's own screen already warns
    about. The script in the dispenser's hand usually has it printed.
    """
    read = (_reading(row).get("prescriber") or {})
    filled: list[str] = []
    differs: list[str] = []

    ahfoz = (read.get("ahfoz_read") or "").strip()
    _put(doctor, "ahfoz_number", ahfoz, said=ahfoz,
         name="an AHFoZ number of", filled=filled, differs=differs)
    practice = (read.get("practice_read") or "").strip()
    _put(doctor, "practice_number", practice, said=practice,
         name="a practice number of", filled=filled, differs=differs)

    if filled:
        db.commit()
        log.info("Capture %s filled %s on prescriber %s", row.id,
                 ", ".join(filled), doctor.id)
    return {"filled": filled, "differs": differs}


def said(filled: list[str], differs: list[str]) -> str:
    """What happened, as a sentence for the counter.

    Both halves, always. "Nothing was filled in" with no reason reads as a
    feature that did not work, when the true answer is usually that the record
    already had everything the paper does.
    """
    parts = []
    if filled:
        parts.append("Recorded " + ", ".join(filled) + ".")
    if differs:
        parts.append(("Nothing was changed where the two disagree: "
                      if filled else "Nothing was recorded, because ")
                     + "; ".join(differs)
                     + ". Correct whichever is wrong on the record itself.")
    if not parts:
        parts.append("There was nothing on the script this record was "
                     "missing.")
    return " ".join(parts)
