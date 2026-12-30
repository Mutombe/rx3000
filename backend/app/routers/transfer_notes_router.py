"""Transfer notes: the document stock travels on, and the count at the far end.

WHY THE BRANCH CHECKS ARE HERE AND WERE NOWHERE

`branches_router.create_transfer` runs under `every_branch()`, correctly,
because a transfer is by definition work that crosses two shops. What nothing
ever did was ask whether the caller had any business in the shop the stock was
leaving. So anybody holding `stock.transfer` could despatch any branch's stock
to anywhere, and book any branch's delivery in, from anywhere - and nothing on
the screen looked wrong.

`transfer_notes.refuse_unless_theirs` is that check, and it is applied on both
sides: you send from a shop you work in, and you count in a note addressed to
a shop you work in.

AND WHY IT CAN BE OVERRIDDEN

Because the van is at the door. A control that stops a real delivery being
unloaded is a control that gets worked around with somebody else's login,
which is strictly worse than the thing it was guarding. So a refusal here is a
428 carrying the step-up prompt: somebody senior authorises it on the spot
with their own code, and the note records who. Head office can then list every
transfer that needed one, which is the thing that was impossible before.
"""
from __future__ import annotations

from fastapi import (APIRouter, Body, Depends, File, Form, Header,
                     HTTPException, Request, Response, UploadFile)
from sqlalchemy.orm import Session, joinedload

from sqlalchemy import func

from .. import branch_scope
from ..auth import acting_user, requires
from ..database import get_db
from ..models import Branch, TransferDiscrepancy, TransferNote, User
from ..services import paging, permissions, transfer_notes
from ..tenancy import unscoped
from .periods_router import require_step_up

router = APIRouter(prefix="/api/transfers", tags=["transfers"])


def _shape_line(line) -> dict:
    sent = int(line.quantity or 0)
    counted = line.counted_quantity
    return {
        "id": line.id,
        "product_id": line.product_id,
        "product": line.product.name if line.product else "",
        "stock_code": getattr(line.product, "stock_code", "") or "",
        "pack_size": getattr(line.product, "units_per_pack", 1) or 1,
        # For the printed note's Cost/Retail/Nett columns. Null rather than
        # nought where a product carries no price: the paper prints "no price
        # recorded" for it, because a nought in a money column reads as free.
        "cost": getattr(line.product, "cost_price", None),
        "retail": getattr(line.product, "unit_price", None),
        "sent": sent,
        # Null rather than nought, and the screens say "not counted yet" for
        # it. Nought is a count: somebody looked and found none.
        "counted": None if counted is None else int(counted),
        "on_shelf": int(line.quantity_received or 0),
        "status": line.status,
        "batches": line.drawn_lines(),
        # WHETHER THE COUNT SHEET HAS TO ASK FOR AN EXPIRY.
        #
        # A lot that travels without a date lands on the shelf undispensable:
        # the branch figure leaves undated stock out of what is sellable and
        # the FEFO walk refuses it by name. The one moment anybody is holding
        # the pack with the date printed on it is when they are counting it
        # in, so that is where it is asked - and the sheet can only ask if it
        # knows, which is this.
        "needs_expiry": any(not (part or {}).get("expiry_date")
                            for part in (line.drawn_lines() or [])),
    }


def _name_of(db: Session, user_id: int | None) -> str:
    """A person's name for the paper, or nothing.

    Never "Unknown" and never a dash. A signature block with a blank above
    the rule is a line waiting to be signed, which is correct; one with
    "Unknown" printed on it is a document asserting something false.

    Takes the request's own session rather than opening one. A fresh session
    per name on a fourteen-line note is fourteen connections bought to print
    three words, and it would read outside this request's transaction.
    """
    if not user_id:
        return ""
    with unscoped():
        who = db.get(User, int(user_id))
    return (who.full_name or who.username or "") if who else ""


