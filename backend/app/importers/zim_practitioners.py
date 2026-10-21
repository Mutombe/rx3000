"""The national prescriber register, loaded once for every pharmacy.

    python -m app.importers.zim_practitioners --file "practitioners.xlsx"
    python -m app.importers.zim_practitioners --file "practitioners.xlsx" --apply

WHY THIS EXISTS

A prescriber is not a fact about a pharmacy. Dr Moyo at Parirenyatwa is the
same Dr Moyo whichever counter her script is carried into, and until now every
pharmacy typed her in by hand at the moment a script arrived - which produces a
different spelling of her in every shop, no speciality at all, and a practice
number somebody guessed. The dispensary's own picker says it out loud: "No
prescriber on file matches ... Add them", in front of somebody holding a
script and a queue.

So the register is loaded once, globally, and the pharmacy's own `Doctor` row
is made from it the first time a script is actually captured against that
prescriber. A shop that has seen forty prescribers holds forty rows, not five
thousand.

WHAT THE REGISTER DOES NOT CARRY

A practice number. The published list is titles, names, emails and
specialities, and a funder adjudicates a claim on the AHFoZ practice number.
So this makes every prescriber in the country FINDABLE and not one of them
CLAIMABLE - the number is still the pharmacy's to record, which is what
`carexpress_prescribers` fills from a pharmacy's own script history. That is a
real limit of the source, stated here rather than papered over, because a
blank number is visibly missing and a guessed one is quietly rejected by the
funder months later.

DUPLICATES, AND WHY THE SPECIALITY IS PART OF THE KEY

Six names appear twice in the published list, and they are not keying slips:
the same person is registered under two specialities, or two different people
share a name. Keyed on (country, squashed name, speciality) both survive, and
the dispenser choosing between them sees the speciality that tells them apart.
Keyed on the name alone, one of the two would vanish silently.

RUN TWICE AND NOTHING HAPPENS

Matched on the squashed name, so a row already held is updated rather than
added again - which is what makes next year's edition a re-run of this command
rather than a migration.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter

from ..database import SessionLocal
from ..models import Prescriber
from ..tenancy import unscoped

HEADER = ("Title", "Name", "Email", "Phone", "Specialty")

#: Titles are not part of a name. Stripped so "Dr Moyo" and "Moyo" are one
#: person, the way `carexpress_prescribers` already does it.
_TITLES = r"\b(DR|DOCTOR|PROF|PROFESSOR|MISS|MRS|MR|MS|SR|SISTER)\b"


def squash(name: str) -> str:
    """A name with its spacing, case and titles taken out."""
    text = re.sub(_TITLES, " ", (name or "").upper())
    return re.sub(r"[^A-Z]", "", text)


def _rows(path: str) -> list[dict]:
    """Every practitioner in the file, as plain dictionaries."""
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    sheet = book[book.sheetnames[0]]
    out: list[dict] = []
    for n, raw in enumerate(sheet.iter_rows(values_only=True)):
        cells = ["" if c is None else str(c).strip() for c in raw]
        while len(cells) < 5:
            cells.append("")
        title, name, email, phone, speciality = cells[:5]
        # The header, and the copy of it that sits in the body of this file.
        if not name or name.lower() == "name" or speciality.lower() == "specialty":
            continue
        out.append({
            "title": title[:20],
            "name": name[:160],
            "match_name": squash(name)[:160],
            "email": email[:160],
            "phone": phone[:40],
            "speciality": speciality[:120],
            "row": n + 1,
        })
    book.close()
    return out


def load(db, rows: list[dict], *, source: str, country: str = "ZW",
         apply: bool = False) -> dict:
    """Put the register in the table. Counts what it would do unless applied."""
    with unscoped():
        held = {(p.country, p.match_name, p.speciality): p
                for p in db.query(Prescriber).filter(
                    Prescriber.country == country).all()}

    added = changed = same = repeated = 0
    # Keys this run has already dealt with. The published file carries one
    # prescriber twice under the same speciality, differing only by email -
    # two people with one name, or one person with two addresses, and nothing
    # in the file says which. Without this the second row overwrites the first
    # on every run, so the register never settles and a re-run is never the
    # no-op it is supposed to be.
    done: set[tuple] = set()
    for row in rows:
        key = (country, row["match_name"], row["speciality"])
        if key in done:
            repeated += 1
            continue
        done.add(key)
        found = held.get(key)
        if found is None:
            added += 1
            if apply:
                db.add(Prescriber(country=country, name=row["name"],
                                  match_name=row["match_name"],
                                  title=row["title"], speciality=row["speciality"],
                                  email=row["email"], phone=row["phone"],
                                  source=source, active=True))
            continue
        # WHAT A RE-RUN IS ALLOWED TO OVERWRITE. The spelling, the title and
        # the contact details, because the register is the authority on those.
        # Never `active`: a pharmacy that has retired somebody has made a
        # decision, and next year's file should not undo it.
        wants = {"name": row["name"], "title": row["title"],
                 "email": row["email"] or found.email,
                 "phone": row["phone"] or found.phone}
        if any(getattr(found, k) != v for k, v in wants.items()):
            changed += 1
            if apply:
                for k, v in wants.items():
                    setattr(found, k, v)
                found.source = source
        else:
            same += 1

    if apply:
        db.commit()
    return {"added": added, "changed": changed, "unchanged": same,
            "repeated": repeated, "in_file": len(rows)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True,
                        help="the published register, as .xlsx")
    parser.add_argument("--country", default="ZW",
                        help="ISO code. One register per country, by law.")
    parser.add_argument("--source", default="",
                        help="which edition this is, for the record")
    parser.add_argument("--apply", action="store_true",
                        help="write it. Without this, nothing is changed.")
    args = parser.parse_args(argv)

    rows = _rows(args.file)
    if not rows:
        print(f"Nothing readable in {args.file}. Expected the columns "
              f"{', '.join(HEADER)}.")
        return 1

    specialities = Counter(r["speciality"] for r in rows)
    clashes = Counter(r["match_name"] for r in rows)
    twice = [n for n, c in clashes.items() if c > 1]

    print(f"{len(rows)} practitioners in {args.file}")
    print(f"{len(specialities)} specialities, "
          f"{sum(1 for r in rows if r['email'])} with an email, "
          f"{sum(1 for r in rows if r['phone'])} with a telephone")
    print(f"{len(twice)} name(s) appear more than once and are kept apart by "
          f"speciality")
    # SAID EVERY TIME, because it is the thing that decides whether a claim is
    # paid and this file cannot supply it.
    print("No practice numbers in this file. The register makes a prescriber "
          "findable; the AHFoZ number that a funder pays against is still the "
          "pharmacy's to record.")

    db = SessionLocal()
    try:
        out = load(db, rows, source=args.source or args.file.split("/")[-1],
                   country=args.country, apply=args.apply)
    finally:
        db.close()

    print()
    print(f"  {out['added']} to add, {out['changed']} to update, "
          f"{out['unchanged']} already right")
    if out["repeated"]:
        print(f"  {out['repeated']} row(s) repeat a name and speciality already "
              f"in this file. The first is kept - nothing in the file says "
              f"which of the two is meant.")
    if not args.apply:
        print("  Nothing was written. Run it again with --apply.")
    return 0


if __name__ == "__main__":                                   # pragma: no cover
    sys.exit(main())
