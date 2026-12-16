"""Pick a parent with no funder code and two parts that have one, per scheme."""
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

print("=== single-ingredient candidates in stock, with how many schemes code them ===")
for r in db.execute(sa.text("""
    select p.id, p.name, p.unit_price, p.quantity_on_hand,
           count(c.id) as schemes_with_a_code
      from products p
      left join scheme_product_codes c on c.product_id = p.id
     where p.pharmacy_id = 5 and p.quantity_on_hand > 20
       and (p.name ilike 'telmisartan%' or p.name ilike 'amlodipine 10mg%'
            or p.name ilike 'metformin%' or p.name ilike 'vildagliptin%')
     group by p.id, p.name, p.unit_price, p.quantity_on_hand
    having count(c.id) > 20
     order by count(c.id) desc, p.name limit 20""")).all():
    print(f"  {r.id:>6} {r.name[:50]:<51} {r.unit_price:>7} shelf {r.quantity_on_hand:>6} "
          f"coded by {r.schemes_with_a_code} schemes")

print("\n=== combination parents in stock that NO scheme codes ===")
for r in db.execute(sa.text("""
    select p.id, p.name, p.unit_price, p.quantity_on_hand,
           count(c.id) as schemes_with_a_code, coalesce(p.nappi_code,'') as ours
      from products p
      left join scheme_product_codes c on c.product_id = p.id
     where p.pharmacy_id = 5 and p.quantity_on_hand > 5
       and (p.name ilike '%telmisartan%' or p.name ilike '%galvus met%'
            or p.name ilike 'amlotel%')
       and p.name ~ '[0-9]+\\s*/\\s*[0-9]+'
     group by p.id, p.name, p.unit_price, p.quantity_on_hand, p.nappi_code
     order by count(c.id), p.quantity_on_hand desc limit 20""")).all():
    print(f"  {r.id:>6} {r.name[:50]:<51} {r.unit_price:>7} shelf {r.quantity_on_hand:>6} "
          f"coded by {r.schemes_with_a_code} schemes  ours={r.ours or '(none)'}")
