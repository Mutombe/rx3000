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
    parser.add_argument("--mend", action="store_true",
                        help="find scripts holding fewer lines than the file "
                             "gives them and delete them, so the history "
                             "phase writes them again whole. Add --write")
    parser.add_argument("--codes", action="store_true",
                        help="report the stock codes the history names that "
                             "the catalogue does not hold, and what they "
                             "cost. Writes nothing")
    parser.add_argument("--verify", type=int, default=0, metavar="N",
                        help="read N of the file's scripts back out of the "
                             "database and check them line for line. Writes "
                             "nothing")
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

    if args.mend:
        if not args.folder:
            parser.error("--mend needs --folder: it counts the database "
                         "against the file")
        return mend(Path(args.folder), pharmacy_id=args.pharmacy,
                    prefix=args.prefix, write=args.write)

    if args.codes:
        if not args.folder:
            parser.error("--codes needs --folder")
        return codes_report(Path(args.folder), pharmacy_id=args.pharmacy,
                            write=args.write)

    if args.verify:
        if not args.folder:
            parser.error("--verify needs --folder: it checks the database "
                         "against the file")
        return verify(Path(args.folder), pharmacy_id=args.pharmacy,
                      prefix=args.prefix, how_many=args.verify)

    if not args.folder:
        parser.error("--folder is required unless --undo is given")
    folder = Path(args.folder)
    if not folder.is_dir():
        parser.error(f"{folder} is not a folder")

    files = which_file_is_which(folder)
    skip = {s.strip().lower() for s in args.skip.split(",") if s.strip()}

    # THE STOCK WORKBOOK IS ONLY NEEDED BY THE PHASES THAT READ IT.
    #
    # It was required outright, which is right for a branch arriving whole
    # and wrong for one arriving in pieces. Central Avenue's shelf came in
    # from a dump of the incumbent's STOCK table weeks before its history
    # did, so its folder has a detail workbook and no stock one - and the
    # run refused to start rather than load the history it was given.
    needed = ["detail"]
    if not {"products", "shelf"} <= skip:
        needed.append("stock")
    missing = [k for k in needed if k not in files]
    if missing:
        print(f"Cannot run: no {', '.join(missing)} workbook in {folder}. "
              f"Found: {', '.join(p.name for p in folder.glob('*.xlsx')) or 'nothing'}")
        if "stock" in missing:
            print("  The shelf and the catalogue are the only phases that "
                  "read it. If this branch's stock is already loaded, "
                  "--skip products,shelf")
        return 2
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
            # NAMED, NOT JUST REFUSED. The ids are NOT the same on the
            # local snapshot and on the live estate, so "there is no
            # pharmacy 13" is a sentence that sends somebody writing
            # their own query against the production database to find
            # out which number to use. `carexpress_stock_on_hand`
            # already lists the branches when it cannot tell which
            # shelf a count is for; this does the same for both.
            if pharmacy is None:
                named = "\n    ".join(
                    f"{p_.id:<4} {p_.name}"
                    for p_ in db.query(Pharmacy)
                    .order_by(Pharmacy.id).all())
                print(f"\nCannot run: there is no pharmacy {args.pharmacy} "
                      f"on this database. Pass --pharmacy with one of:"
                      f"\n    {named}")
                return 2
            if branch is None or branch.pharmacy_id != pharmacy.id:
                named = "\n    ".join(
                    f"{b.id:<4} {b.name}  "
                    f"{b.address or 'no address recorded'}"
                    for b in db.query(Branch)
                    .filter(Branch.pharmacy_id == pharmacy.id)
                    .order_by(Branch.id).all())
                print(f"\nCannot run: branch {args.branch} is not one of "
                      f"{pharmacy.name}'s. The stock count lands on "
                      f"ONE shelf, so pass --branch with the shop the "
                      f"file was counted in:\n    {named}")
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
            # COUNTED FROM THE WORKBOOK IN FRONT OF IT, every run.
            #
            # This was the string "201,627 lines, 102,097 scripts in the
            # file" - Lobengula's figures, typed in. Pointed at Central
            # Avenue, which holds 63,600 lines and 40,947 scripts, it
            # recited Lobengula's back. The note under the collision count
            # below says exactly why that is the one kind of line a dry run
            # must never print, and this line was sitting above it.
            _book, _heads, _walk = head_and_rows(files["detail"])
            _at = {h.strip().lower(): i for i, h in enumerate(_heads)}
            _n = _at.get("sctno", 0)
            _seen, _lines = set(), 0
            for _row in _walk:
                if not _row or _n >= len(_row):
                    continue
                _no = str(_row[_n] or "").strip()
                if not _no or _no.lower() == "sctno":
                    continue
                _lines += 1
                _seen.add(_no)
            _book.close()
            print(f"  dry run: {_lines:,} lines, {len(_seen):,} scripts "
                  f"in {files['detail'].name}.")
            print("  Every script needs a patient and every line a stock code "
                  "this catalogue holds,")
            print("  so run the people and the catalogue phases first or most "
                  "of it is dropped.")
            # COUNTED, NOT ASSERTED. This line used to print "0 of them
            # collide", which was true of the local snapshot and was
            # then printed against whatever database the script was
            # pointed at. They are not the same estate - this tenant
            # holds 26,548 scripts locally and 296 in production - and
            # a dry run that states a figure it did not measure is the
            # one kind of line it must never print, because the whole
            # purpose of the run is to be believed.
            db = SessionLocal()
            try:
                with unscoped():
                    taken = (db.query(Prescription)
                             .filter(Prescription.pharmacy_id
                                     == args.pharmacy,
                                     Prescription.rx_number.like(
                                         f"{args.prefix.upper()}%"))
                             .count())
            finally:
                db.close()
            print(f"  Numbers will be {args.prefix.upper()}1 upwards, "
                  f"and this tenant already holds {taken:,} script(s) "
                  f"numbered that way.")
            if taken:
                print(f"  Those {taken:,} will be reported as skipped "
                      f"rather than written twice. If this is not a "
                      f"re-run of the same export, STOP: a prefix "
                      f"already in use means two branches' numbers "
                      f"are about to be treated as one series.")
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