def _shape(note: TransferNote, db: Session, *,
           with_lines: bool = True) -> dict:
    said = {
        "id": note.id,
        "reference": note.reference,
        "status": note.status,
        "from_branch_id": note.from_branch_id,
        "from_branch": note.from_branch.name if note.from_branch else "",
        "to_branch_id": note.to_branch_id,
        "to_branch": note.to_branch.name if note.to_branch else "",
        "station_no": note.station_no or "",
        "order_no": note.order_no or "",
        "notes": note.notes or "",
        "driver_name": note.driver_name or "",
        "vehicle_registration": note.vehicle_registration or "",
        "company_reference": note.company_reference or "",
        "security_signed_by": note.security_signed_by or "",
        "despatched_at": note.despatched_at,
        # WHERE THIS CAME FROM. NULL on a note the holding shop raised
        # itself, which is most of them; set where the receiving shop asked
        # for it and this shop agreed. Sent as a fact AND as the sentence
        # the screen shows, because every reader of this would otherwise
        # write that sentence for itself and they would drift.
        "requested_at": note.requested_at,
        "came_from_a_request": note.requested_at is not None,
        # The sentence follows the STATUS, because "agreed here" on a note
        # still sitting in `requested` is the screen telling somebody a
        # decision was taken that nobody has taken.
        "origin": (
            ""
            if note.requested_at is None else
            f"Asked for by "
            f"{note.to_branch.name if note.to_branch else 'the other shop'}"
            + (". Nothing has left this shelf yet."
               if note.status == "requested"
               else ", and agreed here.")),
        "counted_at": note.counted_at,
        "closed_at": note.closed_at,
        "authorised_by_id": note.authorised_by_id,
        # Names, not ids: the signature block on the printed note prints
        # these above the rule somebody signs over.
        "raised_by": _name_of(db, note.raised_by_id),
        "counted_by": _name_of(db, note.counted_by_id),
        "despatched_by": _name_of(db, note.despatched_by_id),
        # The photograph of the handwritten sheet, where somebody took one.
        # An id and not the bytes: a list of notes must not carry pictures.
        "paper_document_id": note.paper_document_id,
    }
    if with_lines:
        said["lines"] = [_shape_line(ln) for ln in note.lines]
    return said


@router.post("/notes/requests")
def request_note(body: dict = Body(...), db: Session = Depends(get_db),
                 user: User = Depends(requires("stock.request_transfer"))):
    """Ask another shop to send stock here. Nothing moves.

    WHY THIS IS A SEPARATE ROUTE AND A SEPARATE CAPABILITY.

    A till operator with a patient in front of them and an empty shelf can see
    that another branch has six. Until now they could do nothing about it:
    sending stock is `stock.transfer`, which draws it off a shelf and claims
    what left, and that is the holding shop's act. The two-sided design rests
    on the sender's claim and the receiver's count being two facts with two
    owners; letting one till do both removes the second pair of eyes that
    catches "sent ten, counted nine".

    THE BRANCH CHECK IS THE OTHER WAY ROUND. Sending asks "do you work at the
    shop the stock is leaving". Asking must not: the whole point is to ask a
    shop you do not work at. What it asks instead is "is it coming to YOUR
    shop" - because a request addressed somewhere else puts stock on a third
    party's shelf in their name, which is the same fault the despatch guard
    exists to stop, seen from the other end.

    No step-up, because nothing is authorised here. The shop that holds the
    stock approves it through `awaiting_approval` exactly as it approves an
    over-threshold transfer, and that approval re-checks availability - which
    matters more here, because days may pass.
    """
    from_branch_id = int(body.get("from_branch_id") or 0)
    to_branch_id = int(body.get("to_branch_id") or 0)
    if not transfer_notes.may_reach(db, user, to_branch_id):
        with unscoped():
            shop = db.get(Branch, to_branch_id)
        where = shop.name if shop is not None else "that branch"
        raise HTTPException(
            403, f"You are not placed at {where}, so stock cannot be asked "
                 f"for on its behalf. Ask for it to come to your own shop.")
    try:
        with branch_scope.every_branch():
            note = transfer_notes.raise_note(
                db, from_branch_id=from_branch_id, to_branch_id=to_branch_id,
                lines=body.get("lines") or [], user=user,
                notes=str(body.get("notes") or ""), as_request=True)
    except transfer_notes.TransferError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {
        **_shape(note, db),
        "message": (f"{note.reference} asked of {note.from_branch.name}. "
                    f"Nothing has left their shelf: they decide, and it "
                    f"re-checks what they actually have when they do."),
    }


