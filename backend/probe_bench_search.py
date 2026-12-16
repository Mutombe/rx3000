"""What the mixing bench can now reach, measured on the live catalogue.

Read only. Calls the real endpoint function both ways with a real pharmacist
at a real branch, so the answer is what the dialog will actually be offered
and not a re-implementation of the filter.
"""
import io
import os
import sys


def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()

from app import branch_scope, models, tenancy          # noqa: E402
from app.database import SessionLocal                  # noqa: E402
from app.routers import dispensing_router              # noqa: E402

PHARMACY = 5
BRANCH = 6

token = tenancy.set_current_pharmacy(PHARMACY)
try:
    with branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        who = (db.query(models.User)
               .filter(models.User.role.in_(("pharmacist", "admin")),
                       models.User.branch_id == BRANCH,
                       models.User.active.is_(True))
               .first())
        if who is None:
            who = (db.query(models.User)
                   .filter(models.User.role == "admin").first())
        print(f"asking as role={who.role} branch={who.branch_id}\n")
        for term in ("aqueous", "glycerine", "emulsifying", "paraffin",
                     "white soft", "hydrocortisone", "salicylic"):
            def ask(**how):
                return dispensing_router.products_by_route(
                    route="", q=term, limit=50, db=db, user=who, **how)
            script = {p.name for p in ask()}
            bench = {p.name for p in ask(ingredients=True)}
            gained = sorted(bench - script)
            print(f"{term!r}: script {len(script)}  bench {len(bench)}"
                  f"  (+{len(gained)})")
            for name in gained[:8]:
                print(f"      + {name}")
        db.close()
finally:
    tenancy.reset_current_pharmacy(token)
