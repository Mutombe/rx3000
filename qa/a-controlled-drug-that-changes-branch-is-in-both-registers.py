"""Moving a controlled substance between shops is written in the register.

THE FAULT THIS IS FOR, AND ITS SIZE.

Every other way a schedule 5/6 substance moves writes a line in the
controlled register: dispensing it, receiving a delivery, an adjustment, a
write-off, a return, a compound. Sending one to another branch wrote a
`StockMovement` and nothing else, so the one record an inspector is handed
per shop simply did not know that door existed.

Measured on the live estate before this was fixed: 133 movements of
schedule 5/6 products between Care Xpress branches, 100,349 units, from May
2025 to 30 December 2026, and nought register lines for any of them.

THREE THINGS, AND THEY FAIL DIFFERENTLY.

  The sending shop's register has to lose it. Otherwise a shop's register
  says it still holds morphine that is in another city.

  The receiving shop's register has to gain it, and only what actually
  arrived. A part receipt that booked the whole manifest would put stock in
  the register that is still in the van.

  Each line has to name a shop. A register row with a null branch belongs
  to no register at all - `branch_scope`'s before_flush stamps a homeless
  row with the one branch in force, and transfers run inside
  `every_branch()` where there is none, so the column stays NULL and the
  line is invisible in the one place it was written for. That is the
  failure mode that looks exactly like success from the service's side.

AND A LOW-SCHEDULE PRODUCT MUST NOT BE IN THERE. The register is S5/S6; a
transfer of paracetamol writing a line would turn the book an inspector
reads into a list of everything the group has ever moved.
"""
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
PLANT = "--plant" in sys.argv

BODY = r'''
import os, sys, tempfile, pathlib
db_path = pathlib.Path(tempfile.mkdtemp()) / "guard.db"
os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
sys.path.insert(0, r"BACKEND_PATH")

from app.database import Base, engine, job_session
from app import branch_scope, tenancy
from app.models import (Branch, Pharmacy, Product, RegisterEntry,
                        StockBatch, User)
from app.services import branches

Base.metadata.create_all(bind=engine)
db = job_session()
shop = Pharmacy(name="Guard Pharmacy"); db.add(shop); db.flush()
tenancy.set_current_pharmacy(shop.id)
a = Branch(pharmacy_id=shop.id, name="Alpha", code="ALF", is_default=True)
b = Branch(pharmacy_id=shop.id, name="Beta", code="BET")
db.add_all([a, b]); db.flush()
who = User(pharmacy_id=shop.id, username="guard", password_hash="x",
           full_name="Guard", role="pharmacist", branch_id=a.id)
db.add(who); db.flush()

# One controlled line and one ordinary one, so the guard can tell "writes a
# register line" from "writes a register line for everything".
dd = Product(pharmacy_id=shop.id, name="GUARD MORPHINE", pack_size="10",
             unit_price=10.0, cost_price=5.0, quantity_on_hand=0, schedule=6)
plain = Product(pharmacy_id=shop.id, name="GUARD PARACETAMOL", pack_size="20",
                unit_price=2.0, cost_price=1.0, quantity_on_hand=0, schedule=0)
db.add_all([dd, plain]); db.flush()
for p in (dd, plain):
    db.add(StockBatch(pharmacy_id=shop.id, product_id=p.id, branch_id=a.id,
                      batch_number="B1", quantity_received=100,
                      quantity_remaining=100, status="available"))
db.commit()

wrong = 0
def say(ok, what):
    global wrong
    print(f"  {'OK  ' if ok else ' X  '} {what}")
    if not ok:
        wrong += 1

def lines(product_id, branch_id=None):
    with branch_scope.every_branch():
        q = db.query(RegisterEntry).filter(
            RegisterEntry.product_id == product_id)
        if branch_id is not None:
            q = q.filter(RegisterEntry.branch_id == branch_id)
        return q.all()

# ---------------------------------------------------------------- sending
with branch_scope.every_branch():
    sent = branches.despatch(db, from_branch_id=a.id, to_branch_id=b.id,
                             product_id=dd.id, quantity=40, user_id=who.id)
    branches.despatch(db, from_branch_id=a.id, to_branch_id=b.id,
                      product_id=plain.id, quantity=40, user_id=who.id)

out = lines(dd.id)
say(len(out) == 1,
    f"sending a controlled substance writes one register line (got {len(out)})")
if out:
    e = out[0]
    say(e.quantity_delta == -40,
        f"and it is the shop LOSING 40 (delta {e.quantity_delta})")
    say(e.branch_id == a.id,
        f"written in the SENDING shop's register, not nobody's "
        f"(branch {e.branch_id!r}, wanted {a.id})")
    say(e.entry_type == "transfer_out",
        f"and it says what kind of movement it was ({e.entry_type!r})")
    say("BET" in (e.reference or ""),
        f"and which shop it went to ({e.reference!r})")

say(len(lines(plain.id)) == 0,
    "an unscheduled product stays out of the controlled register")

# -------------------------------------------------------------- receiving
# Half of it arrives first: the register must book the half, not the whole.
with branch_scope.every_branch():
    branches.receive(db, transfer_id=sent.id, user_id=who.id, quantity=25)

landed = [e for e in lines(dd.id) if e.quantity_delta > 0]
say(len(landed) == 1,
    f"a part receipt writes one line at the far end (got {len(landed)})")
if landed:
    e = landed[0]
    say(e.quantity_delta == 25,
        f"for what ARRIVED, not what was sent (delta {e.quantity_delta}, "
        f"25 of 40 arrived)")
    say(e.branch_id == b.id,
        f"in the RECEIVING shop's register (branch {e.branch_id!r}, "
        f"wanted {b.id})")
    say("ALF" in (e.reference or ""),
        f"naming the shop it came from ({e.reference!r})")

with branch_scope.every_branch():
    branches.receive(db, transfer_id=sent.id, user_id=who.id, quantity=15)
landed = [e for e in lines(dd.id) if e.quantity_delta > 0]
say(sum(e.quantity_delta for e in landed) == 40,
    f"and the rest of the van adds up to the whole 40 "
    f"(got {sum(e.quantity_delta for e in landed)})")

# NOBODY'S REGISTER IS NOBODY'S. The one that looks like success.
homeless = [e for e in lines(dd.id) if e.branch_id is None]
say(not homeless,
    f"no register line belongs to no shop ({len(homeless)} homeless)")

if wrong:
    print(f"\nFAIL the register does not account for stock that changed "
          f"branch ({wrong} wrong)")
    raise SystemExit(1)
print("\n  ok: a controlled substance that changes shop leaves one shop's "
      "register and joins the other's")
'''


