"""Can she sign in at all? Reads the SHAPE of the stored hash, never its value.

A cashier placed in a shop who cannot sign in is not a cashier. This says
whether a real password was ever set, without printing or testing one.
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
    for r in db.execute(text(
        "select username, full_name, length(password_hash) len,"
        " left(password_hash, 4) algo, pin_hash is not null has_pin,"
        " active, role from users where pharmacy_id=5 and role='cashier'"
        " and branch_id=6 order by username")):
        print(f"  {r.username:14} hash {r.algo}... len {r.len:3}  "
              f"pin={'yes' if r.has_pin else 'no ':3}  {r.full_name}")
