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

# A REMITTANCE WITH NO PAYMENT DATE IS STILL A REMITTANCE.
#
# Every money screen narrowed on `payment_date >= since`, which quietly
# excludes any advice that arrived without one — and a spreadsheet schedule
# very often has none, because the scheme is telling you what it owes rather
# than announcing a payment run. Imported, it matched 400 claims and then
# appeared on nothing: not the recovery figures, not the short payments, not
# the correction queue. 293 short payments invisible, and no error anywhere.
#
# Undated is included. A date nobody wrote down is not a reason to pretend the
# money did not arrive.
def DATED_SINCE(since):
    """Within the window, or undated."""
    from sqlalchemy import or_
    return or_(Remittance.payment_date >= since,
               Remittance.payment_date.is_(None))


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


def books(db: Session, *, days: int = 270,
          branch_id: int | None = None) -> list[Book]:
    """Every scheme's position, split by the currency the sale was in.

    NARROWED TO ONE SHOP WHERE ASKED. A group running three branches has one
    claims office and three sets of claims, and "which of my shops is not
    getting paid" is a different question from "how much are we owed" — the
    second is the owner's and the first is the one that finds the branch
    quietly failing to collect member numbers.

    The branch is on the SALE, like the currency, so it narrows in the same
    join rather than needing one of its own.
    """
    since, until = _window(days)

    # THE CLAIM'S OWN CURRENCY, FALLING BACK TO THE SALE'S.
    #
    # The claim carries it now, which is what stops a screen adding USD to ZWG
    # by forgetting the join. The fallback is not dead weight: claims raised
    # before the column existed hold an empty string until the backfill reaches
    # them, and on a live estate that is a window of minutes during which the
    # recovery screen must still be right.
    currency = func.upper(
        func.coalesce(
            func.nullif(Claim.currency_code, ""),
            func.nullif(Sale.currency_code, ""),
        ))

    rows = (
        db.query(
            currency.label("currency"),
            Claim.medical_aid_id.label("scheme_id"),
            MedicalAid.name.label("scheme"),
            func.count(Claim.id).label("scripts"),
            func.coalesce(func.sum(Claim.amount_claimed), 0.0).label("claimed"),
        )
        .join(Sale, Claim.sale_id == Sale.id)
        .join(MedicalAid, Claim.medical_aid_id == MedicalAid.id)
        .filter(Claim.created_at >= datetime.combine(since, datetime.min.time()))
        .filter(~Claim.status.in_(ANSWERED))
        .group_by(currency, Claim.medical_aid_id, MedicalAid.name)
    )
    if branch_id is not None:
        rows = rows.filter(Sale.branch_id == branch_id)
    rows = rows.all()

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
        .filter(DATED_SINCE(since))
        .group_by(Remittance.currency_code, Claim.medical_aid_id)
    )
    if branch_id is not None:
        # NARROWED ON BOTH SIDES OR NEITHER. A branch's claims measured against
        # the whole group's payments would report it as fully recovered, which
        # is the one wrong answer this screen must not give.
        paid_rows = (paid_rows.join(Sale, Claim.sale_id == Sale.id)
                     .filter(Sale.branch_id == branch_id))
    paid_rows = paid_rows.all()
    paid_by: dict[tuple[str, int], float] = {}
    for r in paid_rows:
        key = ((r.currency or "").strip().upper() or FALLBACK_CURRENCY, r.scheme_id)
        # Summed rather than assigned, for the same reason as above: two rows
        # for one scheme because one remittance left its currency blank would
        # otherwise report only whichever came last.
        paid_by[key] = paid_by.get(key, 0.0) + float(r.paid or 0)

    # MERGED AFTER NORMALISING, NOT BEFORE.
    #
    # The grouping happens in SQL on the raw `currency_code`, and the fallback
    # for a blank one is applied here — so a scheme with some sales written
    # "USD" and some written "" arrives as TWO rows that both belong to the
    # USD book. Against the real book that showed AHSS Zimbabwe twice, 76
    # scripts in one row and 54 in another, which reads as two schemes with
    # one name and makes every total on the row wrong.
    #
    # Found by running this against the actual database rather than against a
    # fixture, where every sale had a currency because I had written them.
    by_currency: dict[str, Book] = {}
    seen: dict[tuple[str, int], SchemeRow] = {}
    for r in rows:
        code = (r.currency or "").strip().upper() or FALLBACK_CURRENCY
        book = by_currency.setdefault(code, Book(currency=code))
        existing = seen.get((code, r.scheme_id))
        if existing is not None:
            existing.scripts += int(r.scripts or 0)
            existing.claimed += float(r.claimed or 0)
            continue
        row = SchemeRow(
            scheme_id=r.scheme_id, scheme=r.scheme,
            scripts=int(r.scripts or 0),
            claimed=float(r.claimed or 0),
            paid=paid_by.get((code, r.scheme_id), 0.0),
        )
        seen[(code, r.scheme_id)] = row
        book.schemes.append(row)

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
        .filter(DATED_SINCE(since))
        .group_by(Remittance.currency_code)
        .all()
    )
    return [
        {"currency": (r.currency or FALLBACK_CURRENCY).upper(),
         "lines": int(r.lines or 0), "amount": round(float(r.amount or 0), 2)}
        for r in rows if (r.lines or 0) > 0
    ]


def recovery(db: Session, *, days: int = 270, top: int = 10,
             branch_id: int | None = None) -> dict:
    """The whole screen, in one answer."""
    all_books = books(db, days=days, branch_id=branch_id)
    since, until = _window(days)
    return {
        "from": since.isoformat(), "until": until.isoformat(),
        "branch_id": branch_id,
        "books": [b.as_dict(top=top) for b in all_books],
        # Unallocated money is NOT narrowed by branch, on purpose: a payment
        # that is against no claim is against no branch either, so filtering it
        # by one would hide it from every shop at once.
        "unallocated": unallocated(db, days=days),
        # EVERY CURRENCY THE PHARMACY TRADES IN, not only the ones with a book
        # this window. A ZWG book with nothing in it is exactly what somebody
        # is checking when a funder has stopped paying in one currency, and
        # leaving it out hid the switch entirely on a tenant whose claims
        # happened to be all USD.
        "currencies": trading_currencies([b.currency for b in all_books]),
    }


def trading_currencies(found: list[str] | set[str]) -> list[str]:
    """Every currency a claims screen should offer a switch for.

    WHY NOT JUST THE ONES IN THE DATA. That is what the screens did first, and
    the switch vanished: this pharmacy trades in USD and ZWG, and its claims
    this window happened to be all USD, so a control the pharmacist was looking
    for was not drawn at all. "There is no USD/ZWG switch" was exactly right.

    An empty ZWG book is still a book somebody wants to see is empty — that is
    the whole question when a funder has stopped paying in one currency. So the
    jurisdiction's currencies come first, and anything found in the data that
    the jurisdiction does not list is added rather than dropped, because a
    remittance in ZAR is a fact whatever the settings say.
    """
    from ..config import settings

    out: list[str] = []
    for c in settings.jurisdiction.currencies:
        code = (c.code or "").upper()
        if code and code not in out:
            out.append(code)
    for code in sorted({(c or "").upper() for c in found if c}):
        if code not in out:
            out.append(code)
    return out
