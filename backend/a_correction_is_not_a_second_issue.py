"""Prove the repeats refusal lets a CORRECTION through and still stops a reissue.

The fault reported from the counter:

    COTRIMOXAZOLE: no repeats remaining (0/0). A fresh prescription is
    required.

said to a dispenser who had opened the script through Alter to correct it.
`is_repeat` is true for any line with a dispensing behind it, which is every
script anybody could want to correct, so the rule refused every correction
there is - and on a one-off script, 0 of 0 can never improve, so there was no
way through at all.

This calls the dispense endpoint itself, over HTTP, twice on the same
exhausted line: once as an ordinary dispensing, which must still be refused,
and once as a correction, which must not be. Both halves matter - a fix that
only opens the gate is a fix that removes the rule.

    cd backend && python -E a_correction_is_not_a_second_issue.py
"""
import sys

from app.config import settings                                  # noqa: E402

if "sqlite" not in str(getattr(settings, "DATABASE_URL", "") or ""):
    sys.exit("This only runs against a local sqlite database.")

from fastapi.testclient import TestClient                         # noqa: E402
from app.main import app                                          # noqa: E402
from app.database import SessionLocal                             # noqa: E402
from app.models import Prescription, PrescriptionItem             # noqa: E402
from app.tenancy import set_current_pharmacy                      # noqa: E402

set_current_pharmacy(1)
db = SessionLocal()

# AN EXHAUSTED LINE: something has gone out and no repeat is left. That is
# precisely the state the counter was stuck in.
line = None
for cand in (db.query(PrescriptionItem)
               .join(Prescription,
                     Prescription.id == PrescriptionItem.prescription_id)
               .filter(Prescription.pharmacy_id == 1)
               .order_by(PrescriptionItem.id.desc()).limit(400)):
    if (cand.dispensings and (cand.repeats_used or 0) >= (cand.repeats_allowed or 0)):
        line = cand
        break
if line is None:
    sys.exit("No exhausted line to test on in this database.")
rx = db.get(Prescription, line.prescription_id)
print(f"{rx.rx_number}, line {line.id}: {line.product.name}, "
      f"{line.repeats_used or 0} of {line.repeats_allowed or 0} repeats used")

# WHAT WAS THERE BEFORE, so the writes the passing call makes can be found
# again and taken back.
from app.models import Dispensing, Product, StockMovement              # noqa: E402
import sqlalchemy as _sa                                               # noqa: E402

sold = {d.id for d in db.query(Dispensing)
          .filter(Dispensing.prescription_item_id == line.id).all()}
shelf_before = (db.get(Product, line.product_id).quantity_on_hand or 0)
# AND THE REPEAT COUNT, which a successful dispensing advances. Left behind,
# every run of this probe pushes the line further past its allowance and the
# message it prints changes under it - the first version read "0 of 0" and
# three runs later read "2 of 0".
repeats_before = line.repeats_used or 0
movement_high = db.execute(_sa.text(
    "select coalesce(max(id), 0) from stock_movements")).scalar_one()

client = TestClient(app)
token = client.post("/api/auth/login",
                    json={"username": "admin", "password": "admin123"})
if token.status_code != 200:
    sys.exit(f"Could not sign in: {token.status_code} {token.text[:120]}")
head = {"Authorization": f"Bearer {token.json()['access_token']}"}


def attempt(altering: bool):
    # `send_anyway`, because an EARLIER check - "this script is already at
    # the till" - fires before the repeats rule and would decide both halves
    # of this test for the wrong reason. Answering it is what gets the call
    # down to the rule actually under test.
    body = {"item_ids": [line.id], "payment_method": "cash",
            "send_anyway": True, "pharmacist_initial": "SA",
            "supply": {str(line.id): 1}}
    if altering:
        body["altering"] = True
    r = client.post(f"/api/prescriptions/{rx.id}/dispense", json=body,
                    headers=head)
    return r.status_code, (r.json().get("detail") if r.status_code >= 400
                           else "")


ok = True


def check(label, got, want_in_detail=None, want_not=None):
    global ok
    code, detail = got
    said = "no repeats remaining" in str(detail)
    good = (said is want_in_detail) if want_in_detail is not None else (said is not want_not)
    ok = ok and good
    print(f"  {'ok ' if good else 'FAIL'} {label}: {code} "
          f"{str(detail)[:84]!r}")


print("without `altering` - the rule must still hold:")
check("an ordinary dispensing is still refused", attempt(False),
      want_in_detail=True)
print("with `altering` - a correction must get through:")
check("a correction is not stopped by it", attempt(True),
      want_in_detail=False)

# THE PASSING CALL REALLY DISPENSED, and a probe that leaves a dispensing and
# a sale behind is a probe that changes the thing it measures - the next run
# reads a different line, and the shelf is short by one for good.
import sqlalchemy as sa                                           # noqa: E402

before = set(sold)
db.expire_all()
made = [d for d in db.query(Dispensing)
          .filter(Dispensing.prescription_item_id == line.id).all()
        if d.id not in before]
sale_ids = {d.sale_id for d in made if d.sale_id}
for d in made:
    db.delete(d)
db.flush()
# CHILDREN FIRST, AND THE CHILDREN OF THE LINES BEFORE THE LINES. A sale
# line is pointed at by its batch allocations and by any price agreed for it,
# and sqlite refuses the delete rather than orphaning them.
for sid in sale_ids:
    db.execute(sa.text(
        "delete from batch_allocations where sale_item_id in "
        "(select id from sale_items where sale_id = :s)"), {"s": sid})
    db.execute(sa.text(
        "update price_overrides set sale_item_id = null "
        " where sale_item_id in "
        "(select id from sale_items where sale_id = :s)"), {"s": sid})
    for t in ("sale_tenders", "fiscal_receipts", "reprints", "owed_items",
              "claims", "dispense_attempts"):
        col = "settled_sale_id" if t == "dispense_attempts" else "sale_id"
        db.execute(sa.text(f"delete from {t} where {col} = :s"), {"s": sid})
    db.execute(sa.text("delete from sale_items where sale_id = :s"), {"s": sid})
    db.execute(sa.text("delete from sales where id = :s"), {"s": sid})
db.get(PrescriptionItem, line.id).repeats_used = repeats_before
product = db.get(Product, line.product_id)
if product is not None:
    product.quantity_on_hand = shelf_before
    db.execute(sa.text("delete from stock_movements where product_id = :p "
                       "and id > :since"),
               {"p": product.id, "since": movement_high})
db.commit()
print(f"undone: {len(made)} dispensing(s) and {len(sale_ids)} sale(s) removed, "
      f"the shelf reads {db.get(Product, line.product_id).quantity_on_hand} "
      f"and the line reads {db.get(PrescriptionItem, line.id).repeats_used} "
      f"of {line.repeats_allowed or 0} "
      f"({'right' if db.get(Product, line.product_id).quantity_on_hand == shelf_before else 'WRONG'})")

db.close()
sys.exit(0 if ok else 1)
