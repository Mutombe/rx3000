"""Which currency labels the scheme rows actually carry. Read only."""
from __future__ import annotations
import io, os, pathlib, sys


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
import sqlalchemy as sa                                          # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

set_current_pharmacy(5)
db = SessionLocal()
for r in db.execute(sa.text("""
    select coalesce(currency_code,'(null)') as label, count(*) as rows
      from medical_aids group by 1 order by 2 desc""")).all():
    print(f"  {r.label:<10} {r.rows} scheme rows")
print()
for r in db.execute(sa.text("""
    select coalesce(currency_code,'(null)') as cur, count(*) as rows
      from funders group by 1 order by 2 desc""")).all():
    print(f"  funder {r.cur:<10} {r.rows} rows")
db.close()
