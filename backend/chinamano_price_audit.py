"""Every price and every margin at Care Xpress, against the branch's own sheet.

    python -E backend/chinamano_price_audit.py            # report, write nothing
    python -E backend/chinamano_price_audit.py --write    # apply
    python -E backend/chinamano_price_audit.py --undo FILE

TWO DIFFERENT FAULTS LIVE IN THIS DATA AND THEY HAVE DIFFERENT FIXES.

A COPYING FAULT is our figure disagreeing with the branch's. The branch is
right and we are wrong, and the fix is to take theirs. There turn out to be
almost none - which is worth knowing on its own, because it means the prices
people are complaining about are NOT a sync problem and no amount of
re-importing the sheet will touch a single one of them.

A PRICING FAULT is a figure both systems agree on that still loses money: a
retail under its own cost, or equal to it, or a sliver above it. Copying
cannot fix one, because the sheet says exactly the same thing. It needs a
price, and a price has to come from somewhere defensible.

IT COMES FROM THE PHARMACY ITSELF. 6,693 of the 16,269 priced rows on this
sheet - 41.1% - sit at EXACTLY cost x 1.5, and a 33.3% gross margin is the
median in every single department: MISC, OTC VATABLE, DISPENSARY, COSMETICS,
OTC NON VATABLE, CONSIGNMENT. That is not a number this tool picked. It is
the house rule, read off the house's own catalogue, and putting the rows
that break it back onto it is putting them where the other sixteen thousand
already are.

FOUR THINGS IT REFUSES TO DO, EACH LEARNED BY MEASURING RATHER THAN GUESSING:

1. IT WILL NOT PRICE OFF A DUPLICATED CODE. 18 stock codes appear twice on
   this sheet, 16 of them carrying different money - one code holding a 1.50
   lip balm and a 138.00 perfume. Keyed by code alone the second row wins
   silently, and that - not any real disagreement - was the whole of the "14
   prices that disagree with the sheet" an earlier pass of this script
   reported. They are resolved by name where the names allow it and reported
   where they do not.

2. IT WILL NOT COPY ACROSS A NAME IT CANNOT RECOGNISE. On 194 codes our name
   and theirs are different products, not different spellings: DEXTROSE 5%
   against DEXTROSE 10%, ACTEMRA 400MG against ACTIFED, COTTON WOOL 125G
   against 100G. A price copied across one of those is the wrong price on
   the wrong medicine, which is worse than the stale one it replaced.

3. IT WILL NOT TREAT AN ABSURD COST AS A CHEAP PRICE. A fleece throw selling
   at 14.00 with a cost of 1,083.00 is not a 98% loss, it is a broken cost,
   and cost x 1.5 would put a 1,624.50 blanket on the shelf. Where the rule
   would move a price more than MOVE_MAX times, the COST is the suspect and
   the row is reported instead of written.

4. IT WILL NOT INVENT A COST. A row with no price and no cost has nothing to
   derive a price from, and guessing one is making up a number and filing it
   as data. Those are listed by name for somebody holding an invoice.

Everything it does write is reversible with --undo and the file it leaves.
"""
import argparse, io, json, os, re, sys, datetime
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SHEET = r"C:/Users/PC/Downloads/Chinamano Stock sheetn.xlsx"
#: A cent. Below this, two prices are the same price.
CENT = 0.005
#: The house rule, read off the house's own catalogue: cost x 1.5, a 33.3%
#: gross margin. 41.1% of their priced rows are already exactly this.
HOUSE = 1.5
#: Under this a margin does not cover the cost of handling the line. Every
#: department's median is 33.3%, so 10% is generous as a floor.
THIN_GP = 10.0
#: Below this a cost is a placeholder somebody typed, not money that was
#: paid. The same threshold `price_sanity.REAL_COST` uses on uploads.
REAL_COST = 0.05
#: How far the house rule may move a price that already had one before the
#: COST becomes the likelier suspect. Chosen from the data: the moves form
#: two clear populations - 161 under 2x and 29 between 2x and 3x, which are
#: ordinary thin margins, then a gap, then 35 of 3x to 750x which are broken
#: costs to a row.
MOVE_MAX = 3.0


