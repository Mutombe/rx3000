"""Which diagnosis this shop has had PAID on this medicine.

Read only. Picks the ICD-10 code that already sits on approved claim lines
for albendazole at CareXpress, so a test claim carries a diagnosis the
funders here have accepted rather than one taken from a textbook.
"""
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
    select i.icd10_code, count(*) as lines
      from prescription_items i
      join prescriptions r on r.id = i.prescription_id
     where r.pharmacy_id = 5 and i.product_id = 461
       and coalesce(i.icd10_code,'') <> ''
     group by i.icd10_code order by lines desc limit 8""")):
    print(f"   on albendazole here : {r.icd10_code:<10} {r.lines} lines")
print()
for r in db.execute(sa.text("""
    select i.icd10_code, count(*) as lines
      from prescription_items i
      join prescriptions r on r.id = i.prescription_id
     where r.pharmacy_id = 5 and coalesce(i.icd10_code,'') <> ''
     group by i.icd10_code order by lines desc limit 8""")):
    print(f"   commonest here      : {r.icd10_code:<10} {r.lines} lines")
db.close()