@router.post("/notes")
def raise_note(request: Request, body: dict = Body(...),
               db: Session = Depends(get_db),
               user: User = Depends(requires("stock.transfer")),
               x_step_up: str = Header(default="")):
    """Send one or more products from one shop to another, on one document.

    The branch check is here rather than in the service's own `despatch`,
    because the override is a step-up and a service has no request to raise a
    428 against.
    """
    from_branch_id = int(body.get("from_branch_id") or 0)
    to_branch_id = int(body.get("to_branch_id") or 0)
    lines = body.get("lines") or []

    authorised_by = None
    if not transfer_notes.may_reach(db, user, from_branch_id):
        # 428 Precondition Required, carrying the step-up prompt, exactly as
        # the protected acts do. Not 403: this is not "you may never", it is
        # "not on your own".
        from ..services import stepup
        with unscoped():
            shop = db.get(Branch, from_branch_id)
        where = shop.name if shop is not None else "that branch"
        if not x_step_up:
            raise HTTPException(
                status_code=428,
                detail=(f"You are not placed at {where}, so sending its stock "
                        f"needs somebody senior to authorise it. They can do "
                        f"that here with their own code, and the note will "
                        f"record them."),
                headers={"X-Needs-Approval": "1"})
        try:
            grant = stepup.redeem(db, action_key="transfer.other_branch",
                                  token=x_step_up, actor=user)
        except Exception as exc:                               # noqa: BLE001
            raise HTTPException(403, str(exc)) from exc
        authorised_by = grant.approved_by_id
        request.state.spend_capability = "transfer.other_branch"

    try:
        with branch_scope.every_branch():
            note = transfer_notes.raise_note(
                db, from_branch_id=from_branch_id, to_branch_id=to_branch_id,
                lines=lines, user=user,
                station_no=str(body.get("station_no") or ""),
                order_no=str(body.get("order_no") or ""),
                notes=str(body.get("notes") or ""),
                driver_name=str(body.get("driver_name") or ""),
                vehicle_registration=str(body.get("vehicle_registration") or ""),
                authorised_by_id=authorised_by)
    except transfer_notes.TransferError as exc:
        raise HTTPException(400, str(exc)) from exc

    waiting = note.status == "requested"
    return {
        **_shape(note, db),
        "message": (
            f"{note.reference} raised. Nothing has left the shelf: it is "
            f"worth more than the figure this pharmacy set, so somebody has "
            f"to agree it first."
            if waiting else
            f"{note.reference} is on its way to {note.to_branch.name}. It "
            f"stays in transit until somebody there counts it in."),
    }


