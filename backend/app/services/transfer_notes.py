"""A transfer is two claims, not one fact.

WHAT THIS MODULE IS FOR

`services/branches` moves stock between shops. This is the document that
movement travels on, the count somebody makes at the far end, and what
happens when the two disagree.

THE FAULT IT EXISTS TO FIX

The receiving screen could only confirm a whole transfer. So somebody holding
nine boxes against a note for ten had exactly two options: confirm a figure
they had not counted, or do nothing. Doing nothing left the transfer open for
ever with one unit outstanding, that unit sat in the group's stock-in-transit
figure, and weeks later the receiving branch came up short at stocktake and
looked wrong.

Both roads end with the honest person in trouble. That is how a control stops
being used, and it is why the pharmacies were working around this one.

THE RULE EVERYTHING HERE FOLLOWS FROM

    The sender's claim and the receiver's count are two separate recorded
    facts, and the system must never silently prefer one.

So `quantity` is what the sending branch says left, `counted_quantity` is what
somebody at the far end says arrived, and where they differ a
`TransferDiscrepancy` is raised - by the system, from the arithmetic, not by
one person against another. Nobody at the receiving end reports a shortage.
They record a count, and the disagreement is the system's observation.

AND "IN TRANSIT" MEANS SOMETHING AGAIN

A note that has been counted has ARRIVED, whatever the counts said. It leaves
the in-transit figure at the moment somebody looks in the boxes, so that
figure goes back to meaning what it says: stock nobody has opened yet, rather
than stock nobody has opened plus every disagreement nobody ever settled.
"""
from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy.orm import Session, joinedload

from .. import branch_scope, concurrency, tenancy
from ..models import (Branch, BranchTransfer, StockMovement, TransferNote,
                      TransferDiscrepancy, User)

#: The statuses a note moves through. See `TransferNote`.
OPEN_STATUSES = ("requested", "despatched", "counted")


class TransferError(Exception):
    """Refused, with a sentence for the person holding the boxes."""


# ------------------------------------------------------------ the guards --

def may_reach(db: Session, user: User, branch_id: int) -> bool:
    """Does this person work in this shop.

    `None` from `branch_scope.for_user` means every branch, and is returned
    for the three people its own docstring names: head office, anybody with
    `all_branches`, and anybody nobody has placed yet. All three pass, and
    that is what makes a distribution hub work with no special case in this
    module - the person at 52 Chinamano who picks for twelve shops is simply
    somebody whose branch scope is not one shop.
    """
    reach = branch_scope.for_user(db, user)
    return reach is None or int(branch_id) in reach


def refuse_unless_theirs(db: Session, user: User, branch_id: int, *,
                         doing: str) -> None:
    """Refuse an act on a shop this person does not work in, and say what to do.

    THIS WAS NOT CHECKED AT ALL, ON EITHER SIDE.

    `create_transfer` ran under `every_branch()` - correctly, because a
    transfer is by definition work that crosses two shops - and nothing then
    asked whether the caller had any business in the shop the stock was
    leaving. Anybody holding `stock.transfer` could despatch any branch's
    stock anywhere, and receive any branch's delivery, from anywhere, and
    nothing about the screen looked wrong.

    The refusal names the shop and says how to proceed, because the person
    reading it is usually standing next to a van. A sentence that only says
    no is one that gets answered by borrowing somebody's login.
    """
    if may_reach(db, user, branch_id):
        return
    with tenancy.unscoped():
        shop = db.get(Branch, int(branch_id))
    where = (shop.name if shop is not None else "that branch")
    raise TransferError(
        f"You are not placed at {where}, so you cannot {doing} there. "
        f"Somebody who works at {where} can do it, or somebody senior can "
        f"authorise it here and now - it will be recorded against the note.")


# -------------------------------------------------------------- the note --

def _next_reference(db: Session) -> str:
    """One number per document, in the shape the old per-line one had.

    Deliberately the same `IBT-` style sequence rather than reusing
    `branches._next_reference`: a note and a line are different things and
    sharing a sequence would make `TRF-20261104-0007` ambiguous about which
    it named.
    """
    from ..helpers import next_number
    return next_number(db, TransferNote, "IBT-", "reference",
                       period="%Y%m%d-", width=4)


