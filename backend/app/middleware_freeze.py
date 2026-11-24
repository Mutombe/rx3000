"""Stopping a frozen branch from recording anything.

A freeze that is not enforced is a label. It has to bite in one place that
every write passes through, rather than in each router — a guard added to forty
endpoints is a guard missing from the forty-first, and the forty-first is the
one somebody uses.

WHAT IT STOPS, AND WHAT IT DELIBERATELY DOES NOT

Writes: sales, dispensings, stock movements, cash-ups. Everything that moves
money or medicine.

Reading stays open. A branch that cannot look up a patient's allergies, or
check what is on the shelf, is a branch that will work around the freeze within
an hour — on paper, where head office cannot see it at all. The object is to
stop the money moving, not to stop the pharmacists thinking.

Head office keeps its own routes, or the freeze could never be lifted and a
shop would be stopped forever by its own control.
"""
from __future__ import annotations

import jwt
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings
from .database import SessionLocal
from .services import hq


class BranchFreezeMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method.upper() not in hq.WRITING:
            return await call_next(request)

        path = request.url.path
        if not path.startswith("/api/") or any(
                path.startswith(p) for p in hq.ALWAYS_ALLOWED):
            return await call_next(request)

        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            return await call_next(request)

        try:
            payload = jwt.decode(header[7:], settings.SECRET_KEY,
                                 algorithms=["HS256"])
        except jwt.PyJWTError:
            # Not our problem — the auth dependency will refuse it properly,
            # with the message it has written for that case.
            return await call_next(request)

        # ONE LOOKUP, NOT TWO, AND USUALLY NONE AT ALL.
        #
        # This ran `_branch_of` and then `_frozen_reason`, each opening its own
        # session and sending its own statement, on EVERY write request in the
        # product. Measured from inside the server - `/api/health?db_probe=N`
        # - a single round trip costs 95ms, so pressing Complete Sale paid
        # 190ms here before the handler that takes the money had started.
        #
        # (This said 283ms, inferred from outside by differencing two
        # endpoints. That carried the server's own CPU with it and was nearly
        # three times too high. The distance is real; it was never the cause.)
        #
        # The two questions are one join, and the answer is stable: a branch is
        # frozen or released by a deliberate act at head office, which happens
        # about never compared with how often a till records something. So the
        # verdict is held for `_FREEZE_FOR` seconds.
        #
        # WHAT THAT COSTS, SAID PLAINLY: a freeze takes up to ten seconds to
        # bite, and a release up to ten seconds to let the shop trade again.
        # Against a control whose own documented failure mode is "let the shop
        # keep trading rather than stop it because a middleware could not reach
        # the database", ten seconds is nothing. It is the same trade
        # `_code_stamp` in main.py already makes, for the same reason, at
        # thirty.
        branch_id = payload.get("branch_id")
        why = await run_in_threadpool(
            _freeze_verdict, payload.get("sub"), branch_id, path,
            request.method)
        if why:
            # 423 Locked, which is what this is: the resource exists and is
            # deliberately unavailable. A 403 would read as "you personally may
            # not", and the whole branch is stopped rather than the person.
            return JSONResponse(status_code=423, content={"detail": why})
        return await call_next(request)


#: How long a freeze verdict stands before it is asked again. See the note in
#: `dispatch` for what the staleness costs and why it is the right trade.
_FREEZE_FOR = 10.0
#: (user_id, branch_id) -> (asked_at, branch_id or None, frozen, name, reason)
_SAID: dict[tuple, tuple] = {}


def _freeze_verdict(user_id, branch_id, path: str, method: str) -> str:
    """Why this request is refused, or "" - in one statement, at most.

    Both halves of the old pair in one join: the branch a user belongs to AND
    whether it is frozen. Where the token already named the branch, the user
    half is skipped.
    """
    import time

    from .models import Branch, User
    from .tenancy import unscoped

    key = (str(user_id or ""), str(branch_id or ""))
    now = time.monotonic()
    held = _SAID.get(key)
    if held is not None and now - held[0] < _FREEZE_FOR:
        branch = held[1]
    else:
        db = SessionLocal()
        try:
            with unscoped():
                if branch_id:
                    branch = db.get(Branch, int(branch_id))
                else:
                    # THE JOIN. One statement for "which branch is this person
                    # in, and is it frozen", where there used to be two.
                    branch = (db.query(Branch)
                                .join(User, User.branch_id == Branch.id)
                                .filter(User.id == int(user_id))
                                .first()) if user_id else None
            # Detached from the session on purpose: what is kept is the three
            # facts `hq.blocked` reads, not a live ORM row that would reload
            # itself the moment it was touched after `db.close()`.
            held = (now, _Frozen(branch) if branch is not None else None)
            _SAID[key] = held
            branch = held[1]
        except Exception:  # noqa: BLE001 — a control must not stop the shop
            return ""
        finally:
            db.close()

    if branch is None:
        return ""
    return hq.blocked(path, method, branch)


class _Frozen:
    """The three fields `hq.blocked` reads, copied off the row and kept.

    Not the ORM row: that one is bound to a session which is about to close,
    and reading `.frozen` off it afterwards is either a DetachedInstanceError
    or - worse - another statement.
    """

    __slots__ = ("frozen", "name", "frozen_reason")

    def __init__(self, branch) -> None:
        self.frozen = bool(getattr(branch, "frozen", False))
        self.name = getattr(branch, "name", "") or ""
        self.frozen_reason = getattr(branch, "frozen_reason", "") or ""


def _branch_of(user_id) -> int | None:
    if not user_id:
        return None
    from .models import User
    from .tenancy import unscoped

    db = SessionLocal()
    try:
        with unscoped():
            user = db.get(User, int(user_id))
        return getattr(user, "branch_id", None) if user else None
    except Exception:  # noqa: BLE001 — never let the lookup break the request
        return None
    finally:
        db.close()


def _frozen_reason(branch_id: int, path: str, method: str) -> str:
    from .models import Branch
    from .tenancy import unscoped

    db = SessionLocal()
    try:
        with unscoped():
            branch = db.get(Branch, int(branch_id))
        return hq.blocked(path, method, branch)
    except Exception:  # noqa: BLE001
        # A freeze that cannot be read must not stop the shop trading. The
        # failure mode of a control has to be the safe one for the business:
        # a pharmacy unable to sell because a middleware could not reach the
        # database is a worse outcome than a frozen branch trading for an hour.
        return ""
    finally:
        db.close()
