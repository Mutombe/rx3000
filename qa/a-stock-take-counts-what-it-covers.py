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
    #: `pack_size` IS A LABEL AND `units_per_pack` IS THE FIGURE.
    #:
    #: `pack_size` is VARCHAR off the supplier's catalogue - "21s", "1000s" -
    #: and the integer the product counts packs by is `units_per_pack`. The
    #: worksheet called int() on the label, which raises, and the counting
    #: form called Number() on it, which is NaN - so the packs field would
    #: silently never have appeared. Both are set here, and set to DIFFERENT
    #: values, so a reader that goes back to the label is caught rather than
    #: quietly agreeing.
    db.add(Product(id=1, pharmacy_id=1, name="AMOXICILLIN 500MG",
                   category_id=1, category="medicine", active=True,
                   pack_size="30s", units_per_pack=30,
                   cost_price=15.0, bin_location="52"))
    db.add(Product(id=2, pharmacy_id=1, name="PARACETAMOL 500MG",
                   category_id=1, category="medicine", active=True,
                   pack_size="20s", units_per_pack=20,
                   cost_price=4.0, bin_location="52"))
    db.add(Product(id=3, pharmacy_id=1, name="LIP BALM", category_id=2,
                   category="front_shop", active=True, pack_size="each",
                   units_per_pack=1, cost_price=2.0, bin_location="7"))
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
    db.add(StockBatch(id=3, pharmacy_id=1, product_id=2, branch_id=1,
                      batch_number="P1000", expiry_date=later,
                      quantity_received=50, quantity_remaining=50,
                      unit_cost=4.0))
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

    #: THE PACK FIGURE THE SCREEN COUNTS IN. The console offers a packs box
    #: beside the loose box and multiplies by this; read off the VARCHAR
    #: label instead it is 1, the packs box never appears, and somebody
    #: counting three boxes of thirty types 3 and takes 87 units off a
    #: shelf.
    packs = {r["name"]: r.get("per_pack") for r in start["rows"]}
    if packs.get("AMOXICILLIN 500MG") != 30:
        out.append(f"a 30-unit pack is reported as "
                   f"{packs.get('AMOXICILLIN 500MG')} per pack, so the "
                   f"counting screen cannot offer a packs box and whole "
                   f"boxes are counted as single units")
    if packs.get("PARACETAMOL 500MG") != 20:
        out.append(f"a 20-unit pack is reported as "
                   f"{packs.get('PARACETAMOL 500MG')} per pack")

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

    #: AND THE SHELF IS WALKED AGAIN PROPERLY. Step 4 left the breakdown 37
    #: short on purpose, to prove the gap is reported; a count closed in that
    #: state must fall back to a product-level posting, and this guard is
    #: about what happens when the boxes DO account for the count.
    count_line(1, CountIn(
        product_id=1, counted=97,
        batches=[
            CountedBatch(batch_number="A2291", counted=60),
            CountedBatch(batch_number="B5510", counted=30, expiry_date=later),
            CountedBatch(batch_number="Z0001", counted=7, expiry_date=soon),
        ]), db=db, user=user, acting=user, _may=None)

    #: A PRICE FOUND WHILE COUNTING, WHICH RIDES THE COMMIT.
    #:
    #: A count is the one occasion anybody reads every label on a shelf. It
    #: must NOT change what the till charges before the count is signed off
    #: - a till charging one figure while the sheet in somebody's hand says
    #: another is worse than a stale price.
    from app.routers.stocktake_router import PriceIn, propose_price
    propose_price(1, PriceIn(product_id=1, cost_price=18.5,
                             unit_price=29.0),
                  db=db, user=user, acting=user, _may=None)
    pending = db.get(Product, 1)
    if float(pending.cost_price) != 15.0:
        out.append(f"proposing a cost changed it to {pending.cost_price} "
                   f"straight away. A count that moves the till's prices "
                   f"before it is committed is a count nobody has agreed to.")

    #: AND IT CANNOT BE HUNG ON A LINE NOBODY HAS COUNTED, because the
    #: proposal lives on the count's line and there is no line until then.
    from fastapi import HTTPException as _Refused
    try:
        propose_price(1, PriceIn(product_id=3, cost_price=9.0),
                      db=db, user=user, acting=user, _may=None)
        out.append("a price was proposed against a product nobody has "
                   "counted, so it would be applied by a count that never "
                   "looked at it")
    except _Refused:
        pass

    # 6. A COUNT WITH A LINE STILL BLANK DOES NOT CLOSE. An uncounted line
    #    keeps its old figure while the count claims the shelf was checked.
    line_one = (db.query(StockTakeLine)
                .filter(StockTakeLine.stock_take_id == 1,
                        StockTakeLine.product_id == 1).one())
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

    #: COUNTED 40, AND ONLY 25 OF IT BROKEN DOWN. An ordinary half-done
    #: breakdown: somebody read one carton and did not finish. The boxes do
    #: NOT account for the total, so closing must fall back to a
    #: product-level posting rather than treat 25 as the whole shelf.
    count_line(1, CountIn(
        product_id=2, counted=40,
        batches=[CountedBatch(batch_number="P1000", counted=25)]),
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

    # 9. AND THE BOXES MOVED, NOT JUST THE TOTAL.
    #
    # The whole reason to count box by box is the expiry on the carton. A
    # close that posts one product-level movement throws that away at the
    # moment it matters: the shelf total is right and every batch behind it
    # is still wrong, so the short-dated stock the count FOUND is invisible
    # again the next morning.
    db.expire_all()
    batches = {b.batch_number: b for b in db.query(StockBatch)
               .filter(StockBatch.product_id == 1)}
    if "A2291" not in batches or int(batches["A2291"].quantity_remaining) != 60:
        out.append(f"batch A2291 holds "
                   f"{batches.get('A2291') and batches['A2291'].quantity_remaining}"
                   f", not the 60 that were counted on it")
    if "B5510" not in batches or int(batches["B5510"].quantity_remaining) != 30:
        out.append(f"batch B5510 holds "
                   f"{batches.get('B5510') and batches['B5510'].quantity_remaining}"
                   f", not the 30 that were counted")
    found = batches.get("Z0001")
    if found is None:
        out.append("the carton nobody had booked in was not created, so a "
                   "box on the shelf is still absent from the record")
    else:
        if int(found.quantity_remaining) != 7:
            out.append(f"the found carton holds {found.quantity_remaining}, "
                       f"not 7")
        # THE DATE OFF THE CARTON, which is the point of the exercise. An
        # over-count used to be booked in as a batch with NO expiry at all -
        # stock that appears never to go out of date.
        if found.expiry_date != soon:
            out.append(f"the found carton expires {found.expiry_date}, not "
                       f"the {soon} that was read off it. A batch with no "
                       f"expiry is stock that appears never to go out of "
                       f"date, which is the opposite of what counting by "
                       f"box is for.")
    #: AND THE HALF-DONE BREAKDOWN WAS NOT TREATED AS THE WHOLE SHELF.
    #: 40 was counted and 25 of it broken down; acting on the 25 would set
    #: the shelf to 25 and lose fifteen units nobody said were missing.
    partial = branch_svc.on_hand(db, 2, 1)
    if partial != 40:
        out.append(f"a line counted 40 with only 25 of it broken down "
                   f"settled at {partial}. A breakdown that does not add up "
                   f"to the count is somebody half way through reading a "
                   f"shelf, not a statement that the rest is gone.")

    #: AND THE PRICE LANDED WHEN THE COUNT DID.
    db.expire_all()
    priced = db.get(Product, 1)
    if float(priced.cost_price) != 18.5:
        out.append(f"after committing the count the cost is "
                   f"{priced.cost_price}, not the 18.50 that was found "
                   f"while counting - so a correction made with the box in "
                   f"somebody's hand was thrown away at the commit")
    if float(priced.unit_price or 0) != 29.0:
        out.append(f"the selling price is {priced.unit_price}, not 29.00")
    #: THE COUNT'S OWN FIGURES ARE NOT REVALUED BY IT. The variance was
    #: valued at the cost captured when the line was counted; a reprice that
    #: reached back would change the report the count was signed off on.
    #: PER UNIT, not per pack. `cost_price` is a pack figure - 15.00 for a
    #: box of thirty - and the variance is counted in units, so the line is
    #: valued at 0.50. Repricing the pack to 18.50 would make that 0.6167;
    #: the line keeps what it was counted at.
    if round(float(line_one.unit_cost or 0), 4) != 0.5:
        out.append(f"the counted line is now valued at {line_one.unit_cost}, "
                   f"not the 0.50 a unit it was counted at - a reprice must "
                   f"not retrospectively revalue a count somebody has signed")

    shelf = branch_svc.on_hand(db, 1, 1)
    if shelf != 97:
        out.append(f"after posting the boxes the shelf holds {shelf}, not "
                   f"the 97 that were counted - the batches and the total "
                   f"disagree, which is two answers to one question")
    db.close()
    return out


PLANTS = [
    (ROUTER, "        if line.new_cost_price is not None or line.new_unit_price is not None:",
     "        if False:",
     "a price found while counting is dropped at the commit",
     "thrown away at the commit"),
    (ROUTER, "    line.new_cost_price = (None if body.cost_price is None",
     "    product.cost_price = body.cost_price\n"
     "    line.new_cost_price = (None if body.cost_price is None",
     "proposing a price changes the till at once",
     "straight away"),
    (ROUTER, "        if boxed[\"rows\"] and boxed[\"gap\"] == 0:",
     "        if False:",
     "the counted boxes stop being posted at all",
     "was not created"),
    (ROUTER, "            expiry_date=box.expiry_date,",
     "            expiry_date=None,",
     "a found carton is booked in with no expiry",
     "never to go out of date"),
    (ROUTER, "        if boxed[\"rows\"] and boxed[\"gap\"] == 0:",
     "        if boxed[\"rows\"]:",
     "a partial breakdown is posted as if it were the whole shelf",
     "half way through reading a shelf"),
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
