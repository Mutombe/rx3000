# -*- coding: utf-8 -*-
"""The sender's claim and the receiver's count are two facts, and both survive.

WHY THIS GUARD EXISTS

The receiving screen could only confirm a whole transfer. `Branches.tsx`
opened a dialog - "Receive 10 x Stopayne?" - with one button, and posted an
empty body, which the server reads as "all of it". The server had supported a
partial quantity since it was written and nothing in the product ever sent
one.

So somebody holding nine boxes against a note for ten had exactly two options:

  * confirm ten, which puts a unit on the shelf that is not there and makes
    the system's figure a lie that the next stocktake will blame on them; or
  * do nothing, which leaves the transfer open for ever with one unit
    outstanding, sitting in the group's stock-in-transit figure, until the
    same stocktake finds the receiving branch short.

Both roads end with the honest person in trouble. That is not a missing
feature, it is a control that punishes being used, and the pharmacies were
working around it with paper.

WHAT IT PROVES, on a scratch database through the real HTTP stack:

  * a count that matches closes the note and leaves nothing behind;
  * a count that does NOT match still puts what arrived on the shelf - the
    receiving branch is never asked to refuse stock it is holding;
  * the sent quantity is still readable afterwards, because it is the other
    half of the disagreement and overwriting it destroys the evidence;
  * a disagreement exists as a row, with both numbers on it;
  * the note is NOT in transit any more, which is the fix for the phantom
    unit: boxes that have been opened have arrived, whatever the counts said;
  * settling moves the group figure exactly once and says which branch
    carries it;
  * settling is bounded, so a ceiling a pharmacy sets is weighed on it;
  * and a line nobody has counted reads as "not counted", never as nought.

Run: python qa/a-transfer-has-two-sides.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-transfer-has-two-sides.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                      # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.models import (Branch, BranchTransfer, Pharmacy,          # noqa: E402
                        Product, StockBatch, TransferDiscrepancy,
                        TransferNote, User)
from app.services import branches as branch_svc                    # noqa: E402
from app.services import transfer_notes                            # noqa: E402

PASSWORD = "a-password-nobody-guesses-1"
UNIT_COST = 10.0
SENT = 10
COUNTED = 9


def two_shops_and_a_van():
    """Harare Central holds stock; Lobengula is going to receive some."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        central = Branch(pharmacy_id=shop.id, code="CEN", name="Central",
                         address="57 Central Avenue", city="Harare")
        lobengula = Branch(pharmacy_id=shop.id, code="LOB", name="Lobengula",
                           address="Harare Hospital", city="Harare")
        db.add_all([central, lobengula])
        db.commit()
        people = {}
        for name, full, role, where in (
                ("kundai", "Kundai Deshe", "manager", central.id),
                ("rudo", "Rudo Mhaka", "cashier", lobengula.id),
                ("tapiwa", "Tapiwa Zulu", "admin", None)):
            row = User(pharmacy_id=shop.id, username=name, full_name=full,
                       role=role, active=True, branch_id=where,
                       all_branches=where is None,
                       password_hash=auth.hash_password(PASSWORD))
            db.add(row)
            people[name] = row
        db.commit()
        product = Product(
            pharmacy_id=shop.id, name="Stopayne Syrup 100ml",
            stock_code="DAT0515", category="medicine", units_per_pack=1,
            cost_price=UNIT_COST, unit_price=UNIT_COST * 2,
            quantity_on_hand=200, reorder_level=10)
        db.add(product)
        db.commit()
        db.add(StockBatch(pharmacy_id=shop.id, product_id=product.id,
                          branch_id=central.id, batch_number="B1",
                          quantity_received=200, quantity_remaining=200,
                          unit_cost=UNIT_COST))
        db.commit()
        return (db, shop.id, central.id, lobengula.id, product.id,
                {k: v.id for k, v in people.items()})


def _token(db, user_id):
    with tenancy.unscoped():
        return auth.create_token(db.get(User, user_id), db)


# --------------------------------------------------------------- the checks --

