"""Trading periods and step-up authorisation."""
from datetime import date

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from sqlalchemy import desc
from sqlalchemy.orm import Session

from .. import auth
from ..auth import acting_user, get_current_user
from ..database import get_db
from ..models import StepUpGrant, TradingPeriod, User
from ..services import at_the_counter, periods, pins, stepup

router = APIRouter(prefix="/api", tags=["periods"],
                   dependencies=[Depends(get_current_user)])


# ---------------------------------------------------------------------------
# Step-up authorisation
# ---------------------------------------------------------------------------

def require_step_up(action_key: str):
    """Dependency: this endpoint needs a fresh, single-use authorisation.

    The token arrives in a header rather than the body so that protecting an
    endpoint never changes its payload — a route can be made sensitive without
    every caller having to be rewritten.
    """
    def checker(request: Request,
                x_step_up: str = Header(default=""),
                db: Session = Depends(get_db),
                user: User = Depends(acting_user)) -> StepUpGrant:
        # THE ACTING PERSON, which moves all eleven protected routes at once.
        #
        # `stepup.redeem` refuses a grant whose `requested_by_id` is not the
        # person spending it, and that rule is right: a 180-second void grant
        # issued to Jane must not be spendable by Mary. Its only fault was
        # that `actor` had never been anything but the session, so on a shared
        # till the grant belonged to whoever signed in that morning.
        #
        # This and the mint below have to change TOGETHER. One without the
        # other means every step-up on a confirmed till is refused with "that
        # authorisation was issued to a different user" - the grant minted
        # against one person and redeemed against another.
        if not x_step_up:
            detail = {"error_code": "STEP_UP_REQUIRED", **stepup.describe(action_key)}
            detail["message"] = (
                # THE DIALOG ASKS FOR A CODE, so this says code. StepUp.tsx
                # leads with the PIN and keeps the password as the way out
                # for whoever has not set one - "a password typed there is
                # a password read over a shoulder". The message said
                # password anyway, so the one time a counter saw these
                # words instead of the dialog, it read as a demand to
                # retype a login in the middle of a dispensing.
                f"'{detail.get('name', action_key)}' needs your code before it "
                "can be done. " + ("Ask "
                               + stepup.approvers_phrase(detail.get("approvers", []))
                               + " to approve it."
                               if not detail.get("self_approval") else
                               "Enter your code to confirm."))
            # 428 Precondition Required, not 401. A 401 means "you are not
            # signed in", and any sane client responds by sending the user to
            # the login screen, which here would log a cashier out for trying
            # to void a sale. This is "signed in, but this action needs more".
            raise HTTPException(status_code=428, detail=detail)
        try:
            spent = stepup.redeem(db, action_key=action_key, token=x_step_up,
                                  actor=user)
            # NAMED ON THE TRAIL. `AuditLog.capability` is the one column
            # every reader of "which protected thing was this" looks at, and
            # the notice that tells somebody their own code was used is built
            # from it. A grant spent without saying so leaves that notice
            # blind to exactly the acts it exists for.
            request.state.spend_capability = action_key
            return spent
        except stepup.StepUpError as exc:
            raise HTTPException(status_code=403, detail={
                "error_code": "STEP_UP_INVALID", "message": str(exc)}) from exc
    return checker


@router.get("/step-up/actions")
def protected_actions():
    """Every action that needs a password, and why. Published so the UI can explain."""
    return stepup.catalogue()


