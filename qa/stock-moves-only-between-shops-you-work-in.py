# -*- coding: utf-8 -*-
"""A branch's stock is that branch's to send, and nothing ever checked.

WHY THIS GUARD EXISTS

`branches_router.create_transfer` runs its work under `every_branch()`, and
that is correct: a transfer crosses two shops by definition, so the caller's
own branch filter has to come off or the source branch reads as holding
nothing.

Taking the filter off is also what hid the hole. Once it is off, nobody asks
whether the caller has any business in the shop the stock is leaving - so
anybody holding `stock.transfer`, which is five of the eight roles, could
despatch any branch's stock to anywhere in the group, and book any branch's
delivery in, from any machine. Nothing on the screen looked wrong, and the
paperwork afterwards named whoever happened to be signed in.

The model's own comment has said so since it was written: "anybody holding
`stock.transfer` could send any branch's stock anywhere, instantly". The fix
that was built for it was an approval THRESHOLD, which ships at zero and so
asks nobody.

WHY IT CAN BE OVERRIDDEN, AND WHY THAT IS NOT A LOOPHOLE

A van is at the door and the person who should raise the note is not in. A
control that stops a real delivery being unloaded is a control that gets
worked around with a borrowed login, which is strictly worse than the thing
it guards - the stock still moves and now the trail is wrong too. So the
refusal is a 428 carrying the step-up prompt: somebody senior authorises it
with their own code, and the note records who.

WHAT IT PROVES, on a scratch database through the real HTTP stack:

  * despatching from a shop you are not placed at is refused;
  * the refusal names the shop and says what to do, rather than only saying no;
  * it is a 428 with the approval header, not a flat 403, so the screen can
    offer the prompt;
  * a senior's authorisation lets it through AND is written onto the note,
    so head office can list every one;
  * counting in a note addressed to a shop you are not placed at is refused;
  * somebody who covers every shop - head office, a distribution hub - passes
    both, which is what makes a hub work with no special case;
  * and the single-product form is closed too, on both sides, because a hole
    left in the quick form is the hole everybody uses.

Run: python qa/stock-moves-only-between-shops-you-work-in.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "stock-moves-only-between-shops.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                      # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.models import (Branch, Pharmacy, Product, StockBatch,     # noqa: E402
                        TransferNote, User)
from app.services import pins, stepup                              # noqa: E402

PASSWORD = "a-password-nobody-guesses-1"
ADMIN_CODE = "4817"


def three_shops():
    """Central holds the stock. Lobengula receives. Avondale is a bystander."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        made = {}
        for code, name in (("CEN", "Central"), ("LOB", "Lobengula"),
                           ("AVD", "Avondale")):
            row = Branch(pharmacy_id=shop.id, code=code, name=name,
                         address=f"{name} Road", city="Harare")
            db.add(row)
            made[code] = row
        db.commit()
        people = {}
        for name, full, role, where, every in (
                ("kundai", "Kundai Deshe", "manager", made["CEN"].id, False),
                ("rudo", "Rudo Mhaka", "cashier", made["LOB"].id, False),
                ("farai", "Farai Ncube", "manager", made["AVD"].id, False),
                ("tapiwa", "Tapiwa Zulu", "admin", None, True)):
            row = User(pharmacy_id=shop.id, username=name, full_name=full,
                       role=role, active=True, branch_id=where,
                       all_branches=every,
                       password_hash=auth.hash_password(PASSWORD))
            db.add(row)
            people[name] = row
        db.commit()
        pins.set_pin(db, people["tapiwa"], ADMIN_CODE)
        product = Product(
            pharmacy_id=shop.id, name="Stopayne Syrup 100ml",
            stock_code="DAT0515", category="medicine", units_per_pack=1,
            cost_price=10.0, unit_price=20.0, quantity_on_hand=200,
            reorder_level=10)
        db.add(product)
        db.commit()
        db.add(StockBatch(pharmacy_id=shop.id, product_id=product.id,
                          branch_id=made["CEN"].id, batch_number="B1",
                          quantity_received=200, quantity_remaining=200,
                          unit_cost=10.0))
        db.commit()
        return (db, {k: v.id for k, v in made.items()}, product.id,
                {k: v.id for k, v in people.items()})


def _head(db, user_id):
    with tenancy.unscoped():
        return {"Authorization": f"Bearer {auth.create_token(db.get(User, user_id), db)}"}


# --------------------------------------------------------------- the checks --

def an_outsider_cannot_send(client, db, shops, product, people) -> list[str]:
    said = []
    # Farai manages Avondale. The stock is at Central.
    got = client.post("/api/transfers/notes", headers=_head(db, people["farai"]),
                      json={"from_branch_id": shops["CEN"],
                            "to_branch_id": shops["LOB"],
                            "lines": [{"product_id": product, "quantity": 5}]})
    if got.status_code in (200, 201):
        said.append("FAIL  a manager at Avondale despatched Central's stock. "
                    "Anybody with stock.transfer can empty any shop in the "
                    "group from anywhere")
        return said
    if got.status_code != 428:
        said.append(f"FAIL  refused with {got.status_code}, expected 428. A "
                    f"flat refusal gives the screen nothing to offer, and "
                    f"the van is still at the door")
    else:
        said.append("ok    despatching from a shop you do not work in is "
                    "refused with 428")
    detail = (got.json() or {}).get("detail", "")
    if "Central" not in detail:
        said.append(f"FAIL  the refusal does not name the shop: {detail[:90]}")
    elif "authorise" not in detail.lower():
        said.append(f"FAIL  the refusal does not say what to do about it: "
                    f"{detail[:90]}")
    else:
        said.append("ok    the refusal names the shop and says what to do")
    if got.headers.get("x-needs-approval") != "1":
        said.append("FAIL  the refusal does not carry X-Needs-Approval, so "
                    "no screen will offer the prompt")
    else:
        said.append("ok    it carries X-Needs-Approval")
    return said