def a_matching_count_closes_it(client, db, central, lobengula, product,
                               people) -> list[str]:
    said = []
    head = {"Authorization": f"Bearer {_token(db, people['kundai'])}"}
    made = client.post("/api/transfers/notes", headers=head, json={
        "from_branch_id": central, "to_branch_id": lobengula,
        "lines": [{"product_id": product, "quantity": 4}]})
    if made.status_code != 200:
        return [f"FAIL  a note could not be raised ({made.status_code}: "
                f"{made.text[:140]}), so nothing below means anything"]
    note = made.json()
    line_id = note["lines"][0]["id"]

    rudo = {"Authorization": f"Bearer {_token(db, people['rudo'])}"}
    got = client.post(f"/api/transfers/notes/{note['id']}/count", headers=rudo,
                      json={"counts": {str(line_id): 4}})
    if got.status_code != 200:
        return said + [f"FAIL  a matching count was refused "
                       f"({got.status_code}: {got.text[:140]})"]
    body = got.json()
    if body["status"] != "closed":
        said.append(f"FAIL  a note whose count matched is '{body['status']}', "
                    f"not closed. Nothing is outstanding on it")
    elif body["disagreements"]:
        said.append("FAIL  a matching count raised a disagreement")
    else:
        said.append("ok    a count that matches closes the note and leaves "
                    "nothing behind")
    return said


def a_short_count_keeps_both_numbers(client, db, central, lobengula, product,
                                     people) -> list[str]:
    """The headline. Ten were sent, nine arrived, and both facts survive."""
    said = []
    head = {"Authorization": f"Bearer {_token(db, people['kundai'])}"}
    made = client.post("/api/transfers/notes", headers=head, json={
        "from_branch_id": central, "to_branch_id": lobengula,
        "lines": [{"product_id": product, "quantity": SENT}]})
    note = made.json()
    line_id = note["lines"][0]["id"]

    before = branch_svc.on_hand(db, product, lobengula)
    rudo = {"Authorization": f"Bearer {_token(db, people['rudo'])}"}
    got = client.post(f"/api/transfers/notes/{note['id']}/count", headers=rudo,
                      json={"counts": {str(line_id): COUNTED}})
    if got.status_code != 200:
        return [f"FAIL  a short count was refused ({got.status_code}: "
                f"{got.text[:160]}). The person holding nine boxes has "
                f"nowhere to put that fact"]
    body = got.json()

    after = branch_svc.on_hand(db, product, lobengula)
    if after - before != COUNTED:
        said.append(f"FAIL  {COUNTED} were counted and the shelf moved by "
                    f"{after - before}. What somebody counted is what is "
                    f"physically there and has to go on the shelf")
    else:
        said.append(f"ok    {COUNTED} counted, {COUNTED} on the shelf - the "
                    f"receiver is never asked to refuse stock they hold")

    with tenancy.unscoped():
        row = db.get(TransferNote, note["id"])
        line = [ln for ln in row.lines if ln.id == line_id][0]
        db.refresh(line)
        if int(line.quantity or 0) != SENT:
            said.append(f"FAIL  the sent quantity now reads "
                        f"{line.quantity}, not {SENT}. The other half of the "
                        f"disagreement has been overwritten")
        else:
            said.append(f"ok    the note still says {SENT} were sent, which "
                        f"is the other half of the disagreement")
        if line.counted_quantity != COUNTED:
            said.append(f"FAIL  the count was not recorded as "
                        f"{COUNTED} (got {line.counted_quantity})")
        else:
            said.append(f"ok    the count of {COUNTED} is recorded beside it")

        gaps = (db.query(TransferDiscrepancy)
                .filter(TransferDiscrepancy.note_id == row.id).all())
        if len(gaps) != 1:
            said.append(f"FAIL  {len(gaps)} disagreement(s) recorded, "
                        f"expected 1. A difference nobody records is one the "
                        f"stocktake finds instead")
        elif gaps[0].difference != COUNTED - SENT:
            said.append(f"FAIL  the difference reads {gaps[0].difference}, "
                        f"expected {COUNTED - SENT}")
        else:
            said.append("ok    one disagreement, carrying both numbers")

        # THE PHANTOM UNIT. This is the whole reason the status exists.
        if row.status != "counted":
            said.append(f"FAIL  the note is '{row.status}'. A note that has "
                        f"been counted has arrived; leaving it in transit is "
                        f"the phantom unit this guard is named for")
        else:
            said.append("ok    the note is counted and no longer in transit")

    if body.get("disagreements") != 1:
        said.append("FAIL  the reply did not tell the counter that a line "
                    "did not match")
    elif any(w in (body.get("says") or "").lower()
             for w in ("missing", "shortage", "discrepanc", "failed")):
        said.append(f"FAIL  the sentence shown to whoever counted reads as an "
                    f"accusation: {body['says'][:90]}")
    else:
        said.append("ok    the sentence shown to the counter names nobody "
                    "and uses none of the accusing words")
    return said, note["id"]