def _next_order_no(db: Session) -> str:
    """The order number, generated. Nobody types one.

    ASKED FOR: "the [ORDER NUMBER] should be autogenerated, always."

    It was a free-text box on the raising screen, filed under "All optional.
    These print on the note for the gate and the driver to sign" - so the
    person loading a van was asked to invent a number, and the printed note
    said "no order number recorded" on every transfer where they sensibly
    did not. A field that is blank on nearly every document is not a field;
    it is a question nobody can answer.

    A SEPARATE SEQUENCE FROM THE REFERENCE, on purpose. `IBT-20261126-0001`
    is this system's name for the document. The order number is what the two
    shops quote at each other on the phone and what the gate writes in its
    book, and the whole reason it is a different field is that the incumbent
    paper form has both. Giving them the same value would make the form look
    like it had been filled in twice by a machine.
    """
    from ..helpers import next_number
    return next_number(db, TransferNote, "ORD-", "order_no",
                       period="%Y%m%d-", width=4)


def raise_note(db: Session, *, from_branch_id: int, to_branch_id: int,
               lines: list[dict], user: User,
               station_no: str = "", order_no: str = "", notes: str = "",
               driver_name: str = "", vehicle_registration: str = "",
               authorised_by_id: int | None = None,
               as_request: bool = False) -> TransferNote:
    """Send one or more products from one shop to another, on one document.

    `lines` is `[{product_id, quantity}, ...]`. Each becomes a
    `BranchTransfer` carrying this note's reference, through
    `branches.despatch`, which is still the only thing that draws stock off a
    shelf - the batch walk, the quarantine rule, the retired-product refusal
    and the approval threshold all stay exactly where they were.

    ALL OR NOTHING. A note that despatched eleven of its fourteen lines and
    then failed on the twelfth would leave a van loaded against a document
    that does not describe it. The caller's transaction is what makes that
    true; this raises rather than swallowing, so nothing commits.
    """
    from . import branches as _branches

    if int(from_branch_id) == int(to_branch_id):
        raise TransferError(
            "A transfer needs two different shops. This one names the same "
            "shop at both ends.")
    if not lines:
        raise TransferError("Add at least one product before sending this.")

    with tenancy.unscoped():
        target = db.get(Branch, int(to_branch_id))
    if target is None:
        raise TransferError("That branch does not exist.")
    if not target.active:
        raise TransferError(
            f"{target.name} is closed, so stock cannot be sent there.")

    note = TransferNote(
        reference=_next_reference(db),
        from_branch_id=int(from_branch_id), to_branch_id=int(to_branch_id),
        # A REQUEST HAS DESPATCHED NOTHING AND MUST NOT SAY IT HAS.
        #
        # Stamping `despatched_by` and a time on a note that moved no stock
        # puts a name against an act nobody performed, and the in-transit
        # figure would carry boxes still on the sending branch's shelf. The
        # tail of this function moves the status to "requested" once it sees
        # every line waiting; these two must not be filled in ahead of it.
        status="requested" if as_request else "despatched",
        raised_by_id=user.id,
        despatched_by_id=None if as_request else user.id,
        despatched_at=None if as_request else datetime.utcnow(),
        # WHERE IT CAME FROM, said rather than inferred. See the column.
        requested_at=datetime.utcnow() if as_request else None,
        station_no=(station_no or "")[:20],
        # GENERATED, AND WHATEVER THE CALLER SENT IS IGNORED. `order_no` stays
        # in the signature so an older client posting one is not an error -
        # it simply does not decide the number. See `_next_order_no`.
        order_no=_next_order_no(db),
        notes=notes or "", driver_name=(driver_name or "")[:80],
        vehicle_registration=(vehicle_registration or "")[:20],
        authorised_by_id=authorised_by_id)
    db.add(note)
    db.flush()                      # the lines need its id and its reference

    made: list[BranchTransfer] = []
    for line in lines:
        quantity = int(line.get("quantity") or 0)
        product_id = int(line.get("product_id") or 0)
        if quantity <= 0:
            raise TransferError(
                "Every line needs a quantity of at least one. Remove the line "
                "instead of sending nothing on it.")
        try:
            made.append(_branches.despatch(
                db, from_branch_id=int(from_branch_id),
                to_branch_id=int(to_branch_id), product_id=product_id,
                quantity=quantity, user_id=user.id, notes="", note=note,
                as_request=as_request))
        except _branches.BranchError as exc:
            # Named by line, because a fourteen-line note refused with one
            # sentence about "the quantity" sends somebody hunting.
            raise TransferError(str(exc)) from exc

    # A note every line of which is only REQUESTED has moved nothing, and
    # saying "despatched" would get a van loaded against paperwork nobody has
    # agreed to.
    if made and all(line.status == "requested" for line in made):
        note.status = "requested"
        note.despatched_at = None
        note.despatched_by_id = None
    db.commit()
    db.refresh(note)
    _tell_about(db, note, made)
    return note


