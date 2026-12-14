"""Carry Chinamano's year of trade over from Propharm into `product_months`.

WHAT THIS FILE IS AND IS NOT

Their "Stock Usage & History" export is a MONTHLY TOTAL per line: twelve
months of quantity used, quantity purchased, and the cost and retail price
that applied. There are no movements under those totals - no sale, no batch,
no person, no day.

So it goes into `product_months`, which exists for exactly this and is read
only by reordering and forecasting. It does not go into `StockMovement`.
Twelve fabricated movements per line would be a year of events nobody made,
indistinguishable from real ones the moment they are stored, and every report
that trusts the movement log would quietly stop being about what happened.

THEIR QUANTITIES ARE IN PACKS, AND THIS WAS MEASURED RATHER THAN ASSUMED

The same group's other export counts units, and getting this backwards turns
a 500g tub into 500 of them. Two tests, both on the file itself:

  913 of 2,589 non-zero monthly quantities are FRACTIONAL. A count of
  physical units cannot be 2.051; a pack count divided out of a unit count
  routinely is.

  `StockOH` against our own `quantity_on_hand`, on 431 comparable lines,
  matches as packs 258 times and as units 5.

So every quantity is multiplied by `units_per_pack` on the way in and stored
in UNITS, which is what the rest of the system means by a quantity. The
prices are left per pack, which is what `products.cost_price` means too.

    python -E chinamano_stock_history.py            # say what it would do
    python -E chinamano_stock_history.py --write
    python -E chinamano_stock_history.py --undo
"""

from __future__ import annotations

import os
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent

SHEET = (r"C:\Users\PC\AppData\Local\Temp\claude\f75bc92afcbc0b3b"
         r"\6d5bc22f-b856-4dc0-91e1-75f436accb9d\scratchpad\su\stock-usage.xlsx")

PHARMACY = 5
BRANCH_CODE = "CX-CHI"
#: Stamped on every row so carried-over history can be told from our own, and
#: so `--undo` can take back exactly what this put in and nothing else.
SOURCE = "Propharm stock usage 13 Dec 2026"


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def month_of(label: str) -> date | None:
    """`202605 Quantity` -> 1 May 2026. Anything else -> None.

    `TP0Qty` and its companions are deliberately not matched. TP0 is the
    period in progress, which is a different kind of fact from a closed month
    and would be re-stated by the next export - and a row that changes meaning
    between two loads of the same file is the one thing the unique index
    cannot protect anybody from.
    """
    head = label.split(" ")[0]
    if len(head) != 6 or not head.isdigit():
        return None
    year, mon = int(head[:4]), int(head[4:])
    if not (2000 <= year <= 2100 and 1 <= mon <= 12):
        return None
    return date(year, mon, 1)


def number(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def read_sheet() -> tuple[list[dict], dict[str, dict[str, int]]]:
    """The rows, and where each month's four figures live in them."""
    import openpyxl

    path = Path(SHEET)
    if not path.exists():
        sys.exit(f"Not found: {path}")
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))

    head_at = next((i for i, r in enumerate(rows)
                    if r and str(r[0] or "").strip() == "StockCd"), None)
    if head_at is None:
        sys.exit("No StockCd header row - is this the right export?")
    hdr = [("" if v is None else str(v)).strip() for v in rows[head_at]]

    # month -> {"used": col, "bought": col, "cost": col, "retail": col}
    where: dict[str, dict[str, int]] = defaultdict(dict)
    for i, h in enumerate(hdr):
        m = month_of(h)
        if not m:
            continue
        key = m.isoformat()
        if h.endswith("Quantity"):
            where[key]["used"] = i
        elif h.endswith("Purchases"):
            where[key]["bought"] = i
        elif h.endswith("Cost"):
            where[key]["cost"] = i
        elif h.endswith("Retail"):
            where[key]["retail"] = i

    out = []
    for r in rows[head_at + 1:]:
        code = str(r[0]).strip() if r and r[0] else ""
        if not code or code == "StockCd":
            continue
        out.append({"code": code, "name": str(r[1] or "").strip(), "row": r})
    return out, dict(where)


