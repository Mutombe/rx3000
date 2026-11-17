"""Stock received from another branch can be handed to a patient.

WHY THIS EXISTS

A transfer that books stock in and cannot be dispensed is worse than one that
fails outright, because nothing looks wrong. The boxes are on the shelf, the
note says received, the valuation counts them, the branch figure counts them -
and the counter says there are none. Nobody doubts the stock; they doubt the
person standing at the till.

That is not hypothetical. Measured before this guard was written, with no
expiry on the batch:

    despatched  Avondale=6  Borrowdale=0
    received    Avondale=6  Borrowdale=4      <- the branch figure says four
    dispense    "4 asked for, 0 available at this branch"

Two functions written to agree, disagreeing in the same breath. `on_hand`
counted undated stock as sellable on the stated grounds that "the FEFO walk
takes it"; the walk refuses it by name. The fix came in two halves and this
guard holds both of them down:

  1. `sellable_only` now means dispensable, so no screen promises what the
     counter will refuse.
  2. The receiver is asked for the expiry off the pack, at the one moment
     somebody is holding it, so a transfer can no longer CREATE stock in that
     state.

WHAT WOULD BREAK IT AGAIN

Widening the `sellable_only` filter back to include undated stock - which
looks like a kindness, and reads in the query as one - or dropping the expiry
somewhere between the sheet and the shelf so the sheet asks for a date that
goes nowhere.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import date

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
TARGET = BACKEND / "app" / "services" / "branches.py"

# Before `app` is imported anywhere, and before the first world is built: the
# database has to be named ahead of `app.database` reading it, or the engine
# binds to whatever the developer's own .env points at - which for this
# machine is the live Postgres.
sys.path.insert(0, str(BACKEND))
os.environ["DATABASE_URL"] = ("sqlite:///"
                              + str(pathlib.Path(tempfile.mkdtemp()) / "ibt.db"))

SELLABLE_NOW = """        query = query.filter(StockBatch.expiry_date.isnot(None),
                             StockBatch.expiry_date >= date.today())"""

SELLABLE_BEFORE = """        query = query.filter(
            (StockBatch.expiry_date.is_(None))
            | (StockBatch.expiry_date >= date.today()))"""


_WORLDS = [0]


def _a_world():
    """Two branches, one product, and a session stamped the way requests are.

    A fresh pair of branches each time, in the one database, so a scenario
    cannot read the stock another one left lying about. The names carry a
    number for the same reason.

    Its own database. The tenancy stamp is installed as `get_db` installs it -
    a bare `SessionLocal` writes rows with no pharmacy, which are invisible to
    every scoped read, and that alone made an earlier run of this exact
    scenario report that receiving DESTROYS stock. It does not. The guard was
    wrong, and a guard that is wrong this way costs an afternoon.
    """
    from app.database import SessionLocal, engine
    from app import models, tenancy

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
    u = models.User(username="guard" + str(n), full_name="Guard",
                    role="manager", pharmacy_id=ph.id, active=True,
                    password_hash="x")
    p = models.Product(name="Amoxicillin 500mg", pharmacy_id=ph.id,
                       unit_price=1.0, cost_price=0.5)
    s.add_all([a, b, u, p])
    s.commit()
    return s, models, a, b, u, p


def _stock_at(s, models, p, branch, lot, expiry=None):
    s.add(models.StockBatch(product_id=p.id, branch_id=branch.id,
                            batch_number=lot, quantity_received=10,
                            quantity_remaining=10, pharmacy_id=p.pharmacy_id,
                            expiry_date=expiry))
    s.commit()


def _shelf(s, p, branch):
    """What the branch figure promises: the sellable reading, as screens ask."""
    from app.services import branches
    return branches.on_hand_many(s, [p.id], branch.id,
                                 sellable_only=True).get(p.id, 0)


def _can_dispense(s, p, branch, u, how_many):
    """Would the counter actually hand this over? The real FEFO walk."""
    from app import helpers
    try:
        helpers.consume_stock_fefo(s, p, how_many, "dispense", u.id,
                                   reference="guard", branch_id=branch.id)
        s.commit()
        return True, ""
    except Exception as exc:                       # noqa: BLE001 any refusal
        s.rollback()
        return False, str(exc)


def _landed_lot(s, models, branch):
    return (s.query(models.StockBatch)
            .filter(models.StockBatch.branch_id == branch.id).first())


def faults() -> list[str]:
    bad = []
    from app.services import branches

    # ---- 1. A DATED LOT, WHICH IS EVERY LOT ON THE LIVE ESTATE -----------
    s, models, a, b, u, p = _a_world()
    _stock_at(s, models, p, a, "LOT1", date(2027, 6, 30))

    t = branches.despatch(s, product_id=p.id, quantity=4, from_branch_id=a.id,
                          to_branch_id=b.id, user_id=u.id)
    s.commit()
    if _shelf(s, p, a) != 6:
        bad.append("Sending 4 of 10 left " + str(_shelf(s, p, a)) + " at the "
                   "sending branch. Despatch is not taking the stock off the "
                   "shelf it left.")
    branches.receive(s, transfer_id=t.id, user_id=u.id)
    s.commit()
    if _shelf(s, p, b) != 4:
        bad.append("4 units were received and the receiving branch holds "
                   + str(_shelf(s, p, b)) + ". Stock that arrived is not on "
                   "the shelf it arrived at.")
    lot = _landed_lot(s, models, b)
    if lot is None:
        bad.append("Receiving created no batch at the destination at all.")
    else:
        if lot.batch_number != "LOT1":
            bad.append("The lot arrived numbered " + repr(lot.batch_number)
                       + " rather than 'LOT1'. A recall traces the "
                       "manufacturer's number, so renaming it on the road "
                       "loses the trace.")
        if lot.expiry_date != date(2027, 6, 30):
            bad.append("The expiry arrived as " + str(lot.expiry_date)
                       + " rather than 2027-06-30. Stock checked at one shop "
                       "must not land at the next looking like every other "
                       "box on the shelf.")
    ok, said = _can_dispense(s, p, b, u, 4)
    if not ok:
        bad.append("THE WHOLE POINT: 4 units arrived, the branch figure says "
                   "4, and the counter refused to dispense them - " + said)

    # ---- 2. AN UNDATED LOT: THE TWO ANSWERS MUST AGREE -------------------
    s, models, a, b, u, p = _a_world()
    _stock_at(s, models, p, a, "LOT2")
    t = branches.despatch(s, product_id=p.id, quantity=4, from_branch_id=a.id,
                          to_branch_id=b.id, user_id=u.id)
    s.commit()
    branches.receive(s, transfer_id=t.id, user_id=u.id)
    s.commit()

    says = _shelf(s, p, b)
    ok, said = _can_dispense(s, p, b, u, 1)
    if says > 0 and not ok:
        bad.append("The branch figure promises " + str(says) + " undated "
                   "unit(s) and the counter refuses them - " + said
                   + " This is the exact disagreement `sellable_only` exists "
                   "to prevent.")
    if says == 0 and ok:
        bad.append("The branch figure says nothing is available and the "
                   "counter dispensed it anyway, which is the same fault "
                   "pointing the other way.")

    # ---- 3. THE DATE OFF THE PACK MAKES IT DISPENSABLE -------------------
    s, models, a, b, u, p = _a_world()
    _stock_at(s, models, p, a, "LOT3")
    t = branches.despatch(s, product_id=p.id, quantity=4, from_branch_id=a.id,
                          to_branch_id=b.id, user_id=u.id)
    s.commit()
    branches.receive(s, transfer_id=t.id, user_id=u.id,
                     expiry=date(2027, 9, 30))
    s.commit()
    if _shelf(s, p, b) != 4:
        bad.append("An expiry was given at receiving and the receiving branch "
                   "still shows " + str(_shelf(s, p, b)) + " of 4 available.")
    ok, said = _can_dispense(s, p, b, u, 4)
    if not ok:
        bad.append("The receiver read the expiry off the pack and the counter "
                   "still refused the stock - " + said)
    lot = _landed_lot(s, models, b)
    if lot is not None and lot.expiry_date != date(2027, 9, 30):
        bad.append("The expiry entered at receiving was stored as "
                   + str(lot.expiry_date) + " rather than 2027-09-30.")

    # ---- 4. AND THE SHEET'S DATE REACHES THE SHELF -----------------------
    # All the way through, the way the screen posts it: a string on the note's
    # count, not an argument handed straight to `receive`.
    from app.services import transfer_notes
    s, models, a, b, u, p = _a_world()
    _stock_at(s, models, p, a, "LOT4")
    note = transfer_notes.raise_note(
        s, from_branch_id=a.id, to_branch_id=b.id,
        lines=[{"product_id": p.id, "quantity": 4}], user=u)
    s.commit()
    line = list(note.lines)[0]
    transfer_notes.count_in(s, note_id=note.id, counts={line.id: 4}, user=u,
                            expiries={line.id: "2028-01-31"})
    s.commit()
    lot = _landed_lot(s, models, b)
    if lot is None or lot.expiry_date != date(2028, 1, 31):
        bad.append("An expiry typed on the count sheet did not reach the "
                   "batch: it reads "
                   + (str(lot.expiry_date) if lot else "no batch at all")
                   + ". The sheet asks for a date that goes nowhere.")
    elif _shelf(s, p, b) != 4:
        bad.append("The sheet's expiry was stored and the branch still does "
                   "not count the stock: " + str(_shelf(s, p, b)) + " of 4.")
    return bad


def report(bad) -> int:
    if not bad:
        print("ok   stock that arrives at a branch can be dispensed there, "
              "and no figure promises stock the counter will refuse")
        return 0
    for line in bad:
        print("FAIL " + line)
    return 1


def plant() -> int:
    """Put undated stock back into what is sellable, and prove this notices.

    In a fresh process, because this one has already imported the module and
    rewriting a module that is already imported tests nothing.
    """
    before = TARGET.read_text(encoding="utf-8")
    broken = before.replace(SELLABLE_NOW, SELLABLE_BEFORE)
    if broken == before:
        print("PLANT NOT APPLIED - the sellable filter has moved")
        return 1
    TARGET.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                              capture_output=True, text=True,
                              cwd=str(HERE.parent))
    finally:
        TARGET.write_text(before, encoding="utf-8")
    if done.returncode == 0:
        print("PLANT NOT CAUGHT - undated stock was counted as sellable and "
              "nothing complained")
        print((done.stdout or "").strip()[:400])
        return 1
    first = [ln for ln in (done.stdout or "").splitlines()
             if ln.startswith("FAIL")]
    print("plant caught:")
    print("   " + (first[0] if first else (done.stdout or "").strip()[:300]))
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
