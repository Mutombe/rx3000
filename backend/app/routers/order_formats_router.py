"""Describing a wholesaler's file, and writing an order as one.

WHY THESE ARE THEIR OWN ROUTES

A format is not stock and it is not an order; it is a description of how one
company wants to be spoken to. The stock router is already sixty endpoints,
and the thing that makes a format a row rather than a function is that it is
edited like any other record — which is a screen of its own, not a corner of
the buying one.

WHAT A FORMAT MAY SAY, AND WHERE THE LIST COMES FROM

`/facts` is the whole vocabulary, served from `order_document.FACTS` rather
than typed into the screen. A format that could name a fact the document does
not settle would be a file with a column nobody can fill, and the only way to
find out would be the wholesaler's error report.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import PurchaseOrder, StockFileField, StockFileFormat, User
from ..services import order_document, stock_files

router = APIRouter(prefix="/api/order-formats", tags=["order formats"])

#: The handle for the format nobody owns. Not a number, because it is not a
#: row: a pharmacy that has never opened this screen still has it.
BUILT_IN = "spreadsheet"


def _out(spec: StockFileFormat) -> dict:
    return {
        "id": spec.id,
        "handle": str(spec.id) if spec.id else BUILT_IN,
        "name": spec.name,
        "kind": spec.kind,
        "direction": spec.direction,
        "supplier_id": spec.supplier_id,
        "delimiter": spec.delimiter,
        "quote": spec.quote,
        "line_ending": spec.line_ending,
        "encoding": spec.encoding,
        "has_header": bool(spec.has_header),
        "preamble": spec.preamble or "",
        "postamble": spec.postamble or "",
        "filename": spec.filename,
        "active": bool(spec.active) if spec.id else True,
        "source": spec.source or "",
        "notes": spec.notes or "",
        # Built in, so it cannot be edited into something unreadable.
        "editable": spec.id is not None,
        "fields": [{
            "id": field.id,
            "position": field.position,
            "source": field.source,
            "heading": field.heading or "",
            "width": field.width or 0,
            "align": field.align or "left",
            "decimals": field.decimals,
            "date_format": field.date_format or "",
            "letter_case": field.letter_case or "none",
            "when_missing": field.when_missing or "",
            "literal": field.literal or "",
        } for field in sorted(spec.fields or [],
                              key=lambda f: (f.position or 0, f.id or 0))],
    }


def _spec(db: Session, handle: str) -> StockFileFormat:
    """One format by its handle, built in or stored."""
    if handle == BUILT_IN:
        return stock_files.spreadsheet_format()
    try:
        spec = db.get(StockFileFormat, int(handle))
    except (TypeError, ValueError):
        spec = None
    if spec is None:
        raise HTTPException(status_code=404, detail="There is no such format.")
    return spec


@router.get("/facts")
def facts(_user: User = Depends(get_current_user)):
    """Everything a format may name, with what to call it on a screen.

    Served rather than written into the screen, so a fact added to the
    document appears in the builder without anybody remembering to add it,
    and one removed stops being offered rather than becoming a blank column
    somebody has to explain.
    """
    return {"facts": [{"key": key, "says": says}
                      for key, says in order_document.FACTS.items()]}


@router.get("")
def list_formats(db: Session = Depends(get_db),
                 _user: User = Depends(get_current_user)):
    """Every format this pharmacy can write, the built in one first.

    First because it is the one that always works. A pharmacy with no
    wholesaler integration at all still has a file an order desk can open,
    and a list that buried it under six half-described ones would hide the
    only one nobody has to check.
    """
    stored = (db.query(StockFileFormat)
              .filter(StockFileFormat.active)
              .order_by(StockFileFormat.name).all())
    return {"formats": [_out(stock_files.spreadsheet_format())]
                       + [_out(spec) for spec in stored]}


@router.post("")
def create_format(body: dict, db: Session = Depends(get_db),
                  # Administration, like the rest of the control panel.
                  # A format decides what a real order says to a real
                  # wholesaler, which is not a thing a counter changes.
                  _user: User = Depends(require_role("admin"))):
    """Describe a new wholesaler's file."""
    name = " ".join((body.get("name") or "").split())
    if len(name) < 2:
        raise HTTPException(status_code=400,
                            detail="Give the format the wholesaler's name.")
    spec = StockFileFormat(name=name)
    _apply(db, spec, body)
    db.add(spec)
    db.commit()
    db.refresh(spec)
    return _out(spec)


@router.put("/{format_id}")
def update_format(format_id: int, body: dict, db: Session = Depends(get_db),
                  # Administration, like the rest of the control panel.
                  # A format decides what a real order says to a real
                  # wholesaler, which is not a thing a counter changes.
                  _user: User = Depends(require_role("admin"))):
    spec = db.get(StockFileFormat, format_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="There is no such format.")
    if "name" in body:
        name = " ".join((body.get("name") or "").split())
        if len(name) < 2:
            raise HTTPException(status_code=400,
                                detail="Give the format the wholesaler's name.")
        spec.name = name
    _apply(db, spec, body)
    db.commit()
    db.refresh(spec)
    return _out(spec)


