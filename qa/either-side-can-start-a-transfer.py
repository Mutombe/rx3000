"""Either shop can start a transfer, and the other one confirms it.

WHY THIS EXISTS

A transfer between two shops has two shops in it, and for most of this
module's life only one of them could begin one. The shop HOLDING the stock
raised a note, which despatched it. The shop that needed the stock - the one
with an empty shelf and somebody at the counter - could do nothing but ring
up and ask.

Asking was then built, and it stopped half way. A request could be raised and
there was no way for the shop being asked to say yes to it: approval existed
per LINE, through a route on another router, and nothing agreed a document.
So a request went in and sat there, and the only way to actually move the
stock was for the sending branch to raise a second note beside it.

WHAT MUST STAY TRUE

  1. A request moves nothing. Stock stays on the shelf of the shop being
     asked until they agree, because drawing it off their shelf on their
     behalf is the one thing the two-sided design exists to prevent.
  2. Agreeing is the despatch. It re-checks what is actually there rather
     than trusting the figure that was true when the request was raised -
     days pass, and that shop has been dispensing the whole time.
  3. ALL OR NOTHING. A note half agreed is a van loaded with some of a
     document, and the far end counting against a manifest that no longer
     describes what was sent is the disagreement this module was built to
     stop manufacturing.
  4. Only the shop being asked may answer. Not the shop doing the asking,
     however convenient that would be at four o'clock.
  5. A refusal is an answer, with a reason, and the asking shop is told.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
TARGET = BACKEND / "app" / "services" / "transfer_notes.py"

sys.path.insert(0, str(BACKEND))
os.environ["DATABASE_URL"] = ("sqlite:///"
                              + str(pathlib.Path(tempfile.mkdtemp()) / "two.db"))

_WORLDS = [0]
_OPEN = []


def _a_world(stock=10):
    """Two shops, a product, and one member of staff placed at each.

    Placed, which matters: a user with no branch reaches every branch by
    design (head office, the hub picker), so a guard built on unplaced users
    would pass whatever the branch checks did.

    The previous scenario's session is rolled back and closed first. Several
    of these end on a refusal, which leaves a transaction open, and sqlite
    answers the next scenario with "database is locked" - a failure that
    looks like the code under test and is entirely this file's.
    """
    from app.database import SessionLocal, engine
    from app import models, tenancy

    while _OPEN:
        old = _OPEN.pop()
        try:
            old.rollback()
            old.close()
        except Exception:                                      # noqa: BLE001
            pass

    models.Base.metadata.create_all(bind=engine)
    _WORLDS[0] += 1
    n = _WORLDS[0]

    s = SessionLocal()
    tenancy.set_current_pharmacy(1)
    tenancy.stamp(s)
    ph = models.Pharmacy(name="Guard Pharmacy " + str(n))
    s.add(ph)
    s.flush()
    tenancy.set_current_pharmacy(ph.id)

    a = models.Branch(name="Avondale " + str(n), code="AVN" + str(n),
                      pharmacy_id=ph.id)
    b = models.Branch(name="Borrowdale " + str(n), code="BRW" + str(n),
                      pharmacy_id=ph.id)
    s.add_all([a, b])
    s.flush()
    holder = models.User(username="holds" + str(n), full_name="Holding Shop",
                         role="manager", pharmacy_id=ph.id, active=True,
                         password_hash="x", branch_id=a.id)
    asker = models.User(username="asks" + str(n), full_name="Asking Shop",
                        role="manager", pharmacy_id=ph.id, active=True,
                        password_hash="x", branch_id=b.id)
    p = models.Product(name="Amoxicillin 500mg", pharmacy_id=ph.id,
                       unit_price=1.0, cost_price=0.5)
    s.add_all([holder, asker, p])
    s.commit()
    _OPEN.append(s)
    s.add(models.StockBatch(product_id=p.id, branch_id=a.id,
                            batch_number="LOT" + str(n),
                            quantity_received=stock, quantity_remaining=stock,
                            pharmacy_id=ph.id,
                            expiry_date=__import__("datetime").date(2027, 6, 30)))
    s.commit()
    return s, models, a, b, holder, asker, p


def _shelf(s, p, branch):
    from app.services import branches
    return branches.on_hand_many(s, [p.id], branch.id,
                                 sellable_only=True).get(p.id, 0)


def _ask_for(s, p, a, b, asker, want=4):
    """The receiving shop raises a request. Nothing should move."""
    from app.services import transfer_notes
    return transfer_notes.raise_note(
        s, from_branch_id=a.id, to_branch_id=b.id,
        lines=[{"product_id": p.id, "quantity": want}], user=asker,
        as_request=True)


def faults() -> list[str]:
    bad = []
    from app.services import transfer_notes

    # ---- 1. ASKING MOVES NOTHING, AGREEING MOVES IT ----------------------
    s, models, a, b, holder, asker, p = _a_world()
    note = _ask_for(s, p, a, b, asker)
    s.commit()
    if note.status != "requested":
        bad.append("A note raised as a request came out "
                   + repr(note.status) + " rather than 'requested'.")
    if _shelf(s, p, a) != 10:
        bad.append("Asking for stock took " + str(10 - _shelf(s, p, a))
                   + " unit(s) off the shelf of the shop being asked. A "
                   "request moves nothing until they agree.")

    said = transfer_notes.agree(s, note_id=note.id, user=holder)
    s.commit()
    if said.get("status") != "despatched":
        bad.append("Agreeing a request left the note "
                   + repr(said.get("status")) + " rather than 'despatched'.")
    if _shelf(s, p, a) != 6:
        bad.append("The holding shop agreed to send 4 of 10 and its shelf "
                   "reads " + str(_shelf(s, p, a)) + " rather than 6. "
                   "Agreeing is the despatch, so it must draw the stock.")

    # And it must then be countable in, which is the whole chain.
    line = list(transfer_notes.load(s, note.id).lines)[0]
    transfer_notes.count_in(s, note_id=note.id, counts={line.id: 4},
                            user=asker)
    s.commit()
    if _shelf(s, p, b) != 4:
        bad.append("The asking shop counted 4 in and its shelf reads "
                   + str(_shelf(s, p, b)) + ". A transfer that both sides "
                   "agreed to did not arrive.")

    # ---- 2. THE SHOP DOING THE ASKING MAY NOT ANSWER ITSELF --------------
    s, models, a, b, holder, asker, p = _a_world()
    note = _ask_for(s, p, a, b, asker)
    s.commit()
    try:
        transfer_notes.agree(s, note_id=note.id, user=asker)
        s.commit()
        bad.append("The shop that raised the request agreed to it itself. "
                   "That is one till doing both halves, which removes the "
                   "second pair of eyes that catches 'sent ten, counted "
                   "nine'.")
    except transfer_notes.TransferError:
        s.rollback()
    if _shelf(s, p, a) != 10:
        bad.append("A refused self-agreement still moved stock: the holding "
                   "shop reads " + str(_shelf(s, p, a)) + " of 10.")

    # ---- 3. ALL OR NOTHING, AND THE DAYS IN BETWEEN ----------------------
    # A request is raised while both lines can be filled, and by the time
    # somebody looks at it the second line has been dispensed at the holding
    # shop. That is the ordinary case, not a contrived one: a request sits
    # for as long as it takes somebody to open it, and `raise_note` checks
    # availability at the moment it is ASKED, which is not the moment it is
    # agreed. Neither line may go.
    from datetime import date as _date
    s, models, a, b, holder, asker, p = _a_world(stock=10)
    other = models.Product(name="Paracetamol 500mg", pharmacy_id=p.pharmacy_id,
                           unit_price=1.0, cost_price=0.5)
    s.add(other)
    s.commit()
    s.add(models.StockBatch(product_id=other.id, branch_id=a.id,
                            batch_number="PARA", quantity_received=4,
                            quantity_remaining=4, pharmacy_id=p.pharmacy_id,
                            expiry_date=_date(2027, 6, 30)))
    s.commit()
    note = transfer_notes.raise_note(
        s, from_branch_id=a.id, to_branch_id=b.id,
        lines=[{"product_id": p.id, "quantity": 4},
               {"product_id": other.id, "quantity": 4}],
        user=asker, as_request=True)
    s.commit()
    # ...and now the holding shop sells three of the second line.
    from app import helpers
    helpers.consume_stock_fefo(s, other, 3, "dispense", holder.id,
                               reference="guard", branch_id=a.id)
    s.commit()
    try:
        transfer_notes.agree(s, note_id=note.id, user=holder)
        s.commit()
        bad.append("A note whose second line cannot be filled was agreed "
                   "anyway. The far end would count against a manifest that "
                   "does not describe what was sent.")
    except transfer_notes.TransferError:
        pass
    s.rollback()
    left = _shelf(s, p, a)
    if left != 10:
        bad.append("A note that could not be agreed in full still took "
                   + str(10 - left) + " unit(s) of the line it COULD fill "
                   "off the shelf. Nothing may go half sent.")
    again = transfer_notes.load(s, note.id)
    if again.status != "requested":
        bad.append("A note that could not be agreed in full is now "
                   + repr(again.status) + ". It has to stay a request for "
                   "somebody to look at again.")

    # ---- 4. A REFUSAL IS AN ANSWER --------------------------------------
    s, models, a, b, holder, asker, p = _a_world()
    note = _ask_for(s, p, a, b, asker)
    s.commit()
    said = transfer_notes.turn_down(s, note_id=note.id, user=holder,
                                   why="Needed here for a repeat patient.")
    s.commit()
    if said.get("status") != "cancelled":
        bad.append("Turning a request down left it "
                   + repr(said.get("status")) + " rather than 'cancelled'.")
    if _shelf(s, p, a) != 10:
        bad.append("Turning a request down moved stock: the holding shop "
                   "reads " + str(_shelf(s, p, a)) + " of 10.")
    told = (s.query(models.Notification)
            .filter(models.Notification.entity_type == "transfer_note",
                    models.Notification.entity_id == note.id,
                    models.Notification.kind == "transfer.turned_down")
            .first())
    if told is None:
        bad.append("A request was turned down and the shop that asked was "
                   "not told. A request that goes quiet is one somebody "
                   "rings up about.")
    elif "Needed here for a repeat patient." not in (told.body or ""):
        bad.append("The reason given for turning a request down did not "
                   "reach the shop that asked: " + repr(told.body))

    # ---- 5. AND THE SHOP BEING ASKED IS THE ONE TOLD ---------------------
    s, models, a, b, holder, asker, p = _a_world()
    note = _ask_for(s, p, a, b, asker)
    s.commit()
    waiting = (s.query(models.Notification)
               .filter(models.Notification.entity_type == "transfer_note",
                       models.Notification.entity_id == note.id,
                       models.Notification.kind == "transfer.awaiting_approval")
               .first())
    if waiting is None:
        bad.append("A request was raised and nobody was told it is waiting.")
    else:
        if waiting.to_branch_id != a.id:
            bad.append("The shop asked to send stock was not the shop told "
                       "about it: the notice went to branch "
                       + str(waiting.to_branch_id) + " and the stock is at "
                       + str(a.id) + ".")
        if "is asking you for stock" not in (waiting.title or ""):
            bad.append("The notice about a request does not say who is "
                       "asking whom: " + repr(waiting.title))
    return bad


def report(bad) -> int:
    if not bad:
        print("ok   either shop can start a transfer, only the other one can "
              "confirm it, and nothing goes half sent")
        return 0
    for line in bad:
        print("FAIL " + line)
    return 1


def plant() -> int:
    """Let the shop that asked agree to its own request, in a fresh process."""
    before = TARGET.read_text(encoding="utf-8")
    broken = before.replace(
        '''    refuse_unless_theirs(db, user, note.from_branch_id,
                         doing="send this stock")''',
        '''    pass  # the branch check removed''')
    if broken == before:
        print("PLANT NOT APPLIED - the branch check in agree() has moved")
        return 1
    TARGET.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(HERE.parent))
    finally:
        TARGET.write_text(before, encoding="utf-8")
    if done.returncode == 0:
        print("PLANT NOT CAUGHT - one shop did both halves and nothing "
              "complained")
        print((done.stdout or "").strip()[:400])
        return 1
    first = [ln for ln in (done.stdout or "").splitlines()
             if ln.startswith("FAIL")]
    print("plant caught:")
    print("   " + (first[0] if first else (done.stdout or "").strip()[:300]))
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