def settling_moves_the_figure_once(client, db, note_id, product, central,
                                   people) -> list[str]:
    said = []
    tapiwa = {"Authorization": f"Bearer {_token(db, people['tapiwa'])}"}
    listed = client.get("/api/transfers/discrepancies", headers=tapiwa)
    rows = [r for r in listed.json()["discrepancies"] if r["note_id"] == note_id]
    if not rows:
        return ["FAIL  head office cannot see the disagreement at all"]
    said.append("ok    head office can see the disagreement")
    gap = rows[0]

    with tenancy.unscoped():
        before = db.get(Product, product).quantity_on_hand or 0

    settled = client.post(f"/api/transfers/discrepancies/{gap['id']}/settle",
                          headers=tapiwa,
                          json={"settlement": "Picking error at Central."})
    if settled.status_code != 200:
        return said + [f"FAIL  settling was refused ({settled.status_code}: "
                       f"{settled.text[:150]})"]

    with tenancy.unscoped():
        after = db.get(Product, product).quantity_on_hand or 0
        row = db.get(TransferDiscrepancy, gap["id"])
        note = db.get(TransferNote, note_id)
    moved = before - after
    if moved != SENT - COUNTED:
        said.append(f"FAIL  settling moved the group figure by {moved}, "
                    f"expected {SENT - COUNTED}")
    else:
        said.append(f"ok    settling moved the group figure by exactly "
                    f"{SENT - COUNTED}")
    if row.carried_by_branch_id != central:
        said.append("FAIL  the difference did not default to the sending "
                    "branch")
    else:
        said.append("ok    the difference is carried by the sending branch "
                    "by default")
    if row.movement_id is None:
        said.append("FAIL  settling wrote no stock movement, so the figure "
                    "changed with nothing to point at")
    else:
        said.append("ok    settling wrote one movement the row points at")
    if note.status != "closed":
        said.append(f"FAIL  the note is '{note.status}' with nothing open "
                    f"on it")
    else:
        said.append("ok    the note closed once nothing was open on it")

    again = client.post(f"/api/transfers/discrepancies/{gap['id']}/settle",
                        headers=tapiwa, json={"settlement": "Again."})
    if again.status_code == 200:
        said.append("FAIL  the same difference settled twice, which moves "
                    "the stock figure twice for one event")
    else:
        said.append("ok    a difference cannot be settled twice")
    return said


def settling_is_bounded() -> list[str]:
    from app.services import permissions
    if "stock.settle_transfer" not in permissions.BOUNDED:
        return ["FAIL  settling carries a figure and is not in "
                "permissions.BOUNDED, so a pharmacy cannot cap it"]
    return ["ok    settling is bounded, so a ceiling can be set on it"]


def an_uncounted_line_is_not_nought(client, db, central, lobengula, product,
                                    people) -> list[str]:
    said = []
    head = {"Authorization": f"Bearer {_token(db, people['kundai'])}"}
    made = client.post("/api/transfers/notes", headers=head, json={
        "from_branch_id": central, "to_branch_id": lobengula,
        "lines": [{"product_id": product, "quantity": 3}]})
    got = client.get(f"/api/transfers/notes/{made.json()['id']}",
                     headers=head).json()
    if got["lines"][0]["counted"] is not None:
        said.append("FAIL  a line nobody has counted reads as a number. "
                    "Nought is a count: it means somebody looked and found "
                    "none")
    else:
        said.append("ok    a line nobody has counted says so, rather than "
                    "reading as nought")

    # And a note cannot be counted with a line left out.
    rudo = {"Authorization": f"Bearer {_token(db, people['rudo'])}"}
    partial = client.post(f"/api/transfers/notes/{made.json()['id']}/count",
                          headers=rudo, json={"counts": {}})
    if partial.status_code == 200:
        said.append("FAIL  a note was counted with no counts on it at all")
    else:
        said.append("ok    a note cannot be counted with a line left out")
    return said


