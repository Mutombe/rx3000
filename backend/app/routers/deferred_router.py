"""Claims held at the counter, waiting to be sent."""
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import desc, func
from sqlalchemy.orm import Session, joinedload

from ..auth import get_current_user
from ..database import get_db
from ..models import Claim, User
from ..services import claims_engine, currency as currency_svc

router = APIRouter(prefix="/api/claims", tags=["deferred-claims"],
                   dependencies=[Depends(get_current_user)])


def _row(claim: Claim) -> dict:
    return {
        "id": claim.id,
        "claim_number": claim.claim_number,
        "sale_id": claim.sale_id,
        "sale_number": claim.sale.sale_number if claim.sale else "",
        "patient_id": claim.patient_id,
        "patient_name": (f"{claim.patient.first_name} {claim.patient.last_name}".strip()
                         if claim.patient else ""),
        "medical_aid": claim.medical_aid.name if claim.medical_aid else "",
        "amount_claimed": claim.amount_claimed,
        # THE MONEY IT IS IN, WHICH THIS DID NOT SEND.
        #
        # Without it the screen has nothing to label the figure with, so it
        # formatted every amount in the BASE currency - `money()` falls back
        # to the base symbol when it is not told one. A held ZWG claim of
        # 6,370.00 therefore read as "$6,370.00" on a list beside USD claims
        # of forty dollars. Reported from the dispensary as "the numbers are
        # big - there may be ZiG figures displaying as USD", and on this
        # screen that is exactly what was happening.
        #
        # The claim carries its own currency and falls back to the sale's,
        # which is the same order `claim_recovery.books` reads them in.
        "currency": ((claim.currency_code or "").upper()
                     or (claim.sale.currency_code or "").upper()
                     if claim.sale else (claim.currency_code or "").upper()),
        "amount_approved": claim.amount_approved,
        "patient_liable": claim.patient_liable,
        "status": claim.status,
        "deferred_reason": claim.deferred_reason,
        "deferred_at": claim.deferred_at,
        "submitted_at": claim.submitted_at,
        "submit_attempts": claim.submit_attempts,
        "response_message": claim.response_message,
        "created_at": claim.created_at,
    }


@router.get("/deferred")
def deferred(limit: int = 200, db: Session = Depends(get_db)):
    """Claims held rather than sent.

    This is a work queue, not a report. Every row is money the pharmacy has
    dispensed against and not yet asked anybody for, and it stays here until
    somebody sends it, which is exactly why it has to be visible.
    """
    # `_row` names the sale, the patient and the scheme, and all three were
    # fetched one row at a time — thirty held claims cost sixty-five queries.
    rows = (db.query(Claim)
            .options(joinedload(Claim.sale), joinedload(Claim.patient),
                     joinedload(Claim.medical_aid))
            .filter(Claim.status == "deferred")
            .order_by(Claim.created_at).limit(limit).all())
    return [_row(c) for c in rows]


@router.get("/deferred/summary")
def deferred_summary(db: Session = Depends(get_db)):
    """How much is held, PER CURRENCY.

    `value_held` was one `sum(amount_claimed)` over every held claim and the
    message printed it as `{total:.2f}` with no currency on it at all - so a
    held ZWG claim was added to the USD ones and the result was shown as a
    bare number that reads as dollars. Nobody had seen it wrong yet only
    because every claim held today happens to be USD; the first ZWG one to
    be held would have made it wrong without changing anything.

    `held_by_currency` is the answer; `value_held` stays, as the total of
    the BASE currency alone, because that is a figure that means something
    and the field is already on the wire.
    """
    rows = (db.query(
                func.upper(func.coalesce(func.nullif(Claim.currency_code, ""),
                                         "")).label("currency"),
                func.count(Claim.id),
                func.coalesce(func.sum(Claim.amount_claimed), 0.0))
            .filter(Claim.status == "deferred")
            .group_by("currency").all())
    base = (currency_svc.base_code() or "USD").upper()
    by_currency = [{"currency": (cur or base), "held": n, "value": round(v, 2)}
                   for cur, n, v in rows]
    by_currency.sort(key=lambda r: -r["value"])
    count = sum(r["held"] for r in by_currency)
    in_base = sum(r["value"] for r in by_currency if r["currency"] == base)
    oldest = (db.query(Claim).filter(Claim.status == "deferred")
              .order_by(Claim.created_at).first())
    said = " and ".join(f"{r['held']} worth "
                        + (f"US${r['value']:,.2f}" if r["currency"] == "USD"
                           else f"{r['currency']} {r['value']:,.2f}")
                        for r in by_currency)
    return {
        "held": count,
        "value_held": round(in_base, 2),
        "held_by_currency": by_currency,
        "oldest_held_at": oldest.created_at if oldest else None,
        "message": ("" if not count else
                    f"{said} have been dispensed against and not submitted."),
    }


@router.post("/{claim_id}/submit")
def submit(claim_id: int, db: Session = Depends(get_db),
           _user: User = Depends(get_current_user)):
    """Send a held claim. The adjudication is the ordinary one."""
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    try:
        claims_engine.submit_deferred(db, claim)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _row(claim)


@router.post("/deferred/submit-all")
def submit_all(limit: int = Body(default=200, embed=True),
               db: Session = Depends(get_db)):
    """Send everything that is held — what a pharmacy does once the switch is back.

    One failure does not stop the rest: a claim that cannot be sent stays held
    and is reported, rather than aborting the run and leaving the queue in a
    state nobody can reason about.
    """
    rows = (db.query(Claim).filter(Claim.status == "deferred")
            .order_by(Claim.created_at).limit(limit).all())
    sent, failed = [], []
    for claim in rows:
        try:
            claims_engine.submit_deferred(db, claim)
            sent.append(_row(claim))
        except Exception as exc:                                # noqa: BLE001
            failed.append({"claim_number": claim.claim_number, "reason": str(exc)[:160]})
    return {"attempted": len(rows), "submitted": len(sent),
            "still_held": len(failed), "sent": sent, "failed": failed}
