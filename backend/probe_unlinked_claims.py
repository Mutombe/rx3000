"""What is really in the "Rx unlinked (claims)" pile?

The chip is a worklist: "sent to a funder with no prescription on file, if
they ask there is nothing to send". A claim that was refused or taken back is
not waiting for paper, so counting it inflates the pile and sends somebody
looking for a script nobody will ever ask for.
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
    print("=== every claim status at CareXpress ===")
    for r in db.execute(text(
        "select status, count(*) n from claims where pharmacy_id = 5 "
        "group by 1 order by 2 desc")):
        print(f"  {str(r.status):18} {r.n}")
    print("\n=== columns that might mark a reversal ===")
    print([c[0] for c in db.execute(text(
        "select column_name from information_schema.columns "
        "where table_name='claims' and table_schema='public' "
        "and (column_name like '%revers%' or column_name like '%void%' "
        "     or column_name like '%cancel%')"))])
    print("\n=== of the claims with NO paper on file, by status ===")
    for r in db.execute(text("""
        select c.status, count(*) n
          from claims c
         where c.pharmacy_id = 5
           and not exists (select 1 from claim_document_links l
                            where l.claim_id = c.id)
         group by 1 order by 2 desc""")):
        print(f"  {str(r.status):18} {r.n}")
