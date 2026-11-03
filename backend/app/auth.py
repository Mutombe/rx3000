import hashlib
import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from . import branch_scope as _branch_scope
from . import tenancy
from .models import User

_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return salt.hex() + "$" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$")
        salt = bytes.fromhex(salt_hex)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
        return digest.hex() == digest_hex
    except Exception:
        return False


def find_by_username(db: Session, username: str) -> User | None:
    """Look a person up to sign them in, across every pharmacy.

    Authentication is the one thing that cannot be scoped by pharmacy, because
    the pharmacy is what it is about to establish. Somebody typing their
    username has not told us which tenant they are yet — the user record is what
    says so.

    That makes usernames global to a deployment, which is the ordinary trade and
    the one worth taking: the alternative is asking a pharmacist to pick their
    employer from a list before typing a password.

    Every other query about users stays scoped. This function exists so that the
    exception is one named thing that can be read and audited, rather than an
    `unscoped()` block copied into four routers by somebody who needed a login
    to work.
    """
    with tenancy.unscoped():
        return db.query(User).filter(User.username == username).first()


def create_token(user: User, db: Session | None = None) -> str:
    ttl = timedelta(hours=settings.TOKEN_TTL_HOURS)
    # A demo token never outlives the demo. The row is still the authority — see
    # get_current_user, but issuing an eight-hour token for a four-hour account
    # would leave the last four hours of it looking valid right up to the point
    # it is rejected, which reads as a bug rather than an expiry.
    if user.is_demo and user.demo_expires_at is not None:
        remaining = user.demo_expires_at - datetime.now(timezone.utc).replace(tzinfo=None)
        ttl = min(ttl, max(remaining, timedelta(minutes=1)))

    # Without a session there is nothing to read the cover rows from, so the
    # token says "every branch". Callers that have one pass it; the only ones
    # that do not are tests and the demo issuer, where a single branch is the
    # whole estate anyway.
    visible = _branch_scope.for_user(db, user) if db is not None else None
    branches = sorted(visible) if visible is not None else None

    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        # Which pharmacy's data this token may see.
        #
        # Carried in the token rather than looked up, because the lookup is the
        # thing that needs scoping: loading the user to find their pharmacy is
        # itself a query against a scoped table, and at that moment no pharmacy
        # is in force. Putting it in the token breaks that circle — the tenant
        # is known from the first line of the request, before anything reads.
        "pharmacy_id": user.pharmacy_id,
        # Which shops inside that pharmacy this token may see. `null` means all
        # of them, which is what the owner, head office and anybody not yet
        # placed in a branch get.
        #
        # In the token for the same reason the pharmacy is, and stale for the
        # same twelve hours. That staleness is right rather than merely
        # tolerable here: a token lasts about a shift, so somebody transferred
        # on Tuesday afternoon carries Avondale until Wednesday morning, which
        # is when they actually start working at Borrowdale. Recomputed at every
        # sign-in, so a transfer needs no intervention to take effect.
        #
        # Note what this is not. Tenancy is the boundary between two customers
        # and is enforced from the first line of the request. This is a boundary
        # inside one customer's own group, between shops whose staff already
        # work for the same owner.
        "branches": branches,
        "exp": datetime.now(timezone.utc) + ttl,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = jwt.decode(credentials.credentials, settings.SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    # Deliberately unscoped, and the only place in the application that is.
    # The user record is what *says* which pharmacy is in force; scoping it by
    # the pharmacy in force would mean nobody could ever sign in.
    with tenancy.unscoped():
        user = db.get(User, int(payload["sub"]))
    if user is None or not user.active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    # Only staff reach the application.
    #
    # A patient's login belongs to their own record and a prescriber's to the
    # prescribing portal. Neither has a role that means anything here, and a
    # patient login treated as staff would default to `assistant`, which is a
    # real set of permissions over somebody else's pharmacy.
    #
    # Asked as a positive: is this staff. A user type nobody has thought of yet
    # must be refused the application rather than admitted by falling through a
    # list of exclusions.
    from .services import user_types

    if not user_types.may_use_application(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=("This sign-in belongs to "
                    + ("a patient" if user_types.of(user) == "patient"
                       else "a prescriber")
                    + ", not to a member of staff. "
                    + ("Open the link the pharmacy sent you instead."
                       if user_types.of(user) == "patient"
                       else "Use the prescriber portal instead.")))
    # Checked here rather than only at login, so a demo ends four hours after it
    # started and not four hours after the last sign-in. The message is written
    # for the person reading it, because for a prospect this is the last thing
    # the product ever says to them.
    if user.is_demo and user.demo_expires_at is not None:
        if user.demo_expires_at <= datetime.now(timezone.utc).replace(tzinfo=None):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="This demo has ended. Everything you entered has been kept, "
                       "so ask us for an account and you can carry on from where you stopped.",
            )
    return user


