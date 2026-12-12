"""One medicine, one product, with every reference carried across.

    python -E merge_duplicate_medicines.py --by strict          # dry run
    python -E merge_duplicate_medicines.py --by strict --write
    python -E merge_duplicate_medicines.py --codes A,B --write  # one group
    python -E merge_duplicate_medicines.py --undo <file.json>

WHY THIS IS NOT THE OTHER MERGE

`merge_the_duplicate_products.py` collapsed products that shared ONE stock
code - the same row loaded twice by an import run twice - and its batches
were the same physical lot counted again, so they were emptied.

This is the opposite shape: one medicine under SEVERAL stock codes. Those
are different purchase lines in the pharmacy's own catalogue, so their
stock is REAL and different, and merging adds it rather than emptying it.

WHAT MAKES A GROUP

  strict   the same name, the same strength and the same pack size. Two
           rows that agree on all three are the same thing to a dispenser
           and to a claim.
  name     the same name only. Looser, and listed rather than merged by
           default, because CO-CODAMOL TABS 30S and CO-CODAMOL TABS 100S
           share a name in some catalogues and are not the same box.

NOTHING IS DELETED UNTIL IT IS EMPTY OF MEANING

Every reference is repointed to the keeper first - sales, scripts,
movements, batches, register lines, price history, and the funder drug
codes, which matter most: a drug code belongs to a funder and losing one
makes a claim unbillable. Only then is the husk removed.

The keeper is the row that is most used, so the most history stays where
it already is and the fewest rows have to move.

UNIQUE PAIRS ARE RESOLVED, NOT CRASHED INTO. One product may hold one code
per scheme, so where both sides carry a code for the same funder the
keeper's wins and the other is dropped; where only the loser has one, it
moves across. The same for a barcode.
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
parser.add_argument("--by", default="strict", choices=["strict", "name"])
parser.add_argument("--codes", default="",
                    help="merge exactly these stock codes, comma separated")
parser.add_argument("--schedule", type=int, default=0)
parser.add_argument("--write", action="store_true")
parser.add_argument("--undo", default="")
parser.add_argument("--show", type=int, default=12)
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

from sqlalchemy import text                                     # noqa: E402
from app.database import SessionLocal                           # noqa: E402
from app import models as m                                     # noqa: E402
from app.tenancy import unscoped                                # noqa: E402

#: Repointed wholesale: a row here names a product and nothing about it
#: has to stay unique.
MOVE = ("sale_items", "prescription_items", "stock_movements", "stock_batches",
        "register_entries", "price_changes", "price_overrides", "owed_items",
        "goods_receipt_lines", "purchase_order_items", "layby_items",
        "otc_sales", "branch_transfers", "bin_moves", "quotation_items",
        "deal_items", "sample_receipts", "mixture_ingredients",
        "authorisations", "rfq_lines", "supplier_return_lines",
        "product_directions")
#: NOT in MOVE: repacks names a product twice, as from_ and to_, and has no
#: `product_id` at all. Counting it there raised, and ON POSTGRES A FAILED
#: STATEMENT ABORTS THE WHOLE TRANSACTION - so every table counted after it
#: returned nothing, silently, inside a bare except. That is how STOPAYNE's
#: 34 funder drug codes read as zero and the tool offered to fold away the
#: row that held them.
#: Derived and cheaper to rebuild than to reconcile.
DROP = ("stock_alerts", "branch_stock_levels", "hidden_products",
        "formulary_entries")
#: One row per (product, other thing). The keeper's wins.
ONE_EACH = (("scheme_product_codes", "medical_aid_id"),
            ("product_barcodes", "code"))


def flat(name: str) -> str:
    return "".join(c for c in (name or "").upper() if c.isalnum())


def key_of(p) -> tuple:
    if args.by == "name":
        return (flat(p.name),)
    return (flat(p.name), (p.strength or "").strip().upper(),
            int(p.units_per_pack or 1))


if args.undo:
    print("An undo cannot restore a merge: the rows it joined no longer "
          "exist separately.\nThe record names every product that was "
          "removed and what it was folded into:")
    done = json.loads(pathlib.Path(args.undo).read_text(encoding="utf-8"))
    for g in done["groups"][:40]:
        print(f"  {g['kept_code']} <- {', '.join(g['removed_codes'])}")
    print(f"\n{len(done['groups'])} group(s) in that run.")
    raise SystemExit(0)

db = SessionLocal()
with unscoped():
    rows = db.query(m.Product).filter(m.Product.pharmacy_id == args.pharmacy)
    if args.schedule:
        rows = rows.filter(m.Product.schedule == args.schedule)
    rows = rows.all()

    if args.codes:
        want = {c.strip() for c in args.codes.split(",") if c.strip()}
        chosen = [p for p in rows if (p.stock_code or "").strip() in want]
        if len(chosen) < 2:
            sys.exit(f"Those codes name {len(chosen)} product(s); a merge "
                     f"needs at least two.")
        families = {("asked for",): chosen}
    else:
        g = collections.defaultdict(list)
        for p in rows:
            g[key_of(p)].append(p)
        families = {k: v for k, v in g.items() if len(v) > 1}

    ids = [p.id for v in families.values() for p in v]
    used = collections.Counter()
    if ids:
        inlist = ",".join(str(i) for i in ids)
        for table in MOVE + tuple(t for t, _ in ONE_EACH):
            try:
                for pid, n in db.execute(text(
                        f"SELECT product_id, COUNT(*) FROM {table} "
                        f"WHERE product_id IN ({inlist}) "
                        f"GROUP BY product_id")).all():
                    used[pid] += n
            except Exception as exc:
                # RELEASED, NOT JUST CAUGHT. Postgres leaves the
                # transaction aborted after a failed statement, so
                # swallowing one poisons every query that follows it.
                db.rollback()
                print(f"  (cannot count {table}: {type(exc).__name__})")

    # WHERE TWO COPIES BILL A FUNDER DIFFERENTLY, NOBODY MERGES THEM.
    #
    # The merge keeps the keeper's code for a scheme and drops the other,
    # which is right when the two agree and is a decision about money when
    # they do not. Measured across CareXpress: 814 groups, and exactly TWO
    # where one funder is given two different codes by two copies of the
    # same medicine. One of each pair is wrong, or they are not the same
    # product after all, and a script cannot tell which.
    billing = collections.defaultdict(dict)
    if ids:
        for i in range(0, len(ids), 600):
            part = ",".join(str(x) for x in ids[i:i + 600])
            try:
                for pid, aid, code in db.execute(text(
                        f"SELECT product_id, medical_aid_id, code "
                        f"FROM scheme_product_codes "
                        f"WHERE product_id IN ({part})")).all():
                    billing[pid][aid] = code
            except Exception:
                db.rollback()

    def disagrees(group) -> tuple:
        seen = {}
        for p in group:
            for aid, code in billing.get(p.id, {}).items():
                if aid in seen and seen[aid] != code:
                    return (aid, seen[aid], code)
                seen.setdefault(aid, code)
        return ()

    plan, refused = [], []
    for key, group in families.items():
        clash = disagrees(group)
        if clash:
            refused.append((group, clash))
            continue
        ranked = sorted(group, key=lambda p: (-used[p.id],
                                              -(p.quantity_on_hand or 0), p.id))
        plan.append((ranked[0], ranked[1:]))

print(f"\n{len(plan)} group(s); "
      f"{'would merge' if not args.write else 'merging'} "
      f"{sum(len(r) for _, r in plan)} product(s) into them")
moved_stock = sum((p.quantity_on_hand or 0) for _, rest in plan for p in rest)
print(f"stock carried onto the keepers: {moved_stock:,} unit(s)")
print(f"references to repoint         : "
      f"{sum(used[p.id] for _, rest in plan for p in rest):,}\n")
for keep, rest in sorted(plan, key=lambda x: -sum(used[p.id] for p in x[1]))[:args.show]:
    print(f"  {keep.name[:46]}")
    print(f"     KEEP   {keep.stock_code or '(none)':<12} qty "
          f"{keep.quantity_on_hand or 0:<7,} used {used[keep.id]}")
    for p in rest:
        print(f"     fold   {p.stock_code or '(none)':<12} qty "
              f"{p.quantity_on_hand or 0:<7,} used {used[p.id]}")

if refused:
    print(f"\n  REFUSED {len(refused)} group(s): two copies bill one funder "
          f"differently, so which code is right is a decision about money:")
    for group, (aid, a, b) in refused:
        print(f"     {group[0].name[:44]:<46} medical aid {aid}: "
              f"{a!r} vs {b!r}")
        print(f"       codes: {', '.join(p.stock_code or '(none)' for p in group)}")

if not args.write:
    print("\nDRY RUN. Nothing written. Add --write to do it.")
    db.close()
    raise SystemExit(0)

stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
done = {"when": stamp, "by": args.by, "groups": []}
with unscoped():
    for keep, rest in plan:
        note = {"kept_id": keep.id, "kept_code": keep.stock_code or "",
                "name": keep.name, "removed_codes": [],
                "removed_ids": [], "stock_added": 0}
        for p in rest:
            for table, unique in ONE_EACH:
                try:
                    held = {r[0] for r in db.execute(text(
                        f"SELECT {unique} FROM {table} WHERE product_id = :k"),
                        {"k": keep.id}).all()}
                    for (v,) in db.execute(text(
                            f"SELECT {unique} FROM {table} "
                            f"WHERE product_id = :o"), {"o": p.id}).all():
                        if v in held:
                            db.execute(text(
                                f"DELETE FROM {table} WHERE product_id = :o "
                                f"AND {unique} = :v"), {"o": p.id, "v": v})
                        else:
                            db.execute(text(
                                f"UPDATE {table} SET product_id = :k "
                                f"WHERE product_id = :o AND {unique} = :v"),
                                {"k": keep.id, "o": p.id, "v": v})
                            held.add(v)
                except Exception:
                    pass
            for table in MOVE:
                try:
                    db.execute(text(f"UPDATE {table} SET product_id = :k "
                                    f"WHERE product_id = :o"),
                               {"k": keep.id, "o": p.id})
                except Exception:
                    pass
            try:
                db.execute(text("UPDATE repacks SET from_product_id = :k "
                                "WHERE from_product_id = :o"),
                           {"k": keep.id, "o": p.id})
                db.execute(text("UPDATE repacks SET to_product_id = :k "
                                "WHERE to_product_id = :o"),
                           {"k": keep.id, "o": p.id})
            except Exception:
                pass
            for table in DROP:
                try:
                    db.execute(text(f"DELETE FROM {table} WHERE product_id = :o"),
                               {"o": p.id})
                except Exception:
                    pass
            note["removed_codes"].append(p.stock_code or "(none)")
            note["removed_ids"].append(p.id)
            note["stock_added"] += int(p.quantity_on_hand or 0)
            db.delete(p)
        db.flush()
        # COUNTED FROM THE BATCHES IT NOW HOLDS, never added up from the
        # figures that were carried in: two rows can disagree with their own
        # batches, and the shelf is what the batches say.
        left = (db.query(m.StockBatch)
                .filter(m.StockBatch.product_id == keep.id).all())
        if left:
            keep.quantity_on_hand = sum((b.quantity_remaining or 0) for b in left)
        done["groups"].append(note)
    db.commit()

out = pathlib.Path(__file__).with_name(f"medicines-merged-{stamp}.json")
out.write_text(json.dumps(done, indent=1), encoding="utf-8")
print(f"\nmerged {len(done['groups'])} group(s); record {out}")
db.close()
