"""How many branches claim to be the default, per pharmacy?

`branches.default_branch` takes `.first()` of whatever is flagged, with no
ordering, and that function decides where a stock take lands and whose
address heads a document. Two flags means that choice is arbitrary.
"""
import io, os, sys
def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
from sqlalchemy import text
from app.database import SessionLocal
with SessionLocal() as db:
    print("=== pharmacies with more than one default branch ===")
    rows = list(db.execute(text("""
        select pharmacy_id, count(*) n,
               string_agg(name || ' (' || id || ')', ', ' order by id) which
          from branches where is_default group by 1 having count(*) > 1
         order by 2 desc""")))
    if not rows:
        print("  none")
    for r in rows:
        print(f"  pharmacy {r.pharmacy_id}: {r.n} defaults -> {r.which}")
    print("\n=== pharmacies with NO default branch ===")
    for r in db.execute(text("""
        select p.id, p.name, count(b.id) branches
          from pharmacies p left join branches b on b.pharmacy_id = p.id
         where not exists (select 1 from branches d
                            where d.pharmacy_id = p.id and d.is_default)
         group by 1,2 order by 1""")):
        print(f"  pharmacy {r.id} {r.name}: {r.branches} branch(es), none default")
    print("\n=== CareXpress ===")
    for r in db.execute(text(
        "select id, name, code, is_default, active from branches "
        "where pharmacy_id = 5 order by id")):
        print(f"  branch {r.id} {r.name:28} default={r.is_default} active={r.active}")
