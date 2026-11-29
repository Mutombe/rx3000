"""A whole delivery, booked in over HTTP the way the screen books one in.

WHY THIS EXISTS, AND WHAT IT WOULD HAVE CAUGHT.

Receiving stock was completely broken in production and nothing said so. The
add-line handler returned `product.schedule_code` and `receiving.add_line`
read and wrote the same name - and `schedule_code` is NOT A COLUMN on
`Product`. The schedule is stored as an integer ordinal; the letter is derived
from it by `schedule_policy.code_for`, which is what every other caller in the
codebase does.

So every single line added to a goods receipt raised AttributeError, became a
500, and reached the counter as:

    "Something went wrong at our end. Quote 11470714 to whoever looks after
     this system and they can see exactly what it was."

Reported from the dispensary on 26 November 2026, with the question that
should not have needed asking: "are you sure stock receiving functionality is
perfectly created and functional, have you tested it end to end".

It had not been. There were unit tests over `receiving.py`'s arithmetic and
there was no test that called the endpoint, so a name that exists nowhere sat
in two files and every test stayed green. That is the specific gap this
closes: the arithmetic was never the risk.

A SECOND FAULT ON THE SAME SCREEN, also checked here. The schedule dropdown
offered GSL, P, PP, S1, S2, S3 and S4 - South African schedule numbers - under
a comment claiming they were "the schedules a Zimbabwean pharmacy actually
files against". Zimbabwe classifies by MCAZ letter category: HR, P, PIM, PP,
PP10, DD, SR. So a dispenser was being offered another country's
classification, and the two lists share the letters P and PP while disagreeing
about what PP means. The categories now come from the jurisdiction pack, and
this guard asserts the server offers the real ones.

THE REFUSALS MATTER AS MUCH AS THE SUCCESSES:

  - a letter this jurisdiction does not have must NOT be stored. "S3" from an
    old screen, a stale bookmark or a typed value must leave the schedule
    alone and say so, not write a number no screen can render
  - a schedule the catalogue ALREADY holds must not be overwritten from a
    delivery note, because a keying slip must never be able to unschedule a
    controlled medicine. This is the one that carries legal weight
  - and the schedule that IS stored must be the ordinal the rest of the
    product reads, since `>= 3` decides prescribable and `>= 5` decides
    whether identity is checked. Storing the letter, or the wrong ordinal,
    silently changes whether a medicine can be handed over

Run: python -E qa/a-delivery-can-actually-be-booked-in.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "receive-e2e-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (Branch, Pharmacy, Product,             # noqa: E402
                        Supplier, User)

PASSWORD = "rx5000guard"


def a_shop_with_a_supplier_and_two_medicines():
    """One medicine the catalogue has placed, one it has not.

    The pair is the whole point: the rule is "fill a silence, never overwrite
    an answer", and a fixture with only one of them can only check half of it.
    """
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        db.add(Branch(pharmacy_id=shop.id, code="CEN", name="Central",
                      address="Central Avenue", city="Harare"))
        boss = User(pharmacy_id=shop.id, username="tapiwa",
                    full_name="Tapiwa Zulu", role="admin", active=True,
                    all_branches=True,
                    password_hash=auth.hash_password(PASSWORD))
        db.add(boss)
        supplier = Supplier(pharmacy_id=shop.id, name="Zimpharm Distributors")
        db.add(supplier)
        db.commit()

        # Schedule 0 is "the catalogue has not said", which is what a line
        # arriving with a category on the invoice is meant to fill in.
        unplaced = Product(pharmacy_id=shop.id, name="DAPAGLIFLOZIN 10MG 30S",
                           category="medicine", units_per_pack=30, schedule=0,
                           cost_price=10.85, unit_price=16.0, quantity_on_hand=0)
        # Schedule 6 is DD, a dangerous drug. A delivery note must not be able
        # to move this one.
        placed = Product(pharmacy_id=shop.id, name="PETHIDINE 100MG/2ML",
                         category="medicine", units_per_pack=10, schedule=6,
                         cost_price=4.0, unit_price=9.0, quantity_on_hand=0)
        db.add_all([unplaced, placed])
        db.commit()
        return db, boss.id, supplier.id, unplaced.id, placed.id


def _head(db, user_id):
    with tenancy.unscoped():
        return {"Authorization":
                f"Bearer {auth.create_token(db.get(User, user_id), db)}"}


def _schedule_of(db, product_id) -> int:
    with tenancy.unscoped():
        db.expire_all()
        return db.get(Product, product_id).schedule or 0


# --------------------------------------------------------------- the walk --

def walk(client, db, boss_id, supplier_id, unplaced_id, placed_id):
    said: list[str] = []
    boss = _head(db, boss_id)

    def ok(line):
        said.append("ok    " + line)

    def fail(line):
        said.append("FAIL  " + line)

    # ---- 1. the categories the screen is offered ------------------------
    r = client.get("/api/jurisdiction", headers=boss)
    if r.status_code != 200:
        fail(f"/api/jurisdiction answered {r.status_code}, so no screen can "
             f"ask what this country classifies by")
        return said
    offered = {o["code"] for o in (r.json().get("schedule_options") or [])}
    want = {"HR", "P", "PCM", "PIM", "PP", "PP10", "DD"}
    missing = want - offered
    if missing:
        fail(f"the categories on offer are {sorted(offered)}, missing "
             f"{sorted(missing)} - a dispensary cannot file against a "
             f"category the screen does not list")
    else:
        ok(f"the screen is offered this country's own categories: "
           f"{', '.join(sorted(offered))}")
    # The specific drift that was live: South African schedule numbers.
    south_african = offered & {"GSL", "S1", "S2", "S3", "S4", "S5", "S6"}
    if south_african:
        fail(f"{sorted(south_african)} is offered, which is South African "
             f"classification and does not exist in Zimbabwean law")
    else:
        ok("no South African schedule number is offered as a category")

    # ---- 2. open a receipt ----------------------------------------------
    r = client.post("/api/goods-receipts", headers=boss,
                    json={"supplier_id": supplier_id,
                          "delivery_note": "ZD-88119"})
    if r.status_code not in (200, 201):
        fail(f"opening a goods receipt answered {r.status_code}: "
             f"{r.text[:160]}")
        return said
    receipt_id = (r.json().get("receipt") or {}).get("id") or r.json().get("id")
    if not receipt_id:
        fail(f"a receipt was opened but its id is not in the answer: "
             f"{r.text[:160]}")
        return said
    ok("a delivery with no purchase order behind it opens a goods receipt")

    # ---- 3. THE HEADLINE: a line goes on ---------------------------------
    r = client.post(f"/api/goods-receipts/{receipt_id}/lines", headers=boss,
                    json={"product_id": unplaced_id, "packs": 100,
                          "pack_cost": 10.85, "batch_number": "B-4471",
                          "schedule": "PP"})
    if r.status_code != 200:
        fail(f"adding a line answered {r.status_code}: {r.text[:200]}. This "
             f"is the fault that reached the counter - every delivery line "
             f"500'd and stock could not be booked in at all.")
        return said
    body = r.json()
    ok("a line goes onto a delivery without a 500")

    if (body.get("product") or {}).get("schedule_code") != "PP":
        fail(f"the line came back saying the schedule is "
             f"{(body.get('product') or {}).get('schedule_code')!r} rather "
             f"than 'PP', so the screen cannot show what was filed")
    else:
        ok("the answer names the category in this country's letters")

    # ---- 4. the silence was filled, with an ORDINAL ----------------------
    stored = _schedule_of(db, unplaced_id)
    if stored < 3:
        fail(f"the catalogue was silent and a PP delivery left it at "
             f"{stored}, which is below the prescription line - the medicine "
             f"is sellable by anybody")
    elif stored >= 5:
        fail(f"a PP delivery stored {stored}, at or above the tier that "
             f"demands identity verification - stricter than the law, which "
             f"blocks a legitimate hand-over")
    else:
        ok(f"a silent catalogue took the invoice's category: stored as "
           f"{stored}, which reads as prescribable and not as controlled")

    # ---- 5. THE ONE WITH LEGAL WEIGHT: no overwrite ----------------------
    before = _schedule_of(db, placed_id)
    r = client.post(f"/api/goods-receipts/{receipt_id}/lines", headers=boss,
                    json={"product_id": placed_id, "packs": 5,
                          "pack_cost": 4.0, "schedule": "HR"})
    after = _schedule_of(db, placed_id)
    if r.status_code != 200:
        fail(f"a second line answered {r.status_code}: {r.text[:160]}")
    elif after != before:
        fail(f"a delivery note marked 'HR' moved a dangerous drug from "
             f"{before} to {after}. A keying slip can unschedule a controlled "
             f"medicine, which is the fault this rule exists to prevent.")
    else:
        ok(f"a delivery note cannot overwrite a schedule the catalogue "
           f"already holds: the dangerous drug stayed at {before}")
        # AND IT IS STILL NAMED. This medicine was classified before the
        # letter column existed, so its letter is blank and the category has
        # to be resolved from the rank. It is the case that breaks if anyone
        # reads the column raw - which is most of the catalogue, and it fails
        # silently, as a category that is simply not there.
        said_code = (r.json().get("product") or {}).get("schedule_code")
        if said_code != "DD":
            fail(f"a medicine classified before the letter column existed "
                 f"came back as {said_code!r} rather than 'DD'. Its letter is "
                 f"blank and nothing derived it from the rank, so every "
                 f"medicine already on file reads as having no category.")
        else:
            ok("a medicine with no stored letter is still named from its "
               "rank: DD")

    # ---- 6. a category this country does not have ------------------------
    r = client.post(f"/api/goods-receipts/{receipt_id}/lines", headers=boss,
                    json={"product_id": unplaced_id, "packs": 1,
                          "pack_cost": 10.85, "schedule": "S3"})
    if r.status_code != 200:
        fail(f"a line carrying an unknown category answered {r.status_code} "
             f"rather than being accepted and the category declined: "
             f"{r.text[:160]}")
    else:
        says = " ".join(r.json().get("says") or [])
        if "S3" not in says:
            fail("a category this jurisdiction does not have was accepted in "
                 "silence - the dispenser is not told their choice was "
                 "ignored, so they believe the medicine is filed")
        else:
            ok("a category this country does not use is declined, in words")

    # ---- 6b. PCM, the category that shares a rank with P -----------------
    #
    # The one the ordinal cannot express. PCM is exactly as strict as P, so
    # it stores rank 1 and is told apart by the letter - and if the letter is
    # not written down, a complementary medicine is filed as an ordinary
    # pharmacy medicine and the dispenser's choice is silently lost.
    with tenancy.unscoped():
        db.expire_all()
        fresh = Product(pharmacy_id=db.get(Product, unplaced_id).pharmacy_id,
                        name="MORINGA 500MG 60S", category="medicine",
                        units_per_pack=60, schedule=0, cost_price=3.0,
                        unit_price=7.5, quantity_on_hand=0)
        db.add(fresh)
        db.commit()
        pcm_id = fresh.id
    r = client.post(f"/api/goods-receipts/{receipt_id}/lines", headers=boss,
                    json={"product_id": pcm_id, "packs": 12,
                          "pack_cost": 3.0, "schedule": "PCM"})
    if r.status_code != 200:
        fail(f"a PCM line answered {r.status_code}: {r.text[:160]}")
    else:
        back = (r.json().get("product") or {}).get("schedule_code")
        with tenancy.unscoped():
            db.expire_all()
            row = db.get(Product, pcm_id)
            rank, letter = row.schedule or 0, (row.schedule_code or "")
        if back != "PCM" or letter != "PCM":
            fail(f"a complementary medicine was filed as {back!r} with "
                 f"{letter!r} on the record - PCM is indistinguishable from "
                 f"an ordinary pharmacy medicine, which is the whole reason "
                 f"the letter is stored separately")
        elif rank != 1:
            fail(f"PCM stored rank {rank} rather than 1. It is exactly as "
                 f"strict as P, and a different rank changes whether a "
                 f"prescription is demanded for it.")
        else:
            ok("PCM is filed as PCM at P's rank: same strictness, its own "
               "identity")

    # ---- 7. and it signs off ---------------------------------------------
    r = client.post(f"/api/goods-receipts/{receipt_id}/sign-off", headers=boss,
                    json={"force": True, "invoice_number": "ZD-88119",
                          "invoice_total": 1105.0})
    if r.status_code != 200:
        fail(f"signing for the delivery answered {r.status_code}: "
             f"{r.text[:200]}")
    else:
        ok("the delivery is signed for and the receipt closes")

    # ---- 8. the stock actually moved -------------------------------------
    with tenancy.unscoped():
        db.expire_all()
        on_hand = db.get(Product, unplaced_id).quantity_on_hand or 0
    if on_hand <= 0:
        fail(f"the delivery signed off and on-hand is {on_hand} - the whole "
             f"point of booking in stock is that the stock is there")
    else:
        ok(f"the stock is on the shelf afterwards: {on_hand} units")

    return said


def report() -> int:
    from fastapi.testclient import TestClient
    import app.main as main

    db, boss_id, supplier_id, unplaced_id, placed_id = \
        a_shop_with_a_supplier_and_two_medicines()
    client = TestClient(main.app)
    lines = walk(client, db, boss_id, supplier_id, unplaced_id, placed_id)
    for line in lines:
        print(line)
    bad = [l for l in lines if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(lines)} checks failed.")
        return 1
    print(f"All {len(lines)} checks passed: a delivery goes in, onto the "
          f"shelf, and shut over HTTP.")
    return 0


def plant() -> int:
    """Put the fault back exactly as it was in production.

    `product.schedule_code` is not a column, so reading it raises
    AttributeError and the line 500s. This is not an invented fault: it is the
    live one, restored, so the guard is measured against the thing it was
    written for rather than against a convenient substitute.

    A FRESH PROCESS, because this one has already imported the router, and
    with bytecode writing off so the planted module does not outlive the
    restore - `a-plant-must-not-write-bytecode`.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "routers" / "stock_router.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        '"schedule_code": _schedule_policy.code_of(product)},',
        # Reading the category straight off the row instead of
        # resolving it. This WAS an AttributeError and a 500; now that
        # the column is real it is quieter and worse - it returns blank
        # for every medicine filed before the column existed, so the
        # category disappears off the whole catalogue without an error.
        '"schedule_code": product.schedule_code},', 1)
    if broken == src:
        print("FAIL  could not plant: the schedule_code line in the add-line "
              "handler is no longer shaped the way this guard expects, so "
              "plant mode tests nothing")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: the category read straight off "
              "the row, which renders blank for every medicine filed "
              "before the column existed")
        return 0
    print("FAIL  the planted fault went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