@router.delete("/{format_id}")
def retire_format(format_id: int, db: Session = Depends(get_db),
                  # Administration, like the rest of the control panel.
                  # A format decides what a real order says to a real
                  # wholesaler, which is not a thing a counter changes.
                  _user: User = Depends(require_role("admin"))):
    """Retired, not deleted.

    An order sent last month was written through this description, and
    "what exactly did we send them" is the question asked when a delivery is
    wrong. A format nobody can look at any more cannot answer it.
    """
    spec = db.get(StockFileFormat, format_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="There is no such format.")
    spec.active = False
    db.commit()
    return {"message": f"{spec.name} is no longer offered."}


def _apply(db: Session, spec: StockFileFormat, body: dict) -> None:
    """Whatever the body actually says, and nothing it does not.

    Field by field rather than by assignment from the whole body, because a
    body carrying an unexpected key is a body that would otherwise set a
    column nobody meant to expose.
    """
    for key in ("kind", "direction", "delimiter", "quote", "line_ending",
                "encoding", "preamble", "postamble", "filename", "source",
                "notes"):
        if key in body:
            setattr(spec, key, body.get(key) or "")
    if "has_header" in body:
        spec.has_header = bool(body["has_header"])
    if "supplier_id" in body:
        spec.supplier_id = body["supplier_id"] or None

    if "fields" not in body:
        return
    wanted = body.get("fields") or []
    known = set(order_document.FACTS)
    for n, raw in enumerate(wanted):
        source = (raw.get("source") or "").strip()
        if source and source not in known and not raw.get("literal"):
            # Refused on the way in, not discovered in a wholesaler's error
            # report six weeks later. A column that names nothing is a column
            # that is blank on every line of every order.
            raise HTTPException(
                status_code=400,
                detail=f"A column asks for '{source}', which is not something "
                       f"an order knows about.")
    # Replaced wholesale. Matching the old columns to the new ones by position
    # would quietly keep an id against a column that now means something else,
    # and the ordering is the thing most often edited.
    spec.fields = [
        StockFileField(
            position=n,
            source=(raw.get("source") or "").strip(),
            heading=(raw.get("heading") or "").strip(),
            width=int(raw.get("width") or 0),
            align=(raw.get("align") or "left"),
            decimals=(int(raw["decimals"])
                      if raw.get("decimals") not in (None, "") else None),
            date_format=(raw.get("date_format") or "%Y-%m-%d"),
            letter_case=(raw.get("letter_case") or "none"),
            when_missing=(raw.get("when_missing") or ""),
            literal=(raw.get("literal") or ""),
        )
        for n, raw in enumerate(wanted)
    ]


# ---------------------------------------------------------------- one order

orders = APIRouter(prefix="/api/orders", tags=["order formats"])


def _document(db: Session, order_id: int):
    order = db.get(PurchaseOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="There is no such order.")
    return order, order_document.of_order(db, order)


@orders.get("/{order_id}/file/preview")
def preview(order_id: int, format: str = BUILT_IN,
            lines: int = 12, db: Session = Depends(get_db),
            _user: User = Depends(get_current_user)):
    """What the file will look like, before it goes to a wholesaler.

    THE LINES THE OTHER END WILL NOT RECOGNISE ARE NAMED HERE.

    A file keyed on a supplier's own catalogue number is rejected in full when
    that column is blank, and working out which lines were blank from their
    error report is a morning nobody has. Said before it is sent, where it
    costs a glance.
    """
    order, document = _document(db, order_id)
    spec = _spec(db, format)
    written = stock_files.render(document, spec)
    shown = written.splitlines()
    unknown = order_document.missing_their_codes(document)
    return {
        "order_number": order.order_number,
        "format": spec.name,
        "filename": stock_files.filename_for(document, spec),
        "lines": len(shown),
        "preview": "\n".join(shown[:max(1, lines)]),
        "more": max(0, len(shown) - max(1, lines)),
        "bytes": len(stock_files.as_bytes(written, spec)),
        "missing_their_code": [
            {"product": line.name, "quantity": line.quantity}
            for line in unknown],
        "note": (
            f"{len(unknown)} of {document.line_count} line(s) have no "
            f"catalogue number for this supplier. A file keyed on their code "
            f"is usually refused in full when that column is blank."
            if unknown else
            f"Every line carries this supplier's own catalogue number."),
    }


@orders.get("/{order_id}/file")
def download(order_id: int, format: str = BUILT_IN,
             db: Session = Depends(get_db),
             _user: User = Depends(get_current_user)):
    """The order as a file, in the format asked for."""
    _order, document = _document(db, order_id)
    spec = _spec(db, format)
    written = stock_files.as_bytes(stock_files.render(document, spec), spec)
    name = stock_files.filename_for(document, spec)
    return Response(
        content=written,
        media_type="text/csv; charset=" + (spec.encoding or "utf-8"),
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