def _tell_about(db: Session, note: TransferNote, lines: list) -> None:
    """Tell whoever needs to know that this note exists.

    The receiving shop, because a delivery nobody is expecting is a delivery
    that sits in a corner for three days - and the whole reason a count can
    be recorded at all is somebody doing it while the van is still there.

    Addressed to the BRANCH rather than to a person: whoever is standing by
    the door when it arrives is the right reader, and naming somebody who is
    off that day sends it to a screen nobody opens.

    Failure here never fails the transfer. The stock has moved and the note
    exists; not having been told is a worse morning, not a wrong record.
    """
    from . import notifications

    try:
        if note.status == "requested":
            # WHO IS ASKING WHOM, which this had the wrong way round.
            #
            # A request is raised by the shop that WANTS the stock, so
            # "<sender> wants to send" named the wrong branch as the one
            # asking - and it went to everybody holding `stock.approve`
            # across the group rather than to the shop being asked. The shop
            # that has to decide is the one holding the stock, and it is the
            # only shop that can.
            notifications.tell(
                db, kind="transfer.awaiting_approval",
                branch_id=note.from_branch_id,
                title=f"{note.to_branch.name} is asking you for stock",
                body=(f"{note.reference}: {len(lines)} line(s). Nothing has "
                      f"left your shelf - agreeing it is what draws the "
                      f"stock, and it re-checks what you actually have."),
                entity_type="transfer_note", entity_id=note.id,
                urgency="needs_attention")
            return
        notifications.tell(
            db, kind="transfer.incoming", branch_id=note.to_branch_id,
            title=f"Stock on its way from {note.from_branch.name}",
            body=(f"{note.reference}: {len(lines)} line(s). Count it in when "
                  f"it arrives - what you count is what goes on the shelf."),
            entity_type="transfer_note", entity_id=note.id)
    except Exception:                                          # noqa: BLE001
        pass


def _put_back(db: Session, line) -> None:
    """Return a drawn line's stock to the batches it came off.

    The inverse of a recorded fact rather than a guess: `drawn_json` says
    which lot gave how much, so this credits exactly those rows and nothing
    else. Used only when a note cannot be agreed in full - see `agree`.

    A batch that has since been deleted is skipped rather than recreated. It
    cannot happen in the window this covers, and inventing a lot row to hold
    returned stock would be a worse record than being one short.
    """
    from . import branches as _branches
    from ..models import StockBatch

    for part in (line.drawn_lines() or []):
        number = str(part.get("batch_number") or "")
        quantity = int(part.get("quantity") or 0)
        if quantity <= 0:
            continue
        batch = (db.query(StockBatch)
                 .filter(StockBatch.product_id == line.product_id,
                         StockBatch.branch_id == line.from_branch_id,
                         StockBatch.batch_number == number)
                 .first())
        if batch is not None:
            batch.quantity_remaining = (batch.quantity_remaining or 0) + quantity
    line.status = "requested"
    line.drawn_json = ""
    line.approved_by_id = None
    line.approved_at = None
    line.despatched_by_id = None
    line.despatched_at = None
    _ = _branches


