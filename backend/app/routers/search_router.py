"""The one search box, served.

A single endpoint on purpose. The alternative - a search endpoint per kind,
called eleven times from the browser - makes the permission decision eleven
times in eleven places, and puts eleven requests on a Zimbabwean mobile line
for one keystroke. What the person may see is decided once, here, and the
groups that come back are already the groups they are allowed.

See `services/global_search` for what each kind is, why the capability gating
mirrors the navigation's, and why this is Postgres rather than a search engine.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import User
from ..services import global_search

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search")
def search(q: str = Query("", max_length=120),
           db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    """Everything matching `q` that this person is allowed to see.

    Authenticated, like every staff endpoint: the answer depends entirely on
    who is asking, and an unauthenticated search would be a way to read the
    database by guessing. `max_length` is not politeness - an unbounded term
    becomes an unbounded `ILIKE` pattern.
    """
    return global_search.look(db, user, q)


@router.get("/search/kinds")
def kinds(db: Session = Depends(get_db),
          user: User = Depends(get_current_user)):
    """What this person's search covers, so the box can say so.

    The box tells somebody what it looked through before they have typed
    anything. Without it, a cashier searching a supplier's name gets nothing
    and reads it as "no such supplier" rather than "orders are not mine to
    see" - which is a wrong answer dressed as an empty one.
    """
    return {"kinds": [{"key": k.key, "label": k.label, "family": k.family}
                      for k in global_search.kinds_for(db, user)]}