def terminal_here(request: Request, db: Session,
                  token: str | None) -> "object | None":
    """The machine this request came from, where the shop has vouched for it.

    Returns the `Terminal` row, or None for a browser, a phone, a laptop, and
    a desktop install nobody has enrolled. None is not an error: it is the
    ordinary answer almost everywhere, and what hangs off it is only whether a
    four-digit code is honoured.

    Resolved at most once per request and left on `request.state` so the audit
    middleware can say which machine something was done at without decoding
    the header a second time.

    A token that does not resolve - withdrawn, tampered with, from another
    deployment - is treated exactly as no token. There is nothing to refuse
    here, because a terminal grants nothing; the refusal belongs where the
    code is offered, which is `at_the_counter.confirm`, where there is a
    person at a counter to say a sentence to.
    """
    if hasattr(request.state, "terminal"):
        return request.state.terminal
    from .services import terminals as _terminals

    row = None
    if token:
        try:
            row = _terminals.holder(db, token)
        except _terminals.NotEnrolled:
            row = None
        except Exception:
            # A terminal is never worth failing a request over. See above.
            row = None
    request.state.terminal = row
    if row is not None:
        request.state.terminal_id = row.id
        request.state.terminal_name = row.name or ""
        _terminals.seen(db, row)
    return row


def this_terminal(request: Request, db: Session = Depends(get_db),
                  x_terminal: str | None = Header(default=None)):
    """The enrolled machine this request came from, as a dependency.

    Used by the routes that care - offering a code, opening a drawer - rather
    than globally, because resolving it costs a lookup and almost nothing
    needs to know.
    """
    return terminal_here(request, db, x_terminal)


def acting_user(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_actor: str | None = Header(default=None),
    x_terminal: str | None = Header(default=None),
) -> User:
    """Who is standing at the keyboard, which is not always who signed in.

    On a shared till the session is the machine's and the person changes
    several times an hour. `services/at_the_counter` explains why that is the
    counter working rather than a policy failure; this is the half of it the
    rest of the application depends on.

    **Falls back to the session user when no actor is named.** That fallback is
    the whole reason this is one dependency and not three hundred endpoint
    edits: on a machine where nobody ever enters a code, every route behaves
    exactly as it did before this existed, byte for byte.

    A named actor that cannot be resolved is REFUSED rather than quietly
    falling back. Falling back would attribute the write to the session user
    and - because authority follows the named person - authorise it as them
    too, which is the silent mis-attribution this whole mechanism exists to
    prevent. `X-Actor-Stale` tells the till to ask again rather than to show
    an error: the person is still standing there, their twenty minutes simply
    ran out.

    The resolved person is left on `request.state` for the audit middleware,
    which runs outside the router and so cannot call a dependency. It decodes
    the header itself as well, so a route that has not adopted this still
    gets an attributed row - but what is set here overrides that, because only
    this has checked the account is live and the pharmacy and branch are right.
    """
    from .services import at_the_counter
    from .services import terminals as _terminals

    if not x_actor:
        request.state.actor_id = user.id
        request.state.actor_name = user.full_name or user.username
        request.state.actor_basis = "session"
        return user

    # A NAME IS ONLY GOOD WHERE THE CODE THAT MINTED IT WOULD BE.
    #
    # A confirmation lives twenty minutes, so without this a token entered at
    # the till and copied to a laptop inside that window would carry the
    # counter's authority off the shop floor - which is the one thing the
    # terminal exists to stop. Checked here rather than only at `confirm`
    # because the token outlives the moment it was issued.
    #
    # `X-Actor-Void` rather than `X-Actor-Stale`: stale means "ask again",
    # and asking again on a machine that does not accept codes would loop. The
    # till drops the name and stops offering the prompt instead.
    here = terminal_here(request, db, x_terminal)
    if here is None and _terminals.required(db):
        request.state.actor_basis = "unreadable"
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=_terminals.NOT_ENROLLED,
                            headers={"X-Actor-Void": "1"})

    try:
        actor = at_the_counter.read_actor(db, x_actor, user)
    except at_the_counter.NotConfirmed as exc:
        request.state.actor_basis = "unreadable"
        # A READ IS NOT REFUSED FOR THIS, AND THAT IS NOT A LOOPHOLE.
        #
        # "Look, don't touch" is the rule: reading works with nobody named at
        # all, so an expired confirmation can only ever leave a read where it
        # would have been anyway - the session's own rights, which the
        # password already established. Refusing it would mean a till that
        # cannot look up a price twenty minutes after the last code, which is
        # how a lock becomes something staff work around.
        #
        # A write is refused, because that is where the attribution matters.
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=str(exc),
                            headers={"X-Actor-Stale": "1"}) from exc

    request.state.actor_id = actor.id
    request.state.actor_name = actor.full_name or actor.username
    request.state.actor_basis = "confirmed" if actor.id != user.id else "session"
    return actor


