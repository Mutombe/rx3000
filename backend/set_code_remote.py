"""Put an NH263 drug code on a product in the hosted catalogue.

Same contract as `find_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported.

WHY A PRODUCT WITHOUT ONE IS NOT A SMALL PROBLEM. A medicine with no code is
built into the claim as a tariff with an empty code, and NH263's section 2.1
says a blank must not appear in their JSON at all - every string field they
document is "S n", "a string of 1-n chars". So they do not refuse that line,
they refuse the whole document: NX5000, "minLength '1' for type 'string15'",
every other medicine on the script refused with it, in words that name no
product. Observed 24 October 2026 on a claim carrying MIRENA.

WHICH CODE, AND THE PADDING IS NOT COSMETIC. The funders' drug dictionaries
carry the same number twice: a six-digit "H263 Code" that is the drug code
zero-padded, and the funder's own shorter code. It is the padded one that
goes in. The two claims this software has ever had approved carried 003064
and 007286, both six digits, and `scheme_codes.nappi_shaped` refuses anything
shorter for exactly that reason - a four or five digit catalogue number looks
like a filled-in field and comes back from the funder weeks later as "Drug/
Tariff code/ICD not found". So 021001, not 21001.

    python set_code_remote.py 9310 021001            # says what it would do
    python set_code_remote.py 9310 021001 --apply    # does it

Dry by default. Nothing is written without --apply.
"""
from __future__ import annotations

import os
import pathlib
import sys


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


if len(sys.argv) < 3:
    raise SystemExit(__doc__)

os.environ["DATABASE_URL"] = _target()
# A sleeping hosted database takes its time waking up, and the wait the
# application uses is sized for somebody watching a screen. Nobody is
# watching this one, so it may wait.
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
WANTED = [int(n) for n in sys.argv[1].split(",")]
CODE = sys.argv[2].strip()
APPLY = "--apply" in sys.argv

if not CODE.isdigit():
    sys.exit(f"{CODE!r} is not a drug code; they are digits.")

from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.tenancy import unscoped                             # noqa: E402

db = SessionLocal()
with unscoped():
    rows = db.query(m.Product).filter(m.Product.id.in_(WANTED)).all()
    if not rows:
        sys.exit(f"no product with id {WANTED}")

    for p in rows:
        was = (p.nappi_code or "").strip()
        if was == CODE:
            print(f"  #{p.id} {p.name[:46]:<48} already {CODE}")
            continue
        # SAID OUT LOUD WHERE THERE WAS ALREADY A DIFFERENT CODE. Changing a
        # code that is there is a different act from filling one that is
        # missing: the claims already filed were adjudicated on the old one.
        note = f"was {was}" if was else "had no code"
        print(f"  #{p.id} {p.name[:46]:<48} {note} -> {CODE}")
        if APPLY:
            p.nappi_code = CODE

    if APPLY:
        db.commit()
        print("\nwritten.")
    else:
        print("\nnothing written. Pass --apply to write it.")
db.close()
