from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import audit, auth, schemas
from ..config import settings
from ..auth import get_current_user, verify_password
from .periods_router import require_step_up
from ..database import get_db
from datetime import date, datetime as _dt

from ..services import at_the_counter, auth_rules, demo, pins
from ..services import placement as placement_service
from .. import models
from ..models import User
from ..tenancy import unscoped

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=schemas.TokenResponse)
def login(body: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = auth.find_by_username(db, body.username)
    if not user or not auth.verify_password(body.password, user.password_hash):
        # ONE SENTENCE FOR BOTH, AND IT SAYS WHAT TO DO NEXT.
        #
        # Deliberately not "there is no such account" or "that password is
        # wrong". Telling them apart tells anybody at the login screen which
        # usernames are real, and a pharmacy's usernames are its staff list:
        # somebody guessing learns it one attempt at a time. The pharmacist who
        # has genuinely mistyped is no better served by knowing WHICH half is
        # wrong than by being told to check both.
        #
        # What they were missing was not the distinction, it was a way forward.
        # "Invalid username or password" is a verdict; this is a verdict and an
        # answer to "so what do I do now".
        # ONE SHORT SENTENCE. THE SCREEN CARRIES THE REST.
        #
        # This said the verdict AND what to do about it, which made a five line
        # paragraph out of a thing somebody reads in a hurry with a queue
        # behind them. The login screen already offers "I have forgotten my
        # password" as a standing link, so the recovery route was being
        # repeated inside an error message every time anybody mistyped.
        #
        # An error says what happened. The screen says what to do next.
        raise HTTPException(
            status_code=401,
            detail="That username and password do not match.")
    if not user.active:
        # A stopped login is worth saying plainly: it is not a mistake the
        # person can fix by trying harder, and "invalid" would send them round
        # the same loop typing a password that is perfectly correct.
        # The exception to the rule above: there is no self-service route out
        # of a stopped account, so the one thing to do about it has nowhere
        # else to be said.
        raise HTTPException(
            status_code=403,
            detail="That account has been stopped. An administrator can start "
                   "it again.")
    if demo.is_expired(user):
        raise HTTPException(
            status_code=403,
            detail="This demo has ended. Everything you entered has been kept, "
                   "so ask us for an account and you can carry on from where you stopped.",
        )
    # WHAT THIS TILL IS RUNNING, ON THE RECORD.
    #
    # One row per desktop sign-in, and the only way anybody can answer "which
    # of our tills are behind". Nothing else in the product knows: the update
    # check is deliberately silent, so a till that has not taken a release in
    # months is indistinguishable from one that took it this morning - which
    # is exactly how one branch ended up several versions behind another with
    # nobody able to see it.
    #
    # Only when a version is sent. A browser has no installer and this would
    # be a row saying nothing, on every sign-in, for ever.
    if (body.app_version or "").strip():
        audit.note(db, user,
                   f"Signed in on RX5000 {body.app_version.strip()[:24]}",
                   path="/api/auth/login")
    return schemas.TokenResponse(access_token=auth.create_token(user, db), user=user)


@router.get("/me", response_model=schemas.MeOut)
def me(user: User = Depends(auth.get_current_user),
       db: Session = Depends(get_db)):
    """Who is signed in, what they may do, and which shop they are in.

    The capabilities are resolved here and sent as a flat set of booleans, so
    the screens never work out an answer for themselves. Two implementations of
    one rule disagree eventually, and the way this particular disagreement
    presents is a button that is visible, enabled, and refused — which teaches
    people that the software is unreliable rather than that they lack the
    authority.

    So the server decides and the client reads. A screen that hides a button it
    should have shown is a bug report; a screen that shows one the server will
    refuse is an argument at a counter.
    """
    from ..services import permissions as _permissions
    from .. import branch_scope as _branch_scope

    visible = _branch_scope.visible_branch_ids()
    # THE BRANCH TABLE, ONCE.
    #
    # This asked for branches twice: the ones this person can see, and then
    # again for the ones they could switch to. Two questions about a table
    # holding a handful of rows, and against the hosted database each one is
    # about a hundred milliseconds — on an endpoint every page load waits for.
    #
    # Read once and both answers derived below. A pharmacy with so many
    # branches that fetching them all is the expensive part does not exist.
    with _branch_scope.every_branch():
        every = [
            {"id": b.id, "name": b.name, "code": b.code, "active": bool(b.active)}
            for b in db.query(models.Branch).order_by(models.Branch.name).all()
        ]
    branches = [
        {k: v for k, v in b.items() if k != "active"}
        for b in every
        if visible is None or b["id"] in visible
    ]

    out = schemas.UserOut.model_validate(user).model_dump()
    # All seventeen from two queries. Asking one at a time meant thirty-four
    # sequential round trips to Neon on every page load, which is what made
    # this endpoint take four and a half seconds.
    out["can"] = _permissions.everything(db, user)
    out["branches"] = branches

    # A FACT ABOUT THE PERSON, NOT ABOUT WHAT THIS REQUEST WAS NARROWED TO.
    #
    # This was `visible is None`, and `visible` stops being None the moment the
    # app sends `X-Branch` — which the branch picker sends on every request
    # once a branch has been chosen. So choosing a branch to look at reported
    # the administrator as no longer group-wide, and `Layout` hides every
    # `groupWide` sidebar entry on exactly that field: Head office, Branch
    # performance and Pharmacies all vanished, with nothing on screen saying
    # why. Reported from the live client as "THE CARE XPRESS ADMIN DOES NOT
    # HAVE ACCESS TO THE HEAD OFFICE" - and the account was fine.
    #
    # `user.all_branches` is the column that means it, and it does not move
    # when somebody filters a screen. The three front-end readers all want the
    # person's reach rather than this request's scope: the sidebar gate above,
    # `RaiseTransferNote` deciding whether a source branch may be chosen, and
    # the unplaced-account chip.
    reaches_everything = bool(user.all_branches)
    out["all_branches"] = reaches_everything
    out["branch"] = next((b for b in branches if b["id"] == user.branch_id), None)

    # Every branch this person could switch to, as against the one they are
    # currently narrowed to. `branches` above is already narrowed by the header,
    # so on its own it cannot answer "what else could I look at" — and a picker
    # built from it would offer exactly the branch already chosen.
    #
    # NARROWING MUST NOT REMOVE THE CONTROL THAT WIDENS AGAIN. The old
    # condition was `visible is None or len(branches) > 1`, so a group-wide
    # administrator who picked one branch got `may_switch == []` - and
    # `Layout` draws a picker only for `choices.length > 1`, falling back to a
    # STATIC CHIP that looks identical and does nothing. One tap on Chinamano
    # and the way back to the group was gone from the screen entirely:
    # "THE BUTTON TO CHANGE BRANCHES IS NOT ALLOWING ME, ITS AUTOSET ON
    # CHINAMANO". It was not a button by then.
    #
    # Asked of the person, so the answer is the same whichever branch they
    # happen to be looking at. `every` is already in hand from the query
    # above, so this costs nothing.
    if reaches_everything:
        out["may_switch"] = [
            {k: v for k, v in b.items() if k != "active"}
            for b in every if b["active"]
        ]
    elif len(branches) > 1:
        out["may_switch"] = branches
    else:
        # One branch and no choice about it. An empty list rather than a list of
        # one, so the top bar can tell "may choose, and has" from "has no say".
        out["may_switch"] = []
    return out


@router.post("/users", response_model=schemas.UserOut)
def create_user(
    body: schemas.UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(auth.require_role("admin")),
):
    if auth.find_by_username(db, body.username):
        raise HTTPException(
            status_code=400,
            detail="Somebody already signs in with that username. Usernames "
                   "are unique across this deployment, so add a surname or an "
                   "initial.")
    # CHECKED ON THE WAY IN, LIKE THE EDIT BESIDE IT.
    #
    # Creating validated nothing while renaming validated against ROLES, so a
    # role could be typed wrong exactly once: at the moment an account was
    # made, which is the one moment nobody looks at it again. That account
    # then held a role no capability names, which grants nothing at all, and
    # the person holding it finds out at a counter. It is the precise failure
    # ROLES was introduced to prevent, left open on the only path that creates.
    role = (body.role or "").strip().lower()
    if role not in auth.ROLES:
        raise HTTPException(
            status_code=400,
            detail=(f"{body.role} is not a role. Choose one of: "
                    + ", ".join(auth.ROLES) + "."))
    # A PASSWORD THE CALLER DID NOT TYPE IS GENERATED AND HANDED BACK ONCE.
    #
    # The person being set up is usually not at the keyboard - they start on
    # Monday - so there is nobody to type a password they alone know. Left to
    # the manager, what gets typed is one password for the whole shop. The
    # server picks a strong one instead and returns it on this response and
    # no other, to be sent on and changed.
    issued = (body.password or "").strip()
    handed_over = ""
    if not issued:
        issued = auth.temporary_password()
        handed_over = issued
    else:
        # A password somebody did type is held to the same rules as one they
        # change it to later. It was not checked here at all, so the weakest
        # password in the building could only be created, never chosen.
        problem = auth_rules.password_problem(issued)
        if problem:
            raise HTTPException(status_code=400, detail=problem)

    user = User(
        username=body.username,
        password_hash=auth.hash_password(issued),
        full_name=body.full_name,
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    out = schemas.UserOut.model_validate(user)
    out.temporary_password = handed_over
    return out


def colleagues_of(db: Session, reader: User):
    """The staff this person may be shown, as a query.

    WHY THIS EXISTS. `branch_scope` says in as many words that `User` is
    deliberately NOT branch-filtered through the session - scoping it would
    filter the query that finds somebody by username, and a login that
    returns nothing is a login that fails - and that "who may see which staff
    is decided in the staff endpoints, where the answer can be your branch,
    plus yourself".

    The staff endpoints never decided it. Both of them returned every active
    person in the pharmacy, so a pharmacist at a shop that opened three days
    ago was offered thirty-seven colleagues in four towns, and the comment
    above described an intention rather than the code. This is the decision
    it was describing.

    WHO IS IN IT, and each for its own reason:

      the branches they can see   `branch_scope.for_user` already answers
                                  this, including cover that has not expired,
                                  and answering it a second way here is how
                                  the staff list and the stock list come to
                                  disagree about which shops somebody is in.

      head office                 anybody placed at no branch at all, or
                                  carrying `all_branches`. A branch
                                  pharmacist with a ticket for the
                                  accountant must be able to name the
                                  accountant, and the accountant is not at a
                                  shop.

      themselves                  always, whatever the rest of it says. A
                                  list of colleagues that does not contain
                                  the reader is a list they distrust.

    `for_user` answering None is the group - an administrator, head office,
    or a single-shop pharmacy where nobody has ever been placed - and that
    answer is passed straight through rather than reinterpreted.
    """
    from ..branch_scope import for_user

    query = db.query(User).filter(User.is_demo.is_(False))
    visible = for_user(db, reader)
    if visible is None:
        return query
    return query.filter(or_(
        User.branch_id.in_(visible),
        # Head office, by either of the two ways of being there.
        User.branch_id.is_(None),
        User.all_branches.is_(True),
        User.id == reader.id))


@router.get("/roster", response_model=list[schemas.UserOut])
def roster(db: Session = Depends(get_db),
           reader: User = Depends(auth.get_current_user)):
    """Who works here, for the screens that ask you to pick a colleague.

    WHY THIS IS NOT `/users`

    Six screens wanted a list of staff to fill an "assign to" box: a help desk
    ticket, a lead, a sample, a case, a dispensing check. All six called
    `/users`, which is administration and requires an administrator, so for
    every pharmacist and every cashier the request came back 403 and the
    dropdown was simply empty. Each caller swallowed the refusal, so nothing
    said why, and a pharmacist who wanted to pass a ticket to a colleague was
    left looking at an empty list deciding the feature was broken.

    Naming your colleagues is not a privilege inside one pharmacy. Reading
    their accounts is. So this returns the roster — who is here and what they
    do, which is on their badge — and `/users` keeps the administration.

    Only people who still work here: assigning a ticket to somebody who left
    is how work goes missing quietly.

    AND ONLY PEOPLE AT THEIR OWN SHOPS, plus head office. See
    `colleagues_of`. This answered with the whole pharmacy, which on a
    four-branch group is a dropdown of thirty-seven names of whom a handful
    are in the building.
    """
    return (colleagues_of(db, reader)
            .filter(User.active)
            .order_by(User.full_name)
            .all())


@router.get("/users", response_model=list[schemas.UserOut])
def list_users(db: Session = Depends(get_db),
               reader: User = Depends(auth.require_role("admin"))):
    """The pharmacy's staff. Demo visitors are not staff and are left out.

    Narrowed to the reader's own shops by `colleagues_of`, which for an
    administrator is every shop - they are placed at none and carry
    `all_branches` - so the screen this serves is unchanged for the people
    who actually open it. It matters for a BRANCH MANAGER given the role at
    one shop: the staff screen was the whole group and the branch filter had
    nothing to do with it.
    """
    people = (colleagues_of(db, reader)
              .order_by(User.active.desc(), User.full_name).all())
    # THE BRANCH NAME COMES WITH THE LIST, not from a request per person.
    # Thirty-one staff is thirty-one round trips for a column, and the screen
    # that asks for them all at once is the only screen that shows them.
    names = dict(db.query(models.Branch.id, models.Branch.name).all())
    out = []
    for person in people:
        row = schemas.UserOut.model_validate(person)
        row.branch_name = names.get(person.branch_id, "")
        out.append(row)
    return out


@router.put("/users/{user_id}", response_model=schemas.UserOut)
def update_user(user_id: int, body: dict = Body(...),
                db: Session = Depends(get_db),
                actor: User = Depends(auth.require_role("admin"))):
    """Correct a staff record: their name, their role, whether they still work here.

    Staff could be created and listed and never changed. Two consequences, and
    the second is a control failure rather than an inconvenience:

    A role typed wrong was permanent. Somebody set up as an assistant who
    qualifies as a pharmacist needed a second account, and now two logins
    belong to one person and the register cannot say which of them checked a
    controlled item.

    **A staff member who left could not be deactivated.** Their login stayed
    live for as long as the pharmacy existed. That is the single most ordinary
    security failure in a small business — the departed employee who can still
    sign in, and nothing here could prevent it.
    """
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found")

    if "full_name" in body and str(body["full_name"]).strip():
        user.full_name = str(body["full_name"]).strip()[:120]
    if "role" in body and body["role"]:
        role = str(body["role"]).strip()
        if role not in auth.ROLES:
            raise HTTPException(
                status_code=400,
                detail=f"{role} is not a role. Choose one of: "
                       f"{', '.join(sorted(auth.ROLES))}.")
        # The last administrator cannot demote themselves. A pharmacy locked
        # out of its own user management has to be recovered from the database,
        # which on a hosted install means somebody else's engineer.
        if user.role == "admin" and role != "admin":
            others = (db.query(User)
                      .filter(User.role == "admin", User.active.is_(True),
                              User.id != user.id).count())
            if not others:
                raise HTTPException(
                    status_code=400,
                    detail="This is the only active administrator. Give "
                           "somebody else the role first, or the pharmacy "
                           "locks itself out of its own user management.")
        user.role = role
    if "active" in body:
        active = bool(body["active"])
        if not active:
            if user.id == actor.id:
                raise HTTPException(
                    status_code=400,
                    detail="You cannot deactivate the account you are signed "
                           "in with.")
            if user.role == "admin":
                others = (db.query(User)
                          .filter(User.role == "admin", User.active.is_(True),
                                  User.id != user.id).count())
                if not others:
                    raise HTTPException(
                        status_code=400,
                        detail="This is the only active administrator.")
        user.active = active

    db.commit()
    db.refresh(user)
    return user


@router.delete("/users/{user_id}")
def deactivate_user(user_id: int, db: Session = Depends(get_db),
                    actor: User = Depends(auth.require_role("admin"))):
    """Retire a staff member. Never deleted.

    Their name is on every dispensing they checked, every controlled-register
    entry they signed and every till they cashed up. Deleting the row does not
    remove those — it removes the ability to say who did them, which is the
    opposite of what a pharmacy record is for.
    """
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found")
    if user.id == actor.id:
        raise HTTPException(
            status_code=400,
            detail="You cannot deactivate the account you are signed in with.")
    if user.role == "admin":
        others = (db.query(User)
                  .filter(User.role == "admin", User.active.is_(True),
                          User.id != user.id).count())
        if not others:
            raise HTTPException(
                status_code=400,
                detail="This is the only active administrator. Give somebody "
                       "else the role first.")
    user.active = False
    db.commit()
    return {"ok": True,
            "message": (f"{user.full_name} can no longer sign in. Their name "
                        f"stays on everything they did.")}


@router.post("/users/{user_id}/temporary-password",
             response_model=schemas.UserOut)
def reissue_password(user_id: int, db: Session = Depends(get_db),
                     actor: User = Depends(auth.require_role("admin"))):
    """Give a staff member a new temporary password, shown once.

    WHY THIS HAD TO EXIST. The only password recovery in the product was
    `reset-with-pin`, which needs a till PIN. Somebody who never set one, or
    who set one and forgot both, had no route back at all - an administrator
    could change their name, their role and whether they still worked here,
    but not their password. In practice that meant a second account for a
    person who already had one, which is how two logins come to belong to
    one pharmacist and the controlled register stops being able to say which
    of them checked an item.

    IT IS NOT A WAY TO BECOME SOMEBODY ELSE. The password is returned to the
    administrator to hand over, their PIN is cleared with it so a forgotten
    PIN cannot be used to take the account back, and the act is recorded. An
    administrator who wanted to act as a colleague could always simply
    deactivate them; the control here is the record, not the refusal.
    """
    user = db.get(User, user_id)
    if not user or user.is_demo:
        raise HTTPException(status_code=404, detail="Staff member not found")
    if user.id == actor.id:
        raise HTTPException(
            status_code=400,
            detail="Change your own password from your profile instead - "
                   "that way nobody else ever sees it.")

    issued = auth.temporary_password()
    user.password_hash = auth.hash_password(issued)
    # The PIN goes with it. Leaving it would let whoever knew the old PIN
    # reset the password straight back and lock the person out again.
    if hasattr(user, "pin_hash"):
        user.pin_hash = None
    db.commit()
    db.refresh(user)
    out = schemas.UserOut.model_validate(user)
    out.temporary_password = issued
    return out


# ---------------------------------------------------------------- shared tills
@router.post("/pin")
def set_own_pin(pin: str = Body(...), password: str = Body(...),
                username: str = Body(default=""),
                current_pin: str = Body(default=""),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Set your own till PIN, or change it by proving the one you have.

    Deliberately not something an administrator can do for somebody: a PIN that
    another person chose, or knows, attributes an action to the wrong human, and
    the whole point of the code is the attribution. An administrator can only
    CLEAR a code (see below), never choose one.

    `username` does not weaken that. It exists because of where this is actually
    needed: a pharmacist has walked to a cashier's till to approve an override,
    the prompt asks for their code, and they have never set one. The session
    belongs to the cashier, so without this the pharmacist's only route is to
    log the cashier out, sign in, find settings, set a code, sign out, sign the
    cashier back in — and abandon the transaction and the patient at the counter.

    CHANGING A CODE COSTS THE CODE, NOT JUST THE PASSWORD.

    A first code is proved with the password, because there is nothing else to
    prove it with. Replacing one that already exists asks for the current code
    as well, and that is the whole point of this endpoint.

    The PIN answers a different question from the password: the password says
    the session belongs to a person, the PIN says that person is standing here
    now. While the password alone could replace the code, those two questions
    had one answer. Anyone who learned a password — over a shoulder, off a
    note by the till, because it was shared once — could quietly mint that
    person's code and from then on pass every authorisation prompt as them, and
    every controlled-drug entry in the register would carry their name.

    Somebody who has genuinely forgotten their code is not stuck: an
    administrator clears it, which is recorded, and they set a fresh one with
    their password. That path takes another person and leaves a trail, which is
    what makes it different from the one that was here before.
    """
    who = user
    wanted = (username or "").strip()
    if wanted and wanted.lower() != (user.username or "").lower():
        who = (db.query(User)
               .filter(func.lower(User.username) == wanted.lower(),
                       User.active.is_(True))
               .first())
        if who is None:
            raise HTTPException(status_code=404,
                                detail=f"No active user is called '{wanted}'.")
    if not verify_password(password, who.password_hash):
        raise HTTPException(status_code=403, detail="That password was not accepted.")

    replacing = bool(who.pin_hash)
    if replacing:
        if not (current_pin or "").strip():
            raise HTTPException(status_code=409, detail={
                "error_code": "PIN_ALREADY_SET",
                "message": f"{who.full_name or who.username} already has a code. "
                           "Enter the current one to change it, or ask an "
                           "administrator to clear it if it has been forgotten.",
            })
        try:
            # Through `check`, so a stranger guessing at the current code meets
            # the same five-attempt lockout as one guessing at the till.
            pins.check(db, who, current_pin)
        except pins.PinError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if (current_pin or "").strip() == (pin or "").strip():
            raise HTTPException(
                status_code=400,
                detail="That is the code you already have. Choose a different one.")

    try:
        pins.set_pin(db, who, pin)
    except pins.PinError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Named in the trail. The middleware records that this session called this
    # route; on a till signed in as somebody else that is not the same fact as
    # whose code moved.
    audit.note(db, user, f"{'Changed' if replacing else 'Set'} the till code for "
                         f"{who.full_name or who.username}")
    return {"ok": True, "pin_set": True, "username": who.username,
            "full_name": who.full_name or who.username, "replaced": replacing}


@router.delete("/pin/{user_id}")
def clear_pin(user_id: int, db: Session = Depends(get_db),
              actor: User = Depends(auth.requires("staff.manage")),
              _grant=Depends(require_step_up("user.manage"))):
    """Clear somebody's till code so they can set a new one. Never set it.

    The recovery path for a forgotten code, and the reason requiring the
    current code to change one does not strand anybody.

    An administrator can take a code away and cannot choose one, which keeps
    the property the whole feature rests on: nobody but the owner has ever
    known the code, so an action carrying somebody's name was authorised by
    that person. An administrator who could set a code could act as anybody.

    Until the owner sets a new one their till will not lock and the
    authorisation prompts fall back to asking for their password, so clearing a
    code is a nuisance rather than a lockout.
    """
    who = db.get(User, user_id)
    if not who:
        raise HTTPException(status_code=404, detail="No such user.")
    if not who.pin_hash:
        raise HTTPException(status_code=400, detail=(
            f"{who.full_name or who.username} has no code set, so there is "
            "nothing to clear."))
    who.pin_hash = None
    who.pin_set_at = None
    who.pin_failures = 0
    who.pin_locked_until = None
    db.commit()
    audit.note(db, actor,
               f"Cleared the till code for {who.full_name or who.username}")
    return {"ok": True, "pin_set": False, "username": who.username,
            "full_name": who.full_name or who.username}


@router.get("/pin")
def own_pin_state(user: User = Depends(get_current_user)):
    """Whether a PIN is set, and whether it is locked. Never the PIN."""
    return {
        "pin_set": bool(user.pin_hash),
        "locked_for_seconds": pins.locked_for(user),
        "length": pins.PIN_LENGTH,
    }


@router.post("/unlock")
def unlock_till(pin: str = Body(...), username: str = Body(default=""),
                user_id: int = Body(default=0),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                terminal=Depends(auth.this_terminal)):
    """Unlock a locked screen with a code, without ending the session.

    A till locks rather than logs out on purpose. Logging out loses the basket
    and the open script, so staff turn the lock off and the machine then sits
    signed in all day with nothing attributable to anybody. Locking keeps the
    work and asks only who is back at the keyboard.

    CONFIRM IF A NAME WAS GIVEN; IDENTIFY IF ONE WAS NOT.

    `user_id` is a name TAPPED from the roster, and it is still the surest
    path: there is exactly one account to check against, so the five-failure
    lockout counts failures against the person being tried.

    WHAT CHANGED, AND WHY THE OLD RULE WAS REDUNDANCY RATHER THAN SAFETY.

    This used to confirm only. A pharmacist standing at a cashier's till had
    to press "Someone else is taking over", find themselves in the staff grid,
    tap their own name, and then type the code that identifies them anyway -
    which is two acts to answer one question, and the second one is the
    evidence for the first. `set_pin` has refused digits an active colleague
    already uses since the uniqueness rule went in, and its own docstring says
    what that buys: "four digits that belong to exactly one person can answer
    'who is this' as well as 'is this them'". Nothing had ever read it.

    So a code typed with no name attached is now tried against this pharmacy's
    active staff, and where exactly one of them holds it, that is who is
    standing there. Where two do - which `set_pin` will not create, but which
    exists in any pharmacy whose codes were set before that rule arrived - the
    earlier holder keeps the code, the later duplicate is cleared, and the
    unlock goes through. Nobody is sent to the roster and nothing is said on
    screen; see `pins.the_one_who_had_it_first`.

    WHAT THIS REMOVES: the per-account lockout on this path, because there is
    no account to count against until the code has already matched. A wrong
    four digits here is not evidence against any particular person, and
    counting it against everybody would let one mistyped code lock out the
    whole shop. What replaces it is the control that was built for exactly
    this and is already in force: `terminals.code_refused` counts refusals
    against the MACHINE and pauses it, which is the only thing that ever saw
    "four tries on Jane, four on Mary and four on Tendai" anyway. A till the
    shop has not vouched for still honours no codes at all.

    The session's own holder is tried FIRST and on their own, so "it is still
    me" costs one comparison and cannot be made ambiguous by a colleague who
    happens to share digits with them in seeded data.

    `username` is the earlier spelling and still works, for a client that has
    not been rebuilt.

    WHAT CHANGED, AND WHY IT WAS A DEFECT RATHER THAN A GAP.

    This returned `took_over` and the screen acted on it, and nothing ever
    reached the server: the take-over was cosmetic for one render. So the
    screen said one name while every record written afterwards said another,
    which is the worst way for an audit trail to be wrong - confidently.
    `actor_token` is what fixes that. It names the person, it is signed, it
    grants no session, and it is what the rest of the request path reads.
    """
    who = user
    if user_id and user_id != user.id:
        # Scoped, so one pharmacy's till cannot name another pharmacy's staff.
        # The roster this id came from is scoped too; this is the server
        # refusing to take the screen's word for it.
        who = (db.query(User)
               .filter(User.id == user_id, User.active)
               .first())
        if not who:
            raise HTTPException(
                status_code=403,
                detail="That person no longer works here, so nothing can be "
                       "recorded against them.")
    elif username and username != user.username:
        who = (lambda u: u if u and u.active else None)(auth.find_by_username(db, username))
        if not who:
            raise HTTPException(status_code=403, detail=f"No active user is called '{username}'.")
    else:
        # NOBODY WAS NAMED, SO THE CODE NAMES THEM.
        #
        # The session's holder first and alone: that is the common case by far
        # - the same person coming back to their own locked till - and it must
        # cost one comparison rather than a scan of the staff list.
        #
        # `_matches` and not `pins.check`, because a failure here is NOT yet
        # evidence against this person: the next thing tried is everybody
        # else, and a pharmacist typing their own code at a cashier's till
        # would otherwise spend one of that cashier's five attempts every
        # time. The real check with its counting still happens below, once
        # somebody has been named.
        held_by_holder = bool(user.pin_hash) and pins.verify_pin(
            pin, user.pin_hash or "")[0]
        if not held_by_holder:
            # TWO PEOPLE ON THE SAME DIGITS ARE SETTLED, NOT REFUSED.
            #
            # This used to be a 409 that sent the operator to the roster. It
            # was honest and it was unusable: a code that cannot say who is
            # holding it has failed at the only job it has, and the person
            # typing it has done nothing wrong - the pair exists because
            # `set_pin`'s uniqueness rule arrived after their codes did.
            # `pins.identify` applies that rule retrospectively and is the one
            # door all three prompts go through, because this is exactly the
            # kind of decision that gets fixed in one of them and left in the
            # other two.
            found_who, _cleared = pins.identify(db, pin, actor=user)
            if found_who is not None:
                who = found_who
            # Nothing matched: `who` stays the session's holder and the check
            # below refuses it with that person's own sentence and their own
            # attempt count, exactly as it did before. A code typed by someone
            # with no account here is indistinguishable from the holder
            # mistyping theirs, and blaming the holder is the honest reading
            # of a code typed on the holder's open session.
    try:
        token = at_the_counter.confirm(db, who=who, pin=pin,
                                       terminal=terminal)
    except at_the_counter.NotConfirmed as exc:
        # NAMING WHOSE CODE WAS REFUSED, which is the one fact anybody wants.
        #
        # A refused unlock was recorded by the middleware against the SESSION,
        # so the trail said "the cashier was refused" when somebody was trying
        # a pharmacist's code at her till. `audit.note` exists for exactly
        # this: the interesting fact is not in the URL.
        if who.id != user.id:
            audit.note(db, user,
                       f"A code for {who.full_name or who.username} was "
                       f"refused at this till.",
                       path="/api/auth/unlock")
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {
        "ok": True,
        "user": {"id": who.id, "username": who.username,
                 "full_name": who.full_name, "role": who.role},
        "took_over": who.id != user.id,
        #: Who is standing here, signed. Carried back on every request after
        #: this one as `X-Actor`. See services/at_the_counter.py.
        "actor_token": token,
        "actor_seconds": at_the_counter.BACKSTOP_SECONDS,
    }


@router.post("/refresh", response_model=schemas.TokenResponse)
def refresh_session(db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """A fresh token for a live session, so a trading day does not end mid-sale.

    A session lasts about a trading day, which is right for a till that is
    signed in when the shop opens. What is not right is the twelfth hour: the
    token dies while somebody is standing at the counter with a basket, and the
    only thing the product can say is "your session has ended".

    So the front end asks for a new one when the window comes back into focus.
    A live bearer is the only credential needed, because this re-issues what
    the holder already has rather than granting anything: the branch scope is
    recomputed from the cover rows, so a transfer since the morning takes
    effect here, and a deactivated account cannot reach this at all -
    `get_current_user` has already refused it.

    `api.ts` already treats `/api/auth/refresh` as a door rather than as a
    dead session, so a refusal here says what it means instead of bouncing
    somebody to the sign-in screen with a sentence about a token.
    """
    return schemas.TokenResponse(access_token=auth.create_token(user, db), user=user)


@router.post("/demo", response_model=schemas.TokenResponse)
def start_demo(full_name: str = Body(default="", embed=True),
               db: Session = Depends(get_db)):
    """Start a demo session that stops working after four hours.

    No password is issued and none is needed: the visitor gets a session, not
    credentials, so there is nothing to write down and nothing that could later
    be tried against a live install.

    Deliberately not rate-limited by IP here. A pharmacy evaluating this is
    usually behind one address with several people on it, and locking the second
    person out of a demo is a worse failure than a handful of extra rows.

    CLOSED UNLESS `DEMOS_OPEN` SAYS OTHERWISE, AND CLOSED HERE RATHER THAN ON
    THE SIGN-IN PAGE.

    The offer has been taken off the sign-in page, and a route that still
    answers is still a way in: the address is in the landing page's history,
    in four of the guards, and in anybody's bookmarks, and it needs no
    credential to call. Two hundred and sixty eight accounts were started this
    way, every one of them from our own three addresses, so what the open door
    was actually doing was filling the shared demonstration pharmacy up.

    Refused rather than hidden. A 404 on a route that exists would have the
    next person reading this file looking for a deleted endpoint.
    """
    if not settings.DEMOS_OPEN:
        raise HTTPException(
            status_code=403,
            detail="Self-service demonstrations are closed just now. Ask us "
                   "for an account and somebody will walk you through it.")
    user, expires = demo.start(db, full_name)
    return schemas.TokenResponse(access_token=auth.create_token(user, db), user=user)


@router.get("/demo/length")
def demo_length():
    """How long a demo lasts, for the sign-in screen.

    Public, because the screen that quotes it has nobody signed in yet. It is
    read rather than written into the frontend so the number lives in one place;
    the alternative is "four hours" hardcoded across a login form, a banner, two
    emails and a landing page, and wrong in most of them the day it changes.

    Also says whether one can be started at all, so a caller does not have to
    find out by being refused. Nothing asks this today: the sign-in page no
    longer offers a demonstration. It is left answering because a session
    already running still counts itself down against this number.
    """
    return {"hours": demo.DEMO_HOURS, "open": settings.DEMOS_OPEN}


@router.get("/demo/state")
def demo_state(user: User = Depends(get_current_user)):
    """How long is left, for the banner. Silent for a normal account."""
    left = demo.seconds_left(user)
    return {
        "is_demo": bool(user.is_demo),
        "seconds_left": left,
        "hours": demo.DEMO_HOURS,
        # The code that gets a visitor past a step-up prompt, said only to a
        # demo account and only about itself. A real session answers "" here,
        # so nothing on a live till can ever quote a code at anybody.
        #
        # Guarded on the ROW rather than on the constant, so a bug that made
        # this endpoint reachable without a demo session still tells a real
        # user nothing.
        "pin": demo.DEMO_PIN if user.is_demo else "",
        # Who to name at the prompt for the three actions that refuse to be
        # self-approved. A real session gets nothing here either.
        "approver": demo.APPROVER_USERNAME if user.is_demo else "",
        "approver_name": demo.APPROVER_NAME if user.is_demo else "",
    }


@router.post("/reset-with-pin", response_model=schemas.TokenResponse)
def reset_with_pin(username: str = Body(...), pin: str = Body(...),
                   new_password: str = Body(...), db: Session = Depends(get_db)):
    """Set a new password using the till PIN, without an administrator.

    There is no email on a user here, and there should not be: this runs on a
    pharmacy's own machines, often without a mail server, and inventing an SMTP
    dependency to recover a password would make the product harder to install
    for the one week a year anybody needs it.

    The PIN is the second factor that already exists. It is hashed, it has a
    five-failure lockout, and its whole purpose is proving who is at the
    keyboard. Proving that is exactly what a password reset needs.

    Somebody with no PIN set cannot use this, and is told to ask an
    administrator rather than being left guessing.
    """
    user = auth.find_by_username(db, username.strip())
    # The same answer whether the name is wrong or the PIN is: a reset form that
    # distinguishes them is a list of valid usernames.
    # Short, for the same reason as the sign-in refusal above: the panel this
    # form lives on already explains that the till PIN is what sets a new
    # password.
    generic = "That username and PIN do not match."
    if not user or not user.active:
        raise HTTPException(status_code=403, detail=generic)
    if not user.pin_hash:
        raise HTTPException(
            status_code=400,
            detail="No till PIN is set for this account, so it cannot be reset here. "
                   "Ask an administrator to set a new password for you.",
        )
    try:
        pins.check(db, user, pin)
    except pins.PinError as exc:
        # A lockout is worth saying out loud: it is the one refusal that goes
        # away on its own, and silence sends somebody looking for an admin.
        detail = str(exc) if "locked" in str(exc).lower() else generic
        raise HTTPException(status_code=403, detail=detail) from exc

    problem = auth_rules.password_problem(new_password)
    if problem:
        raise HTTPException(status_code=400, detail=problem)

    user.password_hash = auth.hash_password(new_password)
    db.commit()
    db.refresh(user)
    # Signed in on the spot. Being bounced back to a login form to retype a
    # password chosen four seconds ago is friction with no security in it.
    return schemas.TokenResponse(access_token=auth.create_token(user, db), user=user)


# --------------------------------------------------------- where they work --
#
# `branch_scope` narrows what somebody sees once they have a branch, and until
# these existed nothing could give them one. A scoping rule with no way to
# assign a branch never narrows anybody, which is the same as not having
# written it — and it is the shape of failure this codebase keeps producing:
# the capability is present, complete, and unreachable.


@router.get("/users/{user_id}/placement")
def placement(user_id: int, db: Session = Depends(get_db),
              _: User = Depends(auth.requires("staff.manage"))):
    """Where somebody works, what else they cover, and every move they made."""
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found")
    return placement_service.describe(db, user)


@router.post("/users/{user_id}/placement")
def move_staff(user_id: int, branch_id: int | None = Body(default=None),
               reason: str = Body(default=""),
               db: Session = Depends(get_db),
               actor: User = Depends(auth.requires("staff.manage"))):
    """Put somebody in a shop, or move them to another one.

    A move is written to the history as well as to the column. The column
    answers "where is she now" and the rows answer "where was she in March",
    and only the second can be asked of a controlled register.
    """
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found")
    try:
        placement_service.place(db, user, branch_id, actor=actor, reason=reason)
    except placement_service.PlacementError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return placement_service.describe(db, user)


@router.post("/users/{user_id}/reach")
def set_reach(user_id: int, all_branches: bool = Body(..., embed=True),
              db: Session = Depends(get_db),
              actor: User = Depends(auth.requires("staff.manage"))):
    """Let somebody see the whole group, or stop them."""
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found")
    # The last person who can see the group must not remove their own sight of
    # it. A group with nobody able to read across its branches cannot reconcile
    # anything, and recovering from it means editing the database.
    if not all_branches and user.all_branches:
        others = (db.query(User)
                  .filter(User.all_branches.is_(True), User.active.is_(True),
                          User.id != user.id).count())
        if not others:
            raise HTTPException(
                status_code=400,
                detail="This is the only person who can see every branch. "
                       "Give somebody else group-wide sight first, or nobody "
                       "will be able to reconcile across the shops.")
    placement_service.set_reach(db, user, all_branches, actor=actor)
    return placement_service.describe(db, user)


@router.post("/users/{user_id}/cover")
def add_cover(user_id: int, branch_id: int = Body(...),
              until: date | None = Body(default=None),
              reason: str = Body(default=""),
              db: Session = Depends(get_db),
              actor: User = Depends(auth.requires("staff.manage"))):
    """A shop somebody covers besides their own, ending on its own if it should."""
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found")
    try:
        placement_service.add_cover(db, user, branch_id, actor=actor,
                                    until=until, reason=reason)
    except placement_service.PlacementError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return placement_service.describe(db, user)


@router.delete("/users/{user_id}/cover/{branch_id}")
def drop_cover(user_id: int, branch_id: int, db: Session = Depends(get_db),
               _: User = Depends(auth.requires("staff.manage"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found")
    try:
        placement_service.drop_cover(db, user, branch_id)
    except placement_service.PlacementError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return placement_service.describe(db, user)


# ----------------------------------------------------- what a role may do --
#
# The built-in defaults in `permissions.CAPABILITIES` are defaults, and a
# default is all they can be. One pharmacy lets any cashier take a return
# because the shop is small and the owner is always there; another lets nobody
# but a manager touch one. Both are right about their own shop, and without a
# way to say so the first has to grant it to eleven people by name and again to
# every new starter — which in practice means making the eleven people
# managers, and the role column stops meaning anything.


@router.get("/role-matrix")
def role_matrix(db: Session = Depends(get_db),
                _: User = Depends(auth.requires("staff.manage"))):
    """Every capability against every role, as this pharmacy has it.

    Carries the built-in default alongside the effective answer, so the screen
    can mark what has been changed from standard. A grid of toggles that cannot
    say which ones somebody moved is a grid nobody dares touch.
    """
    from ..services import permissions as _permissions

    return {
        "roles": [r for r in auth.ROLES],
        "rows": _permissions.role_matrix(db),
    }


@router.get("/roles")
def list_roles(db: Session = Depends(get_db),
               _: User = Depends(get_current_user)):
    """The roles somebody may be given, and what each one is for.

    Served rather than written into a screen, because a role list typed into
    the browser goes stale the moment one is added here and the way it fails
    is somebody being offered a role that no longer exists. That has already
    happened once in this file's history.
    """
    from ..services import permissions as _permissions

    rows = _permissions.role_matrix_rows(db)
    out = []
    for role in auth.ROLES:
        can = [key for key, _says, _default in _permissions.CAPABILITIES
               if _permissions.role_allows(db, role, key, rows)]
        out.append({"role": role,
                    "says": auth.ROLE_NOTES.get(role, ""),
                    "grants": len(can)})
    return {"roles": out}


@router.put("/role-matrix")
def set_role_matrix(role: str = Body(...), capability: str = Body(...),
                    allowed: bool = Body(...),
                    db: Session = Depends(get_db),
                    actor: User = Depends(auth.requires("staff.manage"))):
    """Move the floor for one role and one capability.

    One cell at a time rather than the whole grid. A save that posts fifty-odd
    booleans overwrites whatever somebody else changed in the meantime, and on
    a permissions screen that is the one place a silent overwrite must not
    happen.
    """
    from ..services import permissions as _permissions

    try:
        _permissions.set_role_capability(db, role, capability, allowed,
                                         actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "rows": _permissions.role_matrix(db)}


# ---------------------------------------------------------------------------
# WHERE YOUR OWN CODE HAS BEEN USED
#
# The one mitigation for a watched code, and the honest cost of four digits
# at a counter is written out at `models.User.code_uses_seen_at`: a code read
# over a shoulder cannot be disproved, so the trail becomes CONFIDENTLY wrong
# rather than absent. Nothing the server can check tells a real entry from a
# stolen one. The person whose code it is can - instantly, from a time and a
# machine - and nobody else ever will.
#
# So this is not a report and it is not for a manager. It answers exactly one
# question, for exactly one person, about themselves.
# ---------------------------------------------------------------------------

#: How many to offer somebody who has never looked. Enough to recognise a
#: pattern, few enough to read standing up.
FIRST_LOOK = 12


def _in_words(key: str) -> str:
    """What a protected act is called, for somebody who does not read keys."""
    from ..services import permissions as _perms
    from ..services import stepup as _stepup

    action = _stepup.ACTIONS.get(key)
    if action is not None:
        return action.name
    named = _perms.BY_KEY.get(key)
    if named is not None:
        return named[1]
    # A key that no longer exists, which happens when an action is retired.
    # Said rather than hidden: the act happened and the record of it stands.
    return key


@router.get("/my-code")
def where_my_code_was_used(db: Session = Depends(get_db),
                           user: User = Depends(auth.acting_user)):
    """Every protected act taken in your name, newest first.

    Read on your own account only. There is no parameter for whose code to
    look at, deliberately: a screen that could be pointed at a colleague
    would be a staff-surveillance tool wearing this one's name, and the whole
    argument for showing it at all is that it is yours.

    THE ACTING PERSON, NOT THE SESSION, and that is the difference between
    this working and this being useless. On a shared till the session belongs
    to whoever signed in that morning, so answering about them would show the
    morning's account its own history and show the cashier who just entered
    her code nothing at all - on the one screen written for her. Where nobody
    has named themselves, the acting person IS the signed-in one and this
    answers about them.

    TWO SOURCES, because the interesting half leaves no ordinary row.

    * `AuditLog` where you were the acting person and the row names a
      protected act - a bounded capability whose figure was weighed, or a
      step-up grant that was spent. Those are the acts worth checking.
    * `StepUpGrant` where your code was the one offered AND REFUSED. That is
      somebody typing four digits at your name and getting them wrong, which
      is the single most useful thing in here and produces no audit row with
      a capability at all, because the refusal happens before the route runs.

    `since` is what you last looked at. Null means never, and then the most
    recent few are offered rather than a career.
    """
    from ..models import AuditLog, StepUpGrant, Terminal

    since = user.code_uses_seen_at
    events: list[dict] = []

    # ONLY WHERE A CODE WAS ACTUALLY INVOLVED, which is what this notice
    # claims and what it did not check.
    #
    # `capability is not null` is not that question. It marks a bounded act -
    # setting a price, adjusting a figure - and a person signed in under
    # their own name does those all day without anybody typing four digits at
    # anything. `actor_basis` is the column that answers it, and it was right
    # here all along:
    #
    #   session    nobody named themselves. No code. This is the whole of the
    #              false alarm.
    #   confirmed  a name was tapped and that person's own code entered.
    #   named      a name was tapped with no code checked, because the line
    #              was down.
    #   unreadable a token arrived that could not be resolved, so it is not
    #              attributable to anybody and must not be reported as this
    #              person's.
    #
    # Measured before this was changed: 109 rows on the live estate carried a
    # capability and EVERY ONE was `session`. Not one was `confirmed`. So the
    # notice had never once reported a real use of anybody's code, and every
    # warning any member of staff had ever been shown was false - including
    # one shown to somebody who had never set a code at all. A security notice
    # that is always wrong is worse than no notice: it teaches the one person
    # who could spot a stolen code to ignore the only screen that would show
    # them.
    #
    # `named` is kept because it is worth knowing and is NOT a code use, so it
    # travels with its basis and the screen words it differently.
    acts = db.query(AuditLog).filter(
        AuditLog.actor_id == user.id,
        AuditLog.capability.isnot(None),
        AuditLog.actor_basis.in_(("confirmed", "named")))
    if since is not None:
        acts = acts.filter(AuditLog.created_at > since)
    for row in acts.order_by(AuditLog.created_at.desc()).limit(FIRST_LOOK).all():
        machine = db.get(Terminal, row.terminal_id) if row.terminal_id else None
        events.append({
            "at": row.created_at,
            "what": _in_words(row.capability or ""),
            # NEVER A DASH, and never blank. A machine nobody vouched for and
            # a machine whose record has since been withdrawn are different
            # facts from "nowhere", and either is something the person
            # reading this may recognise.
            "where": (machine.name if machine is not None
                      else "a machine that was not set up for codes"),
            "amount": round(row.amount, 2) if row.amount is not None else None,
            "refused": bool((row.status_code or 0) >= 400),
            # HOW SURE WE ARE, carried through so the screen can say "your
            # code" about a code and something else about a name taken on
            # trust while the line was down.
            "basis": row.actor_basis or "",
            "audit_id": row.id,
        })

    tried = db.query(StepUpGrant).filter(StepUpGrant.approved_by_id == user.id,
                                         StepUpGrant.granted.is_(False))
    if since is not None:
        tried = tried.filter(StepUpGrant.created_at > since)
    for row in tried.order_by(StepUpGrant.created_at.desc()).limit(FIRST_LOOK).all():
        events.append({
            "at": row.created_at,
            "what": _in_words(row.action or ""),
            # NOTHING, rather than a phrase that invents one. A refused
            # grant is recorded before any route runs, so there is no
            # machine against it - and "a machine that was not recorded"
            # sitting beside "a machine that was not set up for codes" reads
            # as two different situations when one is simply absent. The
            # useful fact in this row is that somebody tried this person's
            # code, and it is already there.
            "where": "",
            "amount": None,
            "refused": True,
            # The server's own sentence, which says whether it was a wrong
            # code or a person who may not approve that act.
            "why": row.reason or "",
            # A refused grant IS somebody typing at this person's code, which
            # is the strongest thing in here.
            "basis": "confirmed",
            "audit_id": None,
        })

    events.sort(key=lambda e: e["at"] or _dt.min, reverse=True)
    events = events[:FIRST_LOOK]

    refused = sum(1 for e in events if e["refused"])
    if not events:
        says = ("Nothing has been done with your code since you last looked."
                if since is not None else
                "Your code has not been used for anything that needs one.")
    elif refused:
        says = (f"{refused} of these was refused. A refusal is somebody "
                f"entering your code and getting it wrong, which is worth a "
                f"second look even once."
                if refused == 1 else
                f"{refused} of these were refused. Repeated refusals on your "
                f"name is what somebody working through the staff list looks "
                f"like from in here.")
    else:
        # SAID FOR WHAT IT ACTUALLY WAS. A name taken on trust while the line
        # was down is not a code use, and calling it one sends somebody to
        # change a code that nobody has had.
        on_trust = sum(1 for e in events if e.get("basis") == "named")
        if on_trust == len(events):
            says = (f"{len(events)} thing{'' if len(events) == 1 else 's'} "
                    f"{'was' if len(events) == 1 else 'were'} done in your "
                    f"name while this machine was offline, so no code could "
                    f"be checked at the time. Anything you do not recognise "
                    f"is worth saying out loud straight away.")
        else:
            says = (f"{len(events)} thing{'' if len(events) == 1 else 's'} "
                    f"{'has' if len(events) == 1 else 'have'} been done with "
                    f"your code. Anything you do not recognise is worth "
                    f"saying out loud straight away.")

    return {"events": events, "since": since, "says": says,
            "refused": refused,
            # So the screen can title itself honestly without re-deriving it.
            "on_trust": sum(1 for e in events if e.get("basis") == "named")}


@router.post("/my-code/seen")
def my_code_seen(db: Session = Depends(get_db),
                 user: User = Depends(auth.acting_user)):
    """Mark what is on screen as looked at, so the notice stops offering it.

    Not a dismissal of the record - nothing is deleted and
    `GET /api/auth/my-code` with no mark still answers. It moves the line
    between "you have seen this" and "this is new", which is the only thing
    that lets a notice be worth reading the second time.
    """
    with unscoped():
        row = db.get(User, user.id)
        row.code_uses_seen_at = _dt.utcnow()
        db.commit()
    return {"ok": True, "since": row.code_uses_seen_at}


@router.post("/stand-down")
def stand_down(db: Session = Depends(get_db),
               user: User = Depends(auth.acting_user)):
    """Whoever is at this keyboard is leaving it.

    SIGNING OUT IS A CHOICE AND THIS IS NOT THE SAME THING

    Somebody going home may sign out or may simply close the lid, and both
    have to be fine: a till is meant to keep working for the next person
    either way. What cannot be optional is the system stopping believing they
    are standing there.

    So this is the half that is not a choice. The front end calls it when
    somebody signs out, when the till lock drops a name, and when somebody
    presses "that is not me" on the notice about their own code. It bumps
    their stand-down counter, and every confirmation naming them stops
    verifying on its next use - on this machine and on every other one, which
    is the part clearing a browser header cannot do.

    WHAT IT DOES NOT DO

    It does not end the session, because on a till there is a session
    underneath that belongs to the shop and should survive. It does not touch
    their password or their code either: this says "not standing here now",
    not "no longer works here".

    `acting_user` rather than `get_current_user`, so on a shared till this
    stands down the person who was named rather than the machine. Standing
    down the shop's own session would mean nothing - it holds no
    confirmations - and would leave the actual person still confirmed.
    """
    from ..services import at_the_counter, the_shop

    if the_shop.is_the_shop(user):
        # Nobody was named, so there is nothing to withdraw. Answered rather
        # than refused: the till calls this on every sign-out, and an error
        # for the ordinary case would be noise in the log for ever.
        return {"stood_down": False, "epoch": 0,
                "says": "Nobody was named at this till, so there was nothing "
                        "to sign out of. The till is still ready to use."}

    epoch = at_the_counter.stand_down(db, user)
    return {
        "stood_down": True,
        "epoch": epoch,
        "who": user.full_name or user.username,
        "says": (f"{user.full_name or user.username} is no longer named at "
                 f"any till. Nothing more will be recorded against them "
                 f"until they enter their code again."),
    }
