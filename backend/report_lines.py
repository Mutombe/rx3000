"""Every line of every document, and whether Kwekwe holds it.

Written to a file rather than printed, because the answer to "is everything
in" is 424 lines long and the question deserves the whole list rather than a
sample of it.
"""
import io, os, sys
def _t():
    for l in io.open('.env', encoding='utf-8', newline=''):
        if l.startswith('SEED_TARGET_URL='): return l.split('=',1)[1].strip()
    sys.exit("no url")
os.environ["DATABASE_URL"] = _t()
sys.path.insert(0, "ibt_data"); sys.path.insert(0, ".")
from sqlalchemy import text
from app import branch_scope, tenancy
from app.database import job_session
from transfers import TRANSFERS
from load_transfers import find

OUT = r"C:\Users\PC\Downloads\KWEKWE-every-line.txt"
db = job_session(); tenancy.set_current_pharmacy(5)
rows, missing = [], []
with branch_scope.every_branch():
    held = dict(db.execute(text(
        "select product_id, sum(quantity_remaining) from stock_batches "
        "where pharmacy_id=5 and branch_id=12 group by 1")).all())
    booked = dict(db.execute(text(
        "select l.product_id, sum(l.quantity) from goods_receipt_lines l "
        "join goods_receipts g on g.id=l.receipt_id "
        "where g.pharmacy_id=5 and g.branch_id=12 group by 1")).all())
    for doc in TRANSFERS:
        rows.append(f"\n{'='*104}\n{doc['reference']}  "
                    f"{doc['from_branch_name']} -> Kwekwe   "
                    f"{len(doc['lines'])} line(s)\n{'='*104}")
        rows.append(f"{'CODE':14s} {'WHAT THE PAPER SAYS':44s} {'PKS':>4} "
                    f"{'WHAT IT LANDED ON':40s} {'BOOKED':>7} {'ON SHELF':>9}")
        for code, name, packs, cost, nett in doc["lines"]:
            p, how = find(db, code, name, doc["reference"])
            if p is None:
                rows.append(f"{str(code):14s} {name[:44]:44s} {packs:>4}  "
                            f"*** NOT IN THE APP - no single product matches")
                missing.append((doc["reference"], code, name, packs))
                continue
            onshelf = int(held.get(p.id, 0) or 0)
            bk = int(booked.get(p.id, 0) or 0)
            flag = "" if bk else "   <-- NOT BOOKED"
            rows.append(f"{str(code):14s} {name[:44]:44s} {packs:>4} "
                        f"{p.name[:40]:40s} {bk:>7} {onshelf:>9}{flag}")
            if not bk:
                missing.append((doc["reference"], code, name, packs))
io.open(OUT, "w", encoding="utf-8").write("\n".join(rows))
print(f"  written: {OUT}")
print(f"  {sum(len(d['lines']) for d in TRANSFERS)} line(s) across "
      f"{len(TRANSFERS)} documents")
print(f"  {len(missing)} line(s) are NOT on the Kwekwe shelf:\n")
for ref, code, name, packs in missing:
    print(f"    {ref:12s} {str(code):12s} {name[:46]:48s} {packs} pack(s)")
db.close()
