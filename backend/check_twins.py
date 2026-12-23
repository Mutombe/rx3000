"""Where a booked line's product has a near-identical twin holding nothing.

The units went onto the row that owns the document's stock code, which is
the safe rule. CareXpress's catalogue carries several rows for one medicine,
so the row somebody SEARCHES BY NAME can be a different one - and it reads
zero. That is not missing stock; it is stock on the sibling.
"""
import io, os, re, sys
def _t():
    for l in io.open('.env', encoding='utf-8', newline=''):
        if l.startswith('SEED_TARGET_URL='): return l.split('=',1)[1].strip()
    sys.exit("no url")
os.environ["DATABASE_URL"] = _t()
sys.path.insert(0, "ibt_data"); sys.path.insert(0, ".")
from sqlalchemy import text
from app import branch_scope, tenancy
from app.database import job_session
from app.models import Product
from transfers import TRANSFERS
from load_transfers import find

def plain(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())

db = job_session(); tenancy.set_current_pharmacy(5)
with branch_scope.every_branch():
    everything = db.query(Product).filter(Product.pharmacy_id == 5).all()
    by_plain = {}
    for p in everything:
        by_plain.setdefault(plain(p.name), []).append(p)
    held = dict(db.execute(text(
        "select product_id, sum(quantity_remaining) from stock_batches "
        "where pharmacy_id=5 and branch_id=12 group by 1")).all())

    landed, twins = set(), []
    for doc in TRANSFERS:
        for code, name, packs, cost, nett in doc["lines"]:
            p, _how = find(db, code, name, doc["reference"])
            if p is not None:
                landed.add(p.id)
    for pid in landed:
        p = db.get(Product, pid)
        key = plain(p.name)
        # Siblings: same letters-and-digits name, or the same name with the
        # spaces moved - which is what "5 FLU" against "5FLU" is.
        family = [q for q in everything
                  if q.id != p.id and plain(q.name) == key]
        empty = [q for q in family if not held.get(q.id)]
        if empty:
            twins.append((p, empty))
    print(f"\n  {len(landed)} product(s) received stock from these documents")
    print(f"  {len(twins)} of them have an identically-named twin holding "
          f"nothing at Kwekwe\n")
    for p, empty in twins[:10]:
        print(f"    HAS {held.get(p.id, 0):>5}  {p.name[:40]:42s} "
              f"code={str(p.stock_code)[:10]}")
        for q in empty:
            print(f"    none         {q.name[:40]:42s} "
                  f"code={str(q.stock_code)[:10]!r} active={q.active}")
db.close()
