"""What the medical aids owe this pharmacy, and how long they have owed it.

WHY THIS IS NOT THE RECOVERY SCREEN AGAIN

`claim_recovery` answers the dispenser's question: who has paid, who has not,
what is worth chasing this morning. This answers the bookkeeper's: how much is
owed, how old it is, and what share of it has gone past the age where it
usually stops arriving.

They share their arithmetic and differ in what they are for, which is why the
figures must agree to the cent — a pharmacy whose claims screen and whose
books disagree about what a funder owes has two numbers and no answer.

WHY THE AGE IS THE REPORT

A total is nearly useless alone. A pharmacy owed 80,000 is in good health if
all of it is current and in trouble if half is past ninety days, and the same
number appears on the balance sheet either way. The buckets are the report;
the total is the footnote.

PER CURRENCY, NEVER SUMMED

A pharmacy here claims in USD and in ZWG. The two are banked and reconciled
separately and there is no rate at which adding them means anything, so every
figure belongs to one currency and a book is never folded into another.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Claim, MedicalAid, RemittanceLine, Sale

#: How old, in days, and what to call it. The last bucket has no upper bound
#: and carries the weight: money past ninety days is money that needs a
#: telephone call today rather than a reminder next month.
BUCKETS = [(0, 30, "Under 30 days"),
           (31, 60, "31 to 60 days"),
           (61, 90, "61 to 90 days"),
           (91, 10_000, "Over 90 days")]

#: Past this, a claim is old enough that somebody has to do something about it
#: rather than wait. Named so the screen and the service cannot disagree.
STALE_FROM = 91


def _bucket(age: int) -> str:
    for low, high, name in BUCKETS:
        if low <= age <= high:
            return name
    return BUCKETS[-1][2]


def receivables(db: Session, *, days: int = 365,
                as_at: date | None = None) -> dict:
    """Every funder's outstanding claims, by age, per currency."""
    today = as_at or date.today()
    since = today - timedelta(days=max(1, days))

    paid_by_claim = dict(
        db.query(RemittanceLine.claim_id,
                 func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0))
        .filter(RemittanceLine.claim_id.isnot(None))
        .group_by(RemittanceLine.claim_id).all())

    # A REFUSED CLAIM IS NOT A RECEIVABLE, and the difference has to be said.
    #
    # The recovery screen excludes only reversed claims, because its question
    # is "what have we claimed and what came back". This is the books, and a
    # claim the funder has refused is money the pharmacy is not owed — it is
    # owed by the patient, or by nobody. So the two screens legitimately show
    # different totals.
    #
    # Two screens showing different totals for one thing is how a pharmacy
    # ends up with two numbers and no answer, so the refused figure is carried
    # here and stated, and an accountant reconciling the two can see the whole
    # of the difference in one line rather than hunting it.
    rows = (db.query(Claim, Sale, MedicalAid)
            .join(Sale, Claim.sale_id == Sale.id)
            .join(MedicalAid, Claim.medical_aid_id == MedicalAid.id)
            .filter(Claim.created_at >= datetime.combine(since,
                                                         datetime.min.time()))
            .filter(~Claim.status.in_(("reversed",)))
            .all())
    refused: dict[str, float] = {}

    # currency -> scheme_id -> the figures
    books: dict[str, dict[int, dict]] = {}
    for claim, sale, scheme in rows:
        claimed = round(float(claim.amount_claimed or 0), 2)
        paid = round(float(paid_by_claim.get(claim.id, 0.0)), 2)
        outstanding = round(claimed - paid, 2)

        # THE CLAIM'S OWN CURRENCY, falling back to the sale's for claims
        # raised before it carried one.
        currency = ((claim.currency_code or "").strip().upper()
                    or (sale.currency_code or "").strip().upper()
                    or "USD")
        raised = claim.created_at.date() if claim.created_at else today
        age = max(0, (today - raised).days)

        if (claim.status or "").lower() == "rejected":
            refused[currency] = round(refused.get(currency, 0.0) + claimed, 2)
            continue

        book = books.setdefault(currency, {})
        entry = book.setdefault(scheme.id, {
            "scheme_id": scheme.id, "scheme": scheme.name,
            "scripts": 0, "submitted": 0.0, "paid": 0.0, "outstanding": 0.0,
            "buckets": {name: 0.0 for _, _, name in BUCKETS},
            "oldest_days": 0})

        # SUBMITTED MEANS SUBMITTED. Counting only the claims still owed made
        # `paid` read zero on a book where everything settled — a receivables
        # report saying the funder has paid nothing is the one sentence it must
        # never say wrongly. Every claim counts towards submitted and paid;
        # only what is still owed is aged.
        entry["scripts"] += 1
        entry["submitted"] = round(entry["submitted"] + claimed, 2)
        entry["paid"] = round(entry["paid"] + paid, 2)
        if outstanding <= 0.004:
            continue
        entry["outstanding"] = round(entry["outstanding"] + outstanding, 2)
        entry["buckets"][_bucket(age)] = round(
            entry["buckets"][_bucket(age)] + outstanding, 2)
        entry["oldest_days"] = max(entry["oldest_days"], age)

    out = []
    for currency, schemes in sorted(books.items()):
        # Most owed first; a funder that has settled everything sits at the
        # bottom rather than vanishing, because "they are square with us" is
        # an answer somebody came for too.
        ranked = sorted(schemes.values(),
                        key=lambda s: (-s["outstanding"], -s["submitted"]))
        totals = {name: round(sum(s["buckets"][name] for s in ranked), 2)
                  for _, _, name in BUCKETS}
        owed = round(sum(s["outstanding"] for s in ranked), 2)
        stale = round(sum(s["buckets"][BUCKETS[-1][2]] for s in ranked), 2)
        out.append({
            "currency": currency,
            "schemes": ranked,
            "submitted": round(sum(s["submitted"] for s in ranked), 2),
            "paid": round(sum(s["paid"] for s in ranked), 2),
            "outstanding": owed,
            "buckets": totals,
            "past_90": stale,
            # THE SHARE THAT IS OLD, which is the health of the book. The same
            # total is a different business depending on this number.
            "past_90_percent": round((stale / owed) * 100, 1) if owed else 0.0,
            # What the recovery screen counts and this does not, so the two
            # can be reconciled in one line instead of hunted.
            "refused": refused.get(currency, 0.0),
            "says": _says(currency, owed, stale, len(ranked),
                          refused.get(currency, 0.0)),
        })

    out.sort(key=lambda b: -b["outstanding"])
    return {"as_at": today.isoformat(), "days": days,
            "books": out,
            "bucket_names": [name for _, _, name in BUCKETS]}


def _says(currency: str, owed: float, stale: float, schemes: int,
          refused: float = 0.0) -> str:
    """The book in one sentence, for somebody who reads nothing else."""
    if not owed:
        return f"Nothing is outstanding in {currency}."
    share = (stale / owed) * 100 if owed else 0
    note = (f" A further {currency} {refused:,.2f} was refused outright and "
            f"is not owed by anybody here, which is why the recovery screen "
            f"shows a larger figure." if refused else "")
    if not stale:
        return (f"{schemes} funder{'' if schemes == 1 else 's'} owe "
                f"{currency} {owed:,.2f}, and none of it is past ninety "
                f"days.{note}")
    return (f"{schemes} funder{'' if schemes == 1 else 's'} owe {currency} "
            f"{owed:,.2f}. {currency} {stale:,.2f} of that — {share:.0f}% — is "
            f"past ninety days, which is the part that needs a telephone call "
            f"rather than another reminder.{note}")
