"""The queues where a payment has been identified and still cannot be settled.

One router rather than four, because they are one question asked four ways -
see `services/claim_recon`. Keeping them together is also what keeps the
counts honest: the tab badges come from the same pass that builds the rows,
so a strip saying three cannot sit above a list of five.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import User
from ..services import claim_recon

router = APIRouter(prefix="/api/claim-recon", tags=["claim reconciliation"],
                   dependencies=[Depends(get_current_user)])


def _named(user: User) -> str:
    return (user.full_name or user.username or "somebody").strip()


def _ask(call, *args, **kwargs):
    """Run an action and turn its refusal into something a screen can show.

    `claim_matching.attach` refuses in sentences - "This is FBC paying a
    CIMAS claim. That does happen ... but it has to be said out loud". Those
    sentences are the product, so they are passed through rather than
    replaced with a status code and a shrug.
    """
    try:
        return call(*args, **kwargs)
    except ValueError as refusal:
        raise HTTPException(status_code=409, detail=str(refusal))


@router.get("/counts")
def counts(db: Session = Depends(get_db)):
    """The badge numbers for the tab strip.

    Nulls rather than noughts where a queue is empty: the strip renders a
    count only when there is one, because "Cross-scheme (0)" reads as a
    broken counter rather than as nothing to do.
    """
    return claim_recon.counts(db)


@router.get("/cross-scheme")
def cross_scheme(db: Session = Depends(get_db)):
    found = claim_recon.disagreements(db)[claim_recon.SCHEME]
    return {"rows": found,
            "value": round(sum(r["paid"] for r in found), 2),
            "nothing": "" if found else (
                "No payment is waiting on a cross-scheme decision. Where a "
                "funder settles another scheme's claim it appears here "
                "first, because the reference being ours is not on its own "
                "a reason to take another funder's money against it.")}


@router.post("/cross-scheme/{line_id}/authorise")
def authorise(line_id: int, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    return _ask(claim_recon.authorise_cross_scheme, db, line_id, _named(user))


@router.get("/currency")
def currency(db: Session = Depends(get_db)):
    found = claim_recon.disagreements(db)[claim_recon.CURRENCY]
    return {"rows": found,
            "nothing": "" if found else (
                "Nothing is waiting on a currency decision. A claim settled "
                "in the currency it was filed in needs no rate, and one "
                "settled in another appears here until somebody chooses "
                "the rate it is credited at.")}


@router.post("/currency/{line_id}/convert")
def convert(line_id: int, rate: float = Body(..., embed=True),
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """Credit the payment at a rate THE PERSON chose.

    The rate arrives from the browser on purpose: the screen offers the one
    on record for that claim's own date and the operator may type a
    different one, because the rate they were actually paid at is a fact
    about a bank statement rather than about our rate table. It is recorded
    with their name against it.
    """
    return _ask(claim_recon.convert, db, line_id, rate, _named(user))


@router.get("/member")
def member(db: Session = Depends(get_db)):
    found = claim_recon.disagreements(db)[claim_recon.MEMBER]
    return {"rows": found,
            "nothing": "" if found else (
                "No payment names a membership this pharmacy does not hold "
                "for the claim it quotes. A dependant billed under the "
                "policyholder shows up here, and the dependant code itself "
                "no longer does - it is ignored on both sides when a "
                "payment is matched.")}


@router.post("/member/{line_id}/accept")
def accept(line_id: int, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    return _ask(claim_recon.accept_member, db, line_id, _named(user))


@router.post("/{line_id}/set-aside")
def set_aside(line_id: int, why: str = Body("", embed=True),
              db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    """Take a line off a decision list without settling it.

    Shared by all three queues because it means the same thing in each: a
    person looked and said this payment is not for the claim its reference
    names. It is not a write-off; the money goes back to the unallocated
    pool to wait for the claim it does belong to.
    """
    return _ask(claim_recon.set_aside, db, line_id, why, _named(user))


@router.get("/nh263")
def nh263(days: int = 180, scheme_id: int | None = None, state: str = "",
          page: int = 1, per_page: int = 100,
          db: Session = Depends(get_db)):
    """What NH263 said about each claim, beside what the money says.

    Read off the claims rather than uploaded. We submit to NH263 live and
    keep their answer - the transaction number, the status, the amount
    allowed - so the reconciliation that other systems do by matching an
    uploaded report back to a schedule is a read here, and better evidence:
    it is what NH263 told us about THIS claim.
    """
    return claim_recon.nh263(db, days=days, scheme_id=scheme_id,
                             state=state, page=page, per_page=per_page)


@router.get("/aging")
def aging(currency: str = "", scheme_id: int | None = None,
          page: int = 1, per_page: int = 100,
          db: Session = Depends(get_db)):
    return claim_recon.aging(db, currency=currency, scheme_id=scheme_id,
                             page=page, per_page=per_page)
