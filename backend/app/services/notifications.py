"""Telling somebody something, without becoming noise.

WHAT THIS IS

The first thing in the product that can tell a branch anything. Before it, a
shop found out that stock was on its way by opening a screen and reading a
list, which works exactly as well as remembering to look.

THE DESIGN PROBLEM IS NOT DELIVERY, IT IS RESTRAINT

Writing rows is easy. The failure mode of every notification system ever
built is that it becomes noise, somebody switches it off, and then the one
message that mattered is the one nobody saw. A bell that has been switched
off does not get switched back on, so the restraint has to be in the design
rather than in a setting somebody tightens later.

Two mechanisms, and they are the whole of it:

* **Addressing.** A notification goes to a shop, to whoever holds an
  authority, or to one person - never to everybody. "A difference needs
  settling" reaching the cashier who counted the boxes is noise to them and
  an accusation besides.

* **`dedupe_key`.** A producer of a standing fact - how many lines are below
  reorder level, how many batches expire this month - writes the same key
  every time it runs, and the row is REPLACED rather than added to. One
  notification that says fourteen today and nine tomorrow, instead of
  twenty-three rows by Friday.

WHAT IS DELIBERATELY NOT HERE

No email, no SMS, no push. Those are different problems with different
failure modes and a different cost per message, and the bell has to be worth
reading before anything is worth forwarding.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..models import Notification, NotificationSeen, User

#: What the bell shows at most. A count that reads "200" tells somebody to
#: give up; one that reads "20+" tells them there is a backlog.
MOST = 20

#: How many rows the page hands back in one read.
PAGE = 60


def tell(db: Session, *, kind: str, title: str, body: str = "",
         branch_id: int | None = None, user_id: int | None = None,
         capability: str | None = None, entity_type: str = "",
         entity_id: int | None = None, urgency: str = "ordinary",
         dedupe_key: str | None = None) -> Notification:
    """Write one notification, or update the one this replaces.

    Exactly one of `branch_id`, `user_id` and `capability` should be given.
    Refused rather than guessed if none is: a notification addressed to
    nobody is written, stored, and never read by anyone, which is the most
    expensive way for a message to fail.

    `dedupe_key` makes this an upsert. See the module note - it is what keeps
    a nightly producer from writing the same standing fact every night until
    the page is unreadable.
    """
    if not (branch_id or user_id or capability):
        raise ValueError(
            "A notification needs somebody to be addressed to: a branch, a "
            "person, or whoever holds a capability.")

    if dedupe_key:
        row = (db.query(Notification)
               .filter(Notification.dedupe_key == dedupe_key).first())
        if row is not None:
            row.title = title[:140]
            row.body = body
            row.entity_type = entity_type
            row.entity_id = entity_id
            row.urgency = urgency
            # Bumped so a standing fact that CHANGED surfaces again rather
            # than staying buried under everything newer. Not `created_at`,
            # which is when it was first true and is worth keeping.
            row.updated_at = datetime.utcnow()
            # And anybody who had read the old figure has not read this one.
            # A row that said fourteen and now says ninety is a different
            # thing to know.
            db.query(NotificationSeen).filter(
                NotificationSeen.notification_id == row.id).delete()
            db.commit()
            return row

    row = Notification(
        kind=kind, title=title[:140], body=body, to_branch_id=branch_id,
        to_user_id=user_id, to_capability=capability,
        entity_type=entity_type, entity_id=entity_id, urgency=urgency,
        dedupe_key=dedupe_key, created_at=datetime.utcnow(),
        updated_at=datetime.utcnow())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _addressed_to(db: Session, user: User):
    """The filter for everything this person is meant to see.

    Three clauses, OR'd:

    * their own branch, and only one branch - the one they are placed at.
      Somebody who covers several sees several; somebody with no branch at
      all sees none of the branch-addressed ones, which is right, because
      "stock is arriving at Avondale" is not news to head office.
    * anything addressed to them by name.
    * anything addressed to an authority they hold, resolved NOW rather than
      when it was written, so a person granted it this afternoon sees what
      was raised this morning.
    """
    from .. import branch_scope
    from . import permissions

    clauses = [Notification.to_user_id == user.id]

    reach = branch_scope.for_user(db, user)
    if reach is None:
        # Everywhere. Head office sees every shop's, which is what makes the
        # estate watchable from one screen.
        clauses.append(Notification.to_branch_id.isnot(None))
    elif reach:
        clauses.append(Notification.to_branch_id.in_(list(reach)))

    held = [key for key, *_ in permissions.CAPABILITIES
            if permissions.check(db, user, key)["allowed"]]
    if held:
        clauses.append(Notification.to_capability.in_(held))

    # STILL OUTSTANDING, and this is why it lives here rather than in each
    # reader. `unread_count` and `feed` both filter on this function and
    # nothing else; putting the settled test in one of them and forgetting
    # the other is a bell that says 3 over a list of none, which is exactly
    # the shape of complaint this change answers.
    return and_(or_(*clauses), Notification.settled_at.is_(None))


def unread_count(db: Session, user: User) -> int:
    """How many this person has not read. One query, and it is capped.

    Capped because a number nobody can act on is a number people stop
    reading: `MOST` and a plus sign says "there is a backlog" without
    pretending the exact figure matters.
    """
    # A select(), not a .subquery(): SQLAlchemy coerces the latter for an
    # IN() and warns about it, and a warning nobody reads is how the next
    # version's behaviour change becomes a silently wrong count.
    seen = (select(NotificationSeen.notification_id)
            .where(NotificationSeen.user_id == user.id))
    return int(db.query(Notification.id)
               .filter(_addressed_to(db, user),
                       Notification.id.notin_(seen))
               .limit(MOST + 1).count())


def feed(db: Session, user: User, *, unread_only: bool = False,
         page: int = 1, per_page: int = 0) -> dict:
    """What this person has been told, newest first.

    Ordered by `updated_at` rather than `created_at`, so a standing fact
    whose figure changed this morning comes back to the top instead of
    staying where it was first written.
    """
    seen_ids = {row[0] for row in
                db.query(NotificationSeen.notification_id)
                .filter(NotificationSeen.user_id == user.id).all()}

    q = (db.query(Notification).filter(_addressed_to(db, user))
         .order_by(Notification.updated_at.desc()))

    # PAGED, AND ONLY WHERE THE CALLER ASKED. The bell's panel wants the
    # newest handful and nothing else; the page wants to walk the lot. A
    # `per_page` of nought keeps the old contract exactly - the first PAGE
    # rows, no envelope of counts - so the panel and every existing caller
    # are untouched.
    if unread_only and seen_ids:
        q = q.filter(Notification.id.notin_(seen_ids))

    envelope: dict = {}
    if per_page:
        from . import paging as _paging

        slice_ = _paging.page(q, page=page, per_page=per_page)
        rows = slice_.items
        # WITHOUT `items`. The envelope carries the rows as ORM objects
        # under that name and this reply already carries them, serialised,
        # under `notifications`. Both would be the same page twice, one of
        # them unreadable.
        envelope = {k: v for k, v in slice_.envelope().items() if k != "items"}
    else:
        rows = q.limit(PAGE).all()

    return {
        **envelope,
        "notifications": [{
            "id": r.id,
            "kind": r.kind,
            "title": r.title,
            "body": r.body or "",
            "entity_type": r.entity_type or "",
            "entity_id": r.entity_id,
            "urgency": r.urgency or "ordinary",
            "at": r.updated_at or r.created_at,
            "read": r.id in seen_ids,
        } for r in rows],
        "unread": unread_count(db, user),
        "most": MOST,
    }


def done(db: Session, *, entity_type: str, entity_id: int,
         kind: str | None = None, by: User | None = None,
         said: str = "") -> int:
    """The work this was about is finished. Clear it, for everybody.

    WHY THIS IS NOT `mark_seen`.

    `mark_seen` is one person saying "I have read this", and it is the right
    model for news. It is the wrong model for work: a branch counts a transfer
    in, the job is over, and the bell goes on offering it to the other
    nineteen members of staff - and to the person who did it, because they
    never opened the list. Reported as "if they resolve eg. an IBT, then that
    notification can be marked as read and done and not show in the top nav
    indicator AND TOP NAV list ... IT GOES THE SAME FOR ALL NOTIFICATIONS".

    TAKES THE ENTITY, NOT THE NOTIFICATION ID.
    
    The act knows which transfer it just finished. It does not know - and must
    not have to know - that three notifications were written about that
    transfer, to two branches and a capability, by a function in another
    module. One call clears all of them, and a notification added for that
    entity next year is cleared by the same call without anybody editing it.

    IDEMPOTENT, and silent when there is nothing to clear. Most acts in this
    product can be repeated; an act that raised on a second press would be a
    worse citizen than one that does nothing.

    THE ROW IS KEPT. "Lobengula counted it in" is the answer to "what became
    of that transfer", and a notification that is deleted takes the answer
    with it. `settled_said` holds it.
    """
    rows = (db.query(Notification)
            .filter(Notification.entity_type == entity_type,
                    Notification.entity_id == int(entity_id),
                    Notification.settled_at.is_(None)))
    if kind:
        rows = rows.filter(Notification.kind == kind)
    found = rows.all()
    when = datetime.utcnow()
    for row in found:
        row.settled_at = when
        row.settled_by_id = getattr(by, "id", None)
        row.settled_said = (said or "")[:200]
    # NOT COMMITTED HERE. Every caller is in the middle of the act this
    # settles - counting a transfer in, approving one - and a notification
    # cleared by a transaction that then rolls back is a bell that has gone
    # quiet about work that did not happen. It commits with the act or not at
    # all.
    return len(found)


def only_these_stand(db: Session, *, prefix: str, keys: set[str],
                     said: str = "") -> int:
    """For a RECOMPUTED fact: everything with this prefix that is no longer
    true is done.

    WHY A STANDING FACT NEEDED ITS OWN ANSWER.

    `dedupe_key` means a sweep can say "fourteen products are below reorder
    level" tonight and "nine" tomorrow in one row rather than two. What it
    could not say was NONE. The stock sweep tallies the open alerts and
    writes one row per (branch, kind, month); when a kind drops to zero the
    loop never visits it, so nothing rewrites that row and nothing clears it.
    "14 products are below reorder level" stayed on the bell after every one
    of them had been reordered - the same complaint as an IBT that stays
    after it is counted in, wearing different clothes.

    So the sweep hands over the keys that are STILL TRUE and everything else
    under the prefix is settled. That is the right shape for a recomputed
    fact: the sweep already knows the whole truth each time it runs, and
    asking it to also remember what it said last time is asking it to keep a
    second copy of that truth.

    CALLED ONLY WHEN THE SWEEP FINISHED. A half-finished sweep knows a
    half-truth, and clearing "nine products are short" because the query that
    would have found them raised is the one failure mode here that matters.
    Both callers have this inside the same `try` as their writes, after them.

    No `by`: nobody did this. It stopped being true.
    """
    rows = (db.query(Notification)
            .filter(Notification.dedupe_key.isnot(None),
                    Notification.dedupe_key.like(f"{prefix}%"),
                    Notification.settled_at.is_(None))
            .all())
    when = datetime.utcnow()
    cleared = 0
    for row in rows:
        if row.dedupe_key in keys:
            continue
        row.settled_at = when
        row.settled_said = (said or "This is no longer the case.")[:200]
        cleared += 1
    return cleared


def mark_seen(db: Session, user: User, ids: list[int] | None = None) -> int:
    """This person has read these, or all of them.

    Writes only what is missing, so pressing "mark all read" twice is not an
    integrity error - the unique constraint is there to make that impossible
    rather than to make it loud.
    """
    q = db.query(Notification.id).filter(_addressed_to(db, user))
    if ids:
        q = q.filter(Notification.id.in_([int(i) for i in ids]))
    mine = {row[0] for row in q.all()}

    already = {row[0] for row in
               db.query(NotificationSeen.notification_id)
               .filter(NotificationSeen.user_id == user.id,
                       NotificationSeen.notification_id.in_(mine or [0])).all()}
    fresh = mine - already
    for one in fresh:
        db.add(NotificationSeen(notification_id=one, user_id=user.id,
                                seen_at=datetime.utcnow()))
    if fresh:
        db.commit()
    return len(fresh)