def agree(db: Session, *, note_id: int, user: User,
          picks: list[dict] | None = None) -> dict:
    """The holding shop agrees a note the receiving shop asked for.

    EITHER SIDE MAY START A TRANSFER, AND THE OTHER CONFIRMS.

    Raising a note despatches it: the shop holding the stock says what left,
    and the shop receiving it counts what arrived. That is one direction. The
    other is a shop with an empty shelf and somebody at the counter asking
    for what another branch has - and until it is agreed nothing has moved,
    because drawing stock off somebody else's shelf on their behalf is the
    one thing the two-sided design exists to prevent.

    So a request waits here, and this is the shop being asked saying yes. It
    is their act, at their end, with their name on it.

    EVERY LINE GOES THROUGH `branches.approve_transfer`, which re-checks what
    is on the shelf rather than trusting the figure that was true when the
    request was raised. Days may pass, and the sending branch has been
    dispensing from those shelves the whole time.

    ALL OR NOTHING, AND THE NOTE IS REDUCED FIRST. A note half agreed is a
    van loaded with some of a document, and a receiving end counting against
    a manifest that no longer describes what was sent is exactly the
    disagreement this module exists to stop manufacturing.

    That is still true, and it is not the same as refusing a partial answer.
    Asked for from the counter: "when the receiving branch receives the
    request they can either turn it into an IBT if they want, or they can
    select items in the request that they have and use those items in an
    IBT."

    The holding shop usually has SOME of what was asked for, and before this
    their only answers were to send everything or to turn the whole thing
    down - which the error message itself admitted, telling them to "reduce
    the note" through a route that did not exist. So `picks` reduces the
    note BEFORE the despatch: the lines not picked come off it, a picked
    line may be cut to the quantity actually available, and what is left is
    then agreed whole. The manifest the receiving end counts against
    describes exactly what was put in the van, because it was rewritten
    before anything was drawn.

    WHAT WAS DROPPED IS WRITTEN DOWN, not silently absent. The shop that
    asked gets a note back listing what is not coming, because a van
    arriving with four of the six things somebody is waiting for is a
    question, and the answer should not be "look at the manifest and work
    it out".

    `picks` is `[{"line_id": int, "quantity": int}]`. None means all of it,
    which is what the button that does not ask sends.
    """
    from . import branches as _branches

    concurrency.serialise(db, f"transfer-note-{int(note_id)}")
    note = load(db, note_id)
    if note.status != "requested":
        raise TransferError(
            f"{note.reference} is already {note.status}, so there is nothing "
            "left to agree. A note is agreed once.")
    refuse_unless_theirs(db, user, note.from_branch_id,
                         doing="send this stock")

    lines = list(note.lines)
    if not lines:
        raise TransferError(
            f"{note.reference} has no lines on it, so there is nothing "
            "to send.")

    dropped: list[str] = []
    if picks is not None:
        wanted = {int(p.get("line_id") or 0): int(p.get("quantity") or 0)
                  for p in picks}
        keeping = []
        for line in lines:
            asked = int(line.quantity or 0)
            take = wanted.get(line.id, 0)
            name = getattr(line.product, "name", None) or f"line {line.id}"
            if take <= 0:
                dropped.append(f"{name}: none of {asked}")
                db.delete(line)
                continue
            if take > asked:
                raise TransferError(
                    f"{name}: {take} picked but only {asked} was asked for. "
                    f"A note cannot send more than the shop asked for - "
                    f"raise your own transfer for the rest.")
            if take < asked:
                dropped.append(f"{name}: {take} of {asked}")
                line.quantity = take
            keeping.append(line)
        if not keeping:
            raise TransferError(
                f"Nothing was picked, so there is nothing to send. Turn "
                f"{note.reference} down instead - that tells the shop that "
                f"asked, and this would leave them waiting.")
        lines = keeping
        db.flush()

    # EVERY LINE IS CHECKED BEFORE ANY LINE IS DRAWN.
    #
    # The first version of this approved the lines in a loop and undid them
    # if one failed, which does not work and was caught by the guard: each
    # `approve_transfer` commits, so there is no transaction left to roll
    # back, and `refuse_transfer` only answers for a line still in
    # `requested` - so the lines that had gone through stayed gone and the
    # error said nothing had been sent. Four units left a shelf and the
    # sentence on the screen said they had not.
    #
    # Asking first is also the better answer for the person reading it: they
    # are told what is short while the note is still a note, rather than
    # being told that something was put back.
    short = []
    for line in lines:
        want = int(line.quantity or 0)
        have = _branches.on_hand(db, line.product_id, note.from_branch_id)
        if have < want:
            name = getattr(line.product, "name", None) or "that line"
            short.append(f"{name}: {want} asked for, {have} here now")
    if short:
        raise TransferError(
            f"Nothing has been sent, so {note.reference} is still a request. "
            "Stock has moved since it was asked for - "
            + "; ".join(short[:3])
            + (f" and {len(short) - 3} more line(s)." if len(short) > 3
               else ".")
            + " Reduce the note or turn it down.")

    # And now the draw, through the one door onto the shelf. A line can still
    # fail here if somebody dispenses between the check above and this loop,
    # which is a real race and a narrow one; what went is put back from
    # `drawn_json`, which records exactly which batches gave how much.
    sent = []
    for line in lines:
        try:
            _branches.approve_transfer(db, transfer_id=line.id,
                                       user_id=user.id)
            sent.append(line)
        except _branches.BranchError as exc:
            for done in sent:
                _put_back(db, done)
            db.commit()
            raise TransferError(
                f"Nothing has been sent and {note.reference} is still a "
                f"request. {exc} Somebody dispensed from that shelf while "
                "this was being agreed, so the lines that had gone through "
                "were put back.") from exc

    note.status = "despatched"
    note.despatched_by_id = user.id
    note.authorised_by_id = user.id
    note.despatched_at = datetime.utcnow()
    if dropped:
        # WHAT IS NOT COMING, ON THE NOTE ITSELF.
        #
        # A van arriving with four of the six things somebody is waiting for
        # is a question, and the answer must not be "compare the manifest
        # with what you asked for". Written where the asking shop reads the
        # note rather than only into a trail they would have to go looking
        # for.
        short_of = ("Not sent: " + "; ".join(dropped[:6])
                    + (f" and {len(dropped) - 6} more line(s)."
                       if len(dropped) > 6 else "."))
        note.notes = f"{(note.notes or '').strip()}\n{short_of}".strip()
    # THE REQUEST HAS BEEN ANSWERED, so the bell stops asking. Only that
    # kind: `_tell_about` is about to raise the "stock is coming" one for the
    # OTHER branch, and clearing everything about this note would clear the
    # notification nobody has acted on yet.
    #
    # Imported here rather than at the top, as everywhere else in this file:
    # `notifications` reaches `permissions`, which reaches back.
    from . import notifications

    notifications.done(
        db, entity_type="transfer_note", entity_id=note.id,
        kind="transfer.awaiting_approval", by=user,
        said=f"{user.full_name or user.username} agreed it")
    db.commit()
    db.refresh(note)
    _tell_about(db, note, lines)
    return {
        "id": note.id, "reference": note.reference, "status": note.status,
        "said": (f"{note.reference} agreed and on its way to "
                 f"{note.to_branch.name}. {len(lines)} line(s) are off your "
                 f"shelf; they count it in at their end."
                 + (f" {len(dropped)} line(s) were not sent, and the note "
                    f"says which." if dropped else "")),
        "dropped": dropped,
    }


