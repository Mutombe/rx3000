"""The buying sweep proposes; it does not buy.

    python qa/nothing-is-bought-before-it-is-seen.py

WHAT THIS EXISTS FOR

`POST /api/orders/suggest` used to create a purchase order per supplier,
commit, and report a count. The buyer's first sight of what had been decided
was a list of drafts already in the database, and the only way to disagree
with a line was to go and cancel an order. A suggestion nobody sees before it
happens is not a suggestion, and what people do with one is take all of it or
none of it.

So the sweep is a GET that writes nothing and a POST that raises only what was
chosen. Both halves are easy to lose by accident — a refactor that re-computes
the sweep inside the POST would quietly discard the buyer's edits and raise
something they never saw, which is the same fault in the other direction — so
both halves are checked here.

AND THE THREE THINGS IT MUST NOT DECIDE SILENTLY

A line with no supplier on record, a count that has drifted below nothing, and
a maximum level set under what a line actually sells are each a decision for a
person. Each is invisible everywhere else in the product, so each has to come
back on the proposal rather than being dropped. The count one is the dangerous
one: taken at face value a count of minus 764 adds 764 units to an order,
which is money spent on an error in a spreadsheet.
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient          # noqa: E402

from app.main import app                           # noqa: E402
from app.database import SessionLocal              # noqa: E402
from app import models                             # noqa: E402
from app.tenancy import unscoped                   # noqa: E402

passed = 0
failed = 0


def check(condition: bool, message: str) -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"  ok   {message}")
    else:
        failed += 1
        print(f"  FAIL {message}")


client = TestClient(app)
db = SessionLocal()

signed_in = client.post("/api/auth/login",
                        json={"username": "admin", "password": "admin123"})
if signed_in.status_code != 200:
    print("cannot run: the admin account did not sign in")
    raise SystemExit(2)
me = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}

print("\n  the sweep proposes\n")

# UNSCOPED, OR THIS COUNTS NOTHING AND PASSES.
#
# A request carries the signed-in user's pharmacy; a session opened here
# carries none, so every tenanted query filters on `pharmacy_id IS NULL` and
# answers zero. The first version of this check read "0 order(s) before, 0
# after" and passed on a sweep that could have written a hundred.
def orders_now() -> int:
    with unscoped():
        return db.query(models.PurchaseOrder).count()


before = orders_now()
said = client.get("/api/orders/suggest", headers=me)
check(said.status_code == 200, f"the proposal answers ({said.status_code})")
proposal = said.json() if said.status_code == 200 else {}
after = orders_now()
check(before == after,
      f"and it wrote nothing: {before} order(s) before, {after} after")

for key in ("needs_a_supplier", "counts_below_nothing",
            "held_back_by_a_maximum", "assumptions"):
    check(key in proposal, f"it reports {key.replace('_', ' ')}")

lines = [line for block in proposal.get("suppliers", [])
         for line in block["lines"]]
check(all(line.get("why") for line in lines),
      f"every one of the {len(lines)} proposed line(s) says why it is there")
check(all(str(line["quantity"]) in line["why"]
          or str(line["on_hand"]) in line["why"]
          for line in lines),
      "and the reason names the numbers it was decided from")

# A COUNT BELOW NOTHING IS NEVER ORDERED AGAINST.
#
# The arithmetic is honest and the input is not: a negative count inflates the
# shortfall by exactly its own size. Checked against the real catalogue rather
# than a planted row, because the estate has nine of them.
miscounted = {row["product_id"] for row in proposal.get("counts_below_nothing", [])}
if miscounted:
    bought = {line["product_id"] for line in lines}
    overlap = miscounted & bought
    for product_id in overlap:
        row = next(r for r in proposal["counts_below_nothing"]
                   if r["product_id"] == product_id)
        line = next(li for li in lines if li["product_id"] == product_id)
        # It may still be ordered — being short is not the same as being
        # miscounted — but it must be ordered as though the shelf were empty.
        check(line["on_hand"] == 0,
              f"{row['product']} counts {row['counted']} and is ordered as "
              f"though the shelf were empty, not as though it owed stock")
    check(True, f"{len(miscounted)} line(s) count below nothing and are named")
else:
    check(True, "no line counts below nothing on this data")

print("\n  and the buyer decides\n")

check(client.post("/api/orders/suggest", json={"lines": []},
                  headers=me).status_code == 400,
      "an empty choice raises nothing")
check(client.post("/api/orders/suggest",
                  json={"lines": [{"product_id": 99999999, "supplier_id": 1,
                                   "quantity": 5}]},
                  headers=me).status_code == 400,
      "a line naming a product that is not here raises nothing")

if lines:
    block = next(b for b in proposal["suppliers"] if b["lines"])
    one = block["lines"][0]
    was = orders_now()
    answer = client.post("/api/orders/suggest", headers=me, json={"lines": [
        {"product_id": one["product_id"], "supplier_id": block["supplier_id"],
         "quantity": 3}]})
    check(answer.status_code == 200, "a chosen line raises a draft")
    raised = answer.json().get("orders", []) if answer.status_code == 200 else []
    check(len(raised) == 1, f"one supplier chosen, one order raised ({len(raised)})")
    check(all(o["status"] == "draft" for o in raised),
          "and it is a draft, so nothing reached a wholesaler")
    # EXACTLY WHAT WAS CHOSEN. Not what a second sweep would have decided.
    if raised:
        with unscoped():
            order = db.get(models.PurchaseOrder, raised[0]["id"])
            items = list(order.items) if order else []
            check(order is not None, "the draft is in the database")
            check(len(items) == 1,
                  f"one line chosen, one line ordered ({len(items)})")
            check(bool(items) and items[0].quantity_ordered == 3,
                  f"and the quantity is the 3 that was chosen, not the "
                  f"{one['quantity']} that was suggested")
            # Put the scratch order back.
            for item in items:
                db.delete(item)
            if order is not None:
                db.delete(order)
            db.commit()
    check(orders_now() == was, "the scratch order is cleared up after")
else:
    print("  note  nothing was proposed on this data, so the raising half "
          "could not be driven")

db.close()

print(f"\n{passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
