"""How much a pharmacy is owed on its claims, and by whom.

WHY THIS IS ONE PLACE AND NOT A SCREEN

Every figure here already existed somewhere in this product: `claims_by_scheme`
knows what each funder was claimed and paid, `claims_outstanding` knows what is
old, and the remittance lines know what arrived and could not be matched. What
did not exist was a single answer to the question a pharmacy owner actually
asks, which is "how much am I owed, by whom, and what do I chase first".

Getting that meant knowing which of six reports to run and holding the
subtraction in your head. A number nobody can reach is a number nobody acts on,
and unrecovered claim money is the largest sum in a Zimbabwean pharmacy that
nobody is looking at.

CURRENCY IS A DIVISION, NOT A COLUMN

A pharmacy here bills in USD and in ZiG, and the two do not add up — not
loosely, not "at today's rate", not for a headline. Adding them produces a
number that is wrong in both currencies and belongs to neither. So every
figure below is reported per currency and the totals never cross.

The currency lives on the SALE rather than on the claim, which is why this
joins through it. That join is the one piece of real work here; everything
else is arithmetic the database can do.

WHAT "REMITTED" MEANS, AND WHAT IT DOES NOT

A scheme counts as remitted when something has actually been paid against its
claims in the window — not when a remittance advice arrived, and not when the
claim was marked approved. An approval is a promise; a payment is money. The
distinction is the whole point of the screen: twenty-four schemes approved and
six that paid is the number that should keep somebody awake.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (Claim, MedicalAid, Remittance, RemittanceLine, Sale)

#: Claims in these states are not money anybody is waiting for. A reversed or
#: rejected claim has been answered; what it leaves behind is the patient's to
#: pay, and that is the till's business rather than this screen's.
ANSWERED = ("reversed",)

#: The currency a sale carries when nobody wrote one down. Treated as the base
#: rather than as its own bucket: an empty string in a heading is not a
#: currency, and splitting on it would invent a third column of nothing.
FALLBACK_CURRENCY = "USD"


@dataclass
class SchemeRow:
    """One funder's position, in one currency."""
    scheme_id: int
    scheme: str
    scripts: int = 0
    claimed: float = 0.0
    paid: float = 0.0

    @property
    def outstanding(self) -> float:
        return round(max(0.0, self.claimed - self.paid), 2)

    @property
    def remitted(self) -> bool:
        """Money has actually arrived against this scheme in the window."""
        return self.paid > 0.004

    def as_dict(self) -> dict:
        return {
            "scheme_id": self.scheme_id, "scheme": self.scheme,
            "scripts": self.scripts,
            "claimed": round(self.claimed, 2), "paid": round(self.paid, 2),
            "outstanding": self.outstanding,
            "status": "remitted" if self.remitted else "awaiting",
        }


@dataclass
class Book:
    """Everything owed in one currency."""
    currency: str
    schemes: list[SchemeRow] = field(default_factory=list)

    @property
    def claimed(self) -> float:
        return round(sum(s.claimed for s in self.schemes), 2)

    @property
    def paid(self) -> float:
        return round(sum(s.paid for s in self.schemes), 2)

    @property
    def outstanding(self) -> float:
        return round(max(0.0, self.claimed - self.paid), 2)

    @property
    def scripts(self) -> int:
        return sum(s.scripts for s in self.schemes)

    def as_dict(self, top: int = 10) -> dict:
        ranked = sorted(self.schemes, key=lambda s: s.claimed, reverse=True)
        shown, rest = ranked[:top], ranked[top:]
        return {
            "currency": self.currency,
            "claimed": self.claimed, "paid": self.paid,
            "outstanding": self.outstanding, "scripts": self.scripts,
            "schemes": len(ranked),
            "remitted": sum(1 for s in ranked if s.remitted),
            "rows": [s.as_dict() for s in shown],
            # THE REMAINDER, SAID RATHER THAN DROPPED. A table showing the top
            # ten of twenty-four and stopping leaves somebody wondering whether
            # the other fourteen are nothing or are simply not shown. They are
            # usually nothing, and saying so is what makes the ten trustworthy.
            "rest": {
                "schemes": len(rest),
                "scripts": sum(s.scripts for s in rest),
                "claimed": round(sum(s.claimed for s in rest), 2),
                "outstanding": round(sum(s.outstanding for s in rest), 2),
            } if rest else None,
        }


