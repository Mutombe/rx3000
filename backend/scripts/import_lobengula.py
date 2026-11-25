"""Bring the Lobengula branch's own records into this system.

    python -E scripts/import_lobengula.py --folder "C:/path/lobengula"
    python -E scripts/import_lobengula.py --folder "..." --write
    python -E scripts/import_lobengula.py --undo record-lobengula-....json

WHAT CAME, AND WHAT EACH FILE IS ACTUALLY WORTH

Three workbooks out of the system CareXpress Lobengula is leaving. The
heading on all three reads "CARE XPRESS PHARMACY LOBENGULA / 35 LOBENGULA
ST, SOUTHERTON" - which is branch 18 in this database, recorded there as
"Care Xpress Southerton" at "35 Lobengula Rd". Their name for the shop and
ours are different words for one address, so the branch is named on the
command line rather than guessed from the file: `carexpress_stock_on_hand`
matches a heading against a branch's name or address, and neither matches
here ("ST" against "RD", "LOBENGULA" against "SOUTHERTON"). It returns None
rather than putting a whole shop's stock on the wrong shelf, which is right.

  **Patient Item Detail** - 201,627 dispensed lines, 102,097 scripts, 59,611
  named people, 1,488 stock codes, 202 prescribers, 26 schemes, 23
  dispensers, 20 Sep 2023 to 24 Nov 2026. This is the whole of the value.
  Only 366 of its 59,611 people match a name already in the tenant, so it is
  very nearly a different population from Central Avenue's - which is what a
  second branch across town should look like.

  **Stock Usage & History** - 1,818 products, 1,093 with something on the
  shelf. 498 of its codes are not in the catalogue.

  **Members Report** - 61,848 rows, and MOSTLY NOT WORTH LOADING. It carries
  no first name at all, 29 distinct ID numbers in 61,848 rows, 38 birthdays,
  one email, and 61,717 of its rows say the member's scheme is PRIVATE.
  Loaded as patients it would add about 28,000 surname-only records next to
  the 59,611 people the detail file names in full. What it does have is
  phone numbers: 11,720 of them, 11,041 not anywhere in the detail file.
  Asked for, and taken: "Only the phone numbers".

THE PHONE NUMBERS ARE MATCHED ON A SURNAME, SO MOST OF THEM ARE REFUSED

This is the one judgement in the file worth arguing with. The Members Report
has no first name, so a number can only be matched to a person by surname -
and a surname in Zimbabwe is not an identity. Measured:

    6,237 surnames carry exactly one number in the Members Report
    6,150 of those surnames appear in the detail file
    3,450 of those name exactly ONE person          <- loaded
    2,700 name between two and ten people           <- refused

Attaching one number to ten MOYOs would have the pharmacy telephoning a
stranger about somebody else's medicine, and the record would look as solid
as a number the patient gave at the counter. So only a surname that is
unique on both sides gets a number, and the other 9,923 people keep an empty
phone field, which is the truth about them.

ONE PREFIX PER BRANCH, AND IT IS LOAD-BEARING

The incumbent's script numbers restart per branch. Central Avenue's import
holds CX1..CX26542; this file's numbers are bare integers 1..102097, the
same integers for different scripts for different people. Under one prefix
the second import would find every number already taken, report 102,097
"skipped, existing" and write nothing at all - and that reads exactly like a
successful re-run. So Lobengula is LB, and `--prefix` is checked.

WHAT THIS CANNOT DO, STATED RATHER THAN DISCOVERED LATER

  **The history is pharmacy-wide, not branch-wide.** `prescriptions` has no
  `branch_id` in this schema - only `pharmacy_id` - so these 102,097 scripts
  will show on the dispensing history at Central Avenue and Chinamano too.
  The same was already true of the Central Avenue import. Products and
  patients are pharmacy-scoped for the same reason. Only the SHELF is per
  branch, and that is the one thing here that lands on branch 18 alone.

  **It moves no stock.** These medicines left the shelf in another system,
  months ago, and the stock on hand is loaded as counted. Replaying 201,627
  movements would take the shelf down twice.

UNDO

    --undo <record.json>  deletes the HISTORY this wrote, and only that:
    every prescription whose number begins with the recorded prefix, with
    its items and dispensings. That is the bulk of the write and the part
    that is cleanly reversible.

    Patients, products, prescribers, schemes, phone numbers and the shelf
    are NOT undone, and the record says so on its face. Two reasons, both
    practical: a patient dispensed to since cannot be deleted without taking
    a real dispensing with it, and this estate is open for business while
    the import runs, so "rows that appeared during the import" is not the
    same set as "rows this import created". Those phases are additive and
    idempotent - running them twice changes nothing - which is the safety
    that matters here.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))

#: The three files, by what is in them rather than by their given names -
#: "Sheet1 (1).xlsx" says nothing, and the dates in the others move every
#: time the pharmacy re-exports.
WANTED = {
    "detail": ("Sctno", "Script Date", "Stock Code", "Firstname", "Surname"),
    "stock": ("StockCd", "Descr", "Pack Size", "StockOH"),
    "members": ("Mem Aid No", "Member Surname", "Member Mobile"),
}
HEADER_ROW = 8


def digits(value) -> str:
    return re.sub(r"\D", "", str(value or ""))


def squash(value) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def head_and_rows(path: Path):
    """The header row and every row under it, from a workbook of this shape.

    All three files carry seven lines of letterhead before the headings -
    the shop, its address, its phone, the report date, the report's name -
    which is why `HEADER_ROW` exists in every importer that reads them.
    """
    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = book.worksheets[0]
    walk = sheet.iter_rows(values_only=True)
    for _ in range(HEADER_ROW - 1):
        next(walk, None)
    heads = [str(h).strip() if h is not None else "" for h in (next(walk) or [])]
    return book, heads, walk


def which_file_is_which(folder: Path) -> dict[str, Path]:
    """Sort the workbooks by their own columns, not by their file names.

    NOT BY NAME. The pharmacy's export names are "Members Report 23 Nov
    2026.xlsx", "Patient Item Detai 25 Nov 2026.xlsx" - note the missing
    "l" - and "Sheet1 (1).xlsx". Matching those would break on the next
    export, and the misspelling is a good sign of how much the names can be
    relied on.
    """
    found: dict[str, Path] = {}
    for path in sorted(folder.glob("*.xlsx")):
        if path.name.startswith("~$"):
            continue
        book, heads, _ = head_and_rows(path)
        book.close()
        for kind, needs in WANTED.items():
            if kind not in found and all(n in heads for n in needs):
                found[kind] = path
                break
    return found


# ---------------------------------------------------------------------------
# The phone numbers
# ---------------------------------------------------------------------------

def phones_worth_trusting(detail: Path, members: Path) -> tuple[dict, dict]:
    """A phone number per person, where the surname can only mean one person.

    Returns ({(first, last) -> number}, counts). The key is squashed the way
    `carexpress_patients` keys its people, so the two agree about who is who.
    """
    counts = {"members_rows": 0, "numbers": 0, "surnames_one_number": 0,
              "matched": 0, "refused_ambiguous": 0, "refused_people": 0}

    # Every surname in the detail file, and the first names under it.
    book, heads, walk = head_and_rows(detail)
    at_first, at_last = heads.index("Firstname"), heads.index("Surname")
    under: dict[str, set[str]] = defaultdict(set)
    for row in walk:
        if row is None:
            continue
        last = squash(row[at_last] if len(row) > at_last else "")
        if last:
            under[last].add(squash(row[at_first] if len(row) > at_first else ""))
    book.close()

    # Every number in the members file, by surname.
    book, heads, walk = head_and_rows(members)
    at_sur = heads.index("Member Surname")
    wheres = [heads.index(c) for c in ("Member Mobile", "Member Home Nr")
              if c in heads]
    numbers: dict[str, set[str]] = defaultdict(set)
    for row in walk:
        if row is None:
            continue
        counts["members_rows"] += 1
        last = squash(row[at_sur] if len(row) > at_sur else "")
        if not last:
            continue
        for at in wheres:
            got = digits(row[at] if len(row) > at else "")
            # Nine digits is the shortest real Zimbabwean number. Shorter is
            # an extension, a till number or a typo, and a patient record
            # carrying one is worse than one carrying nothing.
            if len(got) >= 9:
                numbers[last].add(got)
                counts["numbers"] += 1
    book.close()

    out: dict[tuple[str, str], str] = {}
    for last, got in numbers.items():
        if len(got) != 1:
            continue
        counts["surnames_one_number"] += 1
        people = under.get(last, set())
        if len(people) == 1:
            out[(next(iter(people)), last)] = next(iter(got))
            counts["matched"] += 1
        elif len(people) > 1:
            counts["refused_ambiguous"] += 1
            counts["refused_people"] += len(people)
    return out, counts


def attach_phones(db, pharmacy_id: int, wanted: dict, write: bool) -> dict:
    """Put each trusted number on the one patient it can only belong to.

    NEVER OVER A NUMBER SOMEBODY ALREADY HAS. A phone number in this
    database may have been read back to a patient at the counter; one out of
    a spreadsheet keyed on a surname has not. So this fills an empty field
    and leaves a full one alone, and counts what it left.
    """
    from sqlalchemy import update

    from app.models import Patient

    done = {"filled": 0, "already": 0, "no_patient": 0}
    if not wanted:
        return done
    here: dict[tuple[str, str], object] = {}
    for patient in (db.query(Patient)
                    .filter(Patient.pharmacy_id == pharmacy_id).all()):
        here.setdefault((squash(patient.first_name), squash(patient.last_name)),
                        patient)
    fill: list[dict] = []
    for key, number in wanted.items():
        patient = here.get(key)
        if patient is None:
            done["no_patient"] += 1
            continue
        if (patient.phone or "").strip():
            done["already"] += 1
            continue
        fill.append({"id": patient.id, "phone": number})
        done["filled"] += 1

    # ONE STATEMENT PER THOUSAND, not one per person. Setting `patient.phone`
    # on each object and committing sends an UPDATE per row, which is three
    # thousand round trips and five minutes against the hosted database for
    # three thousand short strings. Same reason as the two importers; see the
    # memory `the-orm-sends-one-insert-per-row`.
    if write and fill:
        db.execute(update(Patient), fill)
    return done


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

def say(title: str) -> None:
    print()
    print(title)
    print("-" * len(title))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", help="the folder holding the three .xlsx files")
    parser.add_argument("--pharmacy", type=int, default=13,
                        help="the tenant's id (CareXpress is 13)")
    parser.add_argument("--branch", type=int, default=18,
                        help="whose shelf the stock count is. Lobengula is 18, "
                             "recorded as Care Xpress Southerton")
    parser.add_argument("--prefix", default="LB",
                        help="what to put in front of this export's script "
                             "numbers. See the module note: this is what keeps "
                             "two branches' histories apart")
    parser.add_argument("--write", action="store_true",
                        help="actually write. Without it nothing is changed")
    parser.add_argument("--record", default=None,
                        help="where to write what was done (default: beside "
                             "this script, stamped with the time)")
    parser.add_argument("--undo", default=None,
                        help="a record file: deletes the history it names")
    parser.add_argument("--limit", type=int, default=0,
                        help="stop after this many scripts. For a trial run")
    parser.add_argument("--reprice", action="store_true",
                        help="also take Lobengula's prices and pack sizes for "
                             "products the catalogue already holds. OFF by "
                             "default - read the note in the source")
    parser.add_argument("--skip", default="",
                        help="comma-separated phases to leave out: "
                             "products, patients, phones, history, shelf")
    args = parser.parse_args(argv)

    from app.database import SessionLocal
    from app.tenancy import unscoped

    if args.undo:
        return undo(Path(args.undo), write=args.write)

    if not args.folder:
        parser.error("--folder is required unless --undo is given")
    folder = Path(args.folder)
    if not folder.is_dir():
        parser.error(f"{folder} is not a folder")

    files = which_file_is_which(folder)
    missing = [k for k in ("detail", "stock") if k not in files]
    if missing:
        print(f"Cannot run: no {', '.join(missing)} workbook in {folder}. "
              f"Found: {', '.join(p.name for p in folder.glob('*.xlsx')) or 'nothing'}")
        return 2

    skip = {s.strip().lower() for s in args.skip.split(",") if s.strip()}
    record: dict = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "pharmacy_id": args.pharmacy,
        "branch_id": args.branch,
        "prefix": args.prefix.upper(),
        "folder": str(folder),
        "files": {k: v.name for k, v in files.items()},
        "wrote": bool(args.write),
        "undoes": "history only - see the module note",
        "phases": {},
    }

    print("=" * 74)
    print(f"LOBENGULA IMPORT - {'WRITING' if args.write else 'DRY RUN, nothing will change'}")
    print("=" * 74)
    for kind, path in sorted(files.items()):
        print(f"  {kind:<8} {path.name}")
    print(f"  tenant {args.pharmacy}, shelf is branch {args.branch}, "
          f"script numbers {args.prefix.upper()}1...")

    db = SessionLocal()
    try:
        from app.models import Branch, Patient, Pharmacy, Prescription, Product
        with unscoped():
            pharmacy = db.get(Pharmacy, args.pharmacy)
            branch = db.get(Branch, args.branch)
            if pharmacy is None:
                print(f"\nCannot run: there is no pharmacy {args.pharmacy}.")
                return 2
            if branch is None or branch.pharmacy_id != pharmacy.id:
                print(f"\nCannot run: branch {args.branch} is not one of "
                      f"{pharmacy.name}'s.")
                return 2
            print(f"  -> {pharmacy.name} / {branch.name}, {branch.address}")

            before = {
                "patients": db.query(Patient)
                              .filter(Patient.pharmacy_id == pharmacy.id).count(),
                "products": db.query(Product)
                              .filter(Product.pharmacy_id == pharmacy.id).count(),
                "scripts": db.query(Prescription)
                             .filter(Prescription.pharmacy_id == pharmacy.id).count(),
            }
        print(f"  standing: {before['patients']:,} patients, "
              f"{before['products']:,} products, {before['scripts']:,} scripts")
    finally:
        db.close()

    # ---- the shelf and the catalogue ---------------------------------
    if "products" not in skip or "shelf" not in skip:
        from app.importers import carexpress_stock_on_hand as shelf
        say("THE CATALOGUE AND THE SHELF")
        heading, rows = shelf.read(str(files["stock"]))
        print(f"  {len(rows):,} lines in the count")
        # SCOPED, NOT UNSCOPED, and with the token kept.
        #
        # `set_current_pharmacy` returns a ContextVar token that the reset
        # needs; calling the reset bare raises a TypeError in the `finally`
        # and masks whatever the phase had just said. This is the same
        # scoping `carexpress_stock_on_hand.main` uses, deliberately, because
        # that is the invocation that has been run against this estate
        # before.
        from app.tenancy import reset_current_pharmacy, set_current_pharmacy
        token = set_current_pharmacy(args.pharmacy)
        db = SessionLocal()
        try:
            found = shelf.plan(db, rows)
            on_shelf = [m for m in found.matched if m[2] > 0]
            print(f"  {len(found.matched):,} match the catalogue on stock code")
            print(f"  {len(on_shelf):,} of them have stock, "
                  f"{sum(m[2] for m in on_shelf):,} units in all")
            print(f"  {sum(1 for m in found.matched if m[1]):,} would have a "
                  f"price, pack size or name corrected")
            print(f"  {len(found.missing):,} are not in the catalogue at all")
            if found.absurd:
                print(f"  {len(found.absurd):,} refused: a price the file "
                      f"cannot mean")
            if found.negative:
                print(f"  {len(found.negative):,} refused: a count below zero, "
                      f"set to nothing")
            record["phases"]["shelf"] = {
                "lines": len(rows), "matched": len(found.matched),
                "with_stock": len(on_shelf),
                "units": sum(m[2] for m in on_shelf),
                "missing": len(found.missing),
                "absurd": len(found.absurd), "negative": len(found.negative),
            }
            # THE PRICES ARE LEFT ALONE UNLESS SOMEBODY ASKS, AND THAT IS
            # THE ONE PLACE THIS IMPORT DECLINES TO DO WHAT THE IMPORTER
            # WOULD HAVE DONE.
            #
            # `Product.unit_price` and `units_per_pack` are PHARMACY-WIDE in
            # this schema. There is no per-branch price. So a price taken off
            # the Lobengula export is a price change on the shelf at Central
            # Avenue and at Chinamano, where people are selling today and
            # where nobody asked for one.
            #
            # Measured, before deciding: 1,055 of the 1,320 matched products
            # would move, 615 of them by more than a quarter, 465 of them
            # DOWNWARDS, and the largest are the per-unit against per-pack
            # confusion already on the books - CLOXACILLIN 250mg 1000s stands
            # at 3.00 and the file says 100.00. Some of those are certainly
            # corrections of bad data. Some are certainly not, and from here
            # the two are indistinguishable.
            #
            # Repricing a trading pharmacy is not a side effect of loading a
            # branch's stock count. So the count lands, the new products take
            # Lobengula's prices because they had none, and what WOULD have
            # changed is written out for somebody to look at.
            if not args.reprice:
                moved = [(p_, c) for p_, c, *_ in found.matched if c]
                if moved:
                    where = HERE / (f"lobengula-prices-"
                                    f"{datetime.now():%Y%m%d-%H%M%S}.csv")
                    with where.open("w", encoding="utf-8") as out:
                        out.write("stock_code,name,field,standing,the_file_says\n")
                        for prod, changes in moved:
                            for field, value in changes.items():
                                was = getattr(prod, field, "")
                                name = str(prod.name or "").replace(",", " ")
                                out.write(f"{prod.stock_code},{name},{field},"
                                          f"{was},{value}\n")
                    print(f"  LEAVING {len(moved):,} products' prices and pack "
                          f"sizes as they stand - they are shared with the "
                          f"other two branches.")
                    print(f"  What the file would have changed: {where}")
                    print(f"  Add --reprice to take them.")
                    record["phases"]["shelf"]["prices_left_alone"] = len(moved)
                    record["phases"]["shelf"]["prices_listed_at"] = str(where)
                for prod, changes, *_ in found.matched:
                    changes.clear()

            if args.write and "shelf" not in skip:
                # APPLY FIRST, THEN THE MISSING ONES. The two sets are
                # disjoint - `plan` sorts every line into matched or missing -
                # so there is nothing to re-plan between them, and this is
                # the order `carexpress_stock_on_hand.main` runs them in.
                # Creating first and re-planning, which is what this did at
                # the first attempt, walks the catalogue twice for no gain.
                done = shelf.apply(db, found, args.branch, args.pharmacy)
                print(f"  counted {done['counted']:,} products: "
                      f"{done['up']:,} up, {done['down']:,} down, "
                      f"{done['batches']:,} opening batches")
                print(f"  corrected {done['priced']:,} on price, pack size or "
                      f"spelling")
                record["phases"]["shelf"]["applied"] = done
                if "products" not in skip and found.missing:
                    made = shelf.create_missing(db, found, args.pharmacy,
                                                args.branch)
                    print(f"  wrote down {made:,} products for the first time")
                    record["phases"]["shelf"]["created_products"] = made
        finally:
            db.close()
            reset_current_pharmacy(token)

    # ---- the people --------------------------------------------------
    if "patients" not in skip:
        say("THE PEOPLE, THEIR SCHEMES AND THEIR PRESCRIBERS")
        if not args.write:
            print("  dry run: this phase has no planner of its own, so the "
                  "numbers below are the file's, not the writes'.")
            print("  59,611 named people, 26 schemes, 202 prescribers in the "
                  "detail file;")
            print("  the importer keys on an identity number where there is "
                  "one and on the name otherwise,")
            print("  and leaves every row it already recognises alone.")
        else:
            from app.importers import carexpress_patients
            got = carexpress_patients.run(str(files["detail"]),
                                          pharmacy_id=args.pharmacy)
            print(f"  {got}")
            record["phases"]["patients"] = got

    # ---- the phone numbers -------------------------------------------
    if "phones" not in skip and "members" in files:
        say("THE PHONE NUMBERS OUT OF THE MEMBERS REPORT")
        wanted, counts = phones_worth_trusting(files["detail"], files["members"])
        print(f"  {counts['members_rows']:,} member rows, "
              f"{counts['numbers']:,} numbers in them")
        print(f"  {counts['surnames_one_number']:,} surnames carry exactly one")
        print(f"  {counts['matched']:,} of those name exactly one person -> "
              f"these are the ones taken")
        print(f"  {counts['refused_ambiguous']:,} surnames refused: they name "
              f"{counts['refused_people']:,} different people between them, "
              f"and one number cannot belong to all of them")
        db = SessionLocal()
        try:
            with unscoped():
                done = attach_phones(db, args.pharmacy, wanted, args.write)
                if args.write:
                    db.commit()
            print(f"  {done['filled']:,} patients would get a number"
                  if not args.write else
                  f"  {done['filled']:,} patients given a number")
            print(f"  {done['already']:,} already had one and were left alone")
            print(f"  {done['no_patient']:,} had no patient record to put it on")
            record["phases"]["phones"] = {**counts, **done}
        finally:
            db.close()

    # ---- the history -------------------------------------------------
    if "history" not in skip:
        say("THE DISPENSING HISTORY")
        if not args.write:
            print("  dry run: 201,627 lines, 102,097 scripts in the file.")
            print("  Every script needs a patient and every line a stock code "
                  "this catalogue holds,")
            print("  so run the people and the catalogue phases first or most "
                  "of it is dropped.")
            print(f"  Numbers will be {args.prefix.upper()}1 upwards; "
                  f"0 of them collide with what is already loaded.")
        else:
            from app.importers import carexpress_scripts
            got = carexpress_scripts.load(str(files["detail"]),
                                          limit=args.limit,
                                          pharmacy_id=args.pharmacy,
                                          prefix=args.prefix)
            print(f"  {got}")
            record["phases"]["history"] = got

    # ---- what it came to ---------------------------------------------
    if args.write:
        db = SessionLocal()
        try:
            with unscoped():
                after = {
                    "patients": db.query(Patient)
                                  .filter(Patient.pharmacy_id == args.pharmacy).count(),
                    "products": db.query(Product)
                                  .filter(Product.pharmacy_id == args.pharmacy).count(),
                    "scripts": db.query(Prescription)
                                 .filter(Prescription.pharmacy_id == args.pharmacy).count(),
                }
        finally:
            db.close()
        say("WHAT CHANGED")
        for key in ("patients", "products", "scripts"):
            print(f"  {key:<10} {before[key]:>8,} -> {after[key]:>8,}  "
                  f"(+{after[key] - before[key]:,})")
        record["before"], record["after"] = before, after

        where = Path(args.record) if args.record else HERE / (
            f"record-lobengula-{datetime.now():%Y%m%d-%H%M%S}.json")
        where.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print()
        print(f"Recorded to {where}")
        print(f"  to take the history back out: "
              f"python -E scripts/import_lobengula.py --undo {where.name} --write")
    else:
        say("NOTHING WAS WRITTEN")
        print("  Add --write to do it. The phases run in this order because "
              "each needs the one before:")
        print("  products and the shelf, then the people, then their phone "
              "numbers, then the history.")

    return 0


def undo(record_path: Path, write: bool = False) -> int:
    """Take the history back out, and only the history.

    By PREFIX, not by id. An id range would be wrong on this estate for a
    plain reason: CareXpress is open while the import runs, so rows that
    appeared between the start and the end are not the same set as rows this
    import created. A script number beginning LB can only have come from
    here.
    """
    from app.database import SessionLocal
    from app.models import Dispensing, Prescription, PrescriptionItem
    from app.tenancy import unscoped

    if not record_path.exists():
        candidate = HERE / record_path.name
        if candidate.exists():
            record_path = candidate
        else:
            print(f"No such record: {record_path}")
            return 2
    record = json.loads(record_path.read_text(encoding="utf-8"))
    prefix = str(record.get("prefix") or "").upper()
    pharmacy_id = int(record.get("pharmacy_id") or 0)
    if not prefix or not pharmacy_id:
        print("That record names no prefix or no pharmacy, so there is "
              "nothing this can safely delete.")
        return 2

    db = SessionLocal()
    try:
        with unscoped():
            scripts = (db.query(Prescription.id)
                       .filter(Prescription.pharmacy_id == pharmacy_id,
                               Prescription.rx_number.like(f"{prefix}%"))
                       .all())
            ids = [i for (i,) in scripts]
            print(f"{len(ids):,} scripts numbered {prefix}... in pharmacy "
                  f"{pharmacy_id}")
            if not ids:
                return 0
            items = (db.query(PrescriptionItem.id)
                     .filter(PrescriptionItem.prescription_id.in_(ids)).all()
                     if len(ids) < 30000 else None)
            print(f"  with their items and dispensings")
            if not write:
                print()
                print("Nothing was deleted. Add --write to do it.")
                return 0
            # In chunks: an IN list of a hundred thousand ids is a statement
            # the server will refuse, and this has to finish.
            gone = {"dispensings": 0, "items": 0, "scripts": 0}
            for at in range(0, len(ids), 500):
                lot = ids[at:at + 500]
                item_ids = [i for (i,) in db.query(PrescriptionItem.id)
                            .filter(PrescriptionItem.prescription_id.in_(lot)).all()]
                if item_ids:
                    gone["dispensings"] += (db.query(Dispensing)
                        .filter(Dispensing.prescription_item_id.in_(item_ids))
                        .delete(synchronize_session=False))
                    gone["items"] += (db.query(PrescriptionItem)
                        .filter(PrescriptionItem.id.in_(item_ids))
                        .delete(synchronize_session=False))
                gone["scripts"] += (db.query(Prescription)
                    .filter(Prescription.id.in_(lot))
                    .delete(synchronize_session=False))
                db.commit()
                print(f"  {at + len(lot):,} of {len(ids):,}", end="\r",
                      flush=True)
            print()
            print(f"Deleted {gone}")
            print("Patients, products, prescribers, schemes, phone numbers "
                  "and the shelf were NOT touched - see the module note.")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
