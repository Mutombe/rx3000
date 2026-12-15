"""Prove that correcting a DISPENSED line moves the stock both ways.

This is the rule that changed, and the one with teeth. `/alter` used to refuse
to change the medicine on a line that had already gone out, with a sentence
telling the counter to reverse the dispensing or capture a new script. The
refusal was right about the danger - the register would stop matching the
shelf - and wrong about the remedy: a counter that has handed over the right
medicine against the wrong line does neither of those things, and keeps a
script that says something untrue.

So the medicine may now change, and the shelf is corrected rather than
protected by a refusal. What has to be true afterwards:

  * the line holds the new medicine,
  * the medicine that was RECORDED as going out is back on the shelf,
  * the medicine that ACTUALLY went out has come off it,
  * both moves are real `StockMovement` rows naming this script, so a stock
    investigation can see why the balance changed,
  * neither move writes anything off - nothing was lost, it was recorded
    against the wrong product,
  * and the script keeps its number.

IT WRITES, AND IT CANNOT TAKE THE WRITE BACK on its own: `alter_script`
commits. It refuses to run against anything but a local sqlite file, says what
it changed, and puts every part of it back by hand at the end.

    cd backend && python -E an_altered_script_corrects_the_shelf.py
"""
import sys

from app.config import settings                                  # noqa: E402

_url = str(getattr(settings, "DATABASE_URL", "") or "")
if "sqlite" not in _url:
    sys.exit("This only runs against a local sqlite database.")

import sqlalchemy as sa                                           # noqa: E402
from app.database import SessionLocal                             # noqa: E402
from app.models import (Dispensing, Prescription,                 # noqa: E402
                        PrescriptionItem, Product, StockMovement,
                        User)
from app.tenancy import set_current_pharmacy                      # noqa: E402
from app.routers.dispensing_extras_router import alter_script     # noqa: E402

set_current_pharmacy(1)
db = SessionLocal()

# A LINE THAT HAS ACTUALLY GONE OUT. That is the whole point: the easy case
# was already covered by `an_altered_line_still_dispenses`, and a probe that
# quietly picks an undispensed line proves the thing that was never broken.
line = rx = None
for cand in (db.query(PrescriptionItem)
               .join(Prescription,
                     Prescription.id == PrescriptionItem.prescription_id)
               .filter(Prescription.pharmacy_id == 1)
               .order_by(PrescriptionItem.id.desc()).limit(400)):
    out = sum((d.quantity or 0) for d in (cand.dispensings or []))
    if out > 0 and cand.product is not None:
        line, rx = cand, db.get(Prescription, cand.prescription_id)
        break
if line is None:
    sys.exit("No dispensed line to test on in this database.")

gone = sum((d.quantity or 0) for d in (line.dispensings or []))
was = line.product
other = (db.query(Product)
           .filter(Product.pharmacy_id == 1, Product.id != was.id,
                   Product.quantity_on_hand.isnot(None))
           .order_by(Product.id).first())
if other is None:
    sys.exit("No second medicine to swap to.")

user = db.query(User).filter(User.pharmacy_id == 1).order_by(User.id).first()
before_was, before_other = (was.quantity_on_hand or 0), (other.quantity_on_hand or 0)
number_before = rx.rx_number
print(f"script {number_before}, line {line.id}: {gone} of {was.name} went out")
print(f"  shelf before: {was.name} {before_was}, {other.name} {before_other}")

alter_script(rx_id=rx.id, item_id=line.id, product_id=other.id,
             quantity=None, dosage_instructions=None, icd10_code=None,
             supply_days=None, remove=False,
             reason="Probe: the counter handed over the other medicine.",
             db=db, user=user, _grant=None)

db.expire_all()
line = db.get(PrescriptionItem, line.id)
was, other = db.get(Product, was.id), db.get(Product, other.id)
rx = db.get(Prescription, rx.id)

ok = True


def check(label: str, got, want) -> None:
    global ok
    good = got == want
    ok = ok and good
    print(f"  {'ok ' if good else 'FAIL'} {label}: {got!r}"
          + ("" if good else f" (expected {want!r})"))


print("after:")
check("the line holds the new medicine", line.product_id, other.id)
check("the recorded medicine is back on the shelf",
      was.quantity_on_hand, before_was + gone)
check("the one that left has come off it",
      other.quantity_on_hand, before_other - gone)
check("the script keeps its number", rx.rx_number, number_before)

# RAW SQL, because a bare `SessionLocal()` writes unstamped rows and the ORM
# read would be scoped past them.
moves = db.execute(sa.text(
    "select product_id, quantity_delta, reason_code from stock_movements "
    " where prescription_id = :rx and reason_code = 'script_altered' "
    " order by id desc limit 2"), {"rx": rx.id}).fetchall()
check("two movements were written, naming this script", len(moves), 2)
check("and they net to nothing",
      sum(m.quantity_delta for m in moves), 0)
from app.services import stock_reasons                            # noqa: E402
check("the reason is a known one that writes nothing off",
      bool(stock_reasons.BY_CODE.get("script_altered"))
      and stock_reasons.BY_CODE["script_altered"].writes_off is False, True)

# PUT IT ALL BACK. `alter_script` committed; nothing here is undone for us.
line.product_id = was.id
was.quantity_on_hand = before_was
other.quantity_on_hand = before_other
db.execute(sa.text("delete from stock_movements where prescription_id = :rx "
                   "and reason_code = 'script_altered'"), {"rx": rx.id})
db.execute(sa.text("delete from script_changes where prescription_item_id = :i "
                   "and reason like 'Probe:%'"), {"i": line.id})
rx.notes = "\n".join(l for l in (rx.notes or "").splitlines()
                     if "Probe: the counter handed over" not in l).strip()
db.commit()
back = db.get(Product, was.id).quantity_on_hand
print(f"undone: the line reads {db.get(PrescriptionItem, line.id).product_id} "
      f"and the shelf reads {back} "
      f"({'right' if back == before_was else 'WRONG'})")

db.close()
sys.exit(0 if ok else 1)
