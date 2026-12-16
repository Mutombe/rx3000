"""For the combinations we dispense, does the funder have codes for the parts?

Read only. No patient identifiers.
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

print("=== AMLOTEL and its parts in this catalogue ===")
for r in db.execute(sa.text("""
    select id, name, unit_price, quantity_on_hand, coalesce(nappi_code,'') as ours
      from products
     where pharmacy_id = 5
       and (name ilike '%amlotel%' or name ilike 'amlodipine%'
            or name ilike 'telmisartan%' or name ilike '%telma%')
     order by name limit 30""")).all():
    print(f"  {r.id:>6} {r.name[:52]:<53} {r.unit_price:>7} "
          f"shelf {r.quantity_on_hand:>6}  ours={r.ours}")

print("\n=== which schemes hold a code for each of those ===")
for r in db.execute(sa.text("""
    select p.id, p.name, a.name as scheme, c.code, c.source
      from products p
      join scheme_product_codes c on c.product_id = p.id
      join medical_aids a on a.id = c.medical_aid_id
     where p.pharmacy_id = 5
       and (p.name ilike '%amlotel%' or p.name ilike 'amlodipine%'
            or p.name ilike 'telmisartan%')
     order by p.name, a.name limit 60""")).all():
    print(f"  {r.name[:40]:<41} {r.scheme[:30]:<31} {r.code:<9} {r.source[:20]}")

print("\n=== combinations claimed with no funder code, biggest first ===")
for r in db.execute(sa.text("""
    with claimed as (
      select c.medical_aid_id, si.product_id, count(*) as lines,
             sum(si.line_total) as money
        from claims c join sales s on s.id = c.sale_id
        join sale_items si on si.sale_id = s.id
       where c.pharmacy_id = 5 and si.product_id is not null
       group by 1, 2)
    select a.name as scheme, p.name as medicine, cl.lines, round(cl.money::numeric,2) as money,
           coalesce(p.nappi_code,'') as ours
      from claimed cl
      join products p on p.id = cl.product_id
      join medical_aids a on a.id = cl.medical_aid_id
      left join scheme_product_codes spc
             on spc.medical_aid_id = cl.medical_aid_id and spc.product_id = cl.product_id
     where spc.id is null and p.name ~ '[0-9]+\\s*/\\s*[0-9]+'
     order by cl.lines desc limit 25""")).all():
    print(f"  {r.scheme[:26]:<27} {r.medicine[:44]:<45} {r.lines:>3} lines "
          f"{r.money:>8}  ours={r.ours}")