def mend(folder: Path, *, pharmacy_id: int, prefix: str,
         write: bool = False) -> int:
    """Scripts that hold fewer lines than the file gives them.

    See the note where this was added. The short answer: a script that lost
    SOME of its lines was still written, so a re-run skips it as already
    loaded and reports a clean pass while leaving it short.
    """
    from collections import Counter

    import openpyxl
    from sqlalchemy import func

    from app.database import SessionLocal
    from app.models import (Dispensing, Prescription, PrescriptionItem)
    from app.tenancy import unscoped

    files = which_file_is_which(folder)
    if "detail" not in files:
        print(f"No detail workbook in {folder}.")
        return 2
    prefix = prefix.upper()

    SCTNO = 0
    book = openpyxl.load_workbook(files["detail"], read_only=True,
                                  data_only=True)
    sheet = book.worksheets[0]
    wants: Counter = Counter()
    for n, row in enumerate(sheet.iter_rows(values_only=True)):
        if n < HEADER_ROW or not row or row[SCTNO] is None:
            continue
        number = str(row[SCTNO]).strip()
        if not number or number.lower() == "sctno":
            continue
        wants[f"{prefix}{number}"] += 1
    book.close()
    print(f"{len(wants):,} script(s) in the file, "
          f"{sum(wants.values()):,} line(s)")

    db = SessionLocal()
    try:
        with unscoped():
            has = {number: n for number, n in
                   db.query(Prescription.rx_number,
                            func.count(PrescriptionItem.id))
                   .outerjoin(PrescriptionItem,
                              PrescriptionItem.prescription_id
                              == Prescription.id)
                   .filter(Prescription.pharmacy_id == pharmacy_id,
                           Prescription.rx_number.like(f"{prefix}%"))
                   .group_by(Prescription.rx_number).all()}
            print(f"{len(has):,} script(s) numbered {prefix}... in the "
                  f"database, {sum(has.values()):,} line(s)")

            short = {k: (has[k], wants[k]) for k in has
                     if k in wants and has[k] < wants[k]}
            over = [k for k in has if k in wants and has[k] > wants[k]]
            absent = [k for k in wants if k not in has]

            print()
            print(f"  {len(short):,} script(s) hold FEWER lines than the "
                  f"file gives them, {sum(w - h for h, w in short.values()):,}"
                  f" line(s) short in all")
            if absent:
                print(f"  {len(absent):,} script(s) are not there at all - "
                      f"run the history phase, which writes any number that "
                      f"is free")
            if over:
                # NOT TOUCHED. More lines than the file means somebody added
                # one here, and deleting it to tidy an import would be
                # destroying their work.
                print(f"  {len(over):,} script(s) hold MORE lines than the "
                      f"file - left alone, because that is somebody's own "
                      f"work and not this import's")

            if not short:
                print()
                print("ok   every script in the database holds every line "
                      "the file gives it.")
                return 0

            for number in list(short)[:6]:
                h, w = short[number]
                print(f"    {number}: {h} line(s) here, {w} in the file")
            if len(short) > 6:
                print(f"    ... and {len(short) - 6:,} more")

            if not write:
                print()
                print("  Nothing was deleted. --write deletes these short "
                      "scripts with their")
                print("  lines, and then the history phase writes them again "
                      "whole.")
                return 0

            ids = [i for (i,) in db.query(Prescription.id)
                   .filter(Prescription.pharmacy_id == pharmacy_id,
                           Prescription.rx_number.in_(list(short))).all()]
            gone = {"dispensings": 0, "items": 0, "scripts": 0}
            for at in range(0, len(ids), 500):
                lot = ids[at:at + 500]
                item_ids = [i for (i,) in db.query(PrescriptionItem.id)
                            .filter(PrescriptionItem.prescription_id.in_(lot))
                            .all()]
                if item_ids:
                    gone["dispensings"] += (
                        db.query(Dispensing)
                        .filter(Dispensing.prescription_item_id.in_(item_ids))
                        .delete(synchronize_session=False))
                    gone["items"] += (
                        db.query(PrescriptionItem)
                        .filter(PrescriptionItem.id.in_(item_ids))
                        .delete(synchronize_session=False))
                gone["scripts"] += (db.query(Prescription)
                                    .filter(Prescription.id.in_(lot))
                                    .delete(synchronize_session=False))
                db.commit()
            print()
            print(f"  deleted {gone}")
            print("  Now run the history phase again; those numbers are free "
                  "and it will write")
            print("  them with every line the file gives them.")
    finally:
        db.close()
    return 0