@router.get("/notes")
def list_notes(direction: str = "all", open_only: bool = True,
               page: int | None = None, per_page: int | None = None,
               db: Session = Depends(get_db),
               user: User = Depends(acting_user)):
    """Notes this person's shops are at one end of, a page at a time.

    `direction` is `in`, `out` or `all`, read from where the person works
    rather than from a branch they type - a list of transfers is only useful
    if it is about the shop you are standing in.

    IT USED TO BE `.limit(200)` AND A BARE LIST, which is the exact failure
    `services/paging` was written about: a list that silently truncates is
    worse than one that refuses, because it returns something that looks
    complete. Chinamano's history from their old system is 1,671 notes on its
    own; everything before the newest two hundred could not be reached from
    this screen at all, and nothing said so.

    THE ENVELOPE IS OPT-IN, and that is not tidiness. A till updates when
    somebody restarts it and the API redeploys on a push, so there is always
    a window - sometimes days - where an old app is talking to a new API. The
    last route to change the SHAPE of its answer by default left every
    un-updated till doing `.map` on an object and showing a white screen
    where the Cash Office is. `page` and `per_page` are `None` until somebody
    names them, and only then is an envelope returned. See the same note on
    `shifts_router.list_shifts`.
    """
    reach = branch_scope.for_user(db, user)
    with branch_scope.every_branch():
        q = (db.query(TransferNote)
             .options(joinedload(TransferNote.lines),
                      joinedload(TransferNote.from_branch),
                      joinedload(TransferNote.to_branch)))
        if reach is not None:
            ids = list(reach)
            if direction == "in":
                q = q.filter(TransferNote.to_branch_id.in_(ids))
            elif direction == "out":
                q = q.filter(TransferNote.from_branch_id.in_(ids))
            else:
                q = q.filter(TransferNote.to_branch_id.in_(ids)
                             | TransferNote.from_branch_id.in_(ids))
        if open_only:
            q = q.filter(TransferNote.status.in_(transfer_notes.OPEN_STATUSES))
        # NEWEST BY WHEN THE NOTE LAST DID SOMETHING, NOT BY ITS ID.
        #
        # `id desc` is only "newest" while ids are issued in time order, and
        # they stopped being: Chinamano's history was loaded from their old
        # system in one go, so 1,671 notes dated 2025 hold the HIGHEST ids in
        # the table. Ordered by id they sort above a transfer raised this
        # morning - the whole screen becomes last year, and the note somebody
        # opened it to find is pages down.
        #
        # The same mistake as the cash-up list, which filed a drawer by when
        # it was opened rather than when it was counted. A document's place
        # in a history is the date ON it.
        last_moved = func.coalesce(
            TransferNote.closed_at, TransferNote.counted_at,
            TransferNote.despatched_at, TransferNote.created_at)
        q = q.order_by(last_moved.desc(), TransferNote.id.desc())

        if page is None and per_page is None:
            # What every till built before this route could page is still
            # exactly what it gets, cap included.
            return {"notes": [_shape(n, db) for n in q.limit(200).all()]}

        got = paging.page(q, page=page or 1, per_page=per_page or 50)
        out = got.envelope(lambda n: _shape(n, db))
        # Named `notes` as well as `items`, so a caller that already reads
        # this route does not have to learn a second word for the same list.
        out["notes"] = out["items"]
        return out


@router.get("/notes/{note_id}")
def one_note(note_id: int, db: Session = Depends(get_db),
             user: User = Depends(acting_user)):
    with branch_scope.every_branch():
        try:
            note = transfer_notes.load(db, note_id)
        except transfer_notes.TransferError as exc:
            raise HTTPException(404, str(exc)) from exc
        return _shape(note, db)


def _as_a_file(note_id: int, db: Session, *, which: str) -> Response:
    """One of the note's three documents, as a PDF to keep.

    `which` is "note", "received" or "grv". A string rather than the two
    booleans this was heading for: "not a receipt and not a voucher" is a
    state two flags can express and one name cannot, and the day they
    disagreed the server would have served one document under the other's
    filename.

    WHY A FILE AND NOT A PRINT. Asked for: "the transfer note should be
    downloadable not printed, goes the same for the reciept". An IBT note
    travels with a driver between two shops and is argued about weeks later in
    a third place, so what the branches need is the file - to attach, to send
    on, to keep. A document that can only be printed is one somebody prints
    and scans back in, which is not a workflow.

    BUILT FROM `_shape`, which is what the screen was given. Not a second
    query and not a second calculation: two arrangements of one figure is how
    a document comes to disagree with the system that produced it.

    `every_branch` because both ends of a transfer have a right to the paper
    and only one of them is the branch it was raised in - the receiving shop
    would otherwise be refused its own receipt.
    """
    from ..services import pharmacy_identity, transfer_pdf

    with branch_scope.every_branch():
        try:
            note = transfer_notes.load(db, note_id)
        except transfer_notes.TransferError as exc:
            raise HTTPException(404, str(exc)) from exc
        said = _shape(note, db)
        shop = pharmacy_identity.name_of(db)

    if which in ("received", "grv") and not said.get("counted_at"):
        # SAID RATHER THAN SERVED EMPTY. A receipt for a note nobody has
        # counted is a page of blanks that looks like a counted note with
        # nothing in it, and it would be filed as one.
        raise HTTPException(
            409, f"{said.get('reference') or 'This note'} has not been "
                 f"counted in yet, so there is no "
                 f"{'goods received voucher' if which == 'grv' else 'receipt'} "
                 f"to download. The note itself is available.")
    if which == "grv" and not any(int(l.get("on_shelf") or 0) > 0
                                  for l in said.get("lines") or []):
        # A VOUCHER FOR NOTHING IS A FALSE DOCUMENT. Counted, and none of it
        # arrived: the stock ledger has no entry to make, and a voucher
        # totalling nought would be filed as a receipt of nought rather than
        # read as "nothing came".
        raise HTTPException(
            409, f"Nothing on {said.get('reference') or 'this note'} went on "
                 f"the shelf, so there is no stock to voucher. The receipt "
                 f"shows what was counted.")

    body = {
        "grv": transfer_pdf.grv_bytes,
        "received": transfer_pdf.receipt_bytes,
        "note": transfer_pdf.note_bytes,
    }[which](said, pharmacy=shop)
    # A FILENAME SOMEBODY CAN FIND AGAIN. It lands in a downloads folder
    # beside forty other things and is sent on an hour later, so it carries
    # the reference rather than "note.pdf".
    safe = "".join(c for c in (said.get("reference") or "transfer")
                   if c.isalnum() or c in "-_") or "transfer"
    kind = which
    return Response(content=body, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{safe}-{kind}.pdf"',
    })


