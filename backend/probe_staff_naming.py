"""Who is already at CareXpress, how are they named, and is she here already?"""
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
    print("=== branches of pharmacy 5 ===")
    for r in db.execute(text(
        "select id, name, code from branches where pharmacy_id=5 order by id")):
        print(f"  branch {r.id}: {r.name} ({r.code})")
    print("\n=== anyone whose name looks like hers ===")
    for r in db.execute(text(
        "select id, username, full_name, role, branch_id, active from users "
        "where upper(full_name) like '%MATSITSIRO%' "
        "   or upper(full_name) like '%TANYARADZWA%' "
        "   or upper(full_name) like '%FRANCISCA%'")):
        print(f"  #{r.id} {r.username} / {r.full_name} / {r.role} "
              f"/ branch {r.branch_id} / active={r.active}")
    print("\n=== how staff at pharmacy 5 are named (role + username) ===")
    for r in db.execute(text(
        "select username, full_name, role, branch_id from users "
        "where pharmacy_id=5 and user_type='staff' and active "
        "order by role, username")):
        print(f"  {r.username:16} {str(r.full_name):34} {str(r.role):14} "
              f"branch {r.branch_id}")