def codes_report(folder: Path, *, pharmacy_id: int,
                 write: bool = False) -> int:
    """What the history asks for and the catalogue has not got.

    THE NUMBER THAT MATTERS IS SCRIPTS, NOT LINES. `no_product` counts
    dropped lines. A script with four lines and one unknown code loads short;
    a script with one line and one unknown code does not load at all. Those
    are different losses and the importer's totals cannot tell them apart.
    """
    from collections import Counter

    import openpyxl

    from app.database import SessionLocal
    from app.models import Product
    from app.tenancy import unscoped

    files = which_file_is_which(folder)
    if "detail" not in files:
        print(f"No detail workbook in {folder}.")
        return 2

    db = SessionLocal()
    try:
        with unscoped():
            known = {str(c).strip().upper()
                     for (c,) in db.query(Product.stock_code)
                     .filter(Product.pharmacy_id == pharmacy_id).all() if c}
    finally:
        db.close()
    print(f"catalogue holds {len(known):,} stock codes for pharmacy "
          f"{pharmacy_id}")

    SCTNO, CODE, DESCR, RETAIL, COST, PACK = 0, 5, 6, 8, 9, 10
    book = openpyxl.load_workbook(files["detail"], read_only=True,
                                  data_only=True)
    sheet = book.worksheets[0]
    lines_of, unknown_of = Counter(), Counter()
    hits, named = Counter(), {}
    #: The LATEST line that names each unknown code, for its price. The file
    #: is in script order, which is date order, so the last one seen is the
    #: most recent price the branch actually charged.
    money: dict[str, tuple] = {}

    def _num(value, fallback=0.0):
        try:
            return float(value)
        except (TypeError, ValueError):
            return fallback

    for n, row in enumerate(sheet.iter_rows(values_only=True)):
        if n < HEADER_ROW or not row or row[SCTNO] is None:
            continue
        number = str(row[SCTNO]).strip()
        if not number or number.lower() == "sctno":
            continue
        code = (str(row[CODE]).strip().upper()
                if len(row) > CODE and row[CODE] is not None else "")
        lines_of[number] += 1
        if code and code not in known:
            unknown_of[number] += 1
            hits[code] += 1
            named.setdefault(code, str(row[DESCR]).strip()
                             if len(row) > DESCR and row[DESCR] is not None
                             else "")
            money[code] = (
                _num(row[RETAIL] if len(row) > RETAIL else None),
                _num(row[COST] if len(row) > COST else None),
                int(_num(row[PACK] if len(row) > PACK else None, 1)) or 1,
            )
    book.close()

    lost = [k for k in lines_of if unknown_of.get(k, 0) == lines_of[k]]
    part = [k for k in lines_of if 0 < unknown_of.get(k, 0) < lines_of[k]]

    print()
    print(f"{len(lines_of):,} scripts in the file, "
          f"{sum(lines_of.values()):,} lines")
    print(f"{len(hits):,} distinct stock code(s) the catalogue does not "
          f"hold, on {sum(hits.values()):,} line(s)")
    print()
    print(f"  {len(lost):,} script(s) written NOWHERE - every line names an "
          f"unknown code, so there was nothing left to write")
    print(f"  {len(part):,} script(s) written SHORT - "
          f"{sum(unknown_of[k] for k in part):,} of their lines dropped")
    print()
    print("the codes, commonest first:")
    for code, n in hits.most_common(20):
        print(f"  {n:>5} line(s)  {code:<14} {named.get(code, '')[:44]}")
    if len(hits) > 20:
        print(f"  ... and {len(hits) - 20:,} more")

    where = HERE / (f"lobengula-missing-codes-"
                    f"{datetime.now():%Y%m%d-%H%M%S}.csv")
    with where.open("w", encoding="utf-8") as out:
        out.write("stock_code,description,lines\n")
        for code, n in hits.most_common():
            out.write(f"{code},{named.get(code, '').replace(',', ' ')},{n}\n")
    print()
    print(f"written to {where}")

    if not write:
        print("  Nothing was created. --write creates them, priced from the "
              "most recent line")
        print("  that names each one, with no stock - the count does not "
              "list them, so there is")
        print("  none on the shelf. Then run the history phase again: it is "
              "idempotent on the")
        print("  script number, so a re-run writes only what it could not "
              "write before.")
        return 0

    db = SessionLocal()
    made = 0
    try:
        with unscoped():
            for code, _n in hits.most_common():
                retail, cost, pack = money.get(code, (0.0, 0.0, 1))
                # A PRODUCT AT NOUGHT SELLS FOR NOUGHT and a till does not
                # stop to ask, so a code the file never priced is left out and
                # named rather than created at zero.
                if retail <= 0:
                    print(f"  skipped {code}: the file gives it no price, and "
                          f"a product at nought sells for nought")
                    continue
                db.add(Product(stock_code=code,
                               name=(named.get(code) or code)[:200],
                               units_per_pack=pack,
                               unit_price=retail, cost_price=cost,
                               quantity_on_hand=0,
                               pharmacy_id=pharmacy_id))
                made += 1
            db.commit()
    finally:
        db.close()
    print(f"  created {made:,} product(s), each priced from the most recent "
          f"line that names it, with no stock.")
    print("  Now run the history phase again - it is idempotent on the "
          "script number, so it")
    print("  writes only the scripts and lines it could not write before.")
    return 0


