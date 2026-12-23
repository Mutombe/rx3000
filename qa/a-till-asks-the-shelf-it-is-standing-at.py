"""The till, the dispensary and the inventory page answer about one shelf.

THE BUG. The till worked out its branch as `body.branch_id or
default_branch(db).id` - which never consulted the person scanning. The
screen sends no branch, so every till in the group asked `default_branch`,
the row flagged `is_default`, which at this group is Central Avenue. A
pharmacist stood at the Kwekwe counter holding 120 capsules and was told
"This branch has none of that in stock", while the inventory page in the
next tab said 120, because the inventory page asked which shop she was in.

IT WAS THE THIRD TIME THE SAME QUESTION WAS ANSWERED A DIFFERENT WAY. Stock
takes had already been bitten - seven counts opened over Central Avenue by
people standing in Chinamano, then invisible to them - and fixed there, in
that one router. `standing_branch` existed. `_branch_of` existed, twice,
with different bodies. So this guard does not check the till: it checks that
every pipe gives the SAME answer, because a lone screen that is right is
what the last two fixes produced.

RUN, NOT READ. A pharmacy with two branches is built on SQLite, stock is put
on the second branch's shelf only, and each pipe is asked in turn about a
person placed there.
"""
import io
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
PLANT = "--plant" in sys.argv

BODY = r'''
import os, sys, tempfile, pathlib
db_path = pathlib.Path(tempfile.mkdtemp()) / "standing.db"
os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
sys.path.insert(0, r"BACKEND_PATH")

from app.database import Base, engine, job_session
from app import branch_scope, tenancy
from app.models import Branch, Pharmacy, Product, StockBatch, User
from app.services import branches as bsvc

Base.metadata.create_all(bind=engine)
db = job_session()
shop = Pharmacy(name="Two Shop Pharmacy"); db.add(shop); db.flush()
tenancy.set_current_pharmacy(shop.id)

# THE DEFAULT IS THE OTHER ONE, which is the whole point.
head = Branch(pharmacy_id=shop.id, name="Head Office", code="HO",
              is_default=True)
far = Branch(pharmacy_id=shop.id, name="Far Shop", code="FAR")
db.add_all([head, far]); db.flush()

who = User(pharmacy_id=shop.id, username="counter", password_hash="x",
           full_name="Counter Person", role="pharmacist", branch_id=far.id)
db.add(who); db.flush()

product = Product(pharmacy_id=shop.id, name="STANDING TABS 30S",
                  pack_size="30", unit_price=10.0, cost_price=5.0,
                  quantity_on_hand=0, schedule=0)
db.add(product); db.flush()

# Stock at the FAR shop only. None at the default.
db.add(StockBatch(pharmacy_id=shop.id, product_id=product.id,
                  branch_id=far.id, batch_number="GUARD-1",
                  quantity_remaining=120,
                  quantity_received=120, status="available"))
db.commit()

branch_scope.set_visible_branches(branch_scope.for_user(db, who))

answers = {}
answers["standing_at"] = bsvc.standing_at(db, who, None)

from app.routers import scan_router, stock_router, dispensing_router

# THE TILL THROUGH ITS OWN FRONT DOOR. Calling `_product_brief` with a
# branch worked out HERE tests nothing about the till: the branch is
# exactly what the till gets wrong, and handing it the right one is a
# fixture that sets the end state. `resolve` is the route the counter
# calls, and it works the branch out itself at the line that was broken.
product.barcodes = product.barcodes if hasattr(product, "barcodes") else None
product.barcode = "5012345678900"
db.commit()
scanned = scan_router.resolve(
    scan_router.ScanIn(code="5012345678900", context="pos", source="typed"),
    db=db, user=who)
brief = scanned.get("product") or {}
answers["till (scan)"] = brief.get("quantity_on_hand")
answers["till warnings"] = "; ".join(scanned.get("warnings") or []) or "none"
env = stock_router.list_products_paged(q="STANDING", page=1, per_page=5,
                                       db=db, user=who)
items = env.get("items", []) if isinstance(env, dict) else env
answers["inventory"] = next((i.get("here") for i in items
                             if i.get("id") == product.id), None)
here = dispensing_router._stock_here(
    db, [product.id], dispensing_router._branch_of(db, who))
got = here.get(product.id)
answers["dispensary"] = got[0] if isinstance(got, tuple) else got

print(f"  the person is placed at branch {far.id}; "
      f"the default branch is {head.id}")
for k, v in answers.items():
    print(f"    {k:14s} {v}")

wrong = [k for k, v in answers.items()
         if k not in ("standing_at", "till warnings") and v != 120]
if answers["standing_at"] != far.id:
    print(f"\n  THE SHELF WAS RESOLVED TO BRANCH {answers['standing_at']}, "
          f"NOT {far.id} WHERE THE PERSON IS STANDING.")
    raise SystemExit(1)
if wrong:
    print(f"\n  {', '.join(wrong)} DID NOT SEE THE 120 ON THE SHELF THE "
          f"OPERATOR IS STANDING AT.")
    print("  A pipe that reads a different shelf tells somebody holding the")
    print("  stock that there is none, and nothing on screen looks wrong.")
    raise SystemExit(1)
print("\n  ok: every pipe answered 120 about the shelf the person is at")
'''


def main() -> int:
    script = BODY.replace("BACKEND_PATH", str(BACKEND).replace("\\", "\\\\"))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    target = BACKEND / "app" / "routers" / "scan_router.py"
    restore = None

    if PLANT:
        original = io.open(target, encoding="utf-8", newline="").read()
        restore = original
        start = original.index(
            "    # WHERE THE OPERATOR IS, NOT WHERE THE FLAG IS.")
        end = original.index(
            "    branch_id = branch_svc.standing_at(db, user, body.branch_id)")
        end += len(
            "    branch_id = branch_svc.standing_at(db, user, body.branch_id)")
        io.open(target, "w", encoding="utf-8", newline="").write(
            original[:start]
            + "    branch_id = body.branch_id or branch_svc.default_branch(db).id"
            + original[end:])

    try:
        done = subprocess.run([sys.executable, "-E", "-"], input=script,
                              capture_output=True, text=True, env=env,
                              cwd=str(BACKEND), timeout=300)
    finally:
        if restore is not None:
            io.open(target, "w", encoding="utf-8", newline="").write(restore)

    out = (done.stdout or "") + (done.stderr or "")
    if PLANT:
        # A CRASH IS NOT A CATCH, per the reversal guard beside this one.
        if "Traceback" in out and "DID NOT SEE" not in out:
            print("  PLANT INCONCLUSIVE: the run did not reach the answers.")
            print(out[-700:])
            return 1
        if done.returncode == 1 and "DID NOT SEE" in out:
            print("  plant caught: the till read the default branch's shelf.")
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
