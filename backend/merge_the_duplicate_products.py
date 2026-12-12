"""One stock code, one product. Collapse the copies and keep the history.

    python -E merge_the_duplicate_products.py                 # dry run
    python -E merge_the_duplicate_products.py --write

WHY

49 stock codes at CareXpress are carried by 147 products. Each of those
codes appears EXACTLY ONCE in the branch's own export - all 49 - so the
duplication is ours, not theirs: an import run more than once, making a
fresh row each time instead of finding the one already there.

It is not harmless.

  THE STOCK IS COUNTED TWICE OR THREE TIMES. 46 of the 49 groups hold
  their batches at the SAME branch and none span two, so OXY FACE WASH BIG
  records 2 units on each of three copies for a shelf holding 2.

  AND EVERY IMPORT FIXES ONE COPY. The stock-totals importer matches on the
  code and updates one row, so TICA900TOR went to a pack of 60 on one copy
  and stayed at 30 on the other two - the same ticagrelor charging 1.80 a
  tablet or 0.90 depending on which row the console reached. That is why
  the prices kept "going back to wrong" after every correction.

HOW A KEEPER IS CHOSEN

The copy that has actually been used: sale lines, prescription lines and
stock movements, counted together. A tie goes to the lowest id, which is
the one that existed first. History is never the thing deleted.

WHAT MOVES AND WHAT GOES

  moved to the keeper   sale_items, prescription_items, stock_movements,
                        price_changes, price_overrides, owed_items, and
                        scheme_product_codes - a drug code belongs to a
                        funder and losing one makes a claim unbillable
  moved, and emptied    stock_batches: a batch at a branch the keeper has
                        no batch at is REAL and moves across holding what it
                        holds. One at a branch the keeper already has is the
                        same lot counted twice, so it moves across EMPTIED -
                        not deleted. A phantom batch can still have been
                        allocated to a sale, and batch_allocations.batch_id
                        is NOT NULL: deleting the row takes a real sale's
                        link with it. Zeroing removes the stock and keeps
                        the record of what was dispensed from where.
  dropped               stock_alerts, which are derived and regenerate

The keeper's quantity_on_hand is then recomputed from the batches it is
actually left holding, rather than trusted.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import pathlib
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--write", action="store_true")
parser.add_argument("--same-name", action="store_true",
                    help="remove a product whose name already belongs to "
                         "another, where it has never been used")
parser.add_argument("--schedule", type=int, default=0,
                    help="only products at this schedule")
args = parser.parse_args()


def _target() -> str:
    for line in pathlib.Path(__file__).with_name(".env").read_text(
            encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

from sqlalchemy import text                                    # noqa: E402
from app.database import SessionLocal                           # noqa: E402
from app import models as m                                     # noqa: E402
from app.tenancy import unscoped                                # noqa: E402

# Repointed wholesale: a row here names a product and nothing else about it
# has to be unique.
MOVE = ("sale_items", "prescription_items", "stock_movements",
        "price_changes", "price_overrides", "owed_items")
# Derived, and cheaper to rebuild than to reconcile.
DROP = ("stock_alerts",)

#: Everything that can point at a product. A row in any of these is a
#: reason to keep it, and the list is exhaustive rather than the four
#: anybody would think of.
POINTS_AT = ("sale_items", "prescription_items", "stock_movements",
             "stock_batches", "register_entries", "price_changes",
             "price_overrides", "owed_items", "scheme_product_codes",
             "goods_receipt_lines", "purchase_order_items", "layby_items",
             "otc_sales", "branch_transfers", "bin_moves", "quotation_items",
             "deal_items", "sample_receipts", "mixture_ingredients",
             "authorisations", "formulary_entries", "product_barcodes",
             "product_directions", "rfq_lines", "supplier_return_lines")

if args.same_name:
    # ONE MEDICINE UNDER TWO STOCK CODES, where one of them has never been
    # used for anything. This is the OPPOSITE shape to the merge below: that
    # one collapsed several products sharing a single code, and this one
    # removes the unused twin of a name that exists twice under two codes.
    #
    # It merges NOTHING. Merging two codes merges two sets of sales history
    # onto one line, which is a decision about a pharmacy's own register and
    # not one a script may take. So a product is removed only when NOTHING
    # anywhere points at it - checked against every table that can - and the
    # twin that carries the history is the one kept, whichever code it is.
    from sqlalchemy import text as _text

    def flat(name):
        return "".join(c for c in (name or "").upper() if c.isalnum())

    db = SessionLocal()
    with unscoped():
        rows = db.query(m.Product).filter(m.Product.pharmacy_id == args.pharmacy)
        if args.schedule:
            rows = rows.filter(m.Product.schedule == args.schedule)
        rows = rows.all()
        groups = collections.defaultdict(list)
        for p in rows:
            groups[flat(p.name)].append(p)
        twins = {k: v for k, v in groups.items() if len(v) > 1}
        ids = [p.id for v in twins.values() for p in v]
        used = collections.Counter()
        if ids:
            inlist = ",".join(str(i) for i in ids)
            for table in POINTS_AT:
                try:
                    for pid, n in db.execute(_text(
                            f"SELECT product_id, COUNT(*) FROM {table} "
                            f"WHERE product_id IN ({inlist}) "
                            f"GROUP BY product_id")).all():
                        used[pid] += n
                except Exception:
                    pass          # a table this estate does not carry
        drop, keep_said = [], []
        for name, group in twins.items():
            unused = [p for p in group
                      if not used[p.id] and not (p.quantity_on_hand or 0)]
            # Never empty a group: if every twin is unused, one still stays.
            if len(unused) == len(group):
                unused = sorted(group, key=lambda p: p.id)[1:]
            drop.extend(unused)
            kept = [p for p in group if p not in unused]
            keep_said.append((group[0].name, kept, unused))
        print(f"\n{len(twins)} name(s) carried by more than one product")
        print(f"{'would remove' if not args.write else 'removing'} "
              f"{len(drop)} unused twin(s)\n")
        for name, kept, gone in keep_said:
            print(f"  {name[:46]}")
            for p in kept:
                print(f"     KEEP   code {p.stock_code or '(none)':<12} "
                      f"qty {p.quantity_on_hand or 0:<5} used {used[p.id]}")
            for p in gone:
                print(f"     remove code {p.stock_code or '(none)':<12} "
                      f"qty {p.quantity_on_hand or 0:<5} used {used[p.id]}")
        if not args.write:
            print("\nDRY RUN. Nothing written. Add --write to do it.")
            db.close()
            raise SystemExit(0)
        stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        done = {"when": stamp, "removed": [
            {"id": p.id, "stock_code": p.stock_code, "name": p.name}
            for p in drop]}
        for p in drop:
            db.delete(p)
        db.commit()
    out = pathlib.Path(__file__).with_name(f"same-name-{stamp}.json")
    out.write_text(json.dumps(done, indent=1), encoding="utf-8")
    print(f"\nremoved {len(drop)}; record {out}")
    db.close()
    raise SystemExit(0)

db = SessionLocal()
with unscoped():
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())
    by_code = collections.defaultdict(list)
    for p in products:
        code = (p.stock_code or "").strip()
        if code:
            by_code[code].append(p)
    dupes = {c: v for c, v in by_code.items() if len(v) > 1}
    if not dupes:
        print("no stock code is carried by more than one product")
        raise SystemExit(0)

    ids = [p.id for v in dupes.values() for p in v]
    inlist = ",".join(str(i) for i in ids)

    def tally(table):
        got = collections.Counter()
        for pid, n in db.execute(text(
                f"SELECT product_id, COUNT(*) FROM {table} "
                f"WHERE product_id IN ({inlist}) GROUP BY product_id")).all():
            got[pid] = n
        return got

    sales, scripts, moves = tally("sale_items"), tally("prescription_items"), tally("stock_movements")
    batches = collections.defaultdict(list)
    for b in db.query(m.StockBatch).filter(m.StockBatch.product_id.in_(ids)).all():
        batches[b.product_id].append(b)

    plan, done = [], {"when": dt.datetime.now().strftime("%Y-%m-%d-%H%M%S"),
                      "groups": []}
    for code, copies in sorted(dupes.items()):
        ranked = sorted(copies, key=lambda p: (
            -(sales[p.id] + scripts[p.id] + moves[p.id]), p.id))
        keeper, rest = ranked[0], ranked[1:]
        plan.append((code, keeper, rest))

    print(f"{len(dupes)} duplicated code(s), {len(ids)} products, "
          f"{len(ids) - len(dupes)} to remove\n")
    moved_batches = dropped_batches = 0
    for code, keeper, rest in plan:
        keeper_branches = {b.branch_id for b in batches[keeper.id]}
        for other in rest:
            for b in batches[other.id]:
                if b.branch_id in keeper_branches:
                    dropped_batches += 1
                else:
                    moved_batches += 1
                    keeper_branches.add(b.branch_id)
    print(f"  batches moved to the keeper (a branch it did not hold): {moved_batches}")
    print(f"  batches emptied (the same lot counted again)          : {dropped_batches}")
    history = sum(sales[p.id] + scripts[p.id] + moves[p.id]
                  for _, _, rest in plan for p in rest)
    print(f"  history rows repointed to the keeper                  : {history}")

    for code, keeper, rest in plan[:6]:
        print(f"\n  {code}  {keeper.name[:40]}")
        print(f"     KEEP   id={keeper.id:<7} used "
              f"{sales[keeper.id] + scripts[keeper.id] + moves[keeper.id]:>3}  "
              f"qty {keeper.quantity_on_hand or 0}")
        for o in rest:
            print(f"     merge  id={o.id:<7} used "
                  f"{sales[o.id] + scripts[o.id] + moves[o.id]:>3}  "
                  f"qty {o.quantity_on_hand or 0}")

    if not args.write:
        print("\nDRY RUN. Nothing was written. Add --write to do it.")
        db.close()
        raise SystemExit(0)

    for code, keeper, rest in plan:
        keeper_branches = {b.branch_id for b in batches[keeper.id]}
        note = {"code": code, "kept": keeper.id, "removed": []}
        for other in rest:
            for b in batches[other.id]:
                b.product_id = keeper.id
                if b.branch_id in keeper_branches:
                    b.quantity_remaining = 0
                else:
                    keeper_branches.add(b.branch_id)
            for table in MOVE:
                db.execute(text(f"UPDATE {table} SET product_id = :k "
                                f"WHERE product_id = :o"),
                           {"k": keeper.id, "o": other.id})
            for table in DROP:
                db.execute(text(f"DELETE FROM {table} WHERE product_id = :o"),
                           {"o": other.id})
            # A FUNDER'S DRUG CODE IS NOT DISPOSABLE, but the same scheme
            # cannot hold two codes for one product. The keeper's own code
            # wins; a scheme it has no code for takes the copy's.
            held = {s for (s,) in db.execute(text(
                "SELECT medical_aid_id FROM scheme_product_codes "
                "WHERE product_id = :k"), {"k": keeper.id}).all()}
            for (sid,) in db.execute(text(
                    "SELECT medical_aid_id FROM scheme_product_codes "
                    "WHERE product_id = :o"), {"o": other.id}).all():
                if sid in held:
                    db.execute(text(
                        "DELETE FROM scheme_product_codes WHERE product_id = :o "
                        "AND medical_aid_id = :s"), {"o": other.id, "s": sid})
                else:
                    db.execute(text(
                        "UPDATE scheme_product_codes SET product_id = :k "
                        "WHERE product_id = :o AND medical_aid_id = :s"),
                        {"k": keeper.id, "o": other.id, "s": sid})
                    held.add(sid)
            note["removed"].append(other.id)
            db.delete(other)
        db.flush()
        # COUNTED, NOT TRUSTED.
        left = (db.query(m.StockBatch)
                .filter(m.StockBatch.product_id == keeper.id).all())
        keeper.quantity_on_hand = sum((b.quantity_remaining or 0) for b in left)
        done["groups"].append(note)
    db.commit()

out = pathlib.Path(__file__).with_name(f"merged-{done['when']}.json")
out.write_text(json.dumps(done, indent=1), encoding="utf-8")
print(f"\nmerged {len(done['groups'])} group(s); record: {out}")
db.close()
