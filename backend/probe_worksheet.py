"""Read-only: does the worksheet answer, and what does it say?"""
import io, os, sys
def _t():
    for l in io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no url")
os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
from app.database import SessionLocal
from app.tenancy import set_current_pharmacy
from app.models import StockTake
from app.routers.stocktake_router import worksheet
set_current_pharmacy(5)
db = SessionLocal()
take = (db.query(StockTake).filter(StockTake.status == "open")
        .filter(StockTake.branch_id == 5)
        .order_by(StockTake.created_at.desc()).first())
print("newest open:", take.reference, "scope cat=", repr(take.scope_category),
      "stale=", take.scope_stale_days)
got = worksheet(take.id, show="all", per_page=5, db=db, _user=None)
print("scope says:", got["scope"])
print("standing:  ", got["standing"]["says"])
print("matching:  ", got["matching"], "pages", got["pages"])
for r in got["rows"][:5]:
    print(f"  bin {r['bin']!r:<8} {r['name'][:38]:<38} here={r['here']:<5} "
          f"counted={r['counted']} pack={r['pack_size']} cost={r['unit_cost']}")