#: The roles a staff member can hold, so a role can be validated rather than
#: accepted as free text. A user set to "pharmasist" is a user with no
#: permissions at all, silently, and it took a database to find out why.
#:
#: Ordered by reach, because this list is read as a list — it fills the role
#: dropdown when somebody is hired and heads the columns of the role matrix, and
#: alphabetical order there puts the administrator between the accountant and
#: the cashier for no reason anybody could name.
ROLES = ("admin", "manager", "supervisor", "pharmacist", "cashier",
         "assistant", "accountant", "sales")

#: THE TWO THAT CAME BACK, AND WHY IT IS NOT THE SAME MISTAKE TWICE.
#:
#: `assistant` was here before and was retired for granting nothing. Not
#: little: nothing. No capability in the whole list named it, so the role
#: conferred exactly what holding no role conferred. It was offered in a
#: dropdown, chosen in good faith, and did not work, which is the worst way
#: for a permission to be missing: silently, and only for the people somebody
#: deliberately placed there.
#:
#: The fix then was to delete it, which was right while there was nothing for
#: it to hold. It is back because there now is. The client's own role table
#: describes two jobs this list could not express:
#:
#:   Pharmacy Assistant — books deliveries in, enters counts, sees stock on
#:   hand, asks for transfers. Cannot approve adjustments or override holds.
#:
#:   Supervisor — everything the assistant does, plus approving adjustments,
#:   transfers, variances and returns, and releasing held stock.
#:
#: Those needed three capabilities that did not exist either (stock.receive,
#: stock.count, stock.approve), so the roles are added WITH them rather than
#: as two more empty names. A role that grants nothing is the bug; a role is
#: only worth adding at the same time as the rights that make it real.
#:
#: Ordered by reach, because this list is read as a list — it fills the role
#: picker when somebody is hired and heads the columns of the role matrix.
#:
#: Roles that used to exist, and what somebody holding one becomes. Empty now
#: that assistant is a real role again: anybody moved onto `cashier` by the
#: earlier migration stays a cashier, because silently promoting them back on
#: an upgrade would hand out stock rights nobody asked for.
RETIRED_ROLES: dict[str, str] = {}

#: What each role is FOR, in one line, for the person choosing one.
#:
#: Somebody hiring is not choosing between seven words; they are deciding what
#: a new colleague will be doing on Monday. The words alone have never been
#: enough to decide that, which is how a qualified pharmacist ends up set up
#: as a cashier by a manager who picked the nearest sounding option.
ROLE_NOTES: dict[str, str] = {
    "admin": "Everything, including staff, branches and configuration.",
    "manager": "Runs the shop: prices, new products, reports, approvals.",
    "supervisor": "Signs off adjustments, transfers, counts and returns, "
                  "and releases held stock. No pricing or new products.",
    "pharmacist": "Dispenses, including controlled medicines, and may "
                  "correct a stock figure at the shelf.",
    "cashier": "The till and the front counter. Sells over the counter and "
               "takes returns; no access to stock records.",
    "assistant": "Day to day stock handling: books deliveries in, enters "
                 "counts, asks for transfers. Approves nothing.",
    "accountant": "The books: claims, creditors, cash ups and the money "
                  "reports. Cannot change the figures being checked.",
    # THE EIGHTH, AND WHY IT IS NOT THE EMPTY-ROLE MISTAKE AGAIN.
    #
    # A pharmacy group that sells to clinics, mines and medical aids has
    # somebody whose week is leads, quotations, campaigns and the accounts
    # they look after, and who never stands at a counter. Until now that
    # person was given a manager's login, which is the same failure the note
    # above describes from the other end: the role was too coarse, so the
    # record says "manager" for work a manager did not do.
    #
    # It arrives WITH `crm.work`, which is the rule the Business screens are
    # now gated on, rather than as a name that grants nothing. That is the
    # whole lesson of `assistant` being retired and brought back.
    "sales": "Leads, quotations, campaigns and the accounts they look "
             "after. No till, no dispensary, no stock.",
}


