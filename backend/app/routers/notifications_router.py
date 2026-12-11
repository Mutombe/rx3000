"""The bell, and the page behind it.

Three endpoints and no more. A notification system that grows settings grows
a settings screen, and the thing that actually keeps a bell worth looking at
is what gets written rather than what each person switches off - see
`services/notifications` on addressing and `dedupe_key`.
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from ..auth import acting_user
from ..database import get_db
from ..models import User
from ..services import notifications

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("")
def my_feed(unread_only: bool = False, page: int = 1, per_page: int = 0,
            db: Session = Depends(get_db),
            user: User = Depends(acting_user)):
    """What this person has been told.

    `acting_user` rather than `get_current_user`: on a shared till the
    session belongs to the shop and the person standing there is whoever
    entered a code. Their notifications are theirs, not the machine's.

    `per_page` of nought means "the newest handful", which is the bell's
    question and the contract every caller before paging was written to.
    The page asks for a page.
    """
    return notifications.feed(db, user, unread_only=unread_only,
                              page=page, per_page=per_page)


@router.get("/count")
def how_many(db: Session = Depends(get_db),
             user: User = Depends(acting_user)):
    """Just the number, for the bell.

    Its own endpoint because the bell asks far more often than the page does,
    and sending sixty rows to render one digit is how a poll becomes a
    performance problem on a shop's connection.
    """
    return {"unread": notifications.unread_count(db, user),
            "most": notifications.MOST}


@router.post("/seen")
def mark_seen(body: dict = Body(default={}), db: Session = Depends(get_db),
              user: User = Depends(acting_user)):
    """Mark some, or all, as read. Read state is this person's alone."""
    ids = body.get("ids") or None
    marked = notifications.mark_seen(db, user, ids)
    return {"marked": marked,
            "unread": notifications.unread_count(db, user)}