@router.get("/notes/{note_id}/note.pdf")
def note_as_a_file(note_id: int, db: Session = Depends(get_db),
                   _user: User = Depends(acting_user)) -> Response:
    """The sender's transfer note, to keep. See `_as_a_file`."""
    return _as_a_file(note_id, db, which="note")


@router.get("/notes/{note_id}/received.pdf")
def receipt_as_a_file(note_id: int, db: Session = Depends(get_db),
                      _user: User = Depends(acting_user)) -> Response:
    """What the receiving branch counted, to keep. See `_as_a_file`."""
    return _as_a_file(note_id, db, which="received")


@router.get("/notes/{note_id}/grv.pdf")
def grv_as_a_file(note_id: int, db: Session = Depends(get_db),
                  _user: User = Depends(acting_user)) -> Response:
    """The goods received voucher for what went on the shelf.

    ASKED FOR: "we need a downloadable GRV in our IBT items". The two
    documents already here are written for the two BRANCHES - what left, and
    what was counted. Neither is the one accounts need: the stock that went
    onto a shelf, by batch and expiry, with what it was held at and a value
    for the lot. See `transfer_pdf.grv_bytes` for why that is a third page
    rather than three more columns on the receipt.

    NO `GoodsReceipt` ROW IS WRITTEN. The supplier GRVs in `services/grv` are
    matched against a supplier invoice and chased through payables; a transfer
    between two of this pharmacy's own shops has no supplier and no invoice,
    and putting it in that list would ask somebody to match it to a bill that
    will never arrive. The voucher's own number is the note's reference, which
    is the number both branches already quote.
    """
    return _as_a_file(note_id, db, which="grv")


@router.post("/notes/{note_id}/count")
def count_note(note_id: int, body: dict = Body(...),
               db: Session = Depends(get_db),
               user: User = Depends(requires("stock.count_in"))):
    """Record what arrived, line by line.

    The body is `{"counts": {line_id: number}, "notes": {...}, "kinds": {...},
    "expiries": {line_id: "YYYY-MM-DD"}, "received_by_id": n}`.
    Every line must carry a count; see `transfer_notes.count_in` for why a
    line left out is not a line counted as nought.
    """
    with branch_scope.every_branch():
        try:
            note = transfer_notes.load(db, note_id)
        except transfer_notes.TransferError as exc:
            raise HTTPException(404, str(exc)) from exc
        try:
            transfer_notes.refuse_unless_theirs(
                db, user, note.to_branch_id, doing="count stock in")
        except transfer_notes.TransferError as exc:
            raise HTTPException(403, str(exc)) from exc

        def _ints(raw) -> dict:
            return {int(k): int(v) for k, v in (raw or {}).items()
                    if str(v).strip() != ""}

        def _strs(raw) -> dict:
            return {int(k): str(v) for k, v in (raw or {}).items()}

        try:
            return transfer_notes.count_in(
                db, note_id=note_id, counts=_ints(body.get("counts")),
                user=user, line_notes=_strs(body.get("notes")),
                kinds=_strs(body.get("kinds")),
                # The expiry read off the pack for a line the manifest could
                # not date, and who actually took delivery.
                expiries=_strs(body.get("expiries")),
                received_by_id=(int(body["received_by_id"])
                                if str(body.get("received_by_id") or "").strip()
                                else None))
        except transfer_notes.TransferError as exc:
            raise HTTPException(400, str(exc)) from exc
        except (TypeError, ValueError):
            raise HTTPException(
                400, "Every count has to be a whole number. Enter nought "
                     "where none of that line arrived.")


