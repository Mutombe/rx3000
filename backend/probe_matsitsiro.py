"""Who fmatsitsiro is, where she has actually worked, and what branch 5 is."""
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
    print("=== every branch, and who owns it ===")
    for r in db.execute(text(
        "select id, name, code, pharmacy_id, active from branches "
        "where pharmacy_id = 5 or id in (5,6,7) order by id")):
        print(f"  branch {r.id}: {r.name} ({r.code}) pharmacy {r.pharmacy_id} "
              f"active={r.active}")
    print("\n=== her record ===")
    for r in db.execute(text(
        "select id, username, full_name, role, branch_id, all_branches, active,"
        " pharmacy_id from users where username = 'fmatsitsiro'")):
        print(f"  #{r.id} {r.username} / {r.full_name} / {r.role} / "
              f"branch {r.branch_id} / all_branches={r.all_branches} / "
              f"active={r.active} / pharmacy {r.pharmacy_id}")
        uid = r.id
    print("\n=== where she has rung up sales ===")
    for r in db.execute(text(
        "select branch_id, count(*) n, min(created_at)::date first,"
        " max(created_at)::date last from sales where cashier_id = :u"
        " group by 1 order by 2 desc"), {"u": uid}):
        print(f"  branch {r.branch_id}: {r.n} sales, {r.first}..{r.last}")
    print("\n=== her shifts ===")
    for r in db.execute(text(
        "select branch_id, count(*) n, max(opened_at)::date last from shifts"
        " where user_id = :u group by 1 order by 2 desc"), {"u": uid}):
        print(f"  branch {r.branch_id}: {r.n} shifts, last {r.last}")
    print("\n=== her placement history ===")
    try:
        for r in db.execute(text(
            "select * from staff_placements where user_id = :u"
            " order by id desc limit 5"), {"u": uid}):
            print(" ", dict(r._mapping))
    except Exception as exc:
        print("  (no staff_placements table readable:", type(exc).__name__, ")")

with SessionLocal() as db:
    print("\n=== has she ever set a till PIN / is she in the staff import ===")
    for r in db.execute(text(
        "select username, full_name, pin_set_at, pin_failures, actor_epoch,"
        " avatar_seed from users where username='fmatsitsiro'")):
        print(f"  pin_set_at={r.pin_set_at} pin_failures={r.pin_failures} "
              f"actor_epoch={r.actor_epoch} avatar_seed={r.avatar_seed!r}")
    print("\n=== how many Chinamano cashiers there are now ===")
    for r in db.execute(text(
        "select branch_id, count(*) n from users where pharmacy_id=5 and "
        "role='cashier' and active group by 1 order by 1")):
        print(f"  branch {r.branch_id}: {r.n} active cashiers")
