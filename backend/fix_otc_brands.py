"""File a named OTC brand as a pharmacy medicine, on the pharmacy's word.

WHO DECIDES. Not a word-match and not me. `classify_schedules` says the
honest answer for the 13,521 it cannot identify "is answered by loading the
pharmacy's own schedule list", and this is that list, one brand at a time,
with who said so written beside it.

S1, NOT S0. `P - Pharmacy medicine`: sold through a licensed pharmacy under
pharmacist supervision, counsel the patient, no prescription and no record.
That is what an over-the-counter flu remedy with actives in it is. S0 is
`HR - Household remedy`, general sale, safe without a pharmacist involved -
which a decongestant is not, and the till sells S0, S1 and S2 alike, so
nothing is gained by going lower and the counselling flag is lost.

NOTHING AT S4 OR ABOVE IS TOUCHED by anything in here, whatever is named.

    python -E fix_otc_brands.py
    python -E fix_otc_brands.py --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv
PHARMACY = 5

#: brand -> who said it is over the counter
SAID_OTC = {
    "CORILIEF": "the pharmacy, 23 Dec 2026: it is supposed to be OTC",
}


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                    # noqa: E402

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402


def main() -> int:
    db = job_session()
    tenancy.set_current_pharmacy(PHARMACY)
    try:
        with branch_scope.every_branch():
            total = 0
            for brand, who in SAID_OTC.items():
                rows = db.execute(text("""
                  select id, name, schedule,
                    coalesce((select sum(b.quantity_remaining)
                      from stock_batches b where b.product_id = products.id
                       and b.branch_id = 12), 0)
                    from products
                   where pharmacy_id = :p and active
                     and name ilike :brand and schedule = 3
                   order by name"""),
                  {"p": PHARMACY, "brand": f"{brand}%"}).all()
                print(f"\n  {brand}: {len(rows)} product(s) at S3  ({who})")
                for r in rows:
                    print(f"    {r[0]:>6} S{r[2]} -> S1  {r[1][:42]:44s} "
                          f"{r[3]:>5} at Kwekwe")
                    if WRITE:
                        db.execute(text("update products set schedule = 1 "
                                        "where id = :i"), {"i": r[0]})
                total += len(rows)
            if WRITE:
                db.commit()
                print(f"\n  {total} product(s) filed as pharmacy medicine (S1)")
            else:
                print(f"\n  {total} would move. Nothing written. Pass --write.\n")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
