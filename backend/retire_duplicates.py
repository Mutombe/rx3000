"""Retire the duplicate catalogue rows that hold nothing and never have.

ONE CAUSE BEHIND ALL OF IT. The catalogue carries two rows for the same
medicine - "CORILIEF 5 FLU SYRUP 200ML" and "CORILIEF 5FLU SYRUP 200ML",
"CENVITAN 10S" and "CENVITAN ADULTS". A transfer carries a stock code, so
the stock lands on the row that owns the code; the counter types a name, so
the till offers the other one. The sale is then declined for no stock while
the stock is on the shelf in front of them.

THE RULE, AND IT IS DELIBERATELY NARROW. A row is retired only when ALL of
these hold:

  it holds nothing, in every branch;
  it has never been sold;
  it has never been dispensed;
  another row with the same letters-and-digits name DOES hold stock.

So nothing with a history is touched, nothing with stock is touched, and
nothing is retired unless the medicine is genuinely still in the catalogue
under its other name. Retired, not deleted: `active = False` takes it out of
searches and leaves the row there to be looked at.

    python -E retire_duplicates.py
    python -E retire_duplicates.py --write
"""
import io
import os
import re
import sys

WRITE = "--write" in sys.argv
PHARMACY = 5


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                    # noqa: E402

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402


def plain(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


FACTS = text("""
  select p.id, p.name, coalesce(p.stock_code,'') code, p.active,
    coalesce((select sum(b.quantity_remaining) from stock_batches b
              where b.product_id = p.id), 0) stock,
    (select count(*) from sale_items s where s.product_id = p.id) sold,
    -- `dispensings` has no product_id; it points at the SCRIPT LINE,
    -- and the line is what names the medicine.
    (select count(*) from dispensings d
       join prescription_items i on i.id = d.prescription_item_id
      where i.product_id = p.id) disp
    from products p where p.pharmacy_id = :p and p.active
""")


def main() -> int:
    db = job_session()
    tenancy.set_current_pharmacy(PHARMACY)
    try:
        with branch_scope.every_branch():
            rows = db.execute(FACTS, {"p": PHARMACY}).all()
            by_name: dict[str, list] = {}
            for r in rows:
                by_name.setdefault(plain(r[1]), []).append(r)

            drop = []
            for key, family in by_name.items():
                if len(family) < 2:
                    continue
                stocked = [r for r in family if r[4] > 0]
                if not stocked:
                    continue
                for r in family:
                    if r[4] == 0 and r[5] == 0 and r[6] == 0:
                        drop.append((r, stocked[0]))

            print(f"\n  {len(rows):,} active products, "
                  f"{sum(1 for f in by_name.values() if len(f) > 1):,} names "
                  f"carried by more than one row")
            print(f"  {len(drop):,} row(s) hold nothing, have never been sold "
                  f"or dispensed, and have a stocked twin\n")
            for dead, live in drop[:14]:
                print(f"    retire {dead[0]:>6} {dead[1][:36]:38s} "
                      f"code={dead[2][:10]!r}")
                print(f"      keep {live[0]:>6} {live[1][:36]:38s} "
                      f"code={live[2][:10]!r}  {live[4]} in stock")
            if len(drop) > 14:
                print(f"    ... and {len(drop) - 14} more")
            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0
            ids = [d[0][0] for d in drop]
            for at in range(0, len(ids), 200):
                db.execute(text("update products set active = false "
                                "where id = any(:ids)"),
                           {"ids": ids[at:at + 200]})
                db.commit()
            print(f"\n  {len(ids):,} duplicate row(s) retired")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
