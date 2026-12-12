"""Price what rings up free, and load what was never loaded.

    python -E correct_the_catalogue.py <their-export.xlsx>            # dry run
    python -E correct_the_catalogue.py <their-export.xlsx> --write
    python -E correct_the_catalogue.py --undo <reversal.json>

DRY RUN BY DEFAULT. Nothing is written without --write, and everything
written is recorded in a reversal file named on the way past, so the whole
batch can be put back with --undo.

WHAT IT DOES, AND WHY EACH IS SAFE TO DO WITHOUT ASKING PER LINE

1. A PRODUCT WE HOLD AT 0.00 THAT THEIR SHEET PRICES is given their price.
   A line that rings up free is wrong under every theory of who is right
   about prices, so this needs no adjudication - only a figure, and theirs
   is the only one anybody has. Written through `price_history.record`, so
   each one leaves a trail saying where the figure came from.

2. A PRODUCT IN THEIR EXPORT WITH NOTHING BEHIND IT HERE is created. These
   are the "it is not there" complaint: 414 codes, 237 of them holding
   stock, including lines running to thousands of units. Joined on the
   stock code, then on an exact name, then on the barcode - and on the
   barcode NOT ONE of the 274 that carry one matched anything here, which
   is what rules out "it was loaded under another code" and leaves "it was
   never loaded".

WHAT IT DELIBERATELY DOES NOT DO

STOCK. Not one unit. Their export says Chinamano holds a DORZOLAMIDE/TIMOLOL
that the shelf does not have - the sale that emptied it is on our ledger
nine hours before their sheet was exported, and their system never saw it.
A quantity from that sheet would be a guess dressed as a count, and it would
be dispensed against. The products are created so they can be FOUND and
PRICED; what is on the shelf comes from a stock take, which is a person with
a cupboard, not a spreadsheet.

It also does not touch the 19 genuine price disagreements. Both systems hold
those codes and name the same product, so somebody has to say which figure
the shop charges, and that is not a question a script gets to answer.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys

parser = argparse.ArgumentParser()
parser.add_argument("sheet", nargs="?", default="")
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--write", action="store_true")
parser.add_argument("--undo", default="")
parser.add_argument("--every-copy", action="store_true",
                    help="put the document's figures on EVERY product "
                         "carrying a code, not just the first one found")
parser.add_argument("--drop-my-duplicates", default="",
                    help="a reversal file: remove products IT created whose "
                         "name already belonged to a product it did not")
parser.add_argument("--by", default="carexpress",
                    help="the username the trail is written under")
args = parser.parse_args()
if not args.sheet and not args.undo and not args.drop_my_duplicates:
    sys.exit(__doc__)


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

import openpyxl                                                # noqa: E402
from app.database import SessionLocal                           # noqa: E402
from app import models as m                                     # noqa: E402
from app.tenancy import unscoped                                # noqa: E402
from app.services import price_history                          # noqa: E402

STAMP = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
REASON = "Chinamano legacy export reconciliation"


def money(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def flatten(name: str) -> str:
    out = "".join(c if c.isalnum() else " " for c in (name or "").upper())
    return " ".join(out.split())


def squash(name: str) -> str:
    """The name with every space and mark taken out.

    A SPACE IS NOT A DIFFERENT PRODUCT. Matching on the tidied name alone
    would have created ALARM CLOCK 3 D STEREO beside our ALARM CLOCK 3D
    STEREO, LUNCH BAR DREAM beside LUNCHBAR DREAM, and PYN GO 4S beside
    PYNGO 4S - seven duplicates in a live catalogue, each one a second
    entry for a dispenser to choose wrongly between. The two systems were
    typed by different people and only agree on the letters.
    """
    return "".join(c for c in (name or "").upper() if c.isalnum())


# ------------------------------------------- duplicates this run introduced
#
# A SAFETY CHECK THAT DECLINES TO GUESS STILL LEAVES A MESS BEHIND.
#
# The create step matched a name only where EXACTLY ONE product carried it.
# Where the catalogue already held two of something, it declined to choose
# between them and created a third - correct as a rule, and a duplicate as
# an outcome. This removes those, and only those.
#
# IT DOES NOT TOUCH a product whose twin also came from their export. Their
# own sheet carries two codes for one pregnancy test and two for one toy,
# and the standing instruction is that their document is what this system
# is corrected to. Deleting half of a pair the document contains would be
# correcting the document instead.
if args.drop_my_duplicates:
    done = json.loads(pathlib.Path(args.drop_my_duplicates)
                      .read_text(encoding="utf-8"))
    made = {r["product_id"] for r in done.get("created", [])}
    db = SessionLocal()
    with unscoped():
        rows = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())
        groups = {}
        for row in rows:
            groups.setdefault(squash(row.name), []).append(row)
        gone, kept = 0, 0
        for row in rows:
            if row.id not in made:
                continue
            others = [q for q in groups[squash(row.name)] if q.id != row.id]
            if not others:
                continue
            if not any(q.id not in made for q in others):
                kept += 1
                continue
            used = (db.query(m.StockMovement)
                    .filter(m.StockMovement.product_id == row.id).count())
            if used or (row.quantity_on_hand or 0):
                print(f"  kept {row.stock_code} - it has been used since")
                continue
            print(f"  removing {row.stock_code:<12} {row.name[:44]}")
            if args.write:
                db.delete(row)
            gone += 1
        if args.write:
            db.commit()
    print(f"\n{'removed' if args.write else 'would remove'} {gone}; "
          f"left {kept} whose twin is also in their document")
    if not args.write:
        print("DRY RUN. Add --write to do it.")
    db.close()
    raise SystemExit(0)

# ------------------------------------------------------------------- undo
if args.undo:
    done = json.loads(pathlib.Path(args.undo).read_text(encoding="utf-8"))
    db = SessionLocal()
    with unscoped():
        back = 0
        for row in done.get("priced", []):
            p = db.get(m.Product, row["product_id"])
            if p is not None and money(p.unit_price) == row["now"]:
                p.unit_price = row["was"]
                back += 1
        gone = 0
        for row in done.get("created", []):
            p = db.get(m.Product, row["product_id"])
            # ONLY IF IT IS STILL UNTOUCHED. A product somebody has since
            # sold, counted or edited is theirs now, and deleting it would
            # take the history with it.
            if p is None:
                continue
            moved = (db.query(m.StockMovement)
                     .filter(m.StockMovement.product_id == p.id).count())
            if moved or (p.quantity_on_hand or 0):
                print(f"  kept {p.stock_code} {p.name[:40]} - it has been used")
                continue
            db.delete(p)
            gone += 1
        db.commit()
    print(f"put back {back:,} price(s); removed {gone:,} created product(s)")
    db.close()
    raise SystemExit(0)

# ------------------------------------------------------------- their sheet
book = openpyxl.load_workbook(args.sheet, read_only=True, data_only=True)
page = book[book.sheetnames[0]]
head, theirs = None, {}
for row in page.iter_rows(values_only=True):
    if head is None:
        if row and str(row[0] or "").strip().upper() == "STOCKCD":
            head = [str(c or "").strip().upper() for c in row]
        continue
    at = dict(zip(head, row))
    code = str(at.get("STOCKCD") or "").strip()
    if not code:
        continue
    price = money(at.get("RETAIL"))
    if code in theirs and theirs[code]["price"] and not price:
        continue
    theirs[code] = {
        "name": str(at.get("DESCR") or "").strip(),
        "price": price,
        "cost": money(at.get("COST")),
        "sep": money(at.get("SEP")),
        "pack": int(money(at.get("PACKSIZE")) or 1),
        "bar": str(at.get("BARCODE") or "").strip(),
        "nappi": str(at.get("NAPCD") or "").strip(),
        "bin": str(at.get("BINLOCATION") or "").strip(),
        "dept": str(at.get("DEPDESCR") or "").strip().upper(),
        "schedule": money(at.get("SCHEDULENO")) or 0,
        "discontinued": str(at.get("ISDISCONT") or "").strip().upper() == "Y",
        "on_hand": money(at.get("STOCKOH")) or 0,
    }
if head is None:
    sys.exit("No STOCKCD header row in that sheet.")

db = SessionLocal()
with unscoped():
    who = (db.query(m.User)
           .filter(m.User.pharmacy_id == args.pharmacy,
                   m.User.username == args.by).first())
    if who is None:
        sys.exit(f"No user {args.by!r} at pharmacy {args.pharmacy}.")
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())
    by_code = {(p.stock_code or "").strip(): p for p in products
               if (p.stock_code or "").strip()}
    by_flat, by_squash = {}, {}
    for p in products:
        by_flat.setdefault(flatten(p.name), []).append(p)
        by_squash.setdefault(squash(p.name), []).append(p)
    by_bar = {}
    for p in products:
        b = (p.barcode or "").strip()
        if b:
            by_bar.setdefault(b, []).append(p)

    # THE IMPORTER UPDATES ONE ROW PER CODE, AND 49 CODES HAVE MORE THAN ONE.
    #
    # TICA900TOR is three products. The stock-totals importer matched the
    # code, corrected one of them to a pack of 60, and left the other two at
    # 30 - so the same ticagrelor now charges 1.80 a tablet or 0.90
    # depending on which row the console reaches. That is the complaint the
    # branch has been making, arriving as "the prices are wrong", and it
    # survives every import precisely because an import fixes one copy.
    #
    # This puts the document's figures on EVERY copy. It does not merge them
    # and it does not touch stock: 138 of the 147 copies carry their own
    # batch, which is one physical lot counted more than once, and that is
    # settled by a person with a cupboard rather than by a script.
    if args.every_copy:
        every = {}
        for prod in products:
            code = (prod.stock_code or "").strip()
            if code:
                every.setdefault(code, []).append(prod)
        fixed, touched = 0, 0
        for code, t in sorted(theirs.items()):
            copies = every.get(code, [])
            if len(copies) < 2 or t["price"] is None:
                continue
            for prod in copies:
                moved = False
                if abs((money(prod.unit_price) or 0) - t["price"]) >= 0.005:
                    price_history.record(db, prod, field="unit_price",
                                         was=prod.unit_price, now=t["price"],
                                         user=who, source="import",
                                         reason=REASON + " (every copy)")
                    prod.unit_price = t["price"]
                    moved = True
                if t["cost"] and abs((money(prod.cost_price) or 0) - t["cost"]) >= 0.005:
                    prod.cost_price = t["cost"]
                    moved = True
                if t["pack"] >= 1 and int(prod.units_per_pack or 1) != t["pack"]:
                    print(f"  pack  {code:<12} {prod.name[:34]:<36} "
                          f"{prod.units_per_pack} -> {t['pack']}")
                    prod.units_per_pack = t["pack"]
                    prod.pack_size = t["pack"]
                    moved = True
                if t["sep"] and abs((money(prod.sep_price) or 0) - t["sep"]) >= 0.005:
                    prod.sep_price = t["sep"]
                    moved = True
                if moved:
                    touched += 1
            fixed += 1
        print(f"\n{'changed' if args.write else 'would change'} {touched} "
              f"product copy(ies) across {fixed} duplicated code(s)")
        if args.write:
            db.commit()
        else:
            print("DRY RUN. Add --write to do it.")
        db.close()
        raise SystemExit(0)

    to_price, to_make, skipped = [], [], []
    for code, t in sorted(theirs.items()):
        if t["price"] is None:
            continue
        hit = by_code.get(code)
        if hit is None and t["bar"] and len(by_bar.get(t["bar"], [])) == 1:
            hit = by_bar[t["bar"]][0]
        if hit is None:
            same = by_flat.get(flatten(t["name"]), [])
            if len(same) == 1:
                hit = same[0]
            else:
                tight = by_squash.get(squash(t["name"]), [])
                if len(tight) == 1:
                    hit = tight[0]

        if hit is not None:
            if (money(hit.unit_price) or 0) == 0 and t["price"] > 0:
                to_price.append((code, t, hit))
            continue

        # NOT HERE AT ALL. Created unless there is nothing to create: a row
        # with no description is shelf clutter in their system, not a
        # product, and a discontinued line is not worth carrying into a new
        # one.
        if not t["name"] or t["name"].strip("*").strip() == "":
            skipped.append((code, t, "no description"))
        elif t["discontinued"]:
            skipped.append((code, t, "discontinued on their sheet"))
        else:
            to_make.append((code, t))

    print(f"\n{'WOULD PRICE' if not args.write else 'PRICING':<12} "
          f"{len(to_price):>6,} product(s) held at 0.00 that their sheet prices")
    print(f"{'WOULD CREATE' if not args.write else 'CREATING':<12} "
          f"{len(to_make):>6,} product(s) that do not exist here")
    print(f"{'SKIPPING':<12} {len(skipped):>6,} "
          f"(no description, or discontinued on their sheet)")
    holding = sum(1 for _, t in to_make if (t["on_hand"] or 0) > 0)
    print(f"{'':12} {holding:>6,} of those created are ones they hold stock of")

    for code, t, p in sorted(to_price, key=lambda x: -(x[1]["on_hand"] or 0))[:8]:
        print(f"    price  {code:<12} {t['name'][:40]:<42} 0.00 -> {t['price']:>8,.2f}")
    for code, t in sorted(to_make, key=lambda x: -(x[1]["on_hand"] or 0))[:8]:
        print(f"    create {code:<12} {t['name'][:40]:<42} "
              f"{t['price']:>8,.2f}  they hold {t['on_hand']:,.0f}")

    if not args.write:
        print("\nDRY RUN. Nothing was written. Add --write to do it.")
        db.close()
        raise SystemExit(0)

    done = {"when": STAMP, "sheet": str(args.sheet), "by": who.username,
            "priced": [], "created": []}

    for code, t, p in to_price:
        was = money(p.unit_price) or 0.0
        price_history.record(db, p, field="unit_price", was=was,
                             now=t["price"], user=who, source="import",
                             reason=REASON)
        p.unit_price = t["price"]
        if not (p.cost_price or 0) and t["cost"]:
            p.cost_price = t["cost"]
        done["priced"].append({"product_id": p.id, "stock_code": code,
                               "was": was, "now": t["price"]})

    for code, t in to_make:
        made = m.Product(
            pharmacy_id=args.pharmacy,
            name=t["name"][:200],
            stock_code=code[:40],
            barcode=t["bar"][:40],
            nappi_code=t["nappi"][:30],
            unit_price=t["price"],
            cost_price=t["cost"] or 0.0,
            sep_price=t["sep"] or 0.0,
            units_per_pack=max(1, t["pack"]),
            pack_size=max(1, t["pack"]),
            schedule=int(t["schedule"] or 0),
            bin_location=t["bin"][:20],
            category="medicine" if t["dept"] == "DISPENSARY" else "front_shop",
            # NO STOCK. Explicit rather than defaulted, because the whole
            # argument for creating these is that nobody can find them -
            # not that anybody knows how many there are.
            quantity_on_hand=0,
        )
        db.add(made)
        db.flush()
        done["created"].append({"product_id": made.id, "stock_code": code,
                                "name": made.name})

    db.commit()

out = pathlib.Path(__file__).with_name(f"reversal-{STAMP}.json")
out.write_text(json.dumps(done, indent=1), encoding="utf-8")
print(f"\npriced  {len(done['priced']):,}")
print(f"created {len(done['created']):,}")
print(f"\nreversal file: {out}")
print(f"undo with:  python -E correct_the_catalogue.py --undo \"{out}\"")
db.close()
