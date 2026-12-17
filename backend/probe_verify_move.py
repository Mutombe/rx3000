"""Read the move back from production, independently of the script that made it."""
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
    for r in db.execute(text(
        "select u.id, u.username, u.full_name, u.role, u.active, u.all_branches,"
        " b.name branch, b.code from users u left join branches b"
        " on b.id = u.branch_id where u.username='fmatsitsiro'")):
        print(f"  #{r.id} {r.username} / {r.full_name} / {r.role} / "
              f"active={r.active} / all_branches={r.all_branches}")
        print(f"  branch: {r.branch} ({r.code})")
    print("\n  staff transfer history:")
    for r in db.execute(text(
        "select t.id, t.moved_on, t.reason, f.name from_, g.name to_"
        " from staff_transfers t"
        " left join branches f on f.id = t.from_branch_id"
        " left join branches g on g.id = t.to_branch_id"
        " where t.user_id = 354 order by t.id")):
        print(f"    #{r.id} {r.moved_on}: {r.from_} -> {r.to_}  ({r.reason})")
    print("\n  cover rows (extra branch reach) she holds:")
    rows = list(db.execute(text(
        "select b.name from user_branches ub join branches b on b.id=ub.branch_id"
        " where ub.user_id = 354")))
    print("   ", [r.name for r in rows] or "none - Chinamano only, as a cashier should be")
    print("\n  active cashiers per branch now:")
    for r in db.execute(text(
        "select branch_id, count(*) n from users where pharmacy_id=5 and"
        " role='cashier' and active group by 1 order by 1")):
        print(f"    branch {r.branch_id}: {r.n}")