def a_note_can_hold_many_lines(client, db, central, lobengula, product,
                               people) -> list[str]:
    """THE CASE THIS GUARD DID NOT HAVE, AND THE BUG IT LET THROUGH.

    Every note raised above has exactly one line, so every check passed while
    a note with two lines failed outright: `branch_transfers` carries UNIQUE
    (pharmacy_id, reference) from when a transfer WAS a line, and a note
    gives all its lines the note's reference. The second line of every
    multi-line note violated the constraint - which is every note worth
    raising as a note, and the whole reason the note exists.

    A one-line fixture is the most comfortable fixture to write and it tests
    the case the feature was not built for.
    """
    said = []
    head = {"Authorization": f"Bearer {_token(db, people['kundai'])}"}
    with tenancy.unscoped():
        second = Product(
            pharmacy_id=db.get(Product, product).pharmacy_id,
            name="Amoxicillin 500mg caps", stock_code="DAT0612",
            category="medicine", units_per_pack=21, cost_price=UNIT_COST,
            unit_price=UNIT_COST * 2, quantity_on_hand=120, reorder_level=5)
        db.add(second)
        db.commit()
        db.add(StockBatch(pharmacy_id=second.pharmacy_id, product_id=second.id,
                          branch_id=central, batch_number="B2",
                          quantity_received=120, quantity_remaining=120,
                          unit_cost=UNIT_COST))
        db.commit()
        second_id = second.id

    made = client.post("/api/transfers/notes", headers=head, json={
        "from_branch_id": central, "to_branch_id": lobengula,
        "lines": [{"product_id": product, "quantity": 6},
                  {"product_id": second_id, "quantity": 7},
                  {"product_id": product, "quantity": 2}]})
    if made.status_code != 200:
        return [f"FAIL  a note with three lines was refused "
                f"({made.status_code}: {made.text[:170]}). A van carrying "
                f"several products is the whole reason a note exists"]
    note = made.json()
    if len(note["lines"]) != 3:
        said.append(f"FAIL  three lines were sent and {len(note['lines'])} "
                    f"were recorded")
    else:
        said.append("ok    a note holds many lines on one reference")

    refs = [ln.get("reference") for ln in note["lines"]]
    with tenancy.unscoped():
        rows = (db.query(BranchTransfer)
                .filter(BranchTransfer.note_id == note["id"]).all())
        refs = [r.reference for r in rows]
    if len(set(refs)) != len(refs):
        said.append(f"FAIL  two lines of one note share a reference: {refs}. "
                    f"branch_transfers has UNIQUE (pharmacy_id, reference)")
    else:
        said.append("ok    every line of a note has its own reference")
    if not all(r.startswith(note["reference"]) for r in refs):
        said.append(f"FAIL  a line's reference does not carry the note's, so "
                    f"a line cannot be traced to the note people quote: "
                    f"{refs}")
    else:
        said.append("ok    each line's reference carries the note's own")

    # And it can be counted in, line by line, which is the point.
    rudo = {"Authorization": f"Bearer {_token(db, people['rudo'])}"}
    counts = {str(ln["id"]): ln["sent"] for ln in note["lines"]}
    got = client.post(f"/api/transfers/notes/{note['id']}/count",
                      headers=rudo, json={"counts": counts})
    if got.status_code != 200:
        said.append(f"FAIL  a three-line note could not be counted in "
                    f"({got.status_code}: {got.text[:140]})")
    else:
        said.append("ok    a three-line note is counted in as one act")
    return said


def report() -> int:
    from fastapi.testclient import TestClient

    db, shop, central, lobengula, product, people = two_shops_and_a_van()
    import app.main as main
    client = TestClient(main.app)

    lines: list[str] = []
    lines += a_matching_count_closes_it(client, db, central, lobengula,
                                        product, people)
    short, note_id = a_short_count_keeps_both_numbers(
        client, db, central, lobengula, product, people)
    lines += short
    lines += settling_moves_the_figure_once(client, db, note_id, product,
                                            central, people)
    lines += settling_is_bounded()
    lines += an_uncounted_line_is_not_nought(client, db, central, lobengula,
                                             product, people)
    lines += a_note_can_hold_many_lines(client, db, central, lobengula,
                                        product, people)

    for line in lines:
        print(line)
    bad = [l for l in lines if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(lines)} checks failed.")
        return 1
    print(f"All {len(lines)} checks passed. A transfer is two claims, and "
          f"both of them survive.")
    return 0


def plant() -> int:
    """Make the count close the line at the figure the note claimed.

    Which is what the product did before any of this: the receiver confirms,
    the sent quantity is recorded as the arrival, and the difference becomes
    the receiving branch's shrinkage weeks later. It looks completely normal
    on screen, which is why it survived.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "services" / "transfer_notes.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace("        counted = int(counts[line.id])",
                         "        counted = int(line.quantity or 0)  # planted",
                         1)
    if broken == src:
        print("FAIL  could not plant: the count is no longer read where this "
              "guard expects it, so plant mode is testing nothing")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run([sys.executable, "-E", str(Path(__file__).resolve())],
                              capture_output=True, text=True,
                              cwd=str(ROOT / "backend"))
        bad = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: the note's own figure was recorded "
              "as the arrival and the disagreement vanished")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
