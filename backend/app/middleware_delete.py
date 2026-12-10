"""Who may delete a record, asked once for every delete in the product.

WHY THIS IS NOT A GUARD ON EACH ENDPOINT

Because that was tried by default and it did not happen. There are **thirty-five
`DELETE` routes** here and **five** of them carried a capability: a CRM
template, an automation rule, a deal line, a driver, a doctor, a payment
instrument, a supplier and a loaded month could be removed by any signed-in
account at all. Nothing about the thirty that were open looked different from
the five that were not, which is the usual shape of this fault and the reason
`branch_scope.py` and `middleware_freeze.py` both argue the same thing in their
own words: a guard added to forty endpoints is a guard missing from the
forty-first, and the forty-first is the one somebody uses.

So it is asked here, where every request passes, and the thirty-sixth endpoint
is covered on the day it is written by somebody who has never read this file.

WHAT ASKED FOR IT

The client's accountants. "they need access to the admnistration layer as well
but they can[not] delete things they are accountants so a lot of things they
just see/read, especially the numbers aspect of things". Whoever checks a
figure must not be able to make it disappear. Every reversal and write-off
their job genuinely needs they keep - `claims.write_off` is theirs - and each
of those writes a row rather than removing one, which is the distinction the
whole request turns on.

THE FAILURE DIRECTION IS THE OPPOSITE OF THE FREEZE'S, DELIBERATELY

`middleware_freeze` lets the request through when it cannot reach the database,
and says so: a pharmacy unable to sell medicine because a control could not be
read is a worse outcome than a frozen branch trading for an hour.

A delete is not that. Nobody is standing at a counter waiting to delete a
supplier, and a refusal here costs a retry. So this one **fails closed**, and
says plainly that the check itself failed rather than that the person is not
allowed - a control whose outage reads as a permission problem is one that
sends somebody to an administrator to have a right granted they already had.

WHAT IS LET THROUGH WITHOUT ASKING

A person's own housekeeping, and the patient's own app. Listed by path with a
reason each, in `MINE_TO_CLEAR`, because an allowlist nobody can read is the
beginning of a hole.

THE SUBJECT IS THE ACTING PERSON

On a shared till the session belongs to the machine and the person changes
several times an hour. `auth.require_role` records what checking the wrong one
cost: "a cashier who confirmed herself at an administrator's till would pass
every role check in the product as an administrator ... Attribution must never
become escalation." The same trap runs the other way here - an accountant
confirming herself at a manager's till would inherit the manager's right to
delete - so the signed `X-Actor` header decides, and the session is only the
fallback when nobody is named. That is the same order `audit.py` uses, and for
the same reason.

NO CACHE, UNLIKE THE FREEZE

The freeze holds its verdict for ten seconds because a till records something
every few seconds and the answer almost never changes. Deletes are rare - this
costs one round trip on a request that is already going to write - and the
first thing somebody does after taking a right away is check that it is gone.
A stale yes here would be the one thing this file exists to prevent.
"""
from __future__ import annotations

import jwt
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings
from .database import SessionLocal

#: The capability. One, because the act is one act. See `permissions.py`.
THE_RIGHT = "record.delete"

#: Deletes that are somebody clearing up after themselves, or a patient acting
#: on their own account, rather than a record of the pharmacy's being removed.
#:
#: Each of these is either filtered to the signed-in person inside the handler
#: or belongs to a `PatientAccount`, which is not a staff login at all and
#: holds no capabilities to check.
MINE_TO_CLEAR = (
    # The patient's own app: a repeat they asked for, a message they sent, a
    # handset they are retiring, a link to a dependant. Authenticated as a
    # PatientAccount, so there is no staff user here to have a right.
    "/api/app/",
    # Their own conversation with the assistant. `ai_router` filters on
    # `AiConversation.user_id == user.id`, so one person can only reach their
    # own.
    "/api/ai/history",
    # Their own dosage shorthand, which is what "mine" in the path means. A
    # dispenser reverting a code they themselves added is not an act on the
    # pharmacy's record.
    "/api/dosage-abbreviations/mine",
)


class DeletesNeedTheRightMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Everything that is not a delete costs one string comparison.
        if request.method.upper() != "DELETE":
            return await call_next(request)

        path = request.url.path
        if not path.startswith("/api/") or any(
                path.startswith(p) for p in MINE_TO_CLEAR):
            return await call_next(request)

        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            # Not our problem, and not ours to refuse either: the route's own
            # authentication will answer it with the message it has written.
            return await call_next(request)

        try:
            payload = jwt.decode(header[7:], settings.SECRET_KEY,
                                 algorithms=["HS256"])
        except jwt.PyJWTError:
            return await call_next(request)

        said = request.headers.get("x-actor", "")
        why = await run_in_threadpool(_refused, payload.get("sub"), said)
        if why:
            return JSONResponse(status_code=403, content={"detail": why})
        return await call_next(request)


def _who(said_actor: str, session_sub) -> int | None:
    """The acting person's id, falling back to the session's. See the docstring.

    A named actor that cannot be read falls back to the session rather than
    being refused outright, which is the opposite of what `auth.acting_user`
    does with the same header - and on purpose. There, falling back would
    attribute a write to the wrong person AND authorise it as them. Here the
    only thing being decided is whether to check, and the session user is
    always a real signed-in account, so the fallback checks somebody rather
    than nobody. The route's own `acting_user` still refuses the stale
    confirmation a moment later, with the sentence written for it.
    """
    if said_actor:
        try:
            from .services import at_the_counter, portal_tokens
            found = portal_tokens.read(said_actor, expect=at_the_counter.KIND)
            if found:
                return int(found)
        except Exception:  # noqa: BLE001 - an unreadable header is not an id
            pass
    try:
        return int(session_sub) if session_sub else None
    except (TypeError, ValueError):
        return None


def _refused(session_sub, said_actor: str) -> str:
    """Why this delete is refused, or "" when it is not.

    The sentence rather than a boolean, because the sentence is the whole
    value: `permissions.check` already writes one that says who the right
    belongs to and how to be given it, and "403" sends somebody to ask for a
    password instead.
    """
    from .services import permissions
    from .models import User
    from .tenancy import unscoped

    user_id = _who(said_actor, session_sub)
    if user_id is None:
        return ""

    db = SessionLocal()
    try:
        with unscoped():
            user = db.get(User, user_id)
        if user is None:
            # Not a staff account - a patient's app token, a driver's portal
            # token. Those carry no role and hold no capabilities; whatever
            # authenticates them decides, as it did before this existed.
            return ""
        verdict = permissions.check(db, user, THE_RIGHT)
        if verdict["allowed"]:
            return ""
        return (verdict.get("why")
                or f"{user.full_name} may not delete records.") + (
            " Reversing or retiring it instead leaves a record of what "
            "happened; deleting it leaves a gap.")
    except Exception:  # noqa: BLE001
        # FAILS CLOSED, which is the inverse of the freeze and is argued in
        # the module docstring. Said as a fault rather than as a refusal, so
        # nobody goes looking for a permission they already hold.
        return ("Whether you may delete this could not be checked just now, "
                "so nothing has been removed. Try again in a moment.")
    finally:
        db.close()
