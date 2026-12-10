"""Put the request's pharmacy in force before anything reads.

The scoping in `tenancy` needs to know which pharmacy is asking. Setting that
inside a dependency is too late and too narrow: dependencies for a synchronous
endpoint run in a worker thread, and a context variable set in one thread is not
reliably visible in the next. A middleware wraps the whole request in one
context, so the tenant is established before the first query and released after
the last one, whichever threads the work touches.

It reads the tenant from the token rather than the database, because looking it
up would itself be a scoped query with no scope yet in force.
"""
from __future__ import annotations

import jwt
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings
from . import branch_scope, tenancy


class TenancyMiddleware(BaseHTTPMiddleware):
    """Establish both scopes for the request: the pharmacy, then the shops.

    Both are read from the same token in the same pass, because the argument
    for doing it here rather than in a dependency applies identically to each:
    a context variable set inside a worker thread is not reliably visible to
    the next one, and by the time a dependency runs the first query may already
    have gone out.
    """

    async def dispatch(self, request, call_next):
        pharmacy_id = None
        branches: frozenset[int] | None = None
        header = request.headers.get("authorization") or ""
        if header.lower().startswith("bearer "):
            try:
                payload = jwt.decode(header[7:], settings.SECRET_KEY,
                                     algorithms=["HS256"])
                raw = payload.get("pharmacy_id")
                pharmacy_id = int(raw) if raw is not None else None
                # Absent (an older token) and null (sees everything) are the
                # same answer here, and both are the safe one: a token issued
                # before this shipped must not narrow its holder to nothing.
                claim = payload.get("branches")
                if claim:
                    branches = frozenset(int(b) for b in claim)
            except Exception:
                # A bad or expired token is not this middleware's problem — the
                # authentication dependency will refuse it with a proper 401.
                # What matters here is that it does not become an *unscoped*
                # request on the way past.
                pharmacy_id = None
                branches = None

        # Somebody who may see several branches can say WHICH OF THEM they are
        # looking at. The header NARROWS and can never widen: it is intersected
        # with what the token already allows, so sending it by hand gets a
        # person branches they already had or nothing at all.
        #
        # An intersection rather than a check-then-assign on purpose. A
        # validation step is something a later edit can forget to keep; an
        # intersection cannot grant what was not already in the set.
        #
        # SEVERAL, NOT ONE - `X-Branch: 3,7`.
        #
        # This read `picked.isdigit()` and accepted a single id, which made the
        # whole product one-branch-at-a-time from the top bar down, and
        # `branch_scope` has taken a SET since the day it was written: its own
        # docstring names "the relief pharmacist covering two shops, the area
        # manager" as one of the three true cases. The accountant comparing
        # two shops' debtors is the same case, and the only thing in the way
        # was this parse.
        #
        # An unreadable id is DROPPED rather than failing the request, and an
        # all-rubbish header is therefore the same as no header. The
        # intersection is what makes that safe: the worst a client can do by
        # sending nonsense is see what it was already entitled to.
        wanted = branches_asked_for(request.headers.get("x-branch") or "")
        if wanted:
            branches = wanted if branches is None else (branches & wanted)

        token = tenancy.set_current_pharmacy(pharmacy_id)
        branch_token = branch_scope.set_visible_branches(branches)
        try:
            return await call_next(request)
        finally:
            branch_scope.reset_visible_branches(branch_token)
            tenancy.reset_current_pharmacy(token)


def branches_asked_for(header: str) -> frozenset[int]:
    """The branch ids a client is asking to be narrowed to.

    Its own function so that it can be ASKED rather than inferred. It was
    three lines inside `dispatch`, which meant the only way to test "does
    `3,7` mean two shops" was to stand up a request, a token and a route - so
    in practice it was tested by reading it, and reading it is what missed
    that `isdigit()` on the whole header rejected every list.

    Unreadable ids are DROPPED rather than refused, so an all-rubbish header
    is the same as no header. The intersection in `dispatch` is what makes
    that safe: the worst a client achieves by sending nonsense is to see what
    it was already entitled to.
    """
    return frozenset(int(part) for part in header.split(",")
                     if part.strip().isdigit())
