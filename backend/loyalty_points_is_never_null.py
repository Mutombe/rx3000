"""A patient who has never earned a point holds nought, not NULL.

WHAT THIS IS FIXING.

`Patient.loyalty_points` is `Column(Integer, default=0)`. That default is
applied by the ORM on insert, so every patient loaded by an importer - which
is nearly all of them - carries NULL instead.

Six places then read it, and `None += int` threw a 500 on
`POST /api/pos/sales/<id>/pay`: **the one press that takes the money**. The
cashier could not bill the sale at all, and all the counter saw was a fault
mark. NULL and 0 mean exactly the same thing here, so this writes the 0.

The code that reads it has been hardened too, in `pos_router`, so a NULL can
never cause this again - but that needs a deploy, and this does not. Run it
and the till works.

    python loyalty_points_is_never_null.py             # count only
    python loyalty_points_is_never_null.py --write     # set them to nought
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                      # noqa: E402

from app.database import engine                                  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true",
                    help="set the NULLs to nought")
    args = ap.parse_args()

    with engine.begin() as cx:
        blank = cx.execute(text(
            "SELECT count(*) FROM patients WHERE loyalty_points IS NULL")
        ).scalar_one()
        total = cx.execute(text("SELECT count(*) FROM patients")).scalar_one()
        print(f"  patients                      {total:>8,}")
        print(f"    holding NULL points         {blank:>8,}")
        if not blank:
            print("\n  Nothing to put right.")
            return
        if not args.write:
            print("\n  Each of those 500s the till on the press that takes "
                  "the money.")
            print("  Run again with --write to set them to nought.")
            return
        done = cx.execute(text(
            "UPDATE patients SET loyalty_points = 0 "
            "WHERE loyalty_points IS NULL")).rowcount
        left = cx.execute(text(
            "SELECT count(*) FROM patients WHERE loyalty_points IS NULL")
        ).scalar_one()
        print(f"\n  set to nought               {done:>8,}")
        print(f"  still NULL                  {left:>8,}")
        print("\n  The till can bill these patients now, without a deploy."
              if not left else "\n  Some are still NULL - look before retrying.")


if __name__ == "__main__":
    main()
