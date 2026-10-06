"""One funder, and everything the pharmacy knows about dealing with them.

WHY A SCHEME NEEDED A PAGE

Every claims screen names one and none of them could open one. A scheme was a
word in a column — which is odd, because it is the single most consequential
counterparty a pharmacy has: it sets what a line is worth, when the claim must
go, when the money comes back, and what it will refuse. All of that existed,
scattered between a settings form nobody visits, a calendar, the recovery
figures and the remittance history.

WHAT BELONGS ON IT, IN THE ORDER SOMEBODY ASKS

  Are they paying us? The money first, because that is why anybody opens a
  funder: claimed, paid, outstanding, and how much of what was claimed has
  actually come back.

  What are they refusing, and why? The findings for this scheme alone — a
  tariff disagreement is one conversation with one funder, and this is that
  funder's page.

  When do they want claims and when do they pay? A cut-off missed costs a
  whole cycle, and it was answered from somebody's memory.

  What do they do to a line? The levy, the discount, the markup — the terms
  that decide what the pharmacy actually earns on their members.

WHAT IS DELIBERATELY NOT HERE

Their members. A scheme with four thousand patients is not a patient list, and
a page that tries to be one buries the four figures somebody came for. The
count is here and it is a link.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..models import (Claim, MedicalAid, Patient, PayOffice, Remittance,
                      RemittanceLine)
from . import claim_assessment, claim_recovery


def _dated_since(since: date):
    """Within the window, or undated — the same rule the other screens use."""
    return or_(Remittance.payment_date >= since,
               Remittance.payment_date.is_(None))


def overview(db: Session, scheme_id: int, *, days: int = 270) -> dict | None:
    """Everything one funder's page shows, in one answer."""
    scheme = db.get(MedicalAid, scheme_id)
    if scheme is None:
        return None
    since = date.today() - timedelta(days=max(1, days))

    # ---- the money, per currency, from the one place that computes it ------
    books = []
    for book in claim_recovery.books(db, days=days):
        row = next((r for r in book.schemes if r.scheme_id == scheme_id), None)
        if row is None:
            continue
        books.append({
            "currency": book.currency,
            "scripts": row.scripts,
            "claimed": round(row.claimed, 2),
            "paid": round(row.paid, 2),
            "outstanding": row.outstanding,
            "recovered": round((row.paid / row.claimed) * 100, 1)
            if row.claimed else 0.0,
            "remitted": row.remitted,
        })

    # ---- what they refuse, and what it costs -------------------------------
    findings = claim_assessment.findings(db, days=days, scheme_id=scheme_id)
    short = claim_assessment.lines(db, days=days, scheme_id=scheme_id, limit=1)

    # ---- how long they take, measured rather than remembered ---------------
    #
    # The agreement says one thing and the bank says another. This is the bank:
    # the days between a claim being raised and money arriving against it.
    paid_rows = (db.query(Claim.created_at, Remittance.payment_date)
                 .join(RemittanceLine, RemittanceLine.claim_id == Claim.id)
                 .join(Remittance, RemittanceLine.remittance_id == Remittance.id)
                 .filter(Claim.medical_aid_id == scheme_id)
                 .filter(RemittanceLine.amount_paid > 0)
                 .filter(Remittance.payment_date.isnot(None))
                 .filter(_dated_since(since))
                 .limit(2000).all())
    waits = [(paid - raised.date()).days
             for raised, paid in paid_rows
             if raised and paid and (paid - raised.date()).days >= 0]
    waits.sort()

    patients = (db.query(func.count(Patient.id))
                .filter(Patient.medical_aid_id == scheme_id).scalar() or 0)
    office = (db.get(PayOffice, scheme.pay_office_id)
              if scheme.pay_office_id else None)

    return {
        "id": scheme.id,
        "name": scheme.name,
        "scheme_code": scheme.scheme_code or "",
        "phone": scheme.phone or "",
        "currency_code": (scheme.currency_code or "").upper(),
        "pay_office": office.name if office is not None else "",
        "patients": patients,
        # When they want claims and when they pay. A cut-off missed costs a
        # whole cycle, and this was answered from somebody's memory.
        "claim_cutoff_day": scheme.claim_cutoff_day or 0,
        "settlement_day": scheme.settlement_day or 0,
        # What they do to a line.
        "levy_fixed": round(float(scheme.levy_fixed or 0), 2),
        "levy_percent": round(float(scheme.levy_percent or 0), 2),
        "discount_percent": round(float(scheme.discount_percent or 0), 2),
        "extra_markup_percent": round(float(scheme.extra_markup_percent or 0), 2),
        "biometric_required": bool(scheme.biometric_required),
        "realtime": bool(scheme.realtime),
        "books": books,
        "findings": findings,
        "short_payments": short["total"],
        # WITH THE CURRENCY IT IS IN. This was the plain sum of every shortfall
        # whatever currency it was in, and the page printed it with the biggest
        # book's symbol in front — so USD 15 short and ZWG 2,000 short read as
        # "US$2,015.00", a figure that is neither currency and matches nothing
        # anybody can count.
        "short_value": short["lost"],
        "short_currency": short.get("lost_currency", ""),
        "short_by_currency": short.get("by_currency", {}),
        # The middle wait rather than the mean: one claim settled after four
        # hundred days drags an average into uselessness, and the question is
        # "how long do they usually take".
        "typical_wait_days": waits[len(waits) // 2] if waits else None,
        "slowest_wait_days": waits[-1] if waits else None,
        "payments_seen": len(waits),
    }
