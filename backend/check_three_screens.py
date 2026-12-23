"""The same product, asked of the three screens that have to agree.

Inventory says a product is on the shelf; the till and the dispensary say
there is none. All three are supposed to read the one figure, so this asks
each of them the way the screen does and prints the three answers side by
side rather than reasoning about which is right.
"""
import io, os, sys
def _t():
    for l in io.open('.env', encoding='utf-8', newline=''):
        if l.startswith('SEED_TARGET_URL='): return l.split('=',1)[1].strip()
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()

from sqlalchemy import text
from app import branch_scope, tenancy
from app.database import job_session
from app.models import Product, StockBatch, User
from app.services import branches as bsvc
from app.routers import stock_router, dispensing_router

WANT = ["PREGABALIN 75MG (CP)", "CLINDAMYCIN (VAR) 150MG",
        "GAVISCON DBL/ACT MINT", "FIBOLAX POWDER SATCHETS"]

db = job_session(); tenancy.set_current_pharmacy(5)
e = db.query(User).filter(User.username == "ebare").first()
scope = branch_scope.for_user(db, e)
print(f"  Ethel: branch_id={e.branch_id} all_branches={e.all_branches} "
      f"role={e.role} -> scope {scope}")
tok = branch_scope.set_visible_branches(scope)
try:
    for name in WANT:
        with branch_scope.every_branch():
            p = (db.query(Product).filter(Product.pharmacy_id == 5,
                                          Product.name.ilike(f"{name}%"))
                 .first())
        if p is None:
            print(f"\n  {name}: no such product"); continue
        print(f"\n  {p.name[:52]}  (id {p.id}, schedule {p.schedule!r})")
        with branch_scope.every_branch():
            rows = db.execute(text(
                "select branch_id, status, expiry_date, quantity_remaining "
                "from stock_batches where product_id=:p and quantity_remaining>0"
                " order by branch_id"), {"p": p.id}).all()
        for r in rows:
            print(f"      batch: branch={r[0]} status={r[1]!r} "
                  f"expiry={r[2]} qty={r[3]}")
        print(f"      group quantity_on_hand column: {p.quantity_on_hand}")
        print(f"      on_hand_many(12, sellable)   : "
              f"{bsvc.on_hand_many(db, [p.id], 12, sellable_only=True)[p.id]}")
        print(f"      on_hand_many(12, everything) : "
              f"{bsvc.on_hand_many(db, [p.id], 12)[p.id]}")
        env = stock_router.list_products_paged(q=p.name[:22], page=1,
                                               per_page=4, db=db, user=e)
        for it in env.get("items", []):
            if it.get("id") == p.id:
                print(f"      INVENTORY page says           : here={it.get('here')}")
        try:
            found = dispensing_router.search(q=p.name[:22], db=db, user=e)
            items = found.get("items", found) if isinstance(found, dict) else found
            hit = [i for i in items if (i.get("id") if isinstance(i, dict) else None) == p.id]
            print(f"      DISPENSARY search says        : "
                  f"{hit[0].get('here') if hit else 'PRODUCT NOT IN RESULTS'}")
        except Exception as ex:
            print(f"      DISPENSARY search FAILED      : "
                  f"{type(ex).__name__}: {str(ex)[:60]}")
finally:
    branch_scope.reset_visible_branches(tok); db.close()
