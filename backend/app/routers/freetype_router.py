"""Labels typed out and printed, with nothing dispensed behind them.

WHY THESE EXIST

Plenty of what a pharmacy sticks a label on was never dispensed: a bottle
already on the shelf, something handed over the counter and paid for at the
till, a pack that needs directions and has no claim behind it. Making somebody
raise a script to get a sticker means either a false dispensing in the record
or a label written by hand, and both are worse than this.

They are not usually claimable, and that is the other half of why they are
separate rather than a kind of dispensing: a claim is built from a dispensing,
and there is no dispensing here to build one from.

WHAT THIS ADDS OVER A TYPEWRITER

A memory. The same label prints again next week without being retyped, and the
pharmacy's own details go on without anybody copying them out of a letterhead.

AND A LIST THAT IS NOT EMPTY ON THE FIRST DAY

A pharmacy opening on this system used to find a typewriter and no memory. It
now finds twenty-five labels a real dispensary was already using - see
`services/starter_labels` for where they came from and what was changed on the
way in. They are offered, never kept: nothing is in anybody's list until
somebody picks one and keeps it, and a starter whose name a pharmacy has
already used is not offered at all.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import audit
from ..auth import get_current_user
from ..database import get_db
from ..models import FreetypeLabel, User
from ..services import starter_labels

router = APIRouter(prefix="/api/labels/freetype", tags=["labels"],
                   dependencies=[Depends(get_current_user)])

#: What fits on the roll these print on. Not a view decision: a label saved
#: with twenty lines would print sixteen and lose four silently.
LINES = 16


def _lines_of(row: FreetypeLabel) -> list[str]:
    """The saved lines, always exactly as many as the roll holds."""
    held = (row.lines or "").split("\n")
    return (held + [""] * LINES)[:LINES]


def _out(row: FreetypeLabel) -> dict:
    return {
        "id": row.id,
        "description": row.description,
        "lines": _lines_of(row),
        "last_copies": row.last_copies or 1,
        "times_printed": row.times_printed or 0,
        "last_printed_at": (row.last_printed_at.isoformat()
                            if row.last_printed_at else None),
        "created_by": row.created_by or "",
    }


@router.get("")
def saved_labels(q: str = "", db: Session = Depends(get_db)):
    """Every label this pharmacy has kept, most used first.

    Ordered by how often each is printed rather than alphabetically, because
    the list exists to be picked from and the one wanted is usually the one
    wanted last time. The description is what is searched: it is the only field
    anybody names a label by.
    """
    query = db.query(FreetypeLabel).filter(FreetypeLabel.active)
    needle = (q or "").strip()
    if needle:
        query = query.filter(FreetypeLabel.description.ilike(f"%{needle}%"))
    rows = query.order_by(FreetypeLabel.times_printed.desc(),
                          FreetypeLabel.description).all()
    # WHAT THIS PHARMACY HAS NOT KEPT, OFFERED SEPARATELY AND SAID TO BE
    # SEPARATE. Not merged into `labels`: a starter has no id, cannot be
    # forgotten and has never been printed, so handing it to a caller that
    # expects a kept row would mean four `if` statements downstream and a
    # delete button that deletes nothing. Searched here too, because a list
    # that answers a search with half of itself is worse than one that does
    # not search.
    #
    # The names come from the WHOLE list, not from `rows`: with a search
    # typed, `rows` is a slice, and a starter would be offered beside the
    # pharmacy's own label of the same name as soon as the two were filtered
    # apart.
    held = {name for (name,) in db.query(FreetypeLabel.description)
            .filter(FreetypeLabel.active).all()}
    starters = starter_labels.offered(held, needle, LINES)
    return {
        "labels": [_out(r) for r in rows],
        "starters": starters,
        "lines": LINES,
        "says": _says(rows, needle, len(starters)),
    }


def _says(rows: list[FreetypeLabel], needle: str, starters: int = 0) -> str:
    ready = (f" {starters} ready-made one{'' if starters == 1 else 's'} "
             f"below can be printed or kept as {'it is' if starters == 1
                                                else 'they are'}."
             if starters else "")
    if needle and not rows:
        return (f"No kept label has “{needle}” in its name. A new one "
                f"can be typed out and kept under any name.{ready}")
    if not rows:
        return ("Nothing has been kept yet. A label typed here can be printed "
                "once and forgotten, or kept and printed again next week "
                f"without retyping it.{ready}")
    used = sum(r.times_printed or 0 for r in rows)
    return (f"{len(rows)} kept label{'' if len(rows) == 1 else 's'}, printed "
            f"{used} time{'' if used == 1 else 's'} between them.{ready}")


@router.get("/company")
def company_details(db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """The pharmacy's own name, address and telephone, as label lines.

    So nobody copies them out of a letterhead and gets a digit wrong.

    Read through the letterhead the printed documents already use rather than
    from the settings directly. A second assembly of the same six settings is
    how one document ends up showing the trading name and another the legal
    one, and the point of this button is that the label agrees with the
    statement.
    """
    from .profile_router import letterhead

    head = letterhead(db=db, _=user)
    name = (head.get("display_name") or "").strip()
    where = ", ".join(part for part in (head.get("address") or []) if part)
    phone = (head.get("phone") or head.get("telephone") or "").strip()

    lines = [line for line in (name, where,
                               f"TEL: {phone}" if phone else "") if line]
    missing = [what for what, got in (("name", name), ("address", where),
                                      ("telephone", phone)) if not got]
    return {
        "lines": lines,
        # SAID WHERE IT IS THIN, rather than returning blanks that read as a
        # bug. A pharmacy whose address is not on file should be told to go and
        # put it there, not handed an empty line.
        "says": ("The pharmacy's name, address and telephone go on."
                 if not missing else
                 f"The pharmacy's {' and '.join(missing)} "
                 f"{'is' if len(missing) == 1 else 'are'} not on file, so "
                 f"only what is there goes on. They are set under the company "
                 f"profile."),
    }


@router.post("")
def keep_label(body: dict = Body(...), db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    """Keep a label so it can be printed again without being retyped."""
    description = " ".join((body.get("description") or "").split())[:120]
    if len(description) < 2:
        raise HTTPException(400, "Give the label a name, so it can be found "
                                 "again in the list.")
    lines = [str(line or "")[:60] for line in (body.get("lines") or [])][:LINES]
    if not any(line.strip() for line in lines):
        raise HTTPException(400, "A label with nothing on it prints a blank "
                                 "sticker. Type at least one line.")

    existing = (db.query(FreetypeLabel)
                .filter(FreetypeLabel.description == description,
                        FreetypeLabel.active).first())
    if existing is not None:
        # KEPT UNDER A NAME ALREADY IN USE IS AN EDIT, not a second row. Two
        # labels called "ASPIRIN TABS" in one list is a list nobody can use.
        existing.lines = "\n".join(lines)
        row = existing
        what = "changed"
    else:
        row = FreetypeLabel(description=description, lines="\n".join(lines),
                            created_by=user.username or "")
        db.add(row)
        what = "kept"
    db.flush()
    audit.note(db, user, f"{what} the free-type label {description}")
    db.commit()
    db.refresh(row)
    return {**_out(row),
            "says": f"“{description}” is {what}, and will be in the "
                    f"list next time."}


@router.post("/{label_id}/printed")
def mark_printed(label_id: int, copies: int = Body(1, embed=True),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Record that a kept label came off the roll.

    Only so the list can put what is used most at the top. The printing itself
    happens in the browser, against the roll or the sheet.
    """
    row = db.get(FreetypeLabel, label_id)
    if row is None:
        raise HTTPException(404, "That label is not in the list any more.")
    row.times_printed = (row.times_printed or 0) + 1
    row.last_printed_at = datetime.utcnow()
    row.last_copies = max(1, min(int(copies or 1), 99))
    db.commit()
    return {"ok": True, "times_printed": row.times_printed}


@router.delete("/{label_id}")
def forget_label(label_id: int, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Take a label out of the list.

    Deactivated rather than deleted, because the audit trail refers to it by
    name and a row that vanishes makes an old entry unreadable.
    """
    row = db.get(FreetypeLabel, label_id)
    if row is None:
        raise HTTPException(404, "That label is not in the list any more.")
    row.active = False
    audit.note(db, user, f"took the free-type label {row.description} "
                         f"out of the list")
    db.commit()
    return {"ok": True,
            "says": f"“{row.description}” is out of the list. What "
                    f"was printed from it before is unaffected."}
