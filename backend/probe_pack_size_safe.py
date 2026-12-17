"""How many pack sizes could be read WITHOUT guessing at free text?

Only a value that is entirely digits is a count. "100ml" is one bottle, not a
hundred of anything, and reading it as a number would turn a shelf of syrup
into a shelf of a hundred times nothing.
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
    print("=== pack_size where units_per_pack is unset, by shape ===")
    for r in db.execute(text("""
        select case
                 when trim(pack_size) ~ '^[0-9]+$' and trim(pack_size)::int > 1
                      then 'all digits, >1  -> safe to read'
                 when trim(pack_size) ~ '^[0-9]+$' then 'all digits, =1'
                 when coalesce(trim(pack_size),'') = '' then 'blank'
                 else 'has letters -> never guess' end shape,
               count(*) n
          from products
         where pharmacy_id = 5 and active and coalesce(units_per_pack,1) <= 1
         group by 1 order by 2 desc""")):
        print(f"  {r.shape:34} {r.n}")
    print("\n=== the ones with letters, so you can see what we are NOT reading ===")
    for r in db.execute(text("""
        select pack_size, count(*) n from products
         where pharmacy_id = 5 and active and coalesce(units_per_pack,1) <= 1
           and coalesce(trim(pack_size),'') <> ''
           and trim(pack_size) !~ '^[0-9]+$'
         group by 1 order by 2 desc limit 10""")):
        print(f"  {r.pack_size!r}: {r.n}")
    print("\n=== of the safe ones, how many actually hold stock ===")
    for r in db.execute(text("""
        select count(*) n from products
         where pharmacy_id = 5 and active and coalesce(units_per_pack,1) <= 1
           and trim(pack_size) ~ '^[0-9]+$' and trim(pack_size)::int > 1
           and coalesce(quantity_on_hand,0) <> 0""")):
        print(f"  {r.n} of them have stock on the shelf right now")
