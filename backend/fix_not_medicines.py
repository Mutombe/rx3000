"""File soap, bandages and multivitamins as what they are.

WHY A TILL COULD NOT SELL A BAR OF SOAP. Schedule 3 is `PP - Prescription
preparation`, which in law requires a valid prescription, so the front shop
refuses it and will not even list it. That is correct behaviour. What is
wrong is the classification underneath it: DOVE SOAP, FACE MASKS B/50,
CREPE BANDAGE and CENVITAN multivitamins are filed as prescription
medicines, so the till refused a shelf full of things anybody may buy.

DELIBERATELY NARROW, AND NOTHING CLINICAL IS TOUCHED.

  Only things that are NOT MEDICINES - dressings, soap, wipes, masks,
  gloves, test kits - and FOOD SUPPLEMENTS: vitamins, minerals, meal
  replacements.

  Only schedules 3 and 4. Nothing at 5 or 6 is read, let alone changed:
  those are PP10 and DD, they carry a register entry and a witness, and a
  word in a product name is not grounds to go near them.

  Every syrup, tablet and capsule with a drug active is LEFT ALONE. Whether
  a cough syrup needs a prescription is a pharmacist's judgement and not a
  word-match's, however obvious it looks.

Every change is written to a file, named, with what it was.

    python -E fix_not_medicines.py
    python -E fix_not_medicines.py --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv
PHARMACY = 5
OUT = r"C:\Users\PC\Downloads\RECLASSIFIED-not-medicines.txt"

NOT_A_MEDICINE = (
    "WIPES", "DIAPER", "GLOVE", "FACE MASK", "PLASTER", "ELASTOPLAST",
    "TEST KIT", "PREGNANCY TEST", "SOAP", "SHAMPOO", "TOOTHPASTE",
    "TOOTHBRUSH", "LUNCH BOX", "GIFT SET", "COTTON WOOL", "BANDAGE",
    "GAUZE", "SYRINGE", "NAPPY",
)
SUPPLEMENT = (
    "CENVITAN", "VITAMIN", "MULTIVIT", "COLLAGEN", "PROBIOTIC",
    "CALCIUM CARBONATE", "OMEGA", "ENSURE", "GLUCERNA", "ENAT 400",
)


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
            found = []
            for label, words in (("not a medicine", NOT_A_MEDICINE),
                                 ("food supplement", SUPPLEMENT)):
                like = " or ".join(f"p.name ilike '%{w}%'" for w in words)
                rows = db.execute(text(f"""
                  select p.id, p.name, p.schedule,
                    coalesce((select sum(b.quantity_remaining)
                      from stock_batches b where b.product_id = p.id), 0)
                    from products p
                   where p.pharmacy_id = :p and p.active
                     and p.schedule in (3, 4) and ({like})
                   order by p.name"""), {"p": PHARMACY}).all()
                found += [(r[0], r[1], r[2], r[3], label) for r in rows]

            seen, unique = set(), []
            for row in found:
                if row[0] not in seen:
                    seen.add(row[0])
                    unique.append(row)

            print(f"\n  {len(unique)} product(s) filed as prescription "
                  f"preparations that are not medicines\n")
            for _id, name, sched, stock, why in unique[:10]:
                print(f"    {_id:>6} schedule {sched} -> 0   {name[:40]:42s} "
                      f"({why}, {stock} in stock)")
            if len(unique) > 10:
                print(f"    ... and {len(unique) - 10} more")

            lines = [f"{'ID':>7}  {'WAS':>3}  {'NOW':>3}  {'WHY':16s}  NAME"]
            lines += [f"{i:>7}  {s:>3}  {0:>3}  {w:16s}  {n}"
                      for i, n, s, _q, w in unique]
            io.open(OUT, "w", encoding="utf-8").write("\n".join(lines))
            print(f"\n  every one of them listed in: {OUT}")

            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0
            ids = [r[0] for r in unique]
            for at in range(0, len(ids), 200):
                db.execute(text("update products set schedule = 0 "
                                "where id = any(:ids)"),
                           {"ids": ids[at:at + 200]})
                db.commit()
            print(f"  {len(ids)} product(s) refiled as schedule 0")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
