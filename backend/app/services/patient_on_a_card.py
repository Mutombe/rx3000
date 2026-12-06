"""Who is already on a membership number, before anybody is added on one.

WHAT THIS PROTECTS, and it is measured rather than feared. 958 of this
pharmacy's 3,950 membership numbers are stored with the dependant code glued
to the end - "2015582351-00". A counter who types "2015582351-01" off a card
finds nothing by exact match, and a feature that then offers to create the
patient has just made a second record for somebody already in the book, with
a different card string, which no later search will ever reconcile.

Duplicate patients are the quietest kind of damage this product can do: the
history splits, the repeats split, the debtor balance splits, and nobody
notices until a refill is refused for a patient who has one.

SO "NOT ON FILE" IS A CLAIM THAT HAS TO BE EARNED. This widens the question
from "is this exact string on file" to "could anybody on file be this card",
using `nexus_member.membership_stem`, which takes formatting and the
dependant code off both sides: "2015582351-04", "2015 582 351" and
"2015582351" all reduce to one thing.

A WIDENING, NEVER AN ANSWER. `membership_stem`'s own note says it must not
be used to decide two records ARE the same patient, and this does not: it
decides only whether to SHOW somebody before offering to create. Erring wide
shows a counter one extra name; erring narrow splits a patient in two.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Patient
from . import nexus_member


def _stem(number: str) -> str:
    try:
        return (nexus_member.membership_stem(number) or "").strip().lower()
    except Exception:                                          # noqa: BLE001
        # Never the reason a counter cannot look somebody up. An unparseable
        # number falls back to the string itself, which is what an exact
        # match would have used anyway.
        return "".join(ch for ch in str(number or "").lower() if ch.isalnum())


def already_on_this_card(db: Session, number: str,
                         scheme_id: int | None = None,
                         dependent_code: str | None = None) -> list[Patient]:
    """Everybody on file who could be the holder of this membership number.

    Scoped by the session's pharmacy, as every patient read is. Pass
    `scheme_id` to narrow to one medical aid; without it the same number
    under two societies is returned, which is rare and worth seeing.

    IN PYTHON, NOT IN SQL, deliberately. The stem has to come off BOTH
    sides and no database here can call it, so a LIKE would match
    "2015582351-00" and miss "2015 582 351" - and the spaced form is the
    one a reconciliation has already been caught by. This reads one short
    column for the shop's patients and compares; it runs once, when
    somebody is about to add a patient, not on every keystroke.
    """
    want = _stem(number)
    if not want:
        return []
    #: A CARD IS A HOUSEHOLD; A PATIENT IS A CARD AND A SUFFIX.
    #
    #: Membership 14305110 is held by a father at 00, a daughter at 01 and
    #: a son at 02. Searching it should show every one of them who is on
    #: file - so the search calls this with no code. But DECIDING WHETHER
    #: SOMEBODY IS ALREADY HERE before adding one of them must compare the
    #: code too, or adding the daughter finds the father and hands him
    #: back. That is the same split-patient fault this module exists to
    #: prevent, arriving from the other direction.
    code = None if dependent_code is None else (dependent_code or "").strip()
    rows = (db.query(Patient)
              .filter(Patient.medical_aid_number.isnot(None),
                      Patient.medical_aid_number != ""))
    if scheme_id:
        rows = rows.filter(Patient.medical_aid_id == scheme_id)
    on_the_card = [p for p in rows.all()
                   if _stem(getattr(p, "medical_aid_number", "")) == want]
    if code is None:
        return on_the_card
    return [p for p in on_the_card
            if str(getattr(p, "dependent_code", "") or "").strip().lstrip("0")
            == code.lstrip("0")]


def is_nobody_yet(db: Session, number: str,
                  scheme_id: int | None = None) -> bool:
    """Whether it is honest to say this card is not on file."""
    return not already_on_this_card(db, number, scheme_id)