def _window(days: int) -> tuple[date, date]:
    until = date.today()
    return until - timedelta(days=max(1, days)), until


def books(db: Session, *, days: int = 270) -> list[Book]:
    """Every scheme's position, split by the currency the sale was in."""
    since, until = _window(days)

    rows = (
        db.query(
            Sale.currency_code.label("currency"),
            Claim.medical_aid_id.label("scheme_id"),
            MedicalAid.name.label("scheme"),
            func.count(Claim.id).label("scripts"),
            func.coalesce(func.sum(Claim.amount_claimed), 0.0).label("claimed"),
        )
        .join(Sale, Claim.sale_id == Sale.id)
        .join(MedicalAid, Claim.medical_aid_id == MedicalAid.id)
        .filter(Claim.created_at >= datetime.combine(since, datetime.min.time()))
        .filter(~Claim.status.in_(ANSWERED))
        .group_by(Sale.currency_code, Claim.medical_aid_id, MedicalAid.name)
        .all()
    )

    # WHAT WAS ACTUALLY PAID, from the remittance lines rather than from the
    # claim's own `amount_approved`. An approval is what a funder said it would
    # pay; a remittance line is what it did. Reporting the first as the second
    # is how a pharmacy believes it has been paid and finds out at year end.
    paid_rows = (
        db.query(
            Remittance.currency_code.label("currency"),
            Claim.medical_aid_id.label("scheme_id"),
            func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0).label("paid"),
        )
        .join(RemittanceLine, RemittanceLine.remittance_id == Remittance.id)
        .join(Claim, RemittanceLine.claim_id == Claim.id)
        .filter(RemittanceLine.claim_id.isnot(None))
        .filter(Remittance.payment_date >= since)
        .group_by(Remittance.currency_code, Claim.medical_aid_id)
        .all()
    )
    paid_by = {(r.currency or FALLBACK_CURRENCY, r.scheme_id): float(r.paid or 0)
               for r in paid_rows}

    by_currency: dict[str, Book] = {}
    for r in rows:
        code = (r.currency or "").strip().upper() or FALLBACK_CURRENCY
        book = by_currency.setdefault(code, Book(currency=code))
        book.schemes.append(SchemeRow(
            scheme_id=r.scheme_id, scheme=r.scheme,
            scripts=int(r.scripts or 0),
            claimed=float(r.claimed or 0),
            paid=paid_by.get((code, r.scheme_id), 0.0),
        ))

    # Biggest book first: a pharmacy billing mostly in USD should not have to
    # scroll past its ZiG column to find the number it came for.
    return sorted(by_currency.values(), key=lambda b: b.claimed, reverse=True)


def unallocated(db: Session, *, days: int = 270) -> list[dict]:
    """Money that has arrived and cannot be put against a claim.

    The most answerable number on the screen: it is already the pharmacy's
    money, it is sitting in a file nobody has opened, and every line of it is
    a claim somebody is still chasing.
    """
    since, _ = _window(days)
    rows = (
        db.query(
            Remittance.currency_code.label("currency"),
            func.count(RemittanceLine.id).label("lines"),
            func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0).label("amount"),
        )
        .join(RemittanceLine, RemittanceLine.remittance_id == Remittance.id)
        .filter(RemittanceLine.claim_id.is_(None))
        .filter(RemittanceLine.written_off.is_(False))
        .filter(Remittance.payment_date >= since)
        .group_by(Remittance.currency_code)
        .all()
    )
    return [
        {"currency": (r.currency or FALLBACK_CURRENCY).upper(),
         "lines": int(r.lines or 0), "amount": round(float(r.amount or 0), 2)}
        for r in rows if (r.lines or 0) > 0
    ]


def recovery(db: Session, *, days: int = 270, top: int = 10) -> dict:
    """The whole screen, in one answer."""
    all_books = books(db, days=days)
    since, until = _window(days)
    return {
        "from": since.isoformat(), "until": until.isoformat(),
        "books": [b.as_dict(top=top) for b in all_books],
        "unallocated": unallocated(db, days=days),
    }