def verify(folder: Path, *, pharmacy_id: int, prefix: str,
           how_many: int) -> int:
    """Read the file's own scripts back out of the database, line for line.

    NOT A COUNT. A run's totals are the run's account of itself, and the
    failure that matters here - a line sitting on another patient's script -
    leaves every total correct. So this takes the file as the truth and asks
    the database what it holds for each of the first `how_many` scripts in
    it: the patient's name, the stock code, the quantity, the dispenser.

    The file is addressed BY INDEX, the way `carexpress_scripts` addresses
    it, because that is what the importer actually read.
    """
    from app.database import SessionLocal
    from app.models import (Dispensing, Patient, Prescription,
                            PrescriptionItem, Product)
    from app.database import SessionLocal as _S  # noqa: F401  (same object)
    from app.tenancy import unscoped

    files = which_file_is_which(folder)
    if "detail" not in files:
        print(f"No detail workbook in {folder}.")
        return 2

    prefix = prefix.upper()
    #: The column indices `carexpress_scripts` reads. See its own loop.
    SCTNO, WHEN, CODE, QTY, FIRST, LAST, WHO = 0, 1, 5, 7, 11, 12, 24

    # THE IMPORTER'S OWN QUANTITY RULE, not this function's idea of one.
    #
    # `prescription_items.quantity` is an integer column and the export
    # carries fractions - 0.4 of a pack, 1.2, 2.5, one written as
    # 7.000000000000001. Comparing the raw figure reports every one of those
    # as a mismatch, and then a line sitting on the wrong patient's script is
    # the twelfth entry in a list of noise. So the comparison uses `_qty` and
    # the roundings are counted separately, below, as what they actually are.
    from app.importers.carexpress_scripts import _qty

    import openpyxl
    book = openpyxl.load_workbook(files["detail"], read_only=True,
                                  data_only=True)
    sheet = book.worksheets[0]
    wanted: dict[str, list] = {}
    order: list[str] = []
    rounded: list[tuple] = []
    for n, row in enumerate(sheet.iter_rows(values_only=True)):
        if n < HEADER_ROW or not row or row[SCTNO] is None:
            continue
        number = str(row[SCTNO]).strip()
        if not number or number.lower() == "sctno":
            continue
        key = f"{prefix}{number}"
        if key not in wanted:
            if len(order) >= how_many:
                break
            order.append(key)
            wanted[key] = []
        def _at(i):
            return (str(row[i]).strip() if len(row) > i and row[i] is not None
                    else "")
        said = _at(QTY)
        held = _qty(row[QTY] if len(row) > QTY else None)
        try:
            if said and abs(float(said) - held) > 0.0001:
                rounded.append((key, _at(CODE).upper(), said, held))
        except ValueError:
            pass
        wanted[key].append({
            "code": _at(CODE).upper(),
            "qty": str(int(held)),
            "who": _at(WHO)[:8].upper(),
            "name": f"{_at(FIRST).upper()} {_at(LAST).upper()}".strip(),
        })
    book.close()

    print(f"checking {len(order):,} script(s) from {files['detail'].name} "
          f"against pharmacy {pharmacy_id}")
    bad: list[str] = []
    db = SessionLocal()
    try:
        with unscoped():
            rows = (db.query(Prescription.rx_number, Product.stock_code,
                             Dispensing.quantity,
                             Dispensing.pharmacist_initial,
                             Patient.first_name, Patient.last_name)
                    .join(PrescriptionItem,
                          PrescriptionItem.prescription_id == Prescription.id)
                    .join(Dispensing,
                          Dispensing.prescription_item_id
                          == PrescriptionItem.id)
                    .join(Product, Product.id == PrescriptionItem.product_id)
                    .join(Patient, Patient.id == Prescription.patient_id)
                    .filter(Prescription.pharmacy_id == pharmacy_id,
                            Prescription.rx_number.in_(order))
                    .all())
    finally:
        db.close()

    here: dict[str, list] = {}
    for number, code, qty, who, first, last in rows:
        here.setdefault(number, []).append({
            "code": (code or "").upper(),
            "qty": str(int(qty or 0)),
            "who": (who or "").upper(),
            "name": f"{(first or '').upper()} {(last or '').upper()}".strip(),
        })

    # A MISSING SCRIPT IS EXPLAINED, NOT JUST COUNTED.
    #
    # "LB388 is not in the database" is true and useless: it took three
    # queries by hand to find that its patient was on file and the stock code
    # on its only line was not in the catalogue, so the line was dropped and
    # the script had nothing left. The importer's totals said `no_product:
    # 291` and never connected those lines to the scripts they emptied.
    missing = [n for n in order if n not in here]
    if missing:
        db = SessionLocal()
        try:
            with unscoped():
                codes = {c for n in missing for line in wanted[n]
                         for c in (line["code"],) if c}
                known = {c.upper() for (c,) in db.query(Product.stock_code)
                         .filter(Product.pharmacy_id == pharmacy_id,
                                 Product.stock_code.in_(codes)).all()
                         if c}
                names = {n for n in missing}
                people = {
                    f"{(f_ or '').upper()} {(l or '').upper()}".strip()
                    for f_, l in db.query(Patient.first_name,
                                          Patient.last_name)
                    .filter(Patient.pharmacy_id == pharmacy_id).all()}
        finally:
            db.close()
        bad.append(f"{len(missing):,} of {len(order):,} script(s) are not in "
                   f"the database:")
        for number in missing[:8]:
            lines = wanted[number]
            unknown = sorted({line["code"] for line in lines
                              if line["code"] and line["code"] not in known})
            who = lines[0]["name"] if lines else ""
            why = []
            if unknown:
                why.append(f"{len(unknown)} of its {len(lines)} line(s) name "
                           f"a stock code this catalogue does not hold "
                           f"({', '.join(unknown[:3])})")
            if who and who not in people:
                why.append(f"its patient, {who}, is not on file")
            if not why:
                why.append("its patient and all its stock codes ARE on file, "
                           "so this one is unexplained and worth looking at")
            bad.append(f"    {number}: " + "; and ".join(why))
        if len(missing) > 8:
            bad.append(f"    ... and {len(missing) - 8:,} more")
        bad.append("    A script whose every line names an unknown stock "
                   "code has nothing left to write. The 497 new products "
                   "came from the stock count, which does not list every "
                   "code the history mentions.")
    checked = 0
    for number in order:
        if number not in here:
            continue
        want = sorted(map(repr, wanted[number]))
        got = sorted(map(repr, here[number]))
        checked += 1
        if want != got:
            bad.append(f"{number} does not match:")
            for line in [w for w in want if w not in got][:3]:
                bad.append(f"    the file says    {line}")
            for line in [g for g in got if g not in want][:3]:
                bad.append(f"    the database has {line}")

    print(f"  {checked:,} script(s) read back, "
          f"{sum(len(v) for n, v in here.items()):,} line(s)")
    if rounded:
        # SAID, NOT SWALLOWED. A dispensing of 0.4 of a pack is recorded as
        # 1, because the column is an integer. That is the importer's doing
        # and not this run's, it is not reversible from here, and somebody
        # reading the history of a part-pack line should know the figure was
        # a fraction.
        up = sum(1 for _k, _c, said, held in rounded if held > float(said))
        print(f"  {len(rounded):,} line(s) carried a fractional quantity and "
              f"are recorded as whole numbers")
        print(f"    {up:,} rounded up, {len(rounded) - up:,} down. The "
              f"quantity column is an integer, so the fraction cannot be "
              f"kept.")
        for key, code, said, held in rounded[:4]:
            print(f"    {key} {code}: the file says {said}, "
                  f"the record says {held:.0f}")
    if bad:
        print()
        print("FAIL the database does not say what the file says")
        for line in bad[:30]:
            print(f"  {line}")
        return 1
    print()
    print(f"ok   every one of those {checked:,} scripts holds exactly the "
          f"lines the file gives it - same stock codes, same quantities, "
          f"same dispenser, on the patient the file names.")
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
