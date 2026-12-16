# -*- coding: utf-8 -*-
"""A count opens, counts in packs and boxes, reconciles and closes.

The whole job end to end, because every piece of it had shipped and none of
it had ever been done: four counts were opened at this pharmacy and ONE line
was ever counted.

What this walks:
  * a count over a department covers that department
  * a count typed as packs plus loose arrives as units
  * the boxes are recorded, matched to batches the system holds, and a box
    the system has never heard of is kept as a finding rather than dropped
  * the batches are reconciled against the total and the gap is said
  * the worksheet knows what is counted, what is left and what disagreed
  * closing posts the variance and the shelf becomes what was counted

Run: python qa/a-stock-take-counts-what-it-covers.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROUTER = ROOT / "backend" / "app" / "routers" / "stocktake_router.py"
SERVICE = ROOT / "backend" / "app" / "services" / "stocktake.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-stock-take-counts.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from app import tenancy                                     # noqa: E402
    from app.database import Base, engine, SessionLocal         # noqa: E402
    from app.models import (Branch, Pharmacy, Product,          # noqa: E402
                            StockBatch, StockCategory, StockTake,
                            StockTakeLine, User)
    from app.routers.stocktake_router import (CountedBatch,     # noqa: E402
                                              CountIn, count_line,
                                              worksheet)
    from app.services import branches as branch_svc             # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="ONE", name="Branch one"))
    db.add(StockCategory(id=1, pharmacy_id=1, name="DISPENSARY", code="DIS"))
    db.add(StockCategory(id=2, pharmacy_id=1, name="COSMETICS", code="COS"))
    db.flush()
    user = User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard", role="pharmacist",
                password_hash="x", active=True)
    db.add(user)
    #: A PACK OF THIRTY, because the whole point of two boxes is a shelf that
    #: holds whole packs and a few loose.
    db.add(Product(id=1, pharmacy_id=1, name="AMOXICILLIN 500MG",
                   category_id=1, category="medicine", active=True,
                   pack_size=30, cost_price=15.0, bin_location="52"))
    db.add(Product(id=2, pharmacy_id=1, name="PARACETAMOL 500MG",
                   category_id=1, category="medicine", active=True,
                   pack_size=20, cost_price=4.0, bin_location="52"))
    db.add(Product(id=3, pharmacy_id=1, name="LIP BALM", category_id=2,
                   category="front_shop", active=True, pack_size=1,
                   cost_price=2.0, bin_location="7"))
    db.flush()
    soon = date.today() + timedelta(days=20)
    later = date.today() + timedelta(days=400)
    db.add(StockBatch(id=1, pharmacy_id=1, product_id=1, branch_id=1,
                      batch_number="A2291", expiry_date=soon,
                      quantity_received=60, quantity_remaining=60,
                      unit_cost=15.0))
    db.add(StockBatch(id=2, pharmacy_id=1, product_id=1, branch_id=1,
                      batch_number="B5510", expiry_date=later,
                      quantity_received=30, quantity_remaining=30,
                      unit_cost=15.0))
    take = StockTake(id=1, pharmacy_id=1, branch_id=1, reference="ST000001",
                     status="open", scope_category="DISPENSARY",
                     created_at=datetime.utcnow(), created_by_id=1)
    db.add(take)
    db.commit()

    out: list[str] = []

    # 1. THE SCOPE. A department count covers the department, not the shop.
    start = worksheet(1, show="all", db=db, _user=user)
    if start["standing"]["in_scope"] != 2:
        out.append(f"a DISPENSARY count covers "
                   f"{start['standing']['in_scope']} products, not 2. The "
                   f"department picker offered names no product matched, so "
                   f"every count opened over nothing.")
    if start["standing"]["counted"] != 0:
        out.append("a count that has just opened says lines are counted")

    # 2. PACKS PLUS LOOSE. The shelf holds three whole boxes of thirty and
    #    seven loose, which is 97 - and 97 is what has to arrive, because
    #    units are the only figure the shelf understands.
    said = count_line(1, CountIn(
        product_id=1, counted=97, note="three boxes and seven loose",
        batches=[
            CountedBatch(batch_number="A2291", counted=60),
            # The expiry printed on this one differs from the file; the
            # carton is the primary record.
            CountedBatch(batch_number="B5510", counted=30,
                         expiry_date=later),
            # A BOX NOBODY BOOKED IN. The most useful thing a count turns
            # up, and the thing a batch model that could only point at known
            # batches would silently drop.
            CountedBatch(batch_number="Z0001", counted=7, expiry_date=soon),
        ]), db=db, user=user, acting=user, _may=None)

    if said["counted"] != 97:
        out.append(f"the shelf was counted as {said['counted']}, not 97")
    if said["expected"] != 90:
        out.append(f"the system was said to hold {said['expected']}, not 90")
    if said["variance"] != 7:
        out.append(f"the difference came out as {said['variance']}, not 7")

    boxes = said["batches"]
    if boxes["rows"] != 3:
        out.append(f"{boxes['rows']} boxes were recorded, not 3")
    if boxes["counted"] != 97:
        out.append(f"the boxes add up to {boxes['counted']}, not 97")
    if boxes["gap"] != 0:
        out.append(f"boxes that account for the count are reported as "
                   f"{boxes['gap']} out")
    if boxes["unrecorded_units"] != 7:
        out.append(f"{boxes['unrecorded_units']} units are reported as not "
                   f"on file, not 7 - a carton no delivery recorded is the "
                   f"most useful thing a count finds and it has been lost")
    if boxes["short_dated_units"] != 67:
        out.append(f"{boxes['short_dated_units']} units are reported short "
                   f"dated, not 67 - an expiry found with somebody holding "
                   f"the box is the finding a count exists for")

    # 3. A KNOWN BATCH IS MATCHED BY THE NUMBER ON THE CARTON, not left as a
    #    stranger because nobody passed an id.
    from app.models import StockTakeBatch
    rows = {b.batch_number: b for b in db.query(StockTakeBatch)}
    if rows.get("A2291") is None or rows["A2291"].stock_batch_id != 1:
        out.append("a batch typed off the carton was not matched to the one "
                   "on file, so a known box is reported as a finding")
    if rows.get("A2291") is not None and rows["A2291"].expected != 60:
        out.append(f"the matched batch expected "
                   f"{rows['A2291'].expected}, not 60")
    if rows.get("Z0001") is not None and rows["Z0001"].stock_batch_id is not None:
        out.append("a box the system has never heard of was matched to one "
                   "it has")

    # 4. THE GAP IS SAID. Two answers to "how many were on the shelf" is a
    #    fault, not a figure to be picked between.
    again = count_line(1, CountIn(
        product_id=1, counted=97,
        batches=[CountedBatch(batch_number="A2291", counted=60)]),
        db=db, user=user, acting=user, _may=None)
    if again["batches"]["gap"] != -37:
        out.append(f"a count whose boxes fall 37 short reports a gap of "
                   f"{again['batches']['gap']}")
    if "left off" not in (again["batches"]["says"] or ""):
        out.append(f"the gap is not said in words: "
                   f"{again['batches']['says']!r}")
    if again["batches"]["rows"] != 1:
        out.append(f"recounting left {again['batches']['rows']} boxes - a "
                   f"second walk is the truth about the shelf, not an "
                   f"addition to the first")

    # 5. THE WORKSHEET KNOWS WHERE THE COUNT HAS GOT TO.
    mid = worksheet(1, show="left", db=db, _user=user)
    if mid["standing"]["counted"] != 1 or mid["standing"]["left"] != 1:
        out.append(f"after one line the count says "
                   f"{mid['standing']['counted']} counted and "
                   f"{mid['standing']['left']} left")
    if [r["name"] for r in mid["rows"]] != ["PARACETAMOL 500MG"]:
        out.append(f"'left to count' lists {[r['name'] for r in mid['rows']]}"
                   f" - a filter that does not narrow is not a filter")
    off = worksheet(1, show="variance", db=db, _user=user)
    if [r["name"] for r in off["rows"]] != ["AMOXICILLIN 500MG"]:
        out.append(f"'disagreed' lists {[r['name'] for r in off['rows']]}")
    found = worksheet(1, q="paracet", show="all", db=db, _user=user)
    if [r["name"] for r in found["rows"]] != ["PARACETAMOL 500MG"]:
        out.append("searching the worksheet does not find a product by name")

    # 6. A COUNT WITH A LINE STILL BLANK DOES NOT CLOSE. An uncounted line
    #    keeps its old figure while the count claims the shelf was checked.
    from app.routers.stocktake_router import close_take
    from fastapi import HTTPException
    try:
        close_take(1, db=db, user=user, acting=user, x_step_up="")
        out.append("a count with a line still blank closed anyway, so an "
                   "unchecked shelf is recorded as checked")
    except HTTPException as refused:
        if "not been counted" not in str(refused.detail):
            out.append(f"a half-done count was refused for the wrong "
                       f"reason: {refused.detail}")

    count_line(1, CountIn(product_id=2, counted=40),
               db=db, user=user, acting=user, _may=None)

    # 7. CLOSING DEMANDS A SECOND CREDENTIAL. It is the largest single
    #    adjustment anybody in the building can make.
    try:
        close_take(1, db=db, user=user, acting=user, x_step_up="")
        out.append("a count closed and posted every variance on one login")
    except HTTPException as asked:
        if asked.status_code != 428:
            out.append(f"closing was refused with {asked.status_code}, not a "
                       f"request for a code")

    # 8. CLOSING POSTS IT, and the shelf becomes what was counted.
    #: A SECOND PERSON, because closing cannot be self-approved: it posts
    #: every variance at once and is the largest single adjustment anybody in
    #: the building can make. Asserted by using one, not by trusting it.
    from app.auth import hash_password
    from app.services import stepup
    manager = User(id=2, pharmacy_id=1, branch_id=1, username="themanager",
                   full_name="The Manager", role="manager",
                   password_hash=hash_password("a-guard-password"),
                   active=True)
    db.add(manager)
    db.commit()
    grant = stepup.request(db, action_key="stocktake.close", actor=user,
                           approver_username="themanager",
                           password="a-guard-password")
    before = branch_svc.on_hand(db, 1, 1)
    if before != 90:
        out.append(f"the shelf held {before} before closing, not 90")
    close_take(1, db=db, user=user, acting=user, x_step_up=grant.token)
    after = branch_svc.on_hand(db, 1, 1)
    if after != 97:
        out.append(f"after closing the shelf holds {after}, not the 97 that "
                   f"were counted - a count that does not move the stock is "
                   f"a count nobody needed to do")
    shut = db.query(StockTake).get(1)
    if shut.status != "closed":
        out.append(f"the count is {shut.status} after being closed")
    db.close()
    return out


PLANTS = [
    (ROUTER, "    if body.batches is not None:",
     "    if False:", "the boxes stop being recorded",
     "boxes were recorded"),
    (ROUTER, "            if b.batch_number:\n"
             "                known.setdefault(b.batch_number.strip().upper(), b)",
     "            pass",
     "a carton number stops matching a batch on file",
     "was not matched"),
    (SERVICE, "    gap = counted - int(line.counted or 0)",
     "    gap = 0", "the gap between the boxes and the total is hidden",
     "reports a gap of"),
    (ROUTER, "            StockTakeBatch.stock_take_line_id == line.id).all():",
     "            StockTakeBatch.stock_take_line_id == -1).all():",
     "a recount adds to the boxes instead of replacing them",
     "a second walk is the truth"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: a count covers its department, takes packs and boxes, "
              "reconciles them, and closing moves the stock.")
    raise SystemExit(1 if problems else 0)
