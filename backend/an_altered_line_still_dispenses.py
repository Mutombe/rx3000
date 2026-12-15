"""Prove a locally swapped line can be corrected and then dispensed.

The console's Alter changes the medicine on a row and the script still holds
the old one until something tells it otherwise. This walks the exact sequence
the Dispense button now performs - `/alter` with the new product, then a
re-read - against the local development database, and checks the three things
that have to be true for the dispensing to go through afterwards:

  * the line holds the new medicine,
  * the change is on the record with a reason and a name,
  * and the script keeps its number.

IT WRITES, AND IT CANNOT TAKE THE WRITE BACK. `alter_script` commits, so a
`rollback()` here reverts nothing - the first version of this probe said
"restored" and had altered a line for good. It refuses to run unless the
configured database is a local sqlite file, names what it changed, and puts it
back by hand afterwards.

    cd backend && python -E an_altered_line_still_dispenses.py
"""
import os
import sys

# Whatever the app itself is configured to use - `rx3000.db` is an older copy
# whose schema is behind the models, and a probe reading the wrong file reports
# a missing column as though the feature were broken.
from app.config import settings                             # noqa: E402
_url = str(getattr(settings, "DATABASE_URL", "") or "")
if "sqlite" not in _url:
    sys.exit("This only runs against a local sqlite database.")

from app.database import SessionLocal                      # noqa: E402
from app.models import (Prescription, PrescriptionItem,    # noqa: E402
                        Product, ScriptChange, User)
from app.tenancy import set_current_pharmacy               # noqa: E402
from app.routers.dispensing_extras_router import alter_script  # noqa: E402

set_current_pharmacy(1)
db = SessionLocal()
# A script with NOTHING DISPENSED on it, because that is the case the console
# is in: the dispenser opened a queued script, changed a medicine on the
# table, and has not pressed Finish yet. A line that has already GONE OUT is
# a different test and has its own probe - `an_altered_script_corrects_the_
# shelf` - because correcting one has to move stock in both directions. It
# used to be refused outright; this comment said so, and said the refusal was
# correct, for as long as it took somebody to read it after the rule changed.
from app.models import Dispensing                           # noqa: E402
gone = {d.prescription_item_id for d in db.query(Dispensing).all()}
rx = line = None
for cand in (db.query(Prescription)
               .filter(Prescription.pharmacy_id == 1,
                       Prescription.status.in_(("active", "pending", "new")))
               .order_by(Prescription.id.desc()).limit(200)):
    rows = db.query(PrescriptionItem).filter(
        PrescriptionItem.prescription_id == cand.id).all()
    fresh = [r for r in rows if r.id not in gone]
    if fresh:
        rx, line = cand, fresh[0]
        break
if not rx:
    sys.exit("No undispensed line to test on in this database.")
items = db.query(PrescriptionItem).filter(
    PrescriptionItem.prescription_id == rx.id).all()
was = db.get(Product, line.product_id)
# Any other stocked medicine will do: this is about the mechanism, not the
# clinical choice.
new = (db.query(Product)
         .filter(Product.pharmacy_id == 1, Product.id != line.product_id,
                 Product.quantity_on_hand > 0)
         .order_by(Product.id).first())
user = db.query(User).filter(User.pharmacy_id == 1).first()

print(f"script   {rx.rx_number}  (id {rx.id}, status {rx.status})")
print(f"line     {line.id}: {was.name}")
print(f"swap to  {new.name}")

# UNSCOPED, because a bare `SessionLocal()` writes rows with no pharmacy stamp
# - see `a-guard-gets-its-own-database` - so a scoped count cannot see the row
# this probe is about to cause. That is the probe's shape, not the product's:
# a real request stamps it.
def _change_count():
    import sqlalchemy as sa
    return db.execute(sa.text(
        "select count(*) from script_changes where prescription_id = :i"),
        {"i": rx.id}).scalar_one()

before_changes = _change_count()
try:
    alter_script(rx.id, item_id=line.id, product_id=new.id,
                 quantity=line.quantity, dosage_instructions=None,
                 icd10_code=None, supply_days=None, remove=False,
                 reason=f"Swapped at the counter for {new.name}",
                 db=db, user=user, _grant=None)
except Exception as exc:                                   # noqa: BLE001
    print(f"REFUSED  {type(exc).__name__}: "
          f"{str(getattr(exc, 'detail', None) or exc)[:120]}")
    db.rollback()
    raise SystemExit(1)

db.expire_all()
after = db.get(PrescriptionItem, line.id)
rx = db.get(Prescription, rx.id)
changes = _change_count()

ok = True
if after.product_id != new.id:
    print(f"FAIL     the line still holds product {after.product_id}")
    ok = False
else:
    print(f"ok       the line now holds {new.name}")
if changes != before_changes + 1:
    print(f"FAIL     {changes - before_changes} change rows written, wanted 1")
    ok = False
else:
    print("ok       the correction is on the record")
if not rx.rx_number:
    print("FAIL     the script lost its number")
    ok = False
else:
    print(f"ok       the script keeps its number, {rx.rx_number}")

# PUT IT BACK BY HAND. `alter_script` has already committed, so this is an
# undo, not a rollback: the line's medicine, the change row, and the sentence
# appended to the script's notes.
import sqlalchemy as sa                                      # noqa: E402
db.rollback()
db.execute(sa.text("update prescription_items set product_id = :p "
                   "where id = :i"), {"p": was.id, "i": line.id})
db.execute(sa.text("delete from script_changes where prescription_id = :i "
                   "and new_value = :n"), {"i": rx.id, "n": new.name})
notes = db.execute(sa.text("select notes from prescriptions where id = :i"),
                   {"i": rx.id}).scalar_one() or ""
db.execute(sa.text("update prescriptions set notes = :n where id = :i"),
           {"n": "\n".join(l for l in notes.splitlines()
                            if f"to {new.name}" not in l).strip(),
            "i": rx.id})
db.commit()
back = db.execute(sa.text("select product_id from prescription_items "
                          "where id = :i"), {"i": line.id}).scalar_one()
print(f"undone   the line reads {back} "
      f"({'right' if back == was.id else 'WRONG - PUT IT BACK BY HAND'})")
raise SystemExit(0 if ok else 1)