@router.post("/step-up")
def request_step_up(request: Request,
                    action: str = Body(...), password: str = Body(default=""),
                    pin: str = Body(default=""),
                    approver: str = Body(default=""), context: str = Body(default=""),
                    approver_id: int = Body(default=0),
                    db: Session = Depends(get_db),
                    user: User = Depends(acting_user),
                    terminal=Depends(auth.this_terminal)):
    """Ask for authority to perform one action, once.

    `approver` names the supervisor typing their own password on someone
    else's till; `approver_id` is the same person TAPPED from the roster
    rather than typed, which is how a pharmacist's username stops ending up
    on a sticky note beside the till. Omit both to re-authenticate as
    yourself.

    MINTED AGAINST THE ACTING PERSON, and it has to be. See `require_step_up`
    above: the grant is redeemed against whoever is standing at the keyboard,
    so a grant minted against the session would be refused on the very next
    request by the rule that makes grants non-transferable.

    ONE CODE WHERE ONE PERSON IS ENOUGH.

    On a till where nobody has named themselves - which on a
    `till.confirm_every_write` branch is the resting state - a protected act
    used to cost the same person two codes thirty seconds apart: the till's
    own grid asking who is there, then this prompt asking them to prove it
    again for one act. The second prompt reads as the software not having
    listened, and that is how a counter arrives at two people sharing one
    code.

    So where nobody is named and a tapped person's own code is accepted here,
    that answers both questions and an actor token for them comes back
    alongside the grant. One tap, one code.

    NOT for `sale.void`, `sale.price_override` or `stocktake.close`. Those
    declare `self_approval=False` because the second person IS the control,
    and a prompt that let one code serve as both the actor's and the
    approver's would be the control quietly removing itself - the worst
    possible way to lose it, since every screen would look right. There, the
    till names somebody first and this prompt asks a second person, which is
    two codes and the correct number for an act that needs two people.
    """
    # NOBODY NAMED, WHICH IS TWO BASES AND NOT ONE.
    #
    # `"session"` is a person who signed in and has not confirmed since;
    # `"terminal"` is the shop's own session, where there is no person at all.
    # Both mean "no one has put their name to this till", which is the
    # condition the one-code path is for - and a till is the case it matters
    # most for, because nobody is ever signed in on one.
    unnamed = getattr(request.state, "actor_basis", "session") in (
        "session", "terminal")
    protected = stepup.ACTIONS.get(action)
    tapped = None
    if (unnamed and pin and approver_id and approver_id != user.id
            and protected is not None and protected.self_approval):
        tapped = (db.query(User)
                  .filter(User.id == approver_id, User.active).first())

    # AND NOBODY TAPPED AT ALL, SO THE CODE SAYS WHO IT WAS.
    #
    # This is the rule the whole four-digit scheme rests on, finally applied
    # here: whoever's code was typed is who did it. Anybody may act on anybody
    # else's screen, and the record names the person who typed, with no name
    # to tap first and nothing to explain.
    #
    # WITHOUT THIS, IT WAS RECORDED AS THE WRONG PERSON. The code identified
    # the APPROVER and stopped there, so a pharmacist typing her own code at a
    # cashier's screen produced a grant requested by the cashier and approved
    # by the pharmacist - and the grant is what the act is spent against, so
    # the price, the sale and the trail all said the cashier did it. Confidently
    # wrong attribution, which is the worst kind: every screen looks right.
    #
    # It has to happen HERE, before the grant is minted, and not afterwards.
    # `require_step_up` redeems a grant against whoever is standing at the
    # keyboard, so handing back a token naming somebody the grant was not
    # minted against would be refused on the very next request.
    #
    # `unnamed` is deliberately NOT required. A code typed just now is better
    # evidence of who is standing here than a confirmation from earlier in the
    # backstop window, and the alternative is a record that contradicts the
    # code it was given.
    #
    # `self_approval` still is required. Where an act needs two people, the
    # second person's code is the authorisation and not a way to become the
    # first - see the docstring above.
    #
    # IT DOES NOT MATTER WHETHER A NAME WAS SENT. This first shipped testing
    # `not approver_id and not approver`, and the prompt PRE-SELECTS whoever
    # is signed in - so a name arrived on every request without anybody
    # choosing one, and this never ran. What decides it is whether the code
    # belongs to the person it would otherwise be checked against.
    if (tapped is None and pin
            and protected is not None and protected.self_approval):
        named = None
        if approver_id:
            named = (db.query(User)
                     .filter(User.id == approver_id, User.active).first())
        elif approver:
            named = (db.query(User)
                     .filter(User.username == approver, User.active).first())
        against = named or user
        holds_it = bool(against.pin_hash) and pins.verify_pin(
            pin, against.pin_hash or "")[0]
        if not holds_it:
            # Somebody other than whoever is already acting. A code two
            # people hold is settled inside `pins.identify` - whoever set it
            # first keeps it and the duplicate is cleared - rather than
            # refused, which is what this used to leave `stepup.request` to
            # do in a sentence.
            found_who, _cleared = pins.identify(db, pin, actor=user)
            if found_who is not None and found_who.id != user.id:
                tapped = found_who

    # The grant belongs to whoever will spend it. Where this prompt is also
    # naming the person, that is them; otherwise the acting person as before.
    holder = tapped or user
    try:
        grant = stepup.request(db, action_key=action, actor=holder,
                               password=password, pin=pin,
                               approver_username=approver,
                               approver_id=approver_id, context=context,
                               # A code nobody holds is counted against the
                               # MACHINE, never against whoever is signed in.
                               # See the identification block in
                               # `services/stepup.request`.
                               terminal=terminal)
    except stepup.StepUpError as exc:
        raise HTTPException(status_code=403, detail={
            "error_code": "STEP_UP_REFUSED", "message": str(exc)}) from exc
    said = {
        "token": grant.token,
        "action": grant.action,
        "expires_at": grant.expires_at,
        "approved_by": grant.approved_by.full_name if grant.approved_by else "",
        "self_approved": grant.approved_by_id == grant.requested_by_id,
    }
    if tapped is not None:
        # Their own code was just checked by `stepup.request`, against this
        # one account, with its lockout. Nothing is re-verified here; this
        # writes down an answer already given.
        said["actor_token"] = at_the_counter.vouched_already(tapped)
        said["actor_name"] = tapped.full_name
    return said