def turn_down(db: Session, *, note_id: int, user: User, why: str = "") -> dict:
    """The holding shop says no. Nothing has moved, so nothing moves back.

    A refusal is a normal answer, not a failure: the usual reason is that the
    stock is no longer there or is needed where it is. It carries a reason so
    the asking shop reads an answer instead of watching a request go quiet,
    which is what makes somebody pick up the phone.
    """
    from . import branches as _branches

    concurrency.serialise(db, f"transfer-note-{int(note_id)}")
    note = load(db, note_id)
    if note.status != "requested":
        raise TransferError(
            f"{note.reference} is already {note.status}. Stock that has left "
            "cannot be turned down: it is counted in and settled at the far "
            "end instead.")
    refuse_unless_theirs(db, user, note.from_branch_id,
                         doing="turn this down")

    for line in list(note.lines):
        try:
            _branches.refuse_transfer(db, transfer_id=line.id,
                                      user_id=user.id, why=why)
        except _branches.BranchError:
            pass
    note.status = "cancelled"
    who = user.full_name or user.username
    note.notes = ((note.notes or "") + (" " if note.notes else "")
                  + f"Turned down by {who}."
                  + (f" {why.strip()}" if why.strip() else ""))[:4000]
    # ANSWERED, even though the answer is no. A refusal is a normal answer -
    # see the docstring - and the shop that was asked has now dealt with it,
    # so the approval request stops being outstanding work on their bell.
    from . import notifications

    notifications.done(
        db, entity_type="transfer_note", entity_id=note.id,
        kind="transfer.awaiting_approval", by=user,
        said=f"{who} turned it down")
    db.commit()
    db.refresh(note)
    try:
        notifications.tell(
            db, kind="transfer.turned_down", branch_id=note.to_branch_id,
            title=f"{note.from_branch.name} cannot send {note.reference}",
            body=((why.strip() or "No reason was given.")
                  + " Nothing has moved. Ask another branch, or ask again."),
            entity_type="transfer_note", entity_id=note.id,
            urgency="needs_attention")
    except Exception:                                          # noqa: BLE001
        pass
    return {
        "id": note.id, "reference": note.reference, "status": note.status,
        "said": (f"{note.reference} turned down. Nothing left your shelf, "
                 f"and {note.to_branch.name} has been told."),
    }


def load(db: Session, note_id: int) -> TransferNote:
    """One note with its lines, or a sentence saying it is not there."""
    note = (db.query(TransferNote)
            .options(joinedload(TransferNote.lines))
            .filter(TransferNote.id == int(note_id)).first())
    if note is None:
        raise TransferError("That transfer note does not exist.")
    return note


# ------------------------------------------------------------ the count --

