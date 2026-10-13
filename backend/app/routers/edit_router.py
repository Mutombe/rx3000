"""Changing one fact where it is read.

Two routes, and both of them are thin. Everything about what may be changed,
who may change it and what has to happen alongside is in
`services/editable.py`, written down once; this file is the door.

`GET /api/edit/{entity}` is asked once per kind of record and held for the
visit, so a table of fifty products asks nothing extra per row. It answers with
what THIS person may change, so the pencil never appears over a value the
server is going to refuse -- the alternative is an editor that looks available,
takes a correction, and throws it away with a message about permissions, which
is the most annoying way software can say no.

`PATCH /api/edit/{entity}/{id}` keeps one fact and says, in a sentence, what it
now is.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import User
from ..services import editable

router = APIRouter(prefix="/api/edit", tags=["edit"],
                   dependencies=[Depends(get_current_user)])


@router.get("/{entity}")
def what_may_change(entity: str, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    try:
        return editable.fields(db, user, entity)
    except editable.Refused as refused:
        raise HTTPException(refused.status, refused.said)


@router.patch("/{entity}/{pk}")
def change_one(entity: str, pk: int,
               field: str = Body(...),
               value: object = Body(None),
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    """Keep one corrected fact.

    `value` is whatever the control produced, as a string in nearly every case,
    and the service coerces it against the column rather than trusting the
    browser to have sent the right type. A date arriving as "1984-03-14" and a
    price as "12.50" is the normal case, not the exception, because that is
    what an `<input>` hands over.
    """
    try:
        return editable.change(db, user, entity, pk, field, value)
    except editable.Refused as refused:
        # The reason travels to the screen as it was written. `JitValue` puts
        # the old value back and says this out loud, because a correction that
        # silently did not save is one somebody will swear they made.
        raise HTTPException(refused.status, refused.said)
