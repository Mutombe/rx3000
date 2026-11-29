"""RECEIVING A DELIVERY PUTS THE STOCK ON THE SHELF.

Asked for directly: "make sure recieving stock and script altering works now".

Script altering has its own check next door
(`a-dispensed-line-can-still-be-corrected.py`). This is the other half, and
it walks the whole counter path rather than calling one endpoint:

    open a receipt against a supplier
      -> add a line for a real product, with packs, a batch and an expiry
        -> sign the delivery off
          -> and the stock is on hand, in a batch, with that expiry

WHY THE WHOLE WALK AND NOT THE LAST CALL. See
`a-fixture-that-sets-the-end-state-proves-nothing`: four green guards once
sat over a feature that could not fire, because each one pre-built the state
the product never reached. A receipt that only ever exists because the test
inserted it proves the closing call works and nothing else. Every step here
goes through HTTP exactly as the receiving screen does, so a 500 anywhere on
the path is a failure of this check.

AND IT ASSERTS THE STOCK MOVED. "The call returned 200" is not "the delivery
is on the shelf" - the count on hand before and after is the only thing a
dispenser cares about, so that is what is measured.

Run:   python -E qa/receiving-stock-actually-puts-it-on-the-shelf.py
Plant: --plant makes the sign-off not move stock, which is the failure that
       looks completely fine on screen.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "receiving-stock-guard.db"
if SCRATCH.exists():
    try:
        SCRATCH.unlink()
    except OSError:
        pass
# A GUARD GETS ITS OWN DATABASE, set before the app is imported.
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import Branch, Pharmacy, Product, User         # noqa: E402

PASSWORD = "rx5000guard"
PLANTING = "--plant" in sys.argv
said: list[str] = []


def ok(m: str) -> None:
    said.append("ok    " + m)


def fail(m: str) -> None:
    said.append("FAIL  " + m)


def a_shop():
    """One pharmacy, one branch, one boss, one product with nothing on hand."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.flush()
        tenancy.set_current_pharmacy(shop.id)
        branch = Branch(name="Main", code="MAIN", pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        boss = User(pharmacy_id=shop.id, username="boss", role="admin",
                    full_name="The Boss", active=True, all_branches=True,
                    password_hash=auth.hash_password(PASSWORD))
        panado = Product(pharmacy_id=shop.id, name="PANADOL 500MG 1000S",
                         category="medicine", units_per_pack=1000,
                         cost_price=7.0, unit_price=12.5,
                         quantity_on_hand=0)
        db.add_all([boss, panado])
        db.flush()
        # job_session() DOES NOT COMMIT. Every write above vanishes at the
        # close without this, and each step still prints success.
        db.commit()
        return db, boss.id, branch.id, panado.id


def on_hand(db, product_id: int) -> float:
    from sqlalchemy import text
    with tenancy.unscoped():
        got = db.execute(
            text("SELECT COALESCE(SUM(quantity_remaining), 0) FROM stock_batches "
                 "WHERE product_id = :p"), {"p": product_id}).scalar()
    return float(got or 0)


def walk(client, db, boss_id, branch_id, product_id):
    # Minted the way the sibling guard next door does it, rather than posting
    # a form: this check is about receiving stock, and a sign-in that changes
    # shape would otherwise fail it for the wrong reason.
    with tenancy.unscoped():
        head = {"Authorization":
                f"Bearer {auth.create_token(db.get(User, boss_id), db)}"}
    ok("a manager is signed in")

    before = on_hand(db, product_id)

    # ---- 1. open the delivery -----------------------------------------
    made = client.post("/api/goods-receipts", headers=head, json={
        "supplier_name": "Zimbabwe Pharmaceuticals",
        "invoice_number": "INV-88213",
        "delivery_note": "DN-5512",
        "branch_id": branch_id,
    })
    if made.status_code != 200:
        fail(f"opening a delivery refused: {made.status_code} "
             f"{made.text[:200]}")
        return
    receipt = (made.json().get("receipt") or {})
    receipt_id = receipt.get("id")
    if not receipt_id:
        fail(f"a delivery was opened but carries no id: {made.text[:200]}")
        return
    ok("a delivery can be opened against a supplier")

    # ---- 2. put a line on it ------------------------------------------
    expires = (date.today() + timedelta(days=400)).isoformat()
    line = client.post(f"/api/goods-receipts/{receipt_id}/lines",
                       headers=head, json={
                           "product_id": product_id,
                           "packs": 3,
                           "batch_number": "B-7741",
                           "expiry_date": expires,
                           "cost_price": 7.25,
                       })
    if line.status_code != 200:
        fail(f"adding a line refused: {line.status_code} {line.text[:200]}")
        return
    ok("a line can be added for a product, with a batch and an expiry")

    # ---- 3. sign it off ------------------------------------------------
    signed = client.post(f"/api/goods-receipts/{receipt_id}/sign-off",
                         headers=head, json={})
    if signed.status_code != 200:
        signed = client.post(f"/api/goods-receipts/{receipt_id}/close",
                             headers=head, json={})
    if signed.status_code != 200:
        fail(f"signing the delivery off refused: {signed.status_code} "
             f"{signed.text[:200]}")
        return
    ok("the delivery can be signed off")

    # ---- 4. AND THE STOCK IS ACTUALLY THERE ----------------------------
    db.expire_all()
    after = on_hand(db, product_id)
    moved = after - before
    want = 3 * 1000          # three packs of a thousand
    if moved <= 0:
        fail(f"the delivery was signed off and nothing reached the shelf: "
             f"{before:g} on hand before, {after:g} after")
        return
    ok(f"the stock reached the shelf: {before:g} before, {after:g} after")
    if abs(moved - want) > 0.01:
        fail(f"three packs of 1,000 arrived as {moved:g} units, not {want}")
    else:
        ok("and it arrived as three packs of a thousand, not three units")

    # ---- 5. in a batch that knows when it expires -----------------------
    from sqlalchemy import text
    with tenancy.unscoped():
        row = db.execute(
            text("SELECT batch_number, expiry_date FROM stock_batches "
                 "WHERE product_id = :p ORDER BY id DESC LIMIT 1"),
            {"p": product_id}).first()
    if not row:
        fail("no batch row was written for the delivery")
    else:
        if (row[0] or "").strip() != "B-7741":
            fail(f"the batch number came through as {row[0]!r}")
        else:
            ok("the batch number is on the stock it arrived as")
        if not row[1]:
            fail("the batch has no expiry date, so nothing can warn on it")
        else:
            ok("and the expiry date came with it")


def plant() -> int:
    """Stop the sign-off moving stock, and re-check in a fresh process."""
    # WHERE THE STOCK ACTUALLY MOVES, which is not where it looks like it
    # does: `grv.close` only sets a status, and the shelf is written when the
    # LINE is filed. Planting the sign-off would have proved nothing, and
    # finding that out is most of the value of planting at all.
    target = ROOT / "backend" / "app" / "services" / "receiving.py"
    was = target.read_text(encoding="utf-8")
    good = "        made = helpers.receive_stock_batch("
    if good not in was:
        print("PLANT COULD NOT BE SET: the batch write in "
              "receiving.add_line has changed shape.")
        return 2
    hurt = was.replace(good, "        packs = 0  # PLANTED\n" + good, 1)
    target.write_text(hurt, encoding="utf-8")
    try:
        env = dict(os.environ)
        # The planted module is cached and would outlive the restore.
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env,
                              cwd=str(ROOT))
        print(((done.stdout or "") + (done.stderr or "")).strip())
        if done.returncode == 0:
            print("\nPLANT NOT NOTICED: the sign-off was stopped from "
                  "writing stock and every check still passed.")
            return 1
        print("\nPlant noticed.")
        return 0
    finally:
        target.write_text(was, encoding="utf-8")


def report() -> int:
    from fastapi.testclient import TestClient
    import app.main as main

    db, boss_id, branch_id, product_id = a_shop()
    client = TestClient(main.app)
    walk(client, db, boss_id, branch_id, product_id)
    for line in said:
        print(line)
    bad = [l for l in said if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(said)} checks failed.")
        return 1
    print(f"All {len(said)} checks passed: a delivery can be opened, lined, "
          f"signed for, and the stock is on the shelf afterwards.")
    return 0


if __name__ == "__main__":
    raise SystemExit(plant() if PLANTING else report())
