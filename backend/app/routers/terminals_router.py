"""Enrolling a machine, so a four-digit code works on it and nowhere else.

Six endpoints. Five of them need an account; one deliberately does not.

WHY `claim` HAS NO ACCOUNT
--------------------------
A fresh install has to be enrolled BEFORE anybody can sign in on it, or the
only machine able to vouch for a new till is one that was already vouched for
- and the first till in a shop could never be set up at all. So the code is
the credential on that one route, exactly as `scanner_router.claim` is and for
the same stated reasons: single use, five minutes, twenty-eight to the sixth,
and worth nothing after it is used.

What it buys is also narrow. A terminal token says which shop a machine is in.
It grants no session, reads no record, and is useless without somebody's own
code on top of it. See `services/terminals`.
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .. import audit
from ..auth import create_token, requires
from ..database import get_db
from ..models import Branch, Terminal, User
from ..services import branches as branch_svc
from ..services import terminals
from ..services import the_shop
from ..tenancy import unscoped

router = APIRouter(prefix="/api/terminals", tags=["terminals"])


def _branch_here(db: Session, user: User, asked: int) -> int:
    """Which shop this machine is being put in, refusing a guess.

    An administrator covering several shops has to say. A terminal placed in
    the wrong branch vouches for codes in a building it is not in, which is
    the one claim this whole table exists to narrow, so it is refused here
    rather than defaulted - and the refusal says what to do.
    """
    if asked:
        row = db.query(Branch).filter(Branch.id == asked).first()
        if row is None:
            raise HTTPException(404, "That branch is not one of this "
                                     "pharmacy's shops.")
        return row.id
    standing = branch_svc.standing_branch(db, user)
    if standing is None:
        raise HTTPException(
            400, "This machine needs to know which shop it is in. You cover "
                 "more than one, so choose the branch and ask again.")
    return standing


@router.post("/offer")
def offer_code(name: str = Body(default=""), branch_id: int = Body(default=0),
               till_no: str = Body(default=""),
               db: Session = Depends(get_db),
               user: User = Depends(requires("staff.manage"))):
    """A code for the machine being enrolled, typed on that machine.

    `staff.manage` rather than a role, so a branch manager setting a new till
    up can be granted it by name without being made an administrator - which
    is the shape every other administrative act in this product takes.
    """
    if getattr(user, "is_demo", False):
        # A SHARED DEMONSTRATION MUST NOT COLLECT EVERY VISITOR'S LAPTOP.
        #
        # One pharmacy is shown to real prospects, so an enrolment made by a
        # visitor would be a machine vouching for codes in a shop they will
        # never see again. A demonstration with no terminal is also the more
        # instructive one: it shows exactly what a machine that has not been
        # set up does, which is ask for a password.
        raise HTTPException(
            403, "A demonstration cannot enrol machines. In a real pharmacy "
                 "an administrator does this once per till, and a code then "
                 "works on that machine and nowhere else.")
    if not (name or "").strip():
        raise HTTPException(400, "Give the machine a name, so a list of "
                                 "terminals means something later.")
    row = terminals.offer(db, user=user, name=name.strip(),
                          branch_id=_branch_here(db, user, branch_id),
                          till_no=till_no)
    db.commit()
    said = terminals.shape(row, with_code=True)
    said["message"] = ("Type this code on the machine you are setting up, on "
                       "its own enrolment screen. It changes every few "
                       "seconds, so read it as you type.")
    said["seconds"] = terminals.ENROL_SECONDS
    return said


@router.post("/roll/{terminal_id}")
def roll_code(terminal_id: int, db: Session = Depends(get_db),
              user: User = Depends(requires("staff.manage"))):
    """A new code on an enrolment nobody has claimed yet."""
    row = db.get(Terminal, terminal_id)
    if row is None or row.enrolled_by_id != user.id:
        raise HTTPException(404, "That enrolment is not one of yours.")
    terminals.roll(db, row)
    db.commit()
    return terminals.shape(row, with_code=True)


@router.get("")
def list_terminals(db: Session = Depends(get_db),
                   user: User = Depends(requires("staff.manage"))):
    """Every machine this pharmacy has vouched for, newest first.

    Pending rows are included without their codes: somebody looking at this
    list is auditing which machines are trusted, and an enrolment started and
    abandoned is part of that answer.
    """
    rows = (db.query(Terminal)
            .filter(Terminal.status != "closed")
            .order_by(Terminal.id.desc()).limit(100).all())
    names = {b.id: b.name for b in db.query(Branch).all()}
    out = []
    for row in rows:
        said = terminals.shape(row)
        # NEVER A DASH. A terminal always has a branch - the column is not
        # null - so a missing name here is a branch that was renamed or
        # removed, and saying which is more use than an empty cell.
        said["branch"] = names.get(row.branch_id) or "a shop no longer listed"
        out.append(said)
    return {"terminals": out,
            "says": _says(out)}


def _says(rows: list[dict]) -> str:
    """What this list amounts to, in a sentence."""
    live = [r for r in rows if r["status"] == "live"]
    if not rows:
        return ("No machine here has been enrolled, so a four-digit code "
                "works wherever somebody is signed in. Enrol each till to "
                "change that.")
    waiting = len(rows) - len(live)
    said = (f"{len(live)} machine{'s' if len(live) != 1 else ''} "
            f"{'are' if len(live) != 1 else 'is'} enrolled")
    if waiting:
        said += f", and {waiting} enrolment{'s' if waiting != 1 else ''} " \
                f"{'are' if waiting != 1 else 'is'} still waiting to be typed in"
    return said + "."


@router.post("/{terminal_id}/close")
def close_terminal(terminal_id: int, db: Session = Depends(get_db),
                   user: User = Depends(requires("staff.manage"))):
    """Withdraw a machine. Codes stop working on it at once.

    Recorded by name, because this is the only control that takes a machine
    out of service and "which till stopped taking codes, and who stopped it"
    is the question somebody will ask.
    """
    row = db.get(Terminal, terminal_id)
    if row is None:
        raise HTTPException(404, "That machine is not one of this pharmacy's.")
    terminals.close(db, row)
    audit.note(db, user,
               f"Withdrew the enrolment for {row.name or 'a machine'}, so "
               f"codes no longer work on it.",
               path=f"/api/terminals/{terminal_id}/close")
    db.commit()
    return {"ok": True,
            "message": f"{row.name or 'That machine'} no longer accepts "
                       f"codes. Anybody on it signs in with a username and "
                       f"password."}


@router.post("/claim")
def claim_terminal(code: str = Body(default=""), machine: str = Body(default=""),
                   db: Session = Depends(get_db)):
    """A machine takes an enrolment. The one endpoint here with no account.

    See the module note: the first till in a shop could not otherwise be set
    up at all. The code is the credential and the token it returns says only
    which shop the machine is in.
    """
    with unscoped():
        row, token = terminals.claim(db, code=code, machine=machine)
        said = terminals.shape(row)
    said["token"] = token
    # AND THE SHOP'S OWN SESSION, so the machine is working the moment it is
    # enrolled. This is what removes the login page from a till: the password
    # that set this up was typed once, by whoever showed the code, on the
    # other screen. Nobody types one on this machine again.
    #
    # It is safe to hand out here for the same reason the enrolment is: the
    # session holds no capability at all, and it names this terminal, so
    # closing the machine from head office stops it. See `services/the_shop`.
    with unscoped():
        said["session"] = session_for(db, row)
    said["message"] = (f"This machine is now {row.name or 'enrolled'}"
                       + (f", till {row.till_no}" if row.till_no else "")
                       + ". It is ready to use, and four-digit codes will "
                         "work on it.")
    return said


def session_for(db: Session, row: Terminal) -> str:
    """The shop's own bearer for an enrolled machine.

    Called by the two routes that hand one out. Kept here rather than in the
    service because minting a session is an authentication concern and
    `services/terminals` is deliberately about the machine's claim alone.
    """
    return create_token(the_shop.for_terminal(db, row), db, terminal_id=row.id)


@router.post("/session")
def shop_session(db: Session = Depends(get_db),
                 x_terminal: str = Header(default="")):
    """A fresh session for the shop, on a machine that is already enrolled.

    No account, because having the terminal token IS the claim this answers,
    and a till with no session is precisely the state that cannot sign in.
    Three jobs:

    * **A machine enrolled before this existed** has a terminal token and no
      shop session. This is how it gets one without being re-enrolled.
    * **Somebody signs out at the end of their shift.** The till drops back to
      the shop's own session rather than to a login page, so the next person
      finds a working counter. See `logout` in the front end.
    * **The session finally expires**, after the days in
      `TOKEN_TTL_TILL_DAYS`. The till re-mints silently instead of asking
      anybody for a password.

    What it hands out is worth no more than the terminal token the caller
    already has: a session with no capability, placed in one branch, named to
    this machine and withdrawn with it.
    """
    if not x_terminal:
        raise HTTPException(403, terminals.NOT_ENROLLED)
    try:
        with unscoped():
            row = terminals.holder(db, x_terminal)
            held = terminals.paused(row)
            if held:
                raise HTTPException(429, held)
            token = session_for(db, row)
            said = terminals.shape(row)
    except terminals.NotEnrolled as exc:
        raise HTTPException(403, str(exc)) from exc
    said["session"] = token
    said["message"] = (f"This machine is working as {said['name'] or 'a till'}"
                       + ". Nobody is named at it yet, so it can look things "
                         "up and will ask for a code at the first change.")
    return said


@router.get("/me")
def this_machine(db: Session = Depends(get_db),
                 x_terminal: str = Header(default="")):
    """What the machine sending this is, if it is anything.

    No account, because the enrolment screen asks this before anybody has
    signed in, to tell "already set up" from "not set up" without making
    somebody type a code to find out. It answers about the caller's own token
    and nothing else, so it discloses only what the caller already holds.
    """
    if not x_terminal:
        return {"enrolled": False, "message": terminals.NOT_ENROLLED}
    try:
        with unscoped():
            row = terminals.holder(db, x_terminal)
            said = terminals.shape(row)
    except terminals.NotEnrolled as exc:
        return {"enrolled": False, "message": str(exc)}
    said["enrolled"] = True
    said["message"] = (f"This machine is enrolled as {said['name'] or 'a till'}"
                       + (f", till {said['till_no']}" if said["till_no"] else "")
                       + ".")
    return said
