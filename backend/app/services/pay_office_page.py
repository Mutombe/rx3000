"""One pay office, and everything that goes through it.

WHAT A PAY OFFICE IS, AND WHY IT NEEDED A PAGE

A funder is who owes the money. A pay office is where the claim is SENT — the
address, real or electronic, that a batch goes to. Several schemes share one;
CIMAS and its ZiG arm and its healthguard product may all be submitted to the
same desk, and a batch is addressed to the office rather than to the scheme.

So the claiming screen is organised by pay office — what is waiting for each,
when each one's cut-off falls, which batches have gone — and the office itself
was the only thing on that screen that opened nothing. A name in bold, eight
times over, on the screen where the week's claiming is planned.

WHAT IT ANSWERS

Who they are and how claims reach them. Which funders send through them, since
that is what makes an office matter at all. What has gone, in batches, and how
each was answered. And what is sitting waiting to go, which is the number the
person on that screen is actually working from.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (Claim, ClaimBatch, MedicalAid, PayOffice, RemittanceLine,
                      Sale)

#: A claim that has been answered one way or the other is not waiting to go.
ANSWERED = ("reversed", "rejected")


def overview(db: Session, office_id: int, *, days: int = 270) -> dict | None:
    """Everything one pay office's page shows, in one answer."""
    office = db.get(PayOffice, office_id)
    if office is None:
        return None
    since = date.today() - timedelta(days=max(1, days))

    # ---- the funders that send through it ---------------------------------
    #
    # This is what makes an office matter: on its own it is an address, and a
    # pharmacist looking at it wants to know whose money is behind it.
    schemes = (db.query(MedicalAid)
               .filter(MedicalAid.pay_office_id == office_id)
               .order_by(MedicalAid.name).all())
    scheme_ids = [s.id for s in schemes]

    paid_by_claim = dict(
        db.query(RemittanceLine.claim_id,
                 func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0))
        .filter(RemittanceLine.claim_id.isnot(None))
        .group_by(RemittanceLine.claim_id).all())

    # ---- what each funder has outstanding through this office -------------
    by_scheme = []
    waiting: dict[str, dict] = {}
    if scheme_ids:
        rows = (db.query(Claim, Sale)
                .join(Sale, Claim.sale_id == Sale.id)
                .filter(Claim.medical_aid_id.in_(scheme_ids))
                .filter(Claim.created_at >= datetime.combine(
                    since, datetime.min.time()))
                .filter(~Claim.status.in_(("reversed",)))
                .all())

        tally: dict[int, dict] = {}
        for claim, sale in rows:
            currency = ((claim.currency_code or "").strip().upper()
                        or (sale.currency_code or "").strip().upper() or "USD")
            claimed = round(float(claim.amount_claimed or 0), 2)
            got = round(float(paid_by_claim.get(claim.id, 0.0)), 2)
            owed = round(max(0.0, claimed - got), 2)

            entry = tally.setdefault(claim.medical_aid_id, {
                "scheme_id": claim.medical_aid_id,
                "scheme": next((s.name for s in schemes
                                if s.id == claim.medical_aid_id), "a funder"),
                "scripts": 0, "claimed": 0.0, "paid": 0.0, "outstanding": 0.0,
                "currency": currency, "unbatched": 0})
            entry["scripts"] += 1
            entry["claimed"] = round(entry["claimed"] + claimed, 2)
            entry["paid"] = round(entry["paid"] + got, 2)
            entry["outstanding"] = round(entry["outstanding"] + owed, 2)

            # NOT YET IN A BATCH, which is the number the claiming screen is
            # built around: a claim nobody has batched has not been sent, and
            # a funder cannot refuse what it never received.
            if claim.batch_id is None and (claim.status or "") not in ANSWERED:
                entry["unbatched"] += 1
                book = waiting.setdefault(currency, {"currency": currency,
                                                     "scripts": 0,
                                                     "value": 0.0})
                book["scripts"] += 1
                book["value"] = round(book["value"] + claimed, 2)

        by_scheme = sorted(tally.values(), key=lambda s: -s["outstanding"])

    # ---- the batches that have gone to it ---------------------------------
    batches = (db.query(ClaimBatch)
               .filter(ClaimBatch.pay_office_id == office_id)
               .order_by(ClaimBatch.id.desc()).limit(25).all())
    sent = [{
        "id": b.id,
        "batch_number": b.batch_number,
        "status": b.status or "",
        "claim_count": getattr(b, "claim_count", 0) or 0,
        "period_from": (b.period_from.isoformat()
                        if getattr(b, "period_from", None) else None),
        "period_to": (b.period_to.isoformat()
                      if getattr(b, "period_to", None) else None),
    } for b in batches]

    owed = round(sum(s["outstanding"] for s in by_scheme), 2)
    return {
        "id": office.id,
        "code": office.code or "",
        "name": office.name,
        "active": bool(office.active),
        # HOW CLAIMS REACH THEM, in words. "manual" on a screen is a stored
        # value; what it means is that somebody carries or emails the batch.
        "submission": office.submission or "manual",
        "submission_says": ("Claims go through as they are dispensed"
                            if (office.submission or "") == "realtime"
                            else "Claims are sent in batches"),
        "contact": office.contact or "",
        "phone": office.phone or "",
        "email": office.email or "",
        "schemes": [{"id": s.id, "name": s.name,
                     "scheme_code": s.scheme_code or ""} for s in schemes],
        "by_scheme": by_scheme,
        "waiting": sorted(waiting.values(), key=lambda b: -b["value"]),
        "batches": sent,
        "outstanding": owed,
        "says": _says(office, schemes, waiting, owed),
    }


def _says(office, schemes, waiting, owed: float) -> str:
    """The office in one sentence, for somebody who reads nothing else."""
    if not schemes:
        return (f"No funder is set to submit through {office.name}, so nothing "
                f"is claimed here. A scheme is pointed at a pay office on the "
                f"scheme's own page.")
    unsent = sum(b["scripts"] for b in waiting.values())
    who = (f"{len(schemes)} funder{'' if len(schemes) == 1 else 's'} "
           f"{'submits' if len(schemes) == 1 else 'submit'} through "
           f"{office.name}")
    if not unsent:
        return f"{who}, and nothing is waiting to be batched."
    money = "; ".join(f"{b['currency']} {b['value']:,.2f}"
                      for b in sorted(waiting.values(),
                                      key=lambda b: -b["value"]))
    return (f"{who}. {unsent} script{'' if unsent == 1 else 's'} worth {money} "
            f"have not been put in a batch yet, so the funder has not seen "
            f"them.")
