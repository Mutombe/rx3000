"""Compare a branch's own stock export against what RX5000 charges.

    python -E what_do_their_prices_say.py "C:/path/Chinamano Stock sheetn.xlsx"
    python -E what_do_their_prices_say.py <sheet> --pharmacy 5 --worst 40

READ ONLY. It writes nothing anywhere.

WHY THIS EXISTS

"The prices are extremely wrong" is said about a whole shop, and answered
with one product at a time - which settles nothing, because a counter
assistant meets a different product every time and the next one is wrong
again. The complaint is about a DISTRIBUTION and it has to be measured as
one: how many agree, how many differ, by how much, and in which direction.

The sheet is the branch's own legacy export, so its RETAIL column is the
figure the staff believe. Ours is `products.unit_price`. The join is
STOCKCD against `products.stock_code`, which is the pharmacy's own code and
the only thing that means the same in both systems - a name match would pair
DORZOLAMIDE with DORZOLAMIDE/TIMOLOL and invent a fault that is not there.

WHAT IT SEPARATES, because these are four different problems:

  missing      in their sheet, no such stock code here - nothing to price
  no price     we hold the product at 0.00, so it rings up free
  differs      both priced, and not the same figure
  agrees       both priced the same, to the cent

A product we price at 0.00 is counted apart from one we price wrongly. One
is an empty field and the other is a wrong answer, and lumping them together
hides the one that can be fixed by loading a number.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys

parser = argparse.ArgumentParser()
parser.add_argument("sheet", help="the branch's stock export (.xlsx)")
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--worst", type=int, default=25,
                    help="how many of the biggest gaps to print")
parser.add_argument("--local", action="store_true",
                    help="read the local database instead of the hosted one")
args = parser.parse_args()


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


if not args.local:
    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

import openpyxl                                              # noqa: E402
from app.database import SessionLocal                         # noqa: E402
from app import models as m                                   # noqa: E402
from app.tenancy import unscoped                              # noqa: E402


def money(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def read_the_sheet(path: str) -> dict:
    """Their export, keyed by stock code. The header row is found, not assumed."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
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
        # LAST ONE WINS IS WRONG HERE. A code can appear once per department,
        # so keep the row that carries a price rather than whichever came last.
        price = money(at.get("RETAIL"))
        if code in theirs and theirs[code]["price"] and not price:
            continue
        theirs[code] = {"name": str(at.get("DESCR") or "").strip(),
                        "price": price,
                        "cost": money(at.get("COST")),
                        "on_hand": money(at.get("STOCKOH")) or 0}
    if head is None:
        sys.exit("No STOCKCD header row in that sheet - is it a stock export?")
    return theirs


theirs = read_the_sheet(args.sheet)
db = SessionLocal()
with unscoped():
    ours = {}
    for p in (db.query(m.Product)
              .filter(m.Product.pharmacy_id == args.pharmacy).all()):
        code = (p.stock_code or "").strip()
        if code:
            ours[code] = p

missing, no_price, both_zero, differs, agrees = [], [], [], [], 0
for code, t in theirs.items():
    if t["price"] is None:
        continue
    p = ours.get(code)
    if p is None:
        missing.append((code, t))
        continue
    mine = money(p.unit_price) or 0.0
    # BOTH AT ZERO IS NOT THE SAME FAULT AS ONE AT ZERO, and counting them
    # together overstates the second by the size of the first. Their own
    # export carries hundreds of lines priced 0.00 - discontinued shelf
    # clutter, a row called "**********", a Bible cover - and a product
    # neither system prices is not a pricing error at all. The one that
    # matters is the product THEY price and WE do not: that one rings up
    # free at the till.
    if mine == 0 and t["price"] == 0:
        both_zero.append((code, t))
    elif mine == 0:
        no_price.append((code, t, p))
    elif abs(mine - t["price"]) < 0.005:
        agrees += 1
    else:
        gap = mine - t["price"]
        pct = (gap / t["price"] * 100) if t["price"] else 0.0
        differs.append((abs(pct), code, t, p, mine, gap, pct))

priced = len([1 for t in theirs.values() if t["price"] is not None])
print(f"\nTheir sheet holds {len(theirs):,} stock codes, {priced:,} of them "
      f"with a retail price.")
print(f"RX5000 pharmacy {args.pharmacy} holds {len(ours):,} products carrying "
      f"a stock code.\n")
seen = priced or 1
print(f"  agrees to the cent      {agrees:>7,}   {agrees / seen * 100:>5.1f}%")
print(f"  differs                 {len(differs):>7,}   "
      f"{len(differs) / seen * 100:>5.1f}%")
print(f"  we hold it at 0.00      {len(no_price):>7,}   "
      f"{len(no_price) / seen * 100:>5.1f}%   <- THEY price it, we ring it "
      f"up free")
print(f"  neither prices it       {len(both_zero):>7,}   "
      f"{len(both_zero) / seen * 100:>5.1f}%   <- 0.00 on both sides, not a "
      f"disagreement")
print(f"  no such code here       {len(missing):>7,}   "
      f"{len(missing) / seen * 100:>5.1f}%   <- nothing to price")