@router.post("/notes/{note_id}/agree")
def agree_note(note_id: int, body: dict = Body(default={}),
               db: Session = Depends(get_db),
               user: User = Depends(requires("stock.transfer"))):
    """The shop holding the stock agrees a note the other shop asked for.

    `stock.transfer` and not `stock.approve`, because this IS the despatch:
    agreeing is the act that draws the stock off this shop's shelf. Whoever
    may send stock may agree to send it.

    SOME OF IT IS AN ANSWER TOO. `lines` is an optional
    `[{"line_id": n, "quantity": n}]`: the holding shop ticks what it
    actually has and the note is cut to that before anything is drawn, so
    the manifest the receiving end counts against describes what was put in
    the van. Absent, the whole note is agreed, which is what the plain
    button sends.
    """
    picks = body.get("lines") if isinstance(body, dict) else None
    with branch_scope.every_branch():
        try:
            return transfer_notes.agree(db, note_id=note_id, user=user,
                                        picks=picks)
        except transfer_notes.TransferError as exc:
            raise HTTPException(400, str(exc)) from exc


@router.post("/notes/{note_id}/turn-down")
def turn_down_note(note_id: int, body: dict = Body(default={}),
                   db: Session = Depends(get_db),
                   user: User = Depends(requires("stock.transfer"))):
    """The shop holding the stock says no. Nothing has moved."""
    with branch_scope.every_branch():
        try:
            return transfer_notes.turn_down(
                db, note_id=note_id, user=user,
                why=str(body.get("why") or ""))
        except transfer_notes.TransferError as exc:
            raise HTTPException(400, str(exc)) from exc


@router.post("/notes/{note_id}/paper")
async def attach_the_paper(note_id: int, file: UploadFile = File(...),
                           note: str = Form(default=""),
                           db: Session = Depends(get_db),
                           user: User = Depends(requires("stock.count_in"))):
    """Hang a photograph of the handwritten sheet on the note.

    OPTIONAL, AND NOT THE RECORD. The counts, the names and the times are in
    the note. What the system cannot hold is the driver's and the guard's wet
    signatures on the branches' own IBT sheet, and that sheet is what gets
    produced in a disagreement weeks later. So the picture is kept beside the
    record rather than instead of it.

    The receiving end attaches it, which is why this is `stock.count_in`:
    they are the ones holding the paper when the van leaves.
    """
    from ..services import script_documents

    with branch_scope.every_branch():
        try:
            held = transfer_notes.load(db, note_id)
        except transfer_notes.TransferError as exc:
            raise HTTPException(404, str(exc)) from exc
        try:
            transfer_notes.refuse_unless_theirs(
                db, user, held.to_branch_id, doing="file the paper for")
        except transfer_notes.TransferError as exc:
            raise HTTPException(403, str(exc)) from exc

        raw_file = await file.read()
        try:
            document = script_documents.take(
                db, content=raw_file, file_name=file.filename or "ibt-note",
                mime_type=file.content_type or "", kind="transfer_note",
                note=(note or f"The paper behind {held.reference}")[:300],
                user=user)
        except script_documents.DocumentError as exc:
            raise HTTPException(exc.status, exc.said) from None

        held.paper_document_id = document.id
        db.commit()
        return {
            "id": held.id, "reference": held.reference,
            "paper_document_id": document.id,
            "said": f"The sheet is filed against {held.reference}.",
        }


