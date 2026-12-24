"""A drafted transfer moves no stock; sending it does.

THE FAULT THIS IS FOR. A goods receipt is born `open` and only becomes
`received` when somebody signs it off, so a counter can key half a delivery,
walk away and come back to it. A branch transfer was born `despatched`: the
first line typed took the stock off the shelf, so a van that never left had
already emptied the shop on screen, and there was no way to compose one.

THE TWO HALVES HAVE TO HOLD TOGETHER, which is why one guard checks both. A
draft that quietly moved stock would be the old bug wearing a new status.
A send that did NOT move stock would be worse: a transfer everybody believes
has gone, with the goods still on the sending shelf and both branches
counting them.

AND A DRAFT IS NOT A REQUEST. `requested` already means one branch is asking
another and waiting on them - it sits in somebody's approval queue. A draft
waits on nobody and must not appear there, or every half-typed transfer
becomes a colleague's job.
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
from app.models import (Branch, BranchTransfer, Pharmacy, Product,
                        StockBatch, User)
from app.services import branches

Base.metadata.create_all(bind=engine)
db = job_session()
shop = Pharmacy(name="Guard Pharmacy"); db.add(shop); db.flush()
tenancy.set_current_pharmacy(shop.id)
a = Branch(pharmacy_id=shop.id, name="Alpha", code="A", is_default=True)
b = Branch(pharmacy_id=shop.id, name="Beta", code="B")
db.add_all([a, b]); db.flush()
who = User(pharmacy_id=shop.id, username="guard", password_hash="x",
           full_name="Guard", role="pharmacist", branch_id=a.id)
db.add(who); db.flush()
product = Product(pharmacy_id=shop.id, name="GUARD TABS", pack_size="30",
                  unit_price=10.0, cost_price=5.0, quantity_on_hand=0,
                  schedule=0)
db.add(product); db.flush()
db.add(StockBatch(pharmacy_id=shop.id, product_id=product.id, branch_id=a.id,
                  batch_number="B1", quantity_received=100,
                  quantity_remaining=100, status="available"))
db.commit()

def shelf():
    with branch_scope.every_branch():
        return sum(int(x.quantity_remaining or 0) for x in db.query(StockBatch)
                   .filter(StockBatch.branch_id == a.id).all())

start = shelf()
if start != 100:
    print(f"  SETUP FAILED: Alpha holds {start}, not 100.")
    raise SystemExit(2)

with branch_scope.every_branch():
    draft = branches.despatch(db, from_branch_id=a.id, to_branch_id=b.id,
                              product_id=product.id, quantity=30,
                              user_id=who.id, as_draft=True)
after_draft = shelf()
print(f"  drafted 30: status {draft.status!r}, Alpha holds {after_draft}")

if draft.status != "draft":
    print(f"\n  A DRAFT WAS WRITTEN AS {draft.status!r}.")
    raise SystemExit(1)
if after_draft != start:
    print(f"\n  THE DRAFT TOOK {start - after_draft} UNIT(S) OFF THE SHELF.")
    print("  Nothing has left the building: a transfer being composed must")
    print("  not empty the shop that is composing it.")
    raise SystemExit(1)

# A DRAFT MUST NOT BE IN ANYBODY'S QUEUE.
with branch_scope.every_branch():
    waiting = (db.query(BranchTransfer)
               .filter(BranchTransfer.status == "requested").count())
    mine = branches.drafts_of(db, who.id)
print(f"  approval queue holds {waiting}; the writer's drafts list holds "
      f"{len(mine)}")
if waiting:
    print("\n  A DRAFT LANDED IN THE APPROVAL QUEUE. `requested` means one")
    print("  branch is waiting on another; a draft waits on nobody.")
    raise SystemExit(1)
if len(mine) != 1:
    print(f"\n  THE DRAFTS LIST SHOWS {len(mine)}, NOT 1.")
    raise SystemExit(1)

# AND SENDING IT HAS TO MOVE THE STOCK.
with branch_scope.every_branch():
    kept = dict(from_branch_id=draft.from_branch_id,
                to_branch_id=draft.to_branch_id,
                product_id=draft.product_id, quantity=draft.quantity)
    db.delete(draft); db.flush()
    sent = branches.despatch(db, user_id=who.id, **kept)
after_send = shelf()
print(f"  sent: status {sent.status!r}, Alpha holds {after_send}")
if after_send != start - 30:
    print(f"\n  SENDING MOVED {start - after_send} UNIT(S), NOT 30.")
    print("  A transfer everybody believes has gone, with the goods still on")
    print("  the sending shelf, is worse than no draft at all.")
    raise SystemExit(1)
with branch_scope.every_branch():
    if branches.drafts_of(db, who.id):
        print("\n  THE DRAFT SURVIVED BEING SENT, so it can be sent twice.")
        raise SystemExit(1)
print("\n  ok: a draft moves nothing and waits on nobody; sending it moves 30")
'''


def main() -> int:
    script = BODY.replace("BACKEND_PATH", str(BACKEND).replace("\\", "\\\\"))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    target = BACKEND / "app" / "services" / "branches.py"
    restore = None

    if PLANT:
        # THE PLANT IS THE BEHAVIOUR BEFORE THIS EXISTED: no draft branch, so
        # a draft falls through and despatches, taking the stock with it.
        original = target.read_text(encoding="utf-8")
        restore = original
        start = original.index("    if as_draft:")
        end = original.index("    if as_request or (threshold", start)
        target.write_text(original[:start] + original[end:], encoding="utf-8")

    try:
        done = subprocess.run([sys.executable, "-E", "-"], input=script,
                              capture_output=True, text=True, env=env,
                              cwd=str(BACKEND), timeout=300)
    finally:
        if restore is not None:
            target.write_text(restore, encoding="utf-8")

    out = (done.stdout or "") + (done.stderr or "")
    if PLANT:
        if "SETUP FAILED" in out or ("Traceback" in out and "OFF THE SHELF" not in out):
            print("  PLANT INCONCLUSIVE: the run did not reach the shelf.")
            print(out[-600:])
            return 1
        if done.returncode == 1:
            print("  plant caught: without the draft branch, composing a "
                  "transfer empties the shop.")
            for line in out.strip().splitlines()[-4:]:
                print(f"    {line.strip()}")
            return 0
        print("  PLANT NOT CAUGHT. Output:")
        print(out)
        return 1

    print(out.rstrip())
    return done.returncode


if __name__ == "__main__":
    raise SystemExit(main())