if differs:
    over = [d for d in differs if d[5] > 0]
    under = [d for d in differs if d[5] < 0]
    pcts = sorted(d[6] for d in differs)
    mid = pcts[len(pcts) // 2]
    print(f"\nOf the {len(differs):,} that differ: we are DEARER on "
          f"{len(over):,} and CHEAPER on {len(under):,}.")
    print(f"The middle one is {mid:+.1f}% against their sheet.")
    print(f"\nThe {min(args.worst, len(differs))} widest, by percentage:")
    print(f"  {'code':<12} {'medicine':<40} {'theirs':>9} {'ours':>9} "
          f"{'gap':>9} {'on hand':>8}")
    print("  " + "-" * 92)
    for _, code, t, p, mine, gap, pct in sorted(differs, reverse=True)[:args.worst]:
        print(f"  {code:<12} {t['name'][:39]:<40} {t['price']:>9,.2f} "
              f"{mine:>9,.2f} {pct:>+8.1f}% {t['on_hand']:>8,.0f}")

# "IT IS NOT THERE" IS A DIFFERENT COMPLAINT FROM "THE PRICE IS WRONG",
# and it is the one worth counting. A code in their export with nothing
# behind it here cannot be sold at all - the assistant searches, finds
# nothing, and reports it as the system being wrong, which is fair enough
# from where they are standing. The ones that matter are those their own
# sheet says they are HOLDING: a line they will be reached for this week.
if missing:
    held = sorted((t["on_hand"], code, t) for code, t in missing
                  if (t["on_hand"] or 0) > 0)
    print(f"\n{len(missing):,} of their codes have no product here at all. "
          f"{len(held):,} of those are ones their sheet says they HOLD "
          f"STOCK of - which is what an assistant reaches for and cannot "
          f"find.")
    if held:
        print(f"\n  {'code':<12} {'medicine':<44} {'theirs':>9} {'they hold':>10}")
        print("  " + "-" * 79)
        for on_hand, code, t in list(reversed(held))[:30]:
            print(f"  {code:<12} {(t['name'] or '(no description)')[:43]:<44} "
                  f"{t['price']:>9,.2f} {on_hand:>10,.0f}")

# A CODE THAT DOES NOT MATCH IS NOT A PRODUCT THAT IS NOT THERE.
#
# MAC02290 in their export is MAC0229 here, one trailing digit apart, and
# their LIBRAX is ours under an entirely different code. So the medicine is
# on the shelf, the assistant finds it, and the price they meet is nothing
# like the one on their list - which is exactly the complaint, arriving as
# "the prices are wrong" because that is what it looks like from the
# counter.
#
# Matched on the NAME, normalised, and only where the name is identical.
# Never on a fragment: `a-wrong-suffix-answers-as-someone-else` applies to
# medicines too, and DORZOLAMIDE is not DORZOLAMIDE/TIMOLOL. Reported as
# CANDIDATES, because a name match is a question and a code match is an
# answer - and the pack size is printed on both sides, since a price per
# pack of 100 set against a price per tablet is not a disagreement at all.
def flatten(name: str) -> str:
    out = "".join(c if c.isalnum() else " " for c in (name or "").upper())
    return " ".join(out.split())


if missing:
    by_name = {}
    for code, prod in ours.items():
        by_name.setdefault(flatten(prod.name), []).append(prod)
    same_name, truly_absent = [], 0
    for code, t in missing:
        hit = by_name.get(flatten(t["name"]), [])
        if len(hit) == 1:
            same_name.append((code, t, hit[0]))
        else:
            truly_absent += 1
    print(f"\nOf those {len(missing):,}: {len(same_name):,} are here under a "
          f"DIFFERENT STOCK CODE with exactly the same name, and "
          f"{truly_absent:,} have no name match at all.")
    if same_name:
        pack_apart = [x for x in same_name
                      if (x[2].units_per_pack or 1) != 1]
        print(f"{len(pack_apart):,} of the {len(same_name):,} are a pack here "
              f"and a single unit on their sheet, so the two prices are not "
              f"even the same question.")
        print(f"\n  {'their code':<12} {'our code':<12} {'medicine':<34} "
              f"{'theirs':>9} {'ours':>9} {'our pack':>9} {'they hold':>10}")
        print("  " + "-" * 101)
        worst = sorted(same_name,
                       key=lambda x: -(x[1]["on_hand"] or 0))[:20]
        for code, t, prod in worst:
            print(f"  {code:<12} {(prod.stock_code or '-'):<12} "
                  f"{t['name'][:33]:<34} {t['price']:>9,.2f} "
                  f"{money(prod.unit_price) or 0:>9,.2f} "
                  f"{prod.units_per_pack or 1:>9,} {t['on_hand']:>10,.0f}")

if no_price:
    print(f"\n{len(no_price):,} product(s) we hold at 0.00 that their sheet "
          f"prices. The first {min(15, len(no_price))}:")
    for code, t, p in no_price[:15]:
        print(f"  {code:<12} {t['name'][:46]:<48} theirs {t['price']:>8,.2f}")
db.close()
