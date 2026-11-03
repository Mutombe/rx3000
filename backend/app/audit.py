"""Per-user action audit log.

A middleware records every state-changing API call (method, path, user, status)
so a pharmacy manager can answer "who did what, when" — required for
controlled-substance compliance and dispute resolution.
"""
import asyncio
import logging

import jwt
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from .config import settings
from .database import SessionLocal
from .models import AuditLog

log = logging.getLogger("rx5000.audit")

#: Audit writes still in flight.
#:
#: Held so the event loop keeps a reference to each one. A task nobody is
#: holding can be collected before it runs, which would lose rows silently and
#: at random — the worst possible failure for a log whose entire job is to be
#: complete.
#:
#: Drained on shutdown by `settle()`, so a deploy or a restart does not drop
#: the calls that were in flight when it began.
_in_flight: set[asyncio.Task] = set()


async def settle(timeout: float = 5.0) -> int:
    """Wait for outstanding audit writes. Called on shutdown."""
    if not _in_flight:
        return 0
    waiting = list(_in_flight)
    done, _ = await asyncio.wait(waiting, timeout=timeout)
    return len(done)

# Never log these (credentials in body, or pure noise)
SKIP_PATHS = {"/api/auth/login"}

# Friendly descriptions keyed by (method, path prefix)
DESCRIPTIONS: list[tuple[str, str, str]] = [
    ("POST", "/api/prescriptions", "Captured or dispensed a prescription"),
    ("POST", "/api/pos/sales", "Processed a sale"),
    ("POST", "/api/stock/adjust", "Adjusted stock"),
    ("POST", "/api/stock/batches", "Wrote off a stock batch"),
    ("POST", "/api/orders", "Created or updated a purchase order"),
    ("POST", "/api/messages", "Sent a patient message"),
    ("POST", "/api/patients", "Created a patient"),
    ("PUT", "/api/patients", "Updated a patient"),
    ("POST", "/api/products", "Created a product"),
    ("PUT", "/api/products", "Updated a product"),
    # The middleware can only see the route. What was actually corrected is
    # written by `services/editable.py` as a NOTE on the request's own
    # transaction, naming the record, the fact, and what it was before. This
    # line is so the middleware's row is not the only one and blank.
    ("PATCH", "/api/edit", "Corrected a value where it was read"),
    ("POST", "/api/shifts", "Shift operation"),
    ("POST", "/api/admin/price-import", "Imported a supplier price file"),
    ("POST", "/api/admin/backup", "Created a database backup"),
    ("POST", "/api/auth/users", "Created a user account"),
]


