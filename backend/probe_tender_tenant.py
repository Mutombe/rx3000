"""Do the tenders the till already writes carry a pharmacy?"""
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
    cols = [r[0] for r in db.execute(text(
        "select column_name from information_schema.columns "
        "where table_name='sale_tenders' and table_schema='public'"))]
    print("sale_tenders columns:", sorted(cols))
    if "pharmacy_id" in cols:
        for r in db.execute(text(
            "select count(*) n, count(pharmacy_id) stamped from sale_tenders")):
            print(f"  {r.n} tenders, {r.stamped} carry a pharmacy")