def main() -> int:
    script = BODY.replace("BACKEND_PATH", str(BACKEND).replace("\\", "\\\\"))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    target = BACKEND / "app" / "services" / "branches.py"
    restore = None

    # Each plant is a way this was, or could quietly become, broken again.
    PLANTS = {
        # How it actually was: the stock moved and the register never heard.
        "silent": ("    _register_the_move(db, product_id=product_id, "
                   "delta=-quantity,",
                   "    _skip_register(db, product_id=product_id, "
                   "delta=-quantity,"),
        # The failure that looks like success from the service's side: the
        # line is written and belongs to no shop.
        "homeless": ("        user_id, reference=said[:60], "
                     "branch_id=branch_id)",
                     "        user_id, reference=said[:60])"),
        # The far end books the whole manifest rather than what arrived, so
        # the receiving register holds stock that is still in the van.
        "whole": ("    _register_the_move(db, product_id=transfer.product_id, "
                  "delta=taking,",
                  "    _register_the_move(db, product_id=transfer.product_id, "
                  "delta=int(transfer.quantity or 0),"),
    }

    if PLANT:
        which = ""
        for arg in sys.argv[1:]:
            if arg != "--plant" and not arg.startswith("-"):
                which = arg
        if which not in PLANTS:
            print(f'PLANT NOT KNOWN: {which!r}. One of {sorted(PLANTS)}')
            return 1
        old, new = PLANTS[which]
        original = target.read_text(encoding="utf-8")
        restore = original
        if original.count(old) != 1:
            print(f"  PLANT STALE: anchor appears "
                  f"{original.count(old)} time(s).")
            return 1
        # `_skip_register` does not exist, which is the point of that plant:
        # the call has to go, so it is replaced by a no-op defined here.
        body = original.replace(old, new, 1)
        if which == "silent":
            body = body.replace(
                "def _register_the_move(",
                "def _skip_register(*a, **k):\n    return None\n\n\n"
                "def _register_the_move(", 1)
        target.write_text(body, encoding="utf-8")

    try:
        done = subprocess.run([sys.executable, "-E", "-"], input=script,
                              capture_output=True, text=True, env=env,
                              cwd=str(BACKEND), timeout=300)
    finally:
        if restore is not None:
            target.write_text(restore, encoding="utf-8")

    out = (done.stdout or "") + (done.stderr or "")
    if PLANT:
        if "SETUP FAILED" in out or (
                "Traceback" in out and "FAIL the register" not in out):
            print("  PLANT INCONCLUSIVE: the run did not reach the register.")
            print(out[-700:])
            return 1
        if done.returncode == 1:
            print("  plant caught:")
            for line in out.strip().splitlines():
                if line.strip().startswith("X"):
                    print(f"    {line.strip()}")
            return 0
        print("  PLANT NOT CAUGHT. Output:")
        print(out)
        return 1

    print(out.rstrip())
    return done.returncode


if __name__ == "__main__":
    raise SystemExit(main())
