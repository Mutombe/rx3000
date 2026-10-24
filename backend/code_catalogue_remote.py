"""Put the national code book onto the hosted catalogues, where it is certain.

Same contract as `find_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported.

WHAT THIS WRITES, AND WHAT IT REFUSES TO

Only `code_proposals.CONFIRMED` - the tier where the book, reached from the
medicine's NAME, lands on exactly the code the pharmacy already holds once it
is padded to six digits. Two independent routes from two different things, the
label's words and the label's number, arriving at the same code. See the note
on CONFIRMED for why that tier and no other: padding alone put "DOVE COTTON
BUDS" against "essentiale capsules" 1,817 times, and matching the name alone
put a 1ml syringe against a box of needles.

Everything weaker is counted and left for a person, because a wrong code is
worse than a missing one and does not look worse: a blank is marked on the
screen and fixed at the counter, while a plausible wrong code reads as
answered and comes back from the funder weeks later as "A21 Drug/Tariff
code/ICD not found", by which time the medicine and the patient have gone.

WHY IT RUNS FOR EVERY PHARMACY AT ONCE

The book is national - one table, `drug_codes`, shared by every tenant on this
deployment, because a medicine's code is a fact about the medicine and not
about who is selling it. What is per pharmacy is which products are on that
pharmacy's shelves, so the matching is done per catalogue and the book is read
once for all of them.

    python code_catalogue_remote.py                 # what it would write
    python code_catalogue_remote.py --apply         # writes the certain ones
    python code_catalogue_remote.py --apply 5       # one pharmacy only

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


os.environ["DATABASE_URL"] = _target()
APPLY = "--apply" in sys.argv
ONLY = [int(a) for a in sys.argv[1:] if a.isdigit()]

from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.services import code_proposals, scheme_codes        # noqa: E402
from app.tenancy import unscoped                             # noqa: E402

db = SessionLocal()
with unscoped():
    book_rows = db.query(m.DrugCode).filter(m.DrugCode.active.is_(True)).count()
    by_both, by_name = code_proposals._book(db)
    print(f"the book: {book_rows:,} active rows, "
          f"{len(by_name):,} distinct medicines by name\n")

    pharmacies = (db.query(m.Pharmacy.id, m.Pharmacy.name)
                  .order_by(m.Pharmacy.id).all())
    written = 0
    for pid, name in pharmacies:
        if ONLY and pid not in ONLY:
            continue
        products = db.query(m.Product).filter(m.Product.pharmacy_id == pid).all()
        if not products:
            continue

        tally: dict[str, int] = {}
        usable = 0
        fixing = []
        for product in products:
            had = (product.nappi_code or "").strip()
            if scheme_codes.nappi_shaped(had):
                usable += 1
                continue
            guess = code_proposals.for_one(product.name or "", by_both,
                                           by_name, had)
            tally[guess["confidence"]] = tally.get(guess["confidence"], 0) + 1
            if guess["confidence"] == code_proposals.CONFIRMED:
                fixing.append((product, guess["codes"][0]))

        print(f"pharmacy {pid} · {name[:34]:<36} {len(products):>6,} products")
        print(f"    {usable:>6,} already carry a code a funder can use")
        for tier in (code_proposals.CONFIRMED, code_proposals.NAME_AND_STRENGTH,
                     code_proposals.NAME_ONLY, code_proposals.SEVERAL,
                     code_proposals.NOTHING):
            if tally.get(tier):
                mark = "  <- written" if tier == code_proposals.CONFIRMED else ""
                print(f"    {tally[tier]:>6,} {tier}{mark}")

        for product, code in fixing[:5]:
            print(f"        e.g. {(product.nappi_code or '-'):>7} -> {code}  "
                  f"{product.name[:46]}")
        if APPLY:
            for product, code in fixing:
                product.nappi_code = code
            written += len(fixing)
        print()

    if APPLY:
        db.commit()
        print(f"written: {written:,} product(s) now carry a code from the book.")
    else:
        print("nothing written. Pass --apply to write the certain ones.")
db.close()
