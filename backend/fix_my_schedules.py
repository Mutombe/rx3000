"""Give the three products created today the schedule their siblings carry.

MY ERROR, AND IN THE DANGEROUS DIRECTION. `make_missing` created each new
product with `schedule=0` - a hard-coded default, not a decision - so
BISOPROLOL 5MG (BILOCOR), a beta-blocker, and OFLOXACIN OPTHALMIC EYE
DROPS, a fluoroquinolone, were both filed as general sale and could have
been sold at a till with no prescription. Every other bisoprolol and every
other fluoroquinolone in this catalogue is schedule 4.

The catalogue's own filing of the same molecule is the evidence, not my
reading of the name.
"""
import io
import os
import sys

WRITE = "--write" in sys.argv

def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")

os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                    # noqa: E402
from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402

#: code -> (schedule, the evidence for it)
RIGHT = {
    "93224123": (4, "every other bisoprolol in this catalogue is schedule 4"),
    "23766191": (4, "every fluoroquinolone in this catalogue is schedule 4"),
}

def main() -> int:
    db = job_session()
    tenancy.set_current_pharmacy(5)
    try:
        with branch_scope.every_branch():
            for code, (want, why) in RIGHT.items():
                row = db.execute(text(
                    "select id, name, schedule from products "
                    "where pharmacy_id=5 and stock_code=:c"), {"c": code}).first()
                if row is None:
                    print(f"  {code}: not on file"); continue
                print(f"  {row[1][:44]:46s} schedule {row[2]} -> {want}")
                print(f"      {why}")
                if WRITE and row[2] != want:
                    db.execute(text("update products set schedule=:s "
                                    "where id=:i"), {"s": want, "i": row[0]})
            if WRITE:
                db.commit()
                print("\n  written")
            else:
                print("\n  Nothing written. Pass --write.\n")
        return 0
    finally:
        db.close()

if __name__ == "__main__":
    raise SystemExit(main())
