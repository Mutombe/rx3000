"""Ask the products page what Ethel sees, by calling the endpoint she calls.

Not a query that reproduces what the endpoint SHOULD do - the endpoint
itself, with her as the user, so a figure it fails to set is a figure this
reads as empty. The bug being chased was exactly that: `ProductOut.here` is
not a column, so an endpoint that never sets it returns null and the screen
draws nought.
"""
import io, os, sys
def _t():
    for l in io.open('.env', encoding='utf-8', newline=''):
        if l.startswith('SEED_TARGET_URL='): return l.split('=',1)[1].strip()
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()

from app import branch_scope, tenancy
from app.database import job_session
from app.models import User
from app.routers import stock_router

db = job_session(); tenancy.set_current_pharmacy(5)
ethel = db.query(User).filter(User.username == "ebare").first()
print(f"  signed in as {ethel.username}, role {ethel.role}, "
      f"branch {ethel.branch_id}")
tok = branch_scope.set_visible_branches(branch_scope.for_user(db, ethel))
try:
    env = stock_router.list_products_paged(q="", page=1, per_page=8,
                                           db=db, user=ethel)
    items = env.get("items", env) if isinstance(env, dict) else env
    print(f"\n  page 1 of the products list, as the screen receives it:\n")
    for it in items:
        print(f"    {str(it.get('here')):>8}  here_undated="
              f"{str(it.get('here_undated')):>6}  group={str(it.get('quantity_on_hand')):>6}"
              f"  {str(it.get('name'))[:40]}")
    nonzero = sum(1 for it in items if (it.get("here") or 0) > 0)
    print(f"\n  {nonzero} of {len(items)} rows report stock on Ethel's shelf")

    print("\n  === and a product this week's delivery actually brought in ===")
    for q in ("GAVISCON", "PREGABALIN 75"):
        env2 = stock_router.list_products_paged(q=q, page=1, per_page=3,
                                                db=db, user=ethel)
        for it in (env2.get("items", []) if isinstance(env2, dict) else env2):
            print(f"    {str(it.get('here')):>8}  {str(it.get('name'))[:46]}")
finally:
    branch_scope.reset_visible_branches(tok); db.close()
