"""An early-refill warning counts only a dispensing that stands.

WHAT WAS WRONG.

    "most of the things that appear in the 'Settle' modals before the
    'Pay&Dispense' modal, assumes that the the previous claim or dispensing for
    the same patient had succeeded so it throws this at us even through we
    didnt manage to dispense, sometimes because the claim was rejected because
    of not having a fingerprint, i understand thats not its problem but it
    doesnt have to assume , it should know"

It can know. A `Dispensing` row is written when the medicine is bagged -
BEFORE the claim is sent, and before anybody knows whether the sale will hold.
`refill_timing` counted every such row, so an attempt that came apart
afterwards was read as thirty days of medicine in the patient's hands, and the
next try at the same script was met with a warning about itself: "last
dispensed 0 days ago... 30 days of the last supply unaccounted for", three
times over on a three-line script.

Two facts already on the record say the medicine did not stay with the
patient, and both were being ignored:

  * `Dispensing.reversed_at` - what the counter writes when a bag comes back;
  * the sale being `void` or `credited`, which is this product's one spelling
    of a cancelled sale and what a dispenser does when a claim will not go.

WHAT IS NOT USED, and why. `collected_at` would be the better test - a bag on
the will-call shelf is not medicine anybody is taking - and it is written by
NOTHING in the live dispensing path. Only the importer and the seed set it, so
requiring it would silence every genuine refill warning in the product. It is
left alone until something fills it.

WHAT IS GUARDED, by building rows and reading the answer rather than by
reading the source:

  1. a completed sale WARNS - the check still does its job
  2. a VOIDED sale is silent
  3. a CREDITED sale is silent - both statuses mean cancelled, and filtering
     on one of them silently keeps the other
  4. a REVERSED dispensing is silent
  5. a dispensing with NO sale behind it still WARNS - a ward issue or an
     import is not a cancelled sale, and an inner join here would have
     dropped every one of them

Run: python -E qa/a-refill-warning-counts-only-what-was-handed-over.py [--plant]
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import warnings as _w
from datetime import datetime

_w.filterwarnings("ignore")

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(os.environ.get("RX_GUARD_DB") or (
    pathlib.Path(tempfile.gettempdir()) / "rx-refill.db"))
SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, SessionLocal, engine                # noqa: E402
from app import migrate                                            # noqa: E402
from app.models import (Dispensing, Patient, Prescription,          # noqa: E402
                        PrescriptionItem, Product, Sale, User)
from app.services import refill_timing                             # noqa: E402

wrong: list[str] = []

#: Only these two are medicine the patient actually has. Named as a set so a
#: new case has to be put on one side or the other on purpose.
SHOULD_WARN = {"a completed sale", "a dispensing with no sale behind it"}

CASES = (
    ("a completed sale", {"status": "completed"}),
    ("a voided sale", {"status": "void"}),
    ("a credited sale", {"status": "credited"}),
    ("a reversed dispensing", {"status": "completed", "reversed_": True}),
    ("a dispensing with no sale behind it", {"status": None}),
)


def check():
    Base.metadata.create_all(bind=engine)
    migrate.run_migrations(engine)
    db = SessionLocal()
    user = User(username="guard", password_hash="x", full_name="Guard",
                role="pharmacist")
    product = Product(name="AMOXYCLAV 1G TABS", schedule=2)
    patient = Patient(first_name="Farayi", last_name="Manyika")
    db.add_all([user, product, patient])
    db.commit()

    made = [0]

    def an_attempt(status, reversed_=False):
        made[0] += 1
        rx = Prescription(patient_id=patient.id, rx_number=f"RX{made[0]}")
        db.add(rx)
        db.flush()
        item = PrescriptionItem(prescription_id=rx.id, product_id=product.id,
                               quantity=30, supply_days=30)
        db.add(item)
        db.flush()
        sale = None
        if status:
            sale = Sale(sale_number=f"S{made[0]}", total=10, status=status)
            db.add(sale)
            db.flush()
        db.add(Dispensing(
            prescription_item_id=item.id, quantity=30,
            dispensed_by_id=user.id, sale_id=(sale.id if sale else None),
            dispensed_at=datetime.utcnow(),
            reversed_at=datetime.utcnow() if reversed_ else None))
        db.commit()

    for label, how in CASES:
        db.query(Dispensing).delete()
        db.query(Sale).delete()
        db.commit()
        an_attempt(**how)
        warned = bool(refill_timing.check(db, patient, [product]))
        want = label in SHOULD_WARN
        if warned == want:
            continue
        if warned:
            wrong.append(
                f"{label} still raises an early-refill warning. The medicine "
                f"did not stay with the patient, so the next try at the same "
                f"script is warned about itself - \"last dispensed 0 days "
                f"ago\" on a script that was never handed over.")
        else:
            wrong.append(
                f"{label} raises NO early-refill warning, and it is medicine "
                f"the patient has. This check exists to catch a controlled "
                f"medicine being collected twice; silencing it here gives "
                f"that away to make a different case tidier.")
    db.close()


def plant() -> int:
    """Count every dispensing again, as the query did until today."""
    target = ROOT / "backend/app/services/refill_timing.py"
    was = target.read_text(encoding="utf-8", newline="")
    good = "Dispensing.reversed_at.is_(None),"
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it removes has moved:")
        print("  " + good)
        return 1
    try:
        target.write_text(was.replace(good, ""), encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                 "RX_GUARD_DB": str(SCRATCH.with_name("rx-refill-p.db"))})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - a reversed dispensing counted as "
                  "medicine in the patient's hands and this guard passed:")
            print((done.stdout or done.stderr or "")[-700:])
            return 1
        print("plant caught:")
        for line in (done.stdout or "").splitlines():
            if line.strip().startswith("a reversed"):
                print("  " + line.strip()[:150])
                break
        return 0
    finally:
        target.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    check()
    if wrong:
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with what counts as a "
              f"previous supply\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   a refill warning counts a dispensing that stands, and not an "
          "attempt that came apart")
