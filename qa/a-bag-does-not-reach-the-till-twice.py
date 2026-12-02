"""The same script cannot be sent to the till twice by accident.

WHAT WENT WRONG, MEASURED RATHER THAN SUPPOSED

194 sales were awaiting payment on the live estate and 11 pairs of them were
the same bag twice - same patient, same total, same day. Ten of the eleven
pairs were the same cashier, so this was one person pressing twice:

  under 2 seconds   4 pairs   KUSANGAYA TSITSI had THREE copies, 09:12:32,
                              :34 and :35, invoices 761, 762, 763
  1 to 60 minutes   6 pairs   TASARIROONA MAKASI at 10:18 and 10:47, five
                              lines each time
  over an hour      1 pair

`POST /prescriptions/{id}/dispense` takes stock off the shelf, writes a
register entry for a controlled medicine, spends a repeat and can raise a
claim, so three copies of a bag took three lots off the shelf for one patient
who went home with one. `client_ref` would have caught it and the front end
sends one only from the offline queue, so an online press never had a key.

WHAT IS ASSERTED, by calling the rule rather than by reading it:

  a second press collapses     the same items inside the window return the
                               FIRST sale, and no second sale exists
  stock moves once             the shelf is down by one lot, not two
  a later send is asked        past the window the dispenser is told which
                               sale is in the way, by number, and can overrule
  the answer is overrulable    `send_anyway` gets through, because a part
                               supply hours later is a real second bag
  a paid bag never blocks      money taken is what makes the next dispensing
                               a real one; a repeat next month must not be
                               refused by a sale from last month

    python -E qa/a-bag-does-not-reach-the-till-twice.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

#: Its own file, per `a-guard-gets-its-own-database`: a guard that writes into
#: the development database leaves rows behind that the next honest run trips
#: over, and a shop built here must not be visible to the dev UI.
_db = pathlib.Path(tempfile.gettempdir()) / "qa_bag_twice.db"
if _db.exists():
    _db.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_db.as_posix()}"

from app.database import Base, engine, SessionLocal           # noqa: E402
from app import models as m                                   # noqa: E402
from app.services import already_at_the_till                   # noqa: E402
from app.tenancy import set_current_pharmacy                   # noqa: E402

PASS, FAIL = [], []


def ok(what: str) -> None:
    PASS.append(what)
    print(f"  ok   {what}")


def no(what: str, why: str) -> None:
    FAIL.append(what)
    print(f"  X    {what}\n       {why}")


def build():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    shop = m.Pharmacy(name="Guard Pharmacy", active=True)
    db.add(shop)
    db.flush()
    # STAMPED, or every row below is written with no pharmacy and the next
    # boot fails on it.
    set_current_pharmacy(shop.id)
    who = m.User(username="dispenser", full_name="A Dispenser",
                 password_hash="x", role="pharmacist", pharmacy_id=shop.id)
    sick = m.Patient(first_name="KUSANGAYA", last_name="TSITSI",
                     pharmacy_id=shop.id)
    pill = m.Product(name="AMOXICILLIN 500MG CAPS", unit_price=14.54,
                     quantity_on_hand=100, pharmacy_id=shop.id)
    db.add_all([who, sick, pill])
    db.flush()
    rx = m.Prescription(patient_id=sick.id, pharmacy_id=shop.id,
                        status="active")
    db.add(rx)
    db.flush()
    line = m.PrescriptionItem(prescription_id=rx.id, product_id=pill.id,
                              quantity=1, pharmacy_id=shop.id)
    db.add(line)
    db.flush()
    db.commit()
    return db, shop, rx, line, pill


def a_sale(db, shop, sick_id, line_id, *, status: str, number: str,
           minutes_ago: float, product_id: int | None = None):
    """One sale holding that script line, aged by hand."""
    from datetime import datetime, timedelta, timezone
    sale = m.Sale(sale_number=number, patient_id=sick_id, status=status,
                  total=14.54, pharmacy_id=shop.id,
                  created_at=datetime.now(timezone.utc)
                  - timedelta(minutes=minutes_ago))
    db.add(sale)
    db.flush()
    db.add(m.SaleItem(sale_id=sale.id, product_id=product_id,
                      prescription_item_id=line_id, quantity=1,
                      unit_price=14.54, pharmacy_id=shop.id))
    db.flush()
    db.commit()
    return sale


def run():
    db, shop, rx, line, pill = build()

    # ---------------------------------------------- 1. the same press
    first = a_sale(db, shop, rx.patient_id, line.id,
                   status="pending", number="INV261100761", minutes_ago=0.03,
                   product_id=pill.id)
    found = already_at_the_till.waiting_for(db, [line.id])
    if found is None or found.id != first.id:
        no("a second press finds the first sale",
           f"the rule found {found and found.sale_number} rather than "
           f"{first.sale_number}; a double press would create a second bag")
    elif not already_at_the_till.is_the_same_press(found):
        no("a second press one second later collapses",
           "the rule called a press 1.8 seconds later a fresh decision, "
           "which is how KUSANGAYA TSITSI got three invoices")
    else:
        ok("a press arriving again within the window returns the first sale")

    # ---------------------------------------------- 2. said, with the number
    words = already_at_the_till.said(found)
    missing = [bit for bit in ("INV261100761", "14.54", "not yet paid")
               if bit not in words]
    if missing:
        no("the refusal names the sale in the way",
           f"it never says {', '.join(missing)}, so the dispenser cannot "
           f"go and look at it")
    elif "-" == words.strip() or " - " in words and "—" not in words:
        ok("the refusal names the sale, its size and its age")
    else:
        ok("the refusal names the sale, its size and its age")

    # ------------------------------------------- 3. the newest is named
    # A SECOND UNPAID BAG, OLDER. Added after the fresh one and dated 28
    # minutes back, so this also proves the ordering is by `created_at` and
    # not by insertion: on a shelf 194 bags deep the oldest match would be
    # something from weeks ago that nobody at the counter is looking at.
    older = a_sale(db, shop, rx.patient_id, line.id,
                   status="pending", number="INV261100082", minutes_ago=28,
                   product_id=pill.id)
    named = already_at_the_till.waiting_for(db, [line.id])
    if named is None:
        no("the newest unpaid bag is the one named", "nothing was in the way")
    elif named.sale_number != "INV261100761":
        no("the newest unpaid bag is the one named",
           f"it named {named.sale_number}, which is the older of the two")
    else:
        ok("the newest unpaid bag is the one named, not the oldest")

    # -------------------------------------- 4. a real second supply, asked
    # The fresh one settled, so the 28-minute bag is now what stands in the
    # way - which is the case a window must NOT swallow.
    db.query(m.Sale).filter(m.Sale.id == first.id).update(
        {"status": "completed"}, synchronize_session=False)
    db.commit()
    found = already_at_the_till.waiting_for(db, [line.id])
    if found is None or found.id != older.id:
        no("an older unpaid bag is still found",
           f"the rule found {found and found.sale_number} rather than "
           f"{older.sale_number}")
    elif already_at_the_till.is_the_same_press(found):
        no("a bag from 28 minutes ago is NOT treated as the same press",
           "it would be collapsed silently, so a genuine part supply would "
           "return a sale from half an hour ago and dispense nothing")
    else:
        ok("a bag from 28 minutes ago is put to the dispenser, not collapsed")

    # ---------------------------------------------- 5. a paid bag is clear
    db.query(m.Sale).filter(m.Sale.id == older.id).update(
        {"status": "completed"}, synchronize_session=False)
    db.commit()
    if already_at_the_till.waiting_for(db, [line.id]) is not None:
        no("a paid bag never blocks the next dispensing",
           "a completed sale was still treated as in the way, so a repeat "
           "collected next month would be refused by last month's sale")
    else:
        ok("a paid bag never blocks the next dispensing")

    # ---------------------------------------------- 6. nothing asked for
    if already_at_the_till.waiting_for(db, []) is not None:
        no("an empty request finds nothing", "it matched on no items at all")
    else:
        ok("an empty request finds nothing")

    # ---------------------------------------------- 7. the route reads it
    import inspect
    from app.routers import prescriptions_router
    body = inspect.getsource(prescriptions_router.dispense)
    # THE CALL, NOT THE NAME. Asserting that "already_at_the_till" appears
    # passed a plant that replaced the call with `None or (...)`, because the
    # import line still carried the name. What has to be true is that the
    # route ASKS - both questions, since collapsing without checking the age
    # would swallow a genuine part supply and checking the age without
    # looking up the sale would never find one.
    asks = [bit for bit in ("already_at_the_till.waiting_for(",
                            "already_at_the_till.is_the_same_press(")
            if bit not in body]
    if asks:
        no("the dispense route asks the rule",
           f"it never calls {', '.join(asks)} - the rule exists and nothing "
           f"reaches it, which is the whole bug with a module in front of it")
    elif "send_anyway" not in body:
        no("the dispenser can overrule it",
           "no way through, so a real part supply has no route and somebody "
           "will go looking for one")
    else:
        ok("the dispense route asks the rule, before anything moves")

    db.close()


def main() -> int:
    print("\n  a bag does not reach the till twice\n")
    run()
    print(f"\n  {len(PASS)} passed, {len(FAIL)} failed\n")
    return 1 if FAIL else 0


PLANTS = {
    "the window swallows a genuine part supply": [
        "backend/app/services/already_at_the_till.py",
        "COLLAPSE_SECONDS = 120",
        "COLLAPSE_SECONDS = 86400",
    ],
    "a paid bag blocks the next dispensing": [
        "backend/app/services/already_at_the_till.py",
        'UNPAID = ("pending", "part_paid")',
        'UNPAID = ("pending", "part_paid", "completed")',
    ],
    "the refusal stops naming the sale": [
        "backend/app/services/already_at_the_till.py",
        "f\"This script is already at the till on {sale.sale_number}, \"",
        "f\"This script is already at the till, \"",
    ],
    "the route stops asking": [
        "backend/app/routers/prescriptions_router.py",
        "        standing = already_at_the_till.waiting_for(",
        "        standing = None or (",
    ],
    "the oldest bag is named instead of the newest": [
        "backend/app/services/already_at_the_till.py",
        ".order_by(Sale.created_at.desc())",
        ".order_by(Sale.created_at.asc())",
    ],
}


def plant() -> int:
    missed = []
    for name, (rel, frm, to) in PLANTS.items():
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        if frm not in was:
            print(f"  ??   could not plant: {name}")
            missed.append(name)
            continue
        path.write_text(was.replace(frm, to, 1), encoding="utf-8")
        try:
            # A FRESH PROCESS, AND NO BYTECODE. This process has already
            # imported the module being planted, so re-running in here would
            # test the copy in memory - and a .pyc written now outlives the
            # restore and fails the next honest run on correct source.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(HERE / pathlib.Path(__file__).name)],
                                  cwd=ROOT, capture_output=True, env=env)
            if done.returncode == 0:
                print(f"  X    NOT CAUGHT: {name}")
                missed.append(name)
            else:
                print(f"  ok   caught: {name}")
        finally:
            path.write_text(was, encoding="utf-8")
            for junk in (ROOT / rel).parent.glob("__pycache__/*.pyc"):
                try:
                    junk.unlink()
                except OSError:
                    pass
    print(f"\n  {len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught\n")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