def flat(s):
    """A name with everything that is not a letter or digit taken out."""
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def same_thing(ours, theirs):
    """Is this the same product, allowing for two systems' spelling?"""
    a, b = flat(ours), flat(theirs)
    if not a or not b:
        return None                      # nothing to judge on
    return a == b or a.startswith(b[:14]) or b.startswith(a[:14])


def load_env():
    """Read SEED_TARGET_URL out of backend/.env without printing it."""
    here = os.path.dirname(os.path.abspath(__file__))
    for line in io.open(os.path.join(here, ".env"), encoding="utf-8"):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    sys.exit("no SEED_TARGET_URL in backend/.env")


def read_sheet():
    """STOCKCD -> every row carrying it, because some carry two."""
    import openpyxl
    wb = openpyxl.load_workbook(SHEET, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows, head = defaultdict(list), None
    for r in ws.iter_rows(values_only=True):
        if head is None:
            if r and r[0] == "STOCKCD":
                head = {n: i for i, n in enumerate(r) if n}
            continue
        code = str(r[head["STOCKCD"]] or "").strip().upper()
        if not code:
            continue
        def num(col):
            try: return float(r[head[col]])
            except (TypeError, ValueError, KeyError): return None
        rows[code].append({
            "descr": (r[head["DESCR"]] or "").strip(),
            "soh": num("STOCKOH") or 0, "retail": num("RETAIL"),
            "cost": num("COST"), "packsize": num("PACKSIZE"),
            "dept": (r[head["DEPDESCR"]] or "?")})
    return rows


def gp(price, cost):
    """Gross margin per cent, or None when it cannot be worked out."""
    if not price or price <= 0 or cost is None or cost <= 0:
        return None
    return (price - cost) / price * 100.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--undo", metavar="FILE")
    ap.add_argument("--pharmacy", type=int, default=5)
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    engine = create_engine(load_env())

    if args.undo:
        back = json.load(io.open(args.undo, encoding="utf-8"))["changes"]
        with engine.begin() as c:
            for ch in back:
                c.execute(text("update products set unit_price=:p, cost_price=:c"
                               " where id=:i"),
                          {"p": ch["was_price"], "c": ch["was_cost"], "i": ch["id"]})
        print(f"put {len(back):,} products back as they were")
        return

    sheet = read_sheet()
    # RAW SQL, DELIBERATELY. `SessionLocal` carries the tenant scope and a
    # script has no request to take a pharmacy from, so the ORM answered this
    # with 0 of 17,601 products - an empty shop rather than a missing scope.
    # A read that has to be right about money names its pharmacy in the WHERE
    # clause, where anybody can see which shop it is talking about.
    with engine.connect() as c:
        prods = c.execute(text(
            "select id, name, stock_code, unit_price, cost_price"
            "  from products where pharmacy_id = :p order by id"),
            {"p": args.pharmacy}).all()

    print(f"the sheet carries {sum(len(v) for v in sheet.values()):,} rows"
          f" under {len(sheet):,} stock codes")
    print(f"pharmacy {args.pharmacy} carries {len(prods):,} products\n")

    tally = Counter()
    changes, held, cannot = [], [], []

    for pid, name, code, price, cost in prods:
        code = (code or "").strip().upper()
        price, cost = float(price or 0), float(cost or 0)
        rows = sheet.get(code) or []

        # WHICH ROW OF THEIRS IS THIS PRODUCT, IF ANY.
        row, trust = None, ""
        if len(rows) == 1:
            row = rows[0]
            agrees = same_thing(name, row["descr"])
            trust = "ours" if agrees is False else "sheet"
            if agrees is False:
                tally["the sheet's name is a different product"] += 1
        elif len(rows) > 1:
            hits = [r for r in rows if same_thing(name, r["descr"])]
            if len(hits) == 1:
                row, trust = hits[0], "sheet"
                tally["a duplicated code, told apart by name"] += 1
            else:
                trust = "ours"
                tally["a duplicated code nothing can tell apart"] += 1
                held.append({"id": pid, "name": name, "stock_code": code,
                             "why": "this code appears more than once on the "
                                    "sheet and the names cannot tell them apart"})
        else:
            trust = "ours"
            tally["not on the branch sheet at all"] += 1

        new_price, new_cost, why = price, cost, []

        # 1. THE COPYING FAULT - only where the row is certainly this product.
        if row and trust == "sheet":
            if row["cost"] is not None and row["cost"] > 0 \
                    and abs(cost - row["cost"]) > CENT:
                new_cost = row["cost"]
                why.append(f"cost {cost:.2f} was not the sheet's {new_cost:.2f}")
                tally["our cost disagreed with the sheet"] += 1
            if row["retail"] is not None and row["retail"] > 0 \
                    and abs(price - row["retail"]) > CENT:
                new_price = row["retail"]
                why.append(f"price {price:.2f} was not the sheet's {new_price:.2f}")
                tally["our price disagreed with the sheet"] += 1

        # 2. THE PRICING FAULT, on the figures as they now stand.
        margin = gp(new_price, new_cost)
        soh = row["soh"] if row else None
        if new_cost <= REAL_COST:
            if new_price <= 0:
                cannot.append({"id": pid, "name": name, "stock_code": code,
                               "soh": soh,
                               "why": "no price, and no cost to work one out from"})
                tally["cannot be priced: nothing to go on"] += 1
            else:
                tally["priced, but no cost on file to judge it by"] += 1
        elif new_price <= 0 or margin is None or margin < THIN_GP:
            want = round(new_cost * HOUSE, 2)
            kind = ("had no price at all" if new_price <= 0 else
                    "sold BELOW its own cost" if new_price < new_cost - CENT else
                    "sold at exactly its cost" if abs(new_price - new_cost) <= CENT
                    else f"made under {THIN_GP:.0f}% gross")
            # THE COST IS THE SUSPECT WHEN THE MOVE IS ABSURD.
            if new_price > 0 and want / new_price > MOVE_MAX:
                held.append({"id": pid, "name": name, "stock_code": code,
                             "soh": soh, "price": round(new_price, 2),
                             "cost": round(new_cost, 2),
                             "would_become": want,
                             "why": f"the rule would move this {want/new_price:.0f}x, "
                                    f"so the cost of {new_cost:.2f} is the likelier "
                                    f"mistake, not the price of {new_price:.2f}"})
                tally["held back: the COST looks wrong, not the price"] += 1
            else:
                why.append(f"{kind}, {new_price:.2f} -> {want:.2f} "
                           f"(cost {new_cost:.2f} x {HOUSE})")
                tally["repriced, because it " + kind] += 1
                new_price = want

        if why:
            changes.append({
                "id": pid, "name": name, "stock_code": code,
                "dept": row["dept"] if row else "", "soh": soh,
                "was_price": round(price, 2), "price": round(new_price, 2),
                "was_cost": round(cost, 2), "cost": round(new_cost, 2),
                "gp_before": (round(g, 1) if (g := gp(price, cost)) is not None else None),
                "gp_after": round(gp(new_price, new_cost) or 0, 1),
                "why": "; ".join(why)})

    for k, v in tally.most_common():
        print(f"  {k:<48}{v:>8,}")

    print(f"\n{len(changes):,} products to change."
          f"  {len(held):,} held back for somebody to look at."
          f"  {len(cannot):,} cannot be priced at all.")
    onshelf = [c for c in changes if (c["soh"] or 0) > 0]
    if onshelf:
        lost = sum((c["cost"] - c["was_price"]) * (c["soh"] or 0)
                   for c in onshelf if c["was_price"] < c["cost"])
        print(f"  {len(onshelf):,} of the changes have stock on the shelf today,"
              f" giving away {lost:,.2f}")

    stamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       f"price-audit-{stamp}.json")
    io.open(out, "w", encoding="utf-8").write(json.dumps(
        {"house_multiplier": HOUSE, "changes": changes,
         "held_back": held, "cannot_be_priced": cannot}, indent=1, default=str))
    print(f"\nevery row of it is in backend/{os.path.basename(out)}")

    if not args.write:
        print("\nnothing was written. --write applies it; --undo FILE puts it back.")
        return

    with engine.begin() as c:
        for ch in changes:
            c.execute(text("update products set unit_price=:p, cost_price=:c"
                           " where id=:i"),
                      {"p": ch["price"], "c": ch["cost"], "i": ch["id"]})
    print(f"\nwritten: {len(changes):,} products.")


if __name__ == "__main__":
    main()