def _describe(method: str, path: str) -> str:
    for m, prefix, text_ in DESCRIPTIONS:
        if method == m and path.startswith(prefix):
            return text_
    return f"{method} {path}"


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)

        path = request.url.path
        method = request.method
        if method in ("GET", "HEAD", "OPTIONS") or not path.startswith("/api") or path in SKIP_PATHS:
            return response

        username, user_id = "", None
        # Who was REALLY doing it. An impersonated token carries both, and
        # without recording the second the trail says a cashier in Bulawayo
        # voided a sale at two in the morning when it was head office.
        acted_as_id, acted_as = None, ""
        # WHERE IT WAS DONE, off the token rather than off the session. This
        # row is written in a worker thread after the response has gone, where
        # the request's branch scope is not reliably in force - and asking the
        # database instead would be a query on every audited request. The
        # token already names the branches this person may see; where it names
        # exactly one, that is where they were standing. Where it names
        # several, the trail says nothing rather than guessing, because "head
        # office, could have been any of four shops" is the honest answer.
        branch_id = None
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            try:
                payload = jwt.decode(auth[7:], settings.SECRET_KEY, algorithms=["HS256"])
                username = payload.get("username", "")
                user_id = int(payload["sub"])
                said = payload.get("branches") or []
                if len(said) == 1:
                    branch_id = int(said[0])
                if payload.get("imp"):
                    acted_as_id = int(payload["imp"])
                    acted_as = str(payload.get("imp_name", ""))[:50]
            except jwt.PyJWTError:
                username = "(invalid token)"

        # WHO WAS STANDING THERE, read twice, and the order matters.
        #
        # First off the header, exactly the way the bearer is decoded above.
        # This middleware runs outside the router, so it cannot call a
        # dependency - and reading the header here means a route that has not
        # adopted `auth.acting_user` still produces an attributed row instead
        # of a quietly wrong one. The signature is checked, because
        # `portal_tokens.read` checks it; nothing here grants anything, so the
        # worst a forged header could do is put a name in a log, and it cannot
        # even do that without the deployment's own key.
        #
        # Then off `request.state`, which wins. The dependency has checked
        # three things this cannot: that the account is still active, that it
        # belongs to this pharmacy, and that the person can work at this
        # branch. Where a route resolved the actor properly, that answer is
        # the better one.
        #
        # Starlette backs `request.state` on the ASGI scope and passes the
        # same scope down through every middleware, so what a dependency sets
        # is visible here - provided the row is built in `dispatch`, as it is,
        # and not in the worker thread below, which has no request at all.
        actor_id, actor_name, actor_basis = user_id, username, "session"
        said_actor = request.headers.get("x-actor", "")
        if said_actor:
            actor_basis = "unreadable"
            try:
                from .services import at_the_counter, portal_tokens
                actor_id = portal_tokens.read(said_actor, expect=at_the_counter.KIND)
                actor_name, actor_basis = "", "confirmed"
            except Exception:  # noqa: BLE001 - auditing never breaks a request
                actor_id = None
        state = getattr(request, "state", None)
        if getattr(state, "actor_basis", None):
            actor_id = getattr(state, "actor_id", None)
            actor_name = getattr(state, "actor_name", "") or ""
            actor_basis = state.actor_basis

        # Written in a worker thread, not on the event loop. This is a blocking
        # database write inside an async middleware: under load it waited for a
        # pooled connection, or for SQLite's write lock, with the event loop
        # stopped behind it — every other request in the building frozen until
        # it got one. Three counters dispensing at once was enough.
        row = AuditLog(
            user_id=user_id,
            username=username,
            acted_as_id=acted_as_id,
            acted_as=acted_as,
            action=method,
            path=path,
            summary=_describe(method, path),
            status_code=response.status_code,
            ip_address=request.client.host if request.client else "",
            branch_id=branch_id,
            actor_id=actor_id,
            actor_name=(actor_name or "")[:80],
            actor_basis=actor_basis,
        )
        # NOT AWAITED, DELIBERATELY.
        #
        # The response is already built by this point: `call_next` returned
        # above and nothing below can change what the caller gets. Awaiting
        # the write meant every state-changing request also waited for a
        # connection, an INSERT and a COMMIT before the client saw a byte —
        # three database round trips, which against the hosted database is
        # about three hundred milliseconds added to every sale, every
        # dispensing and every stock movement.
        #
        # The row is still written, and still written from a worker thread so
        # it cannot block the event loop. What changed is who waits for it: the
        # server rather than the person at the counter.
        #
        # It is tracked rather than fired and forgotten, because an audit log
        # that loses rows when a deploy lands is not one anybody can rely on.
        # See `_in_flight` and `settle`.
        task = asyncio.create_task(run_in_threadpool(_write, row))
        _in_flight.add(task)
        task.add_done_callback(_in_flight.discard)
        return response


def _write(row: AuditLog) -> None:
    db = SessionLocal()
    try:
        db.add(row)
        db.commit()
    except Exception as exc:  # noqa: BLE001 — auditing must never break a request
        log.warning("Audit write failed: %s", exc)
        db.rollback()
    finally:
        db.close()


def note(db, actor, summary: str, path: str = "", acting=None) -> None:
    """Record something the middleware cannot see from the outside.

    The middleware knows the route, the session and the status, which for most
    actions is the whole story. It is not the whole story when the interesting
    fact is not in the URL: "POST /api/auth/pin, 200, signed in as the cashier"
    does not say whose code was changed, and on a shared till that is the only
    part anybody will want later.

    Written on the request's own session and transaction rather than a separate
    one, so a note about a change cannot survive that change being rolled back.
    Failure is swallowed, as everywhere else in here: a trail that can refuse a
    dispensing is a trail that gets switched off.
    """
    try:
        db.add(AuditLog(
            user_id=getattr(actor, "id", None),
            username=(getattr(actor, "username", "") or "")[:50],
            action="NOTE",
            path=path or "(recorded by the action itself)",
            summary=summary[:200],
            status_code=200,
            # A note row would otherwise be the one kind with no actor at all,
            # which reads in a list of rows as "nobody" rather than as "the
            # person signed in". `acting` where the caller knows it, and the
            # session otherwise, which is what it always meant.
            actor_id=getattr(acting or actor, "id", None),
            actor_name=((getattr(acting or actor, "full_name", "")
                         or getattr(acting or actor, "username", "")) or "")[:80],
            actor_basis="confirmed" if acting is not None
                        and getattr(acting, "id", None) != getattr(actor, "id", None)
                        else "session",
        ))
        db.commit()
    except Exception as exc:  # noqa: BLE001
        log.warning("Audit note failed: %s", exc)
        db.rollback()