def _a_date(said: str, product_id: int | None = None) -> date | None:
    """An expiry as typed, or nothing, and never a wrong date read as a right one.

    An unparseable date must not fall through as None. None means "the
    manifest did not say", which books the stock in undated - so a typo in
    this field would be indistinguishable from leaving it blank, and the
    stock would land on the shelf unable to be dispensed with nobody told
    why. A date that cannot be read is said out loud instead.
    """
    text = str(said or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise TransferError(
            f"{text!r} is not a date this can read. An expiry is entered as "
            "the year, the month and the day - 2027-06-30 for the end of "
            "June 2027.") from exc


def count_in(db: Session, *, note_id: int, counts: dict[int, int],
             user: User, line_notes: dict[int, str] | None = None,
             kinds: dict[int, str] | None = None,
             expiries: dict[int, str] | None = None,
             received_by_id: int | None = None) -> dict:
    """Record what somebody counted, line by line, and book it in.

    `counts` maps line id to the number counted. Every line on the note must
    appear: a line left out is not a line counted as zero, and guessing which
    one the caller meant is how a count becomes fiction.

    WHAT HAPPENS TO A LINE THAT DISAGREES

    The counted quantity is what goes on the shelf, because it is what is
    physically there. The sent quantity stays on the line untouched, because
    it is what the other shop said. A `TransferDiscrepancy` records that the
    two differ, and the note stays open until somebody settles it.

    Nothing here blames anybody and nothing here is phrased as a complaint.
    The person at this end records a number. The disagreement is arithmetic.
    """
    from . import branches as _branches

    concurrency.serialise(db, f"transfer-note-{int(note_id)}")
    note = load(db, note_id)
    if note.status == "requested":
        raise TransferError(
            "This has not been sent yet - it is still waiting to be agreed, "
            "so there is nothing to count.")
    if note.status in ("closed", "cancelled"):
        raise TransferError(
            f"This note is already {note.status}. A note is counted once.")
    if note.status == "counted":
        raise TransferError(
            "This note has already been counted. Any difference on it is "
            "settled rather than counted again.")

    lines = list(note.lines)
    missing = [ln.id for ln in lines if ln.id not in counts]
    if missing:
        raise TransferError(
            f"{len(missing)} line(s) on this note have no count. Enter what "
            f"arrived for every line, including nought where none of it did.")

    disagreements: list[TransferDiscrepancy] = []
    for line in lines:
        counted = int(counts[line.id])
        if counted < 0:
            raise TransferError("A count cannot be less than nothing.")
        sent = int(line.quantity or 0)
        line.counted_quantity = counted

        # What is physically there goes on the shelf. `branches.receive` is
        # still the only door onto it, so the batch replay, the expiry dates
        # and the movement row all stay where they were.
        if counted > 0:
            try:
                # The expiry the receiver read off the pack, for a line whose
                # manifest carries none. Without it the stock lands on the
                # shelf undispensable; see `branches.receive`.
                said = (expiries or {}).get(line.id) or ""
                _branches.receive(
                    db, transfer_id=line.id, user_id=user.id,
                    quantity=min(counted, sent),
                    expiry=_a_date(said, line.product_id))
            except _branches.BranchError as exc:
                raise TransferError(str(exc)) from exc
        if counted <= sent:
            line.status = "received"
        # WHO TOOK DELIVERY, which is not always who is typing. The person
        # who signed for the boxes may be on the floor with the trolley while
        # somebody else enters the sheet, and the note is the record that is
        # read back later in an argument about what arrived. So the receiver
        # is named, and defaults to whoever is at the keyboard.
        line.received_by_id = received_by_id or user.id
        line.received_at = datetime.utcnow()

        kind = (kinds or {}).get(line.id) or ""
        if counted != sent:
            kind = kind or ("over" if counted > sent else "short")
        if counted != sent or kind in ("damaged", "wrong_item",
                                       "expiry_mismatch"):
            row = TransferDiscrepancy(
                note_id=note.id, line_id=line.id, product_id=line.product_id,
                sent_quantity=sent, counted_quantity=counted,
                difference=counted - sent, kind=kind or "short",
                status="open",
                counted_note=((line_notes or {}).get(line.id) or "")[:2000])
            db.add(row)
            disagreements.append(row)

    note.counted_by_id = received_by_id or user.id
    note.counted_at = datetime.utcnow()
    # COUNTED, NOT IN TRANSIT. The boxes have been opened. Whether the two
    # shops agree about what was in them is a separate question with its own
    # record, and leaving the note in transit until that question is answered
    # is exactly the bug this module exists to remove.
    note.status = "counted" if disagreements else "closed"
    if not disagreements:
        note.closed_at = datetime.utcnow()

    # THE VAN HAS BEEN COUNTED IN, which is the act the bell was asking for.
    #
    # This is the case that was reported: "when there is a notification in the
    # top of the nav and i go there click it and go to the action page and do
    # the action, then i think the indication in the nav should reduce the
    # number". `transfer.incoming` is now answered and stops being
    # outstanding for everybody - the person who counted, and the other
    # nineteen who never opened the list.
    #
    # `transfer.turned_down` goes with it where there is one: a note that was
    # refused, raised again and counted in has nothing left to tell anybody.
    #
    # NOT the disagreement, which is raised immediately below and is the one
    # thing here that still needs somebody.
    from . import notifications

    who = user.full_name or user.username
    for kind in ("transfer.incoming", "transfer.turned_down"):
        notifications.done(
            db, entity_type="transfer_note", entity_id=note.id, kind=kind,
            by=user,
            said=(f"{who} counted it in"
                  + (f", with {len(disagreements)} difference"
                     f"{'' if len(disagreements) == 1 else 's'}"
                     if disagreements else "")))
    db.commit()
    db.refresh(note)

    if disagreements:
        _tell_about_disagreement(db, note, disagreements)

    return {
        "reference": note.reference,
        "status": note.status,
        "lines": len(lines),
        "disagreements": len(disagreements),
        "says": _counting_says(len(lines), disagreements),
    }


def _counting_says(line_count: int, disagreements: list) -> str:
    """The sentence the person who just counted reads.

    Written to be read by somebody who may have just recorded a number that
    makes another shop look careless. It states what was recorded and what
    happens next, names nobody, and does not use the words missing, shortage
    or discrepancy - every one of which reads as an accusation to the person
    who was honest enough to type the real figure.
    """
    if not disagreements:
        return (f"All {line_count} line(s) counted and on the shelf. The "
                f"count matched the note, so there is nothing outstanding.")
    short = sum(1 for d in disagreements if d.difference < 0)
    over = sum(1 for d in disagreements if d.difference > 0)
    parts = []
    if short:
        parts.append(f"{short} where fewer arrived than the note says")
    if over:
        parts.append(f"{over} where more did")
    other = len(disagreements) - short - over
    if other:
        parts.append(f"{other} noted for another reason")
    return (f"Counted, and what you counted is on the shelf. "
            f"{len(disagreements)} of {line_count} line(s) do not match the "
            f"note - " + ", ".join(parts) + ". Both shops can see them, and "
            "somebody senior settles them. Nothing further is needed from "
            "you.")


# ------------------------------------------------------------- settling --

def answer(db: Session, *, discrepancy_id: int, user: User,
           said: str) -> TransferDiscrepancy:
    """The sending branch's account of a line that did not match.

    Asked for as "what do you think happened", and recorded as an account
    rather than as a defence. It settles nothing by itself: it is what the
    person who settles reads before deciding, and on most lines it is the
    only thing anybody knows - a picker remembers putting ten in the crate,
    or remembers being interrupted.
    """
    row = db.get(TransferDiscrepancy, int(discrepancy_id))
    if row is None:
        raise TransferError("That line is not one with a difference on it.")
    if row.status == "settled":
        raise TransferError(
            "This one has already been settled, so there is nothing further "
            "to add to it.")
    if not (said or "").strip():
        raise TransferError("Say what you think happened before sending it.")
    row.answered_by_id = user.id
    row.answer = said.strip()[:2000]
    row.answered_at = datetime.utcnow()
    row.status = "answered"
    db.commit()
    db.refresh(row)
    return row


def worth_of(db: Session, row: TransferDiscrepancy) -> float:
    """What the difference on this line is worth, at cost.

    Read by the permission check before the act, because
    `stock.settle_transfer` is bounded: a pharmacy can say somebody may
    settle differences up to twenty dollars and anything larger needs a
    manager, exactly as it can for a void or a write-off.
    """
    from ..models import Product
    from . import valuation

    product = db.get(Product, row.product_id)
    if product is None:
        return 0.0
    return abs(float(valuation.at_cost(product, abs(int(row.difference))) or 0.0))


def settle(db: Session, *, discrepancy_id: int, user: User,
           carried_by_branch_id: int | None = None,
           settlement: str = "") -> TransferDiscrepancy:
    """Decide which count stands and where the difference goes.

    WHY THE BATCHES ARE USUALLY ALREADY RIGHT, WHICH IS SURPRISING

    Branch stock is summed from `StockBatch.quantity_remaining`, so after a
    short count the shelves already tell the truth: ten came off the sending
    branch when it despatched, nine went onto the receiving branch when
    somebody counted them, and the one that does not exist is already absent
    from both. Nothing needs moving between shops.

    What is stale is `Product.quantity_on_hand`, the GROUP total, which a
    transfer deliberately does not touch - stock moving between two of your
    own shops is not stock leaving the business. On a short it now is leaving
    the business, so this is where the group total catches up, and the
    movement row is what says which branch carries it.

    An over is the other way about: the extra unit is physically on the
    receiving branch's shelf and was never booked in, so it is booked in here.

    WHERE IT LANDS

    `carried_by_branch_id` defaults to the SENDING branch. A hub picking for
    twelve shops should carry its own picking errors rather than pushing them
    onto the shops that merely counted honestly. Whoever settles can name
    another shop - stock lost on the road is not a picking error - and has to
    say so, which is what `settlement` is.
    """
    from ..models import Product
    from .. import helpers as _helpers

    row = db.get(TransferDiscrepancy, int(discrepancy_id))
    if row is None:
        raise TransferError("That line is not one with a difference on it.")
    if row.status == "settled":
        raise TransferError("That difference has already been settled.")
    if not (settlement or "").strip():
        raise TransferError(
            "Say what you decided and why. This is the record somebody reads "
            "in six months when the stocktake is argued about.")

    note = load(db, row.note_id)
    carries = int(carried_by_branch_id or note.from_branch_id)
    product = db.get(Product, row.product_id)
    if product is None:
        raise TransferError("That product no longer exists.")

    movement: StockMovement | None = None
    short_by = -int(row.difference)          # positive when fewer arrived
    if short_by > 0:
        movement = _helpers.move_stock(
            db, product, -short_by, "transfer_loss", user.id,
            reference=note.reference,
            notes=(f"Settled on {note.reference}: {note.from_branch.name} "
                   f"sent {row.sent_quantity}, {note.to_branch.name} counted "
                   f"{row.counted_quantity}."))
        movement.branch_id = carries
    elif short_by < 0:
        # More arrived than the note says. It is on the receiving branch's
        # shelf whatever the paperwork claims, so it is booked in there.
        batch = _helpers.receive_stock_batch(
            db, product, -short_by, user.id,
            batch_number=note.reference, reference=note.reference,
            movement_type="transfer_in", branch_id=note.to_branch_id,
            notes=(f"Settled on {note.reference}: {row.counted_quantity} "
                   f"counted against {row.sent_quantity} sent."))
        carries = note.to_branch_id
        movement = (db.query(StockMovement)
                    .filter(StockMovement.reference == note.reference)
                    .order_by(StockMovement.id.desc()).first())

    row.status = "settled"
    row.settled_by_id = user.id
    row.settled_at = datetime.utcnow()
    row.settlement = settlement.strip()[:2000]
    row.carried_by_branch_id = carries
    db.flush()
    if movement is not None:
        row.movement_id = movement.id

    # The note closes when nothing on it is open any more.
    still_open = (db.query(TransferDiscrepancy)
                  .filter(TransferDiscrepancy.note_id == note.id,
                          TransferDiscrepancy.status != "settled").count())
    if not still_open:
        note.status = "closed"
        note.closed_at = datetime.utcnow()
        # AND THE BELL STOPS, but only now. `transfer.disagreed` was raised
        # to two branches and to whoever may settle it; while ANY line on the
        # note is still open it is still true for all of them, so it is
        # cleared on the last one rather than on each - a bell that went
        # quiet after the first of three differences was settled would be
        # telling every one of those people the argument was over.
        from . import notifications

        notifications.done(
            db, entity_type="transfer_note", entity_id=note.id,
            kind="transfer.disagreed", by=user,
            said=f"settled by {user.full_name or user.username}")
    db.commit()
    db.refresh(row)
    return row


def _tell_about_disagreement(db: Session, note: TransferNote,
                             rows: list) -> None:
    """Both shops, and whoever may settle it. Identical words to everybody.

    The sending branch is told because they are the only people who can say
    what they think happened, and because finding out at a stocktake is how
    this becomes an argument rather than a question.

    Nobody is named in any of it. The sentence states two numbers.
    """
    from . import notifications

    how_many = len(rows)
    says = (f"{note.reference}: {how_many} line(s) counted at "
            f"{note.to_branch.name} do not match what "
            f"{note.from_branch.name} recorded as sent.")
    try:
        for where in (note.from_branch_id, note.to_branch_id):
            notifications.tell(
                db, kind="transfer.disagreed", branch_id=where,
                title=f"{how_many} line(s) on {note.reference} do not match",
                body=says, entity_type="transfer_note", entity_id=note.id,
                urgency="needs_attention")
        notifications.tell(
            db, kind="transfer.disagreed", capability="stock.settle_transfer",
            title=f"{note.reference} has {how_many} line(s) to settle",
            body=says, entity_type="transfer_note", entity_id=note.id,
            urgency="needs_attention")
    except Exception:                                          # noqa: BLE001
        pass