def migrate_roles(db) -> dict[str, int]:
    """Move anybody on a retired role onto the one that replaced it.

    Idempotent, and reports what it did rather than doing it quietly: a person's
    role changing under them is the sort of thing they find out about when a
    button is missing, so whoever runs this should be able to say who moved.
    """
    from .models import User

    moved: dict[str, int] = {}
    for gone, becomes in RETIRED_ROLES.items():
        rows = db.query(User).filter(User.role == gone).all()
        for row in rows:
            row.role = becomes
        if rows:
            moved[f"{gone} -> {becomes}"] = len(rows)
    if moved:
        db.commit()
    return moved


def require_role(*roles: str):
    """Gate on a role. Superseded by `requires`, and kept for what still uses it.

    THE ROLE CHECKED IS THE ACTING PERSON'S, AND IT HAS TO BE.

    This read the session user, which on a shared till is whoever signed in
    that morning. So a cashier who confirmed herself at an administrator's
    till would pass every role check in the product as an administrator - the
    exact inverse of what naming the person is for, and strictly worse than
    the problem it was meant to fix, because the trail would then say she did
    it. Attribution must never become escalation.
    """
    def checker(user: User = Depends(acting_user)) -> User:
        if user.role not in roles and user.role != "admin":
            raise HTTPException(status_code=403, detail=f"Requires role: {', '.join(roles)}")
        return user
    return checker


def requires(capability: str):
    """Gate an endpoint on a capability rather than on a role.

    `require_role("admin", "manager")` is what this codebase had, and it is the
    thing `services/permissions` was written to replace: it cannot express "this
    assistant may void a sale under twenty dollars at Avondale until the locum
    leaves", so a pharmacy that needs that gives her a manager's login and every
    record afterwards says manager.

    The refusal carries the service's own sentence, which says who may do the
    thing and how to get it, rather than "Requires role: admin". A message that
    only says no is one that gets answered by sharing a password.

    Deliberately without an amount. A ceiling needs the body, which a dependency
    would have to read and rewind; the endpoints that have ceilings call
    `permissions.check(..., amount=)` themselves, where the figure is in hand.
    This is the yes/no half, which is what nearly every endpoint needs.
    """

    def gate(user: User = Depends(acting_user),
             db: Session = Depends(get_db)) -> User:
        # THE ACTING PERSON, NOT THE SESSION. See `acting_user` and
        # `require_role` above: on a shared till the session is the machine's,
        # so checking it means a code confers whatever the morning's sign-in
        # held. `permissions.check` needs no change for this - it reads only
        # `.id`, `.role` and `.full_name` off whoever it is handed.
        from .services import permissions as _permissions

        # Where somebody works in exactly one shop, that is where they are
        # standing, and a grant scoped to a branch should apply there. Somebody
        # covering several has no single answer, so only their unscoped grants
        # count — the narrower reading, which is the right way for a permission
        # check to be uncertain.
        visible = _branch_scope.visible_branch_ids()
        branch_id = next(iter(visible)) if visible and len(visible) == 1 else None

        decision = _permissions.check(db, user, capability, branch_id=branch_id)
        if decision["allowed"]:
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=decision["why"],
            headers=({"X-Needs-Approval": "1"}
                     if decision.get("needs_approval") else None),
        )

    return gate


def require_platform_admin(user: User = Depends(get_current_user)) -> User:
    """Only whoever operates the platform, never a customer's administrator.

    This guards the one part of the system that deliberately crosses tenants:
    creating pharmacies and deciding which pharmacy a person belongs to. A
    pharmacy's own `admin` must not reach it — an administrator who can move a
    user between tenants can read another pharmacy's patients by moving
    themselves, which undoes the whole of `tenancy` from the inside.

    So this checks the flag and nothing else. `require_role` deliberately treats
    `admin` as passing every check, which is right within a pharmacy and exactly
    wrong here.
    """
    if not user.is_platform_admin:
        raise HTTPException(
            status_code=403,
            detail="This is reserved for whoever operates RX5000, not for a "
                   "pharmacy's own administrator.")
    return user
