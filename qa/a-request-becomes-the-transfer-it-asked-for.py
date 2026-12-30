"""A shop asked for six things; the other had four. Four is an answer.

ASKED FOR FROM THE COUNTER: "we need to be able to do a stock request from
one branch to the other... when the receiving branch receives the request
they can either turn it into an IBT if they want, or they can select items in
the request that they have and use those items in an IBT. We should also have
a good trailing that will showcase the origination of the IBT, that it's from
the request."

WHAT WAS ALREADY THERE. `POST /transfers/notes/requests` raises a note in
`requested`, the holding shop is told through `transfer.awaiting_approval`,
and `agree` turns it into a despatch. The two-sided design and the notifying
are done.

WHAT WAS NOT. `agree` was all or nothing, so the holding shop's only answers
were to send everything or to turn the whole thing down. Its own error
message admitted the gap - "Reduce the note or turn it down" - through a
route that did not exist. The real case is the common one: they have some of
it.

AND NOTHING SAID WHERE AN IBT CAME FROM. Once agreed, a note raised as a
request and a note raised as a despatch are the same row in the same status,
so provenance could only be guessed from whether the raiser happened to work
at the other end. `requested_at` says it instead.

WHAT THIS GUARD HOLDS

  1. A request is a request: nothing leaves the shelf when it is raised.
  2. Picking some of it sends that, cuts the note to it, and leaves the
     shelf short by exactly what went - the manifest the receiving end
     counts against describes what is in the van.
  3. WHAT WAS NOT SENT IS WRITTEN ON THE NOTE. A van arriving with four of
     six is a question, and the answer must not be "compare the manifest".
  4. Picking nothing is refused, and says to turn it down instead - which
     tells the shop that asked, where this would leave them waiting.
  5. Picking MORE than was asked for is refused.
  6. The agreed note still says it began as a request.

Run: python qa/a-request-becomes-the-transfer-it-asked-for.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICE = ROOT / "backend/app/services/transfer_notes.py"
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-request-becomes-a-transfer.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, branch_scope, tenancy                        # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.models import (Branch, Pharmacy, Product,                 # noqa: E402
                        StockBatch, TransferNote, User)
from app.services import branches as branch_svc                    # noqa: E402
from app.services import transfer_notes                            # noqa: E402

UNIT_COST = 10.0
fails: list[str] = []


def two_shops():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        holds = Branch(pharmacy_id=shop.id, code="CEN", name="Central")
        asks = Branch(pharmacy_id=shop.id, code="LOB", name="Lobengula")
        db.add_all([holds, asks])
        db.commit()
        sender = User(pharmacy_id=shop.id, username="kundai",
                      full_name="Kundai Deshe", role="manager", active=True,
                      branch_id=holds.id, password_hash="x")
        asker = User(pharmacy_id=shop.id, username="rudo",
                     full_name="Rudo Mhaka", role="cashier", active=True,
                     branch_id=asks.id, password_hash="x")
        db.add_all([sender, asker])
        db.commit()
        made = []
        for n, (name, have) in enumerate(
                [("Stopayne Syrup", 50), ("Panado 500mg", 50),
                 ("Brufen 400mg", 50)], start=1):
            p = Product(pharmacy_id=shop.id, name=name,
                        stock_code=f"S{n}", category="medicine",
                        units_per_pack=1, cost_price=UNIT_COST,
                        unit_price=UNIT_COST * 2, quantity_on_hand=have)
            db.add(p)
            db.commit()
            db.add(StockBatch(pharmacy_id=shop.id, product_id=p.id,
                              branch_id=holds.id, batch_number=f"B{n}",
                              quantity_received=have, quantity_remaining=have,
                              unit_cost=UNIT_COST))
            db.commit()
            made.append(p)
        return db, holds, asks, sender, asker, made


def ask_for(db, holds, asks, asker, wants):
    with branch_scope.every_branch():
        return transfer_notes.raise_note(
            db, from_branch_id=holds.id, to_branch_id=asks.id,
            lines=[{"product_id": p.id, "quantity": q} for p, q in wants],
            user=asker, notes="", as_request=True)


def main() -> int:
    db, holds, asks, sender, asker, made = two_shops()
    try:
        # ---- 1. a request moves nothing -----------------------------
        note = ask_for(db, holds, asks, asker,
                       [(made[0], 10), (made[1], 10), (made[2], 10)])
        if note.status != "requested":
            fails.append(f"a request was raised as {note.status!r}")
        if note.requested_at is None:
            fails.append("a request did not record WHEN it was asked, so an "
                         "agreed note cannot say it began as one")
        with branch_scope.every_branch():
            left = branch_svc.on_hand(db, made[0].id, holds.id)
        if left != 50:
            fails.append(f"raising a request moved stock: the shelf went to "
                         f"{left} and nothing has been agreed")

        # ---- 2 and 3. some of it ------------------------------------
        line_ids = {ln.product_id: ln.id for ln in note.lines}
        with branch_scope.every_branch():
            out = transfer_notes.agree(
                db, note_id=note.id, user=sender,
                picks=[{"line_id": line_ids[made[0].id], "quantity": 4},
                       {"line_id": line_ids[made[1].id], "quantity": 10}])
        db.expire_all()
        with branch_scope.every_branch():
            again = db.get(TransferNote, note.id)
            kept = {ln.product_id: int(ln.quantity or 0) for ln in again.lines}
            shelf0 = branch_svc.on_hand(db, made[0].id, holds.id)
            shelf2 = branch_svc.on_hand(db, made[2].id, holds.id)

        if again.status != "despatched":
            fails.append(f"a part-agreed note is {again.status!r} and should "
                         f"have gone")
        if kept.get(made[0].id) != 4:
            fails.append(f"the cut line reads {kept.get(made[0].id)} and "
                         f"should read 4 - the manifest the other end counts "
                         f"against must describe what is in the van")
        if made[2].id in kept:
            fails.append("a line nobody picked is still on the despatched "
                         "note, so the receiving end will count against "
                         "something that was never sent")
        if shelf0 != 46:
            fails.append(f"the shelf holds {shelf0} and should hold 46 - "
                         f"four left, not ten")
        if shelf2 != 50:
            fails.append(f"an unpicked line still came off the shelf: "
                         f"{shelf2} of 50 left")
        if "Not sent" not in (again.notes or ""):
            fails.append("the note does not say what was NOT sent, so the "
                         "shop that asked has to compare the manifest with "
                         "their own request to find out")
        if not out.get("dropped"):
            fails.append("the answer to the person agreeing does not say "
                         "anything was left behind")

        # ---- 4. nothing picked --------------------------------------
        empty = ask_for(db, holds, asks, asker, [(made[0], 5)])
        try:
            with branch_scope.every_branch():
                transfer_notes.agree(db, note_id=empty.id, user=sender,
                                     picks=[])
            fails.append("agreeing with nothing picked was allowed, which "
                         "despatches an empty van")
        except transfer_notes.TransferError as exc:
            if "turn" not in str(exc).lower():
                fails.append(f"refusing an empty pick does not point at "
                             f"turning it down: {exc}")

        # ---- 5. more than was asked for -----------------------------
        try:
            with branch_scope.every_branch():
                ln = list(empty.lines)[0]
                transfer_notes.agree(
                    db, note_id=empty.id, user=sender,
                    picks=[{"line_id": ln.id, "quantity": 500}])
            fails.append("a shop sent more than was asked for")
        except transfer_notes.TransferError:
            pass

        # ---- 6. and all of it still works ---------------------------
        whole = ask_for(db, holds, asks, asker, [(made[2], 6)])
        with branch_scope.every_branch():
            transfer_notes.agree(db, note_id=whole.id, user=sender)
            done = db.get(TransferNote, whole.id)
            shelf = branch_svc.on_hand(db, made[2].id, holds.id)
        if done.status != "despatched" or shelf != 44:
            fails.append(f"agreeing a whole request broke: status "
                         f"{done.status!r}, shelf {shelf} of an expected 44")
        if done.requested_at is None:
            fails.append("an agreed note no longer says it began as a "
                         "request, so an IBT cannot be traced to the ask "
                         "behind it")

        # ---- 7. AS MANY LINES AS THE SHOP NEEDS ---------------------
        #
        # Reported from the counter as "it only limits them to 4 items on
        # each IBT". No such cap was found anywhere in the transfer path -
        # not in the screen, not in the service, not in the printed note -
        # and twelve lines go through end to end. This is here so that if a
        # cap is ever introduced, it is this that says so rather than
        # somebody at a counter.
        many = []
        with branch_scope.every_branch():
            for n in range(12):
                p = Product(pharmacy_id=holds.pharmacy_id,
                            name=f"Bulk line {n}", stock_code=f"BK{n}",
                            category="medicine", units_per_pack=1,
                            cost_price=1.0, unit_price=2.0,
                            quantity_on_hand=20)
                db.add(p)
                db.commit()
                db.add(StockBatch(pharmacy_id=holds.pharmacy_id,
                                  product_id=p.id, branch_id=holds.id,
                                  batch_number=f"BK{n}", quantity_received=20,
                                  quantity_remaining=20, unit_cost=1.0))
                db.commit()
                many.append(p)
            big = transfer_notes.raise_note(
                db, from_branch_id=holds.id, to_branch_id=asks.id,
                lines=[{"product_id": p.id, "quantity": 1} for p in many],
                user=sender, notes="")
            held = len(list(big.lines))
        if held != 12:
            fails.append(f"a transfer raised with 12 lines kept {held}. "
                         f"Four would be the cap the counter reported")
    finally:
        db.close()

    if fails:
        print("a request does not become the transfer it asked for:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok a request moves nothing, some of it is an answer, the note "
          "says what")
    print("   was not sent, and an agreed one still names the ask behind it")
    return 0


def plant() -> int:
    """Ignore the picks and send the whole note, as it did before."""
    was = SERVICE.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace("    if picks is not None:",
                          "    if False:", 1)
    if broken == text:
        print("plant could not be set", file=sys.stderr)
        return 1
    try:
        SERVICE.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        SERVICE.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: the picks were ignored and the whole note "
              "went, and the guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