def main() -> int:
    write = "--write" in sys.argv
    undo = "--undo" in sys.argv

    os.environ["DATABASE_URL"] = target_url()
    sys.path.insert(0, str(HERE))

    from app import tenancy
    from app.database import job_session
    from app.models import Branch, Product, ProductMonth
    from sqlalchemy import insert

    data, where = read_sheet()
    months = sorted(where)
    print(f"{len(data):,} line(s), {len(months)} month(s): "
          f"{months[0]} to {months[-1]}")

    # THE TABLE, IF THE APP HAS NOT BOOTED SINCE IT WAS ADDED.
    #
    # `Base.metadata.create_all` is what makes a new table on start-up, and it
    # had not run here yet - so this did exactly what boot does, for this one
    # table and nothing else. Naming the table rather than calling the whole
    # of `create_all` is deliberate: a loader is not the right place to find
    # out that some other model drifted from the live schema.
    from app.database import engine
    from app.models import Base
    Base.metadata.create_all(bind=engine, tables=[ProductMonth.__table__])

    db = job_session()
    tenancy.set_current_pharmacy(PHARMACY)

    branch = db.query(Branch).filter(Branch.code == BRANCH_CODE).first()
    if not branch:
        sys.exit(f"No branch {BRANCH_CODE} at pharmacy {PHARMACY}")
    print(f"branch: {branch.name} (id {branch.id})")

    if undo:
        n = (db.query(ProductMonth)
               .filter(ProductMonth.branch_id == branch.id,
                       ProductMonth.imported_from == SOURCE).delete())
        db.commit()
        print(f"Removed {n:,} carried-over month(s).")
        return 0

    # The catalogue, by the code their export is keyed on.
    by_code: dict[str, tuple[int, int]] = {}
    for pid, code, upp in db.query(Product.id, Product.stock_code,
                                   Product.units_per_pack).all():
        if code:
            by_code.setdefault(str(code).strip(), (pid, max(int(upp or 1), 1)))

    already = {(b, p, m) for b, p, m in
               db.query(ProductMonth.branch_id, ProductMonth.product_id,
                        ProductMonth.month)
                 .filter(ProductMonth.branch_id == branch.id).all()}

    rows: list[dict] = []
    unmatched: list[str] = []
    quiet = 0
    for item in data:
        hit = by_code.get(item["code"])
        if not hit:
            unmatched.append(f"{item['code']} {item['name'][:40]}")
            continue
        pid, per_pack = hit
        r = item["row"]

        # ANYTHING AT ALL IN THE WINDOW? A line that neither moved nor was
        # bought in twelve months has nothing to say, and writing twelve zeros
        # for it would put 9,000 rows of silence in front of the 11,000 that
        # mean something.
        moved = any(number(r[c["used"]]) or number(r[c["bought"]])
                    for c in where.values()
                    if "used" in c and "bought" in c)
        if not moved:
            quiet += 1
            continue

        for key in months:
            c = where[key]
            y, mo, d = (int(x) for x in key.split("-"))
            when = date(y, mo, d)
            if (branch.id, pid, when) in already:
                continue
            cost = number(r[c["cost"]]) if "cost" in c else 0.0
            retail = number(r[c["retail"]]) if "retail" in c else 0.0
            rows.append({
                "branch_id": branch.id,
                "product_id": pid,
                "month": when,
                # PACKS -> UNITS, once, here. See the module docstring for the
                # two measurements that settled which this file means.
                "quantity_used": round(
                    number(r[c["used"]]) * per_pack, 3) if "used" in c else 0.0,
                "quantity_purchased": round(
                    number(r[c["bought"]]) * per_pack, 3) if "bought" in c else 0.0,
                # Null rather than zero where nobody priced it that month: a
                # zero would read as free.
                "cost_price": cost if cost else None,
                "retail_price": retail if retail else None,
                "imported_from": SOURCE,
                "pharmacy_id": PHARMACY,
            })

    print(f"  matched the catalogue : {len(data) - len(unmatched):,}")
    print(f"  no match, left out    : {len(unmatched):,}")
    print(f"  nothing in 12 months  : {quiet:,}")
    print(f"  month rows to write   : {len(rows):,}")
    if unmatched[:6]:
        print("  a few of the unmatched:")
        for u in unmatched[:6]:
            print(f"     {u}")

    if not write:
        print("\nNothing written. Run again with --write.")
        return 0

    # A KEYED CORE INSERT, which batches. The ORM sends one statement per row
    # and this is eleven thousand of them.
    done = 0
    for i in range(0, len(rows), 500):
        db.execute(insert(ProductMonth), rows[i:i + 500])
        done += len(rows[i:i + 500])
        print(f"   {done:,}/{len(rows):,}")
    db.commit()

    held = (db.query(ProductMonth)
              .filter(ProductMonth.branch_id == branch.id,
                      ProductMonth.imported_from == SOURCE).count())
    print(f"\nWrote {done:,}. The branch now holds {held:,} carried-over month(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
