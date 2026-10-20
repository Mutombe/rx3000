"""The dispensings that did not go through, kept so they can be finished.

A dispenser presses Pay & dispense and the server refuses: the pharmacy has no
AHFoZ number, the repeat is spent, the pack scanned is the wrong one, the
scheme has no member number on the card. Before this, the entire record of
that was a red notice on one screen for as long as somebody looked at it. The
script returned to the worklist indistinguishable from one nobody had opened,
and the question "what keeps failing, and on which scripts" had no answer
anywhere in the system.

WHY NOT THE AUDIT LOG. It has the row already - path, user, status - and it is
the wrong place to look: it is written for an investigation, not for the person
who still has to get this medicine to this patient. This is a worklist. It
carries the words the dispenser was shown and the lines they had ticked, so
coming back to it means reopening the script as it was rather than rebuilding
it from memory.

WHY IT WRITES ON ITS OWN SESSION, AND WHICH SESSION. The refusal has already rolled the request's
transaction back, or is about to, and a row written on that session would roll
back with it - the trail would hold exactly the failures that did not matter
and none of the ones that did. Same reasoning, same shape, as `audit._write`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..database import job_session
from ..models import DispenseAttempt, Prescription, PrescriptionItem, Sale, User

log = logging.getLogger(__name__)

#: How long a refusal stays interesting. A script refused three months ago has
#: either gone out some other way or been abandoned, and keeping it on the
#: screen's default view would make the list say less the longer it runs.
DEFAULT_DAYS = 30


def _words(detail) -> str:
    """The sentence the dispenser was shown, out of whatever was raised.

    A `detail` may be a string, or the dict the message guard raises
    (`{"error_code": ..., "message": ...}`), or something nobody has thought
    of. The trail is worth having in all three cases, so this never raises -
    it is being called while another error is on its way up.
    """
    if isinstance(detail, dict):
        for key in ("message", "detail", "error"):
            if detail.get(key):
                return str(detail[key])
        return str(detail)
    return "" if detail is None else str(detail)


def record(*, rx_id: int, item_ids, user, detail, status_code: int) -> None:
    """Keep one refused attempt. Never raises, and never blocks the refusal.

    The person is owed the refusal itself above all else; a trail that can
    turn a clear "no" into a 500 is a trail that gets switched off within the
    week.
    """
    # `job_session`, not a bare `SessionLocal`: the tenant stamp binds to a
    # session's identity map, so a row written on an unstamped one carries no
    # pharmacy - and a tenant row with no pharmacy is invisible to the shop it
    # is about, because that column is what the scoping filter matches on.
    # This house has already lost 1,081 stock findings that way.
    db = job_session()
    try:
        rx = db.get(Prescription, rx_id) if rx_id else None
        ids = []
        for raw in (item_ids or []):
            try:
                ids.append(int(raw))
            except (TypeError, ValueError):
                continue
        names = []
        if ids:
            for line in (db.query(PrescriptionItem)
                         .filter(PrescriptionItem.id.in_(ids)).all()):
                product = line.product
                if product:
                    named = f"{product.name} {product.strength or ''}".strip()
                    names.append(f"{named} ×{line.quantity}")
                else:
                    names.append(f"line {line.id}")
        db.add(DispenseAttempt(
            prescription_id=rx.id if rx else None,
            patient_id=rx.patient_id if rx else None,
            user_id=getattr(user, "id", None),
            reason=_words(detail)[:2000],
            status_code=int(status_code or 0),
            item_ids=",".join(str(i) for i in ids)[:300],
            lines="; ".join(names)[:2000],
        ))
        db.commit()
    except Exception as exc:  # noqa: BLE001 - the refusal matters more
        log.warning("A failed dispensing could not be recorded: %s", exc)
        db.rollback()
    finally:
        db.close()


def settle(db: Session, *, rx_id: int, sale_id: int | None) -> None:
    """Close the outstanding attempts on a script that has now gone out.

    On the request's own session and transaction, unlike `record`: if the
    dispensing that closes these rows is itself rolled back, they must stay
    open, because the medicine did not go anywhere.
    """
    if not rx_id:
        return
    try:
        (db.query(DispenseAttempt)
         .filter(DispenseAttempt.prescription_id == rx_id,
                 DispenseAttempt.settled_at.is_(None))
         .update({DispenseAttempt.settled_at: datetime.utcnow(),
                  DispenseAttempt.settled_sale_id: sale_id},
                 synchronize_session=False))
    except Exception as exc:  # noqa: BLE001
        log.warning("Failed attempts could not be closed off: %s", exc)


def open_for(db: Session, rx_ids) -> dict[int, int]:
    """How many outstanding refusals each of these scripts carries.

    For the worklist, which is where somebody decides what to pick up next: a
    script that has already been refused twice is not the same piece of work as
    one nobody has touched, and the rail said nothing about it.
    """
    ids = [int(i) for i in rx_ids if i]
    if not ids:
        return {}
    rows = (db.query(DispenseAttempt.prescription_id,
                     DispenseAttempt.id)
            .filter(DispenseAttempt.prescription_id.in_(ids),
                    DispenseAttempt.settled_at.is_(None)).all())
    counts: dict[int, int] = {}
    for rx_id, _ in rows:
        counts[rx_id] = counts.get(rx_id, 0) + 1
    return counts


def rows(db: Session, *, days: int = DEFAULT_DAYS, outstanding_only: bool = True,
         patient_id: int = 0, limit: int = 200) -> list[dict]:
    """The trail, newest first, as the history screen reads it."""
    query = db.query(DispenseAttempt)
    if days > 0:
        query = query.filter(
            DispenseAttempt.attempted_at >= datetime.utcnow() - timedelta(days=days))
    if outstanding_only:
        query = query.filter(DispenseAttempt.settled_at.is_(None))
    if patient_id:
        query = query.filter(DispenseAttempt.patient_id == patient_id)
    found = (query.order_by(DispenseAttempt.attempted_at.desc())
             .limit(max(1, min(limit, 500))).all())

    # The three names each row shows, in one query each rather than per row.
    rx_ids = {a.prescription_id for a in found if a.prescription_id}
    scripts = {r.id: r for r in db.query(Prescription)
               .filter(Prescription.id.in_(rx_ids or [0])).all()}
    user_ids = {a.user_id for a in found if a.user_id}
    users = {u.id: u for u in db.query(User)
             .filter(User.id.in_(user_ids or [0])).all()}
    sale_ids = {a.settled_sale_id for a in found if a.settled_sale_id}
    sales = {s.id: s for s in db.query(Sale)
             .filter(Sale.id.in_(sale_ids or [0])).all()}

    out = []
    for a in found:
        rx = scripts.get(a.prescription_id or 0)
        patient = a.patient
        who = users.get(a.user_id or 0)
        sale = sales.get(a.settled_sale_id or 0)
        out.append({
            "id": a.id,
            "attempted_at": a.attempted_at.isoformat() if a.attempted_at else "",
            "prescription_id": a.prescription_id,
            "rx_number": (rx.rx_number if rx else "") or "",
            "patient_id": a.patient_id,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else ""),
            "tried_by": (who.full_name or who.username) if who else "",
            "reason": a.reason or "",
            "status_code": a.status_code or 0,
            # A refusal is the pharmacy's own rule or the funder's saying no; a
            # fault is this software breaking. They are read differently and
            # fixed by different people, so the row says which it was rather
            # than leaving a number for somebody to interpret.
            "kind": "fault" if (a.status_code or 0) >= 500 else "refused",
            "item_ids": [int(x) for x in (a.item_ids or "").split(",") if x.strip()],
            "lines": a.lines or "",
            "settled_at": a.settled_at.isoformat() if a.settled_at else "",
            "settled_sale": sale.sale_number if sale else "",
        })
    return out
