"""Can a quotation actually become an invoice? Only if its lines name products."""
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
    print("=== quotations on file ===")
    for r in db.execute(text(
        "select pharmacy_id, status, count(*) n from quotations "
        "group by 1,2 order by 3 desc limit 10")):
        print(f"  pharmacy {r.pharmacy_id} {str(r.status):12} {r.n}")
    print("\n=== their lines: do they name a product? ===")
    for r in db.execute(text("""
        select case when is_heading then 'heading'
                    when product_id is null then 'free text - cannot be sold'
                    else 'names a product' end what,
               count(*) n
          from quotation_items group by 1 order by 2 desc""")):
        print(f"  {r.what:28} {r.n}")
    print("\n=== per quotation, how many lines could not be invoiced ===")
    for r in db.execute(text("""
        select q.number,
               sum(case when not i.is_heading and i.product_id is null
                        then 1 else 0 end) free_text,
               sum(case when not i.is_heading and i.product_id is not null
                        then 1 else 0 end) priced
          from quotations q join quotation_items i on i.quotation_id = q.id
         group by q.number order by 2 desc limit 8""")):
        print(f"  {r.number}: {r.priced} sellable, {r.free_text} free text")