@router.get("/step-up/log")
def step_up_log(action: str = "", granted: bool | None = None, limit: int = 100,
                db: Session = Depends(get_db)):
    """Who asked for what, who approved it, and what was refused.

    Refusals are the interesting rows: repeated refusals on one till is what
    theft looks like from the outside.
    """
    query = db.query(StepUpGrant)
    if action:
        query = query.filter(StepUpGrant.action == action)
    if granted is not None:
        query = query.filter(StepUpGrant.granted.is_(granted))
    rows = query.order_by(desc(StepUpGrant.created_at)).limit(limit).all()
    return [{
        "id": g.id, "action": g.action,
        "action_name": (stepup.ACTIONS[g.action].name if g.action in stepup.ACTIONS
                        else g.action),
        "requested_by": g.requested_by.full_name if g.requested_by else "",
        "approved_by": g.approved_by.full_name if g.approved_by else "",
        "granted": g.granted, "reason": g.reason, "context": g.context,
        "created_at": g.created_at, "used_at": g.used_at,
        "supervisor_override": bool(g.approved_by_id
                                    and g.approved_by_id != g.requested_by_id),
    } for g in rows]


# ---------------------------------------------------------------------------
# Trading periods
# ---------------------------------------------------------------------------

@router.get("/periods")
def list_periods(limit: int = 36, db: Session = Depends(get_db)):
    return [periods.summarise(db, p, live=False)
            for p in periods.list_periods(db, limit)]


@router.get("/periods/current")
def current_period(db: Session = Depends(get_db)):
    return periods.summarise(db, periods.current(db))


@router.get("/periods/{code}")
def get_period(code: str, db: Session = Depends(get_db)):
    period = db.query(TradingPeriod).filter(TradingPeriod.code == code).first()
    if not period:
        raise HTTPException(status_code=404, detail=f"No trading period {code}")
    return periods.summarise(db, period)


@router.get("/periods/postable/check")
def check_postable(on: date | None = None, db: Session = Depends(get_db)):
    """Whether a transaction dated `on` may be posted. The till asks before saving."""
    ok, reason = periods.is_postable(db, on)
    return {"date": on or date.today(), "postable": ok, "reason": reason}


@router.post("/periods/{code}/open")
def open_period(code: str, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Create or reopen a period by code, for a pharmacy loading its history."""
    try:
        period = periods.open_code(db, code, user.id)
    except periods.PeriodError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return periods.summarise(db, period)


@router.post("/periods/{code}/close")
def close_period(code: str, notes: str = Body(default="", embed=True),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    period = db.query(TradingPeriod).filter(TradingPeriod.code == code).first()
    if not period:
        raise HTTPException(status_code=404, detail=f"No trading period {code}")
    try:
        periods.close(db, period, user.id, notes)
    except periods.PeriodError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return periods.summarise(db, period)


@router.post("/periods/{code}/reopen")
def reopen_period(code: str, reason: str = Body(..., embed=True),
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  _grant=Depends(require_step_up("period.reopen"))):
    """Reopen a signed-off month. Needs an administrator's password and a reason."""
    period = db.query(TradingPeriod).filter(TradingPeriod.code == code).first()
    if not period:
        raise HTTPException(status_code=404, detail=f"No trading period {code}")
    try:
        periods.reopen(db, period, user.id, reason)
    except periods.PeriodError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return periods.summarise(db, period)


@router.post("/periods/{code}/lock")
def lock_period(code: str, reason: str = Body(default="", embed=True),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    period = db.query(TradingPeriod).filter(TradingPeriod.code == code).first()
    if not period:
        raise HTTPException(status_code=404, detail=f"No trading period {code}")
    try:
        periods.lock(db, period, user.id, reason)
    except periods.PeriodError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return periods.summarise(db, period)
