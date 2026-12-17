"""What a document prints as the premises, per branch and for the group."""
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
    print("=== the GROUP row (what prints when no single branch is in force) ===")
    for r in db.execute(text(
        "select id, name, address, city, phone, email, registration_no"
        " from pharmacies where id = 5")):
        print(f"  name:    {r.name}")
        print(f"  address: {r.address}")
        print(f"  city:    {r.city}")
        print(f"  phone:   {r.phone}")
        print(f"  reg:     {r.registration_no}")
    print("\n=== each branch's own details ===")
    for r in db.execute(text(
        "select id, name, code, address, city, phone, is_default from branches"
        " where pharmacy_id = 5 order by id")):
        print(f"  branch {r.id} {r.name} ({r.code})")
        print(f"     address: {r.address}")
        print(f"     city:    {r.city}   phone: {r.phone}   is_default={r.is_default}")
