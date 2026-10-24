"""Put the national code book onto the hosted catalogues, where it is certain.

Same contract as `find_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported.

WHAT THIS WRITES, AND WHAT IT REFUSES TO

Two tiers, and the point of writing them is that nobody should have to look a
code up at the counter when the funders have already published it.

`code_proposals.CONFIRMED` - the book, reached from the medicine's NAME, lands
on exactly the code the pharmacy already holds once it is padded to six
digits. Two independent routes from two different things, the label's words
and the label's number, arriving at the same code.

`code_proposals.NAME_AND_STRENGTH` - the molecule words agree, EVERY dose
figure on the label agrees, and the book holds exactly one code for that pair.
Safe only since the tier was made to mean what it said: it used to be reached
by a label carrying no strength at all, matching book rows equally silent, so
"COUGH DROPS" wore the top tier on the strength of neither side having a dose.
Those are `name` now and are left alone.

Nothing weaker is written. Padding alone put "DOVE COTTON BUDS" against
"essentiale capsules" 1,817 times, and the name alone put a 1ml syringe
against a box of 21G needles.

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
# A sleeping hosted database takes its time waking up, and the wait the
# application uses is sized for somebody watching a screen. Nobody is
# watching this one, so it may wait.
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
APPLY = "--apply" in sys.argv
ONLY = [int(a) for a in sys.argv[1:] if a.isdigit()]

import time                                                  # noqa: E402

from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.services import code_proposals, scheme_codes        # noqa: E402
from app.tenancy import unscoped                             # noqa: E402

#: A PAGE AT A TIME, BECAUSE THE LINE IS NOT RELIABLE. Sixteen thousand
#: products read in one query over a Zimbabwean connection to a database in
#: Ohio is a single long-lived socket, and when it dies the run dies with it:
#: observed twice on 24 October 2026, once as "server closed the connection
#: unexpectedly" mid-read and once as nine minutes of silence. Paged, a dropped
#: connection costs one page, and because a product that already carries a
#: usable code is skipped, finishing a half-done run is just running it again.
PAGE = 1500
TRIES = 4

#: The tiers a machine may write. Everything below these is counted and left
#: for a person, because a wrong code reads as answered.
WRITABLE = (code_proposals.CONFIRMED, code_proposals.NAME_AND_STRENGTH)


def retrying(what: str, work):
    """Run `work(db)` on a fresh session, giving the line a few chances."""
    for attempt in range(1, TRIES + 1):
        db = SessionLocal()
        try:
            with unscoped():
                return work(db)
        except Exception as exc:                             # noqa: BLE001
            short = str(exc).strip().splitlines()[0][:90]
            if attempt == TRIES:
                sys.exit(f"\n{what} failed {TRIES} times. Last: {short}\n"
                         f"The line dropped rather than the work being wrong; "
                         f"run it again when the connection is steadier and it "
                         f"will carry on from where it stopped.")
            print(f"    {what}: attempt {attempt} dropped ({short}); "
                  f"trying again")
            time.sleep(3 * attempt)
        finally:
            db.close()


def read_book(db):
    rows = db.query(m.DrugCode).filter(m.DrugCode.active.is_(True)).count()
    return rows, code_proposals._book(db)


book_rows, (by_both, by_name) = retrying("reading the book", read_book)
print(f"the book: {book_rows:,} active rows, "
      f"{len(by_name):,} distinct medicines by name\n")

pharmacies = retrying("listing the pharmacies", lambda db: (
    db.query(m.Pharmacy.id, m.Pharmacy.name).order_by(m.Pharmacy.id).all()))

written = 0
for pid, name in pharmacies:
    if ONLY and pid not in ONLY:
        continue

    tally: dict[str, int] = {}
    usable = 0
    seen = 0
    examples: list[tuple[str, str, str]] = []
    after = 0

    while True:
        def page(db, pid=pid, after=after):
            rows = (db.query(m.Product.id, m.Product.name, m.Product.nappi_code)
                    .filter(m.Product.pharmacy_id == pid, m.Product.id > after)
                    .order_by(m.Product.id).limit(PAGE).all())
            looked = []
            fixing = []
            for row in rows:
                had = (row.nappi_code or "").strip()
                if scheme_codes.nappi_shaped(had):
                    looked.append(("usable", ""))
                    continue
                guess = code_proposals.for_one(row.name or "", by_both,
                                               by_name, had)
                looked.append((guess["confidence"], ""))
                if guess["confidence"] in WRITABLE:
                    fixing.append((row.id, guess["codes"][0],
                                   had or "no code", row.name or ""))
            # THE WRITE GOES WITH THE READ THAT FOUND IT, on the same
            # connection, so a page is either counted and written or neither.
            if APPLY and fixing:
                for product_id, code, _, _ in fixing:
                    (db.query(m.Product)
                     .filter(m.Product.id == product_id)
                     .update({m.Product.nappi_code: code},
                             synchronize_session=False))
                db.commit()
            return rows[-1].id if rows else 0, looked, fixing

        last, looked, fixing = retrying(f"pharmacy {pid} products", page)
        if not looked:
            break
        seen += len(looked)
        for tier, _ in looked:
            if tier == "usable":
                usable += 1
            else:
                tally[tier] = tally.get(tier, 0) + 1
        for product_id, code, had, product_name in fixing:
            if len(examples) < 5:
                examples.append((had, code, product_name))
        written += len(fixing) if APPLY else 0
        after = last
        if len(looked) < PAGE:
            break

    if not seen:
        continue

    print(f"pharmacy {pid} · {name[:34]:<36} {seen:>6,} products")
    print(f"    {usable:>6,} already carry a code a funder can use")
    for tier in (code_proposals.CONFIRMED, code_proposals.NAME_AND_STRENGTH,
                 code_proposals.NAME_ONLY, code_proposals.SEVERAL,
                 code_proposals.NOTHING):
        if tally.get(tier):
            mark = ("  <- written" if APPLY else "  <- would be written") \
                if tier in WRITABLE else ""
            print(f"    {tally[tier]:>6,} {tier}{mark}")
    for had, code, product_name in examples:
        print(f"        e.g. {had:>7} -> {code}  {product_name[:46]}")
    print()

if APPLY:
    print(f"written: {written:,} product(s) now carry a code from the book.")
else:
    print("nothing written. Pass --apply to write the certain ones.")