def a_senior_can_authorise_it(client, db, shops, product, people) -> list[str]:
    """And the note records who, which is the whole point of allowing it."""
    said = []
    farai = _head(db, people["farai"])
    with tenancy.unscoped():
        actor = db.get(User, people["farai"])
        grant = stepup.request(db, action_key="transfer.other_branch",
                               actor=actor, approver_id=people["tapiwa"],
                               pin=ADMIN_CODE, context="Van at the door.")
        token = grant.token if hasattr(grant, "token") else grant["token"]

    got = client.post("/api/transfers/notes",
                      headers={**farai, "X-Step-Up": token},
                      json={"from_branch_id": shops["CEN"],
                            "to_branch_id": shops["LOB"],
                            "lines": [{"product_id": product, "quantity": 5}]})
    if got.status_code != 200:
        return said + [f"FAIL  an authorised despatch was still refused "
                       f"({got.status_code}: {got.text[:150]})"]
    said.append("ok    a senior's code lets it through")

    with tenancy.unscoped():
        note = db.get(TransferNote, got.json()["id"])
        if note.authorised_by_id != people["tapiwa"]:
            said.append(f"FAIL  the note does not record who authorised it "
                        f"(got {note.authorised_by_id}). Head office cannot "
                        f"list the overrides, which is the only reason "
                        f"allowing them is defensible")
        else:
            said.append("ok    the note records who authorised it")
    return said


def an_outsider_cannot_count_in(client, db, shops, product, people) -> list[str]:
    said = []
    made = client.post("/api/transfers/notes", headers=_head(db, people["kundai"]),
                       json={"from_branch_id": shops["CEN"],
                             "to_branch_id": shops["LOB"],
                             "lines": [{"product_id": product, "quantity": 6}]})
    note = made.json()
    line_id = note["lines"][0]["id"]

    got = client.post(f"/api/transfers/notes/{note['id']}/count",
                      headers=_head(db, people["farai"]),
                      json={"counts": {str(line_id): 6}})
    if got.status_code in (200, 201):
        said.append("FAIL  a manager at Avondale booked Lobengula's delivery "
                    "in. Stock lands on somebody else's shelf, in their name")
    elif got.status_code != 403:
        said.append(f"FAIL  refused with {got.status_code}, expected 403")
    else:
        said.append("ok    counting in a note addressed elsewhere is refused")
    return said, note, line_id


def the_hub_passes_both(client, db, shops, product, people, note,
                        line_id) -> list[str]:
    """Somebody who covers every shop is how a distribution hub works."""
    said = []
    tapiwa = _head(db, people["tapiwa"])
    got = client.post(f"/api/transfers/notes/{note['id']}/count",
                      headers=tapiwa, json={"counts": {str(line_id): 6}})
    if got.status_code != 200:
        said.append(f"FAIL  somebody who covers every shop could not count a "
                    f"delivery in ({got.status_code}: {got.text[:130]}). A "
                    f"distribution hub cannot work")
    else:
        said.append("ok    somebody who covers every shop can count in")

    out = client.post("/api/transfers/notes", headers=tapiwa,
                      json={"from_branch_id": shops["CEN"],
                            "to_branch_id": shops["AVD"],
                            "lines": [{"product_id": product, "quantity": 2}]})
    if out.status_code != 200:
        said.append(f"FAIL  somebody who covers every shop could not despatch "
                    f"({out.status_code}: {out.text[:130]})")
    else:
        said.append("ok    somebody who covers every shop can despatch")
    return said


def the_quick_form_is_closed_too(client, db, shops, product, people) -> list[str]:
    """A hole left in the single-product form is the hole everybody uses."""
    said = []
    got = client.post("/api/branches/transfers", headers=_head(db, people["farai"]),
                      json={"from_branch_id": shops["CEN"],
                            "to_branch_id": shops["LOB"],
                            "product_id": product, "quantity": 2})
    if got.status_code in (200, 201):
        said.append("FAIL  the single-product form still lets anybody "
                    "despatch any shop's stock")
    else:
        said.append(f"ok    the single-product form refuses it "
                    f"({got.status_code})")
    return said


def report() -> int:
    from fastapi.testclient import TestClient

    db, shops, product, people = three_shops()
    import app.main as main
    client = TestClient(main.app)

    lines: list[str] = []
    lines += an_outsider_cannot_send(client, db, shops, product, people)
    lines += a_senior_can_authorise_it(client, db, shops, product, people)
    refused, note, line_id = an_outsider_cannot_count_in(
        client, db, shops, product, people)
    lines += refused
    lines += the_hub_passes_both(client, db, shops, product, people, note,
                                 line_id)
    lines += the_quick_form_is_closed_too(client, db, shops, product, people)

    for line in lines:
        print(line)
    bad = [l for l in lines if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(lines)} checks failed.")
        return 1
    print(f"All {len(lines)} checks passed. A branch's stock is that "
          f"branch's to send.")
    return 0


def plant() -> int:
    """Let anybody reach any shop, which is where this started."""
    import subprocess

    target = ROOT / "backend" / "app" / "services" / "transfer_notes.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        "    reach = branch_scope.for_user(db, user)\n    return reach is None or int(branch_id) in reach",
        "    return True  # planted", 1)
    if broken == src:
        print("FAIL  could not plant: `may_reach` is no longer shaped the way "
              "this guard expects, so plant mode is testing nothing")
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
        print("ok  planted fault caught: a manager at one shop moved "
              "another shop's stock and nothing objected")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