@router.get("/discrepancies")
def list_discrepancies(settled: bool = False, db: Session = Depends(get_db),
                       user: User = Depends(acting_user)):
    """Lines where the two counts disagree.

    Both shops see the same rows with the same words, and head office sees
    all of them. A difference that only one side can see is a difference the
    other side finds out about at stocktake.
    """
    reach = branch_scope.for_user(db, user)
    with branch_scope.every_branch():
        q = (db.query(TransferDiscrepancy)
             .options(joinedload(TransferDiscrepancy.note),
                      joinedload(TransferDiscrepancy.product)))
        if not settled:
            q = q.filter(TransferDiscrepancy.status != "settled")
        rows = q.order_by(TransferDiscrepancy.id.desc()).limit(300).all()
        if reach is not None:
            rows = [r for r in rows if r.note is not None
                    and (r.note.from_branch_id in reach
                         or r.note.to_branch_id in reach)]
        return {"discrepancies": [{
            "id": r.id,
            "note_id": r.note_id,
            "reference": r.note.reference if r.note else "",
            "from_branch": r.note.from_branch.name if r.note and r.note.from_branch else "",
            "to_branch": r.note.to_branch.name if r.note and r.note.to_branch else "",
            # The ids as well as the names, because settling has to NAME the
            # branch that carries the difference and a name is not something
            # the server can turn back into a row reliably - two shops in a
            # group can be called the same thing.
            "from_branch_id": r.note.from_branch_id if r.note else None,
            "to_branch_id": r.note.to_branch_id if r.note else None,
            "product": r.product.name if r.product else "",
            "sent": int(r.sent_quantity or 0),
            "counted": int(r.counted_quantity or 0),
            "difference": int(r.difference or 0),
            "kind": r.kind,
            "status": r.status,
            "counted_note": r.counted_note or "",
            "answer": r.answer or "",
            "settlement": r.settlement or "",
            "raised_at": r.raised_at,
            "worth": round(transfer_notes.worth_of(db, r), 2),
            # One sentence, identical on both sides. See the wording note in
            # `services/transfer_notes`.
            "says": (f"{r.note.from_branch.name if r.note and r.note.from_branch else 'One shop'} "
                     f"recorded {int(r.sent_quantity or 0)} sent and "
                     f"{r.note.to_branch.name if r.note and r.note.to_branch else 'the other'} "
                     f"counted {int(r.counted_quantity or 0)}."),
        } for r in rows]}


@router.post("/discrepancies/{discrepancy_id}/answer")
def answer_discrepancy(discrepancy_id: int, body: dict = Body(...),
                       db: Session = Depends(get_db),
                       user: User = Depends(requires("stock.transfer"))):
    """What the sending branch thinks happened. Settles nothing by itself."""
    with branch_scope.every_branch():
        try:
            row = transfer_notes.answer(
                db, discrepancy_id=discrepancy_id, user=user,
                said=str(body.get("said") or ""))
        except transfer_notes.TransferError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": row.id, "status": row.status,
                "message": "Recorded, and both shops can see it."}


@router.post("/discrepancies/{discrepancy_id}/settle")
def settle_discrepancy(discrepancy_id: int, request: Request,
                       body: dict = Body(...),
                       db: Session = Depends(get_db),
                       user: User = Depends(acting_user)):
    """Decide which count stands and where the difference goes.

    Bounded, like the four other acts that carry a figure: a pharmacy can say
    somebody may settle up to twenty dollars and that anything larger needs a
    manager. `permissions.spend` weighs the ceiling and the daily allowance
    and raises the house refusal with its own sentence.
    """
    with branch_scope.every_branch():
        row = db.get(TransferDiscrepancy, int(discrepancy_id))
        if row is None:
            raise HTTPException(404, "That difference does not exist.")
        permissions.spend(db, request, user, "stock.settle_transfer",
                          amount=transfer_notes.worth_of(db, row))
        try:
            settled = transfer_notes.settle(
                db, discrepancy_id=discrepancy_id, user=user,
                carried_by_branch_id=(int(body["carried_by_branch_id"])
                                      if body.get("carried_by_branch_id")
                                      else None),
                settlement=str(body.get("settlement") or ""))
        except transfer_notes.TransferError as exc:
            raise HTTPException(400, str(exc)) from exc
        with unscoped():
            carries = db.get(Branch, settled.carried_by_branch_id)
        return {
            "id": settled.id, "status": settled.status,
            "carried_by": carries.name if carries else "",
            "message": (f"Settled. The difference of "
                        f"{abs(int(settled.difference))} is carried by "
                        f"{carries.name if carries else 'the sending branch'}, "
                        f"and the stock figures now agree."),
        }
