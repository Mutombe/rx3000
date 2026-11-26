"""Central Avenue's catalogue and opening shelf, out of their own database dump.

    python -E scripts/import_central.py --folder "…/New folder" --pharmacy 5
    python -E scripts/import_central.py --folder … --pharmacy 5 --branch 3 --write
    python -E scripts/import_central.py --folder … --pharmacy 5 --members

WHAT ARRIVED, AND WHAT IT IS WORTH

Three files, and they are not the spreadsheet exports the other two branches
came as. These are raw INSERT statements out of the incumbent's own database,
which is richer in some ways and useless in one that matters.

  PRODUCTS101.sql       16,123 STOCK rows, 16,107 distinct codes. The real
                        thing: description, pack size, cost, retail, barcode
                        and StockOH. 15,994 are priced and 1,300 have stock
                        on hand, 324,775 units in all. THIS IS THE FILE WORTH
                        LOADING and everything below is about it.

  SCRIPTS101.sql        41,066 SCRIPTHEADER rows, 2 December 2021 to
                        23 November 2026 - fresher and four years longer than
                        either spreadsheet. AND NOT ONE DISPENSED LINE. There
                        is no SCRIPTDETAIL table in the file: no stock code,
                        no quantity, no medicine name anywhere. It also names
                        no patient, only MEMNO into a member table nobody
                        sent, and the Member Address file carries no member
                        number, so the two cannot be joined.

                        So this script does not load it, and that is the whole
                        reason. 41,066 prescriptions with no patient and no
                        medicine would make the history read as present and
                        hold nothing, which is worse than an empty branch -
                        an empty branch is a question somebody asks.

                        What to ask them for instead: the SAME "Patient Item
                        Detail" report they already ran for Lobengula and for
                        Chinamano. It carries names, ID numbers, medicines,
                        quantities, dispensers and telephone numbers, the
                        importer reads it unchanged, and it is the same menu
                        item they have used twice.

  Member Address        18,829 people, 18,716 mobile numbers - and INITIALS
                        rather than first names, no ID number, no member key.
                        --members measures what loading it would do rather
                        than loading it, because "L ZINYEMBA" cannot be
                        matched to a patient already on file and matching the
                        wrong person is the one mistake in this product that
                        reaches a patient. Dispense.tsx records what it cost
                        the last time: RX261100057 went out under the wrong
                        patient's name.

PRICES ARE PHARMACY-WIDE, WHICH IS THE DANGER HERE

`Product.unit_price`, `cost_price` and `units_per_pack` hang off the pharmacy,
not the branch. Only the shelf - `StockBatch.branch_id` - is per branch. So a
price loaded for Central Avenue is the price at Chinamano and at Lobengula
too, and 15,994 of these rows are priced against a catalogue of about 18,000.
The overlap is most of the shop.

So prices and names are DECLINED by default and written to a CSV instead.
--reprice takes them, and the figure that deserves reading first is not the
retail price: on the Lobengula load 130 products disagreed on PACK SIZE, and a
pack size is dispensing arithmetic rather than a number on a shelf edge.

WHAT THIS REUSES RATHER THAN REBUILDS

`carexpress_stock_on_hand.plan/apply/create_missing`, by reading the dump into
the row shape that importer already takes. That carries its hard-won rules for
free: StockOH is in PACKS and is multiplied out to units, a count SETS rather
than ADDS so it is re-runnable, a retail above a thousand times its own cost is
refused and listed rather than put on a label, a negative count becomes zero
and is named, and the shelf lands as one undated OPENING batch per product so
the counter is asked for the expiry off the pack in hand.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

#: STOCK's columns, in the order the dump writes them.
STOCK_COLS = (
    "STOCKID DEPARTID STOCKCD DESCR PACKSIZE COST RETAIL PTYPE RETAIL1 "
    "RETAIL2 RETAIL3 RETAIL4 STOCKOH AVGCOST AVGRETAIL MANUFACTURER SUPPLIER "
    "MINLEVEL MAXLEVEL ISSEASON ISDISCONT ISNET ISACTIV"
).split()
AT = {name: i for i, name in enumerate(STOCK_COLS)}


def values(line: str) -> list[str]:
    """One INSERT's VALUES(...), split so a comma inside a string stays put.

    Not a CSV reader and not `eval`. The dump is a downloaded file, so it is
    read as text and nothing in it is executed - and a description containing
    a comma is ordinary in a pharmacy catalogue ("PANADO 500MG, 20S"), where a
    naive split silently shifts every column after it.
    """
    at = line.index("VALUES (") + 8
    out: list[str] = []
    cur: list[str] = []
    quoted = False
    i = at
    end = len(line)
    while i < end:
        c = line[i]
        if quoted:
            if c == "'":
                if i + 1 < end and line[i + 1] == "'":   # a doubled quote
                    cur.append("'")
                    i += 2
                    continue
                quoted = False
            else:
                cur.append(c)
        elif c == "'":
            quoted = True
        elif c == ",":
            out.append("".join(cur).strip())
            cur = []
        elif c == ")" and i >= end - 3:
            break
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur).strip().rstrip(");"))
    return out


def _num(text: str, fallback: float = 0.0) -> float:
    try:
        return float(text)
    except (TypeError, ValueError):
        return fallback


def read_stock(path: Path) -> list[dict]:
    """The dump, in the row shape `carexpress_stock_on_hand` already takes."""
    rows: list[dict] = []
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            # THE BRACKET IS PART OF THE MATCH. Without it this also
            # takes INSERT INTO STOCKMOVEMENT and INSERT INTO
            # STOCKTAKE, whose columns are not these columns.
            if not line.startswith("INSERT INTO STOCK ("):
                continue
            v = values(line)
            if len(v) <= AT["STOCKOH"]:
                continue
            code = v[AT["STOCKCD"]].strip()
            if not code:
                continue
            pack = _num(v[AT["PACKSIZE"]], 1) or 1
            on_hand = _num(v[AT["STOCKOH"]])
            rows.append({
                "StockCd": code,
                "Descr": v[AT["DESCR"]].strip(),
                "Pack Size": pack,
                "TP0Retail": _num(v[AT["RETAIL"]]),
                "TP0Cost": _num(v[AT["COST"]]),
                # STOCKOH HERE IS UNITS, AND StockOH IN THE SPREADSHEET IS
                # PACKS. A column with nearly the same name is not a column
                # with the same meaning, and reading the second rule onto
                # this file multiplied Central Avenue's shelf by its pack
                # sizes - 171,776,372 units where there are 324,775, with
                # paracetamol 1000s reading seventy million tablets.
                #
                # The evidence, measured: the spreadsheet is 23.9%
                # fractional and this is 1.9%; of its 25 fractional lines
                # exactly ONE comes out whole when multiplied by its pack
                # size, and a pack count would come out whole almost every
                # time; and 70,469 packs of paracetamol 1000s is centuries
                # of stock for one branch while 70,469 tablets is seventy
                # packs.
                #
                # PRE-DIVIDED rather than passed with a pack size of 1,
                # because `plan` uses Pack Size for two things - the
                # conversion AND `units_per_pack` on a product it has to
                # create. 212 products were created from this file and their
                # pack size is the one thing about them that is certain. So
                # the real pack size stays and the importer's own
                # multiplication becomes the inverse of this division.
                "StockOH": on_hand / pack,
                #: Kept so the round trip can be checked rather than trusted.
                "_units": on_hand,
            })
    return rows


def verify_units(rows: list[dict]) -> list[str]:
    """Does the importer's multiplication give back the file's own figure?

    Asserted rather than assumed. The division above is only correct if
    `int(round(packs * pack))` recovers the units the file states, and a
    float division that is out by one unit on a 1000-pack is out by a
    thousand on the shelf.
    """
    off: list[str] = []
    for r in rows:
        pack = max(1, int(r["Pack Size"] or 1))
        back = int(round(r["StockOH"] * pack))
        want = int(round(r["_units"]))
        if back != want:
            off.append(f"{r['StockCd']}: the file says {want:,} and the "
                       f"round trip gives {back:,}")
    return off


def which_file_is_which(folder: Path) -> dict[str, Path]:
    """By what is inside, not by what it is called.

    The folder arrived named "New folder" and the workbook
    "Member Address 23 Nov 20261234.xlsx", so a name is not evidence of
    anything. A file is identified by the table its INSERTs name.
    """
    found: dict[str, Path] = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() == ".sql":
            with path.open(encoding="utf-8", errors="replace") as fh:
                head = fh.readline()
            if head.startswith("INSERT INTO STOCK ("):
                found["stock"] = path
            elif head.startswith("INSERT INTO SCRIPTHEADER ("):
                found["scripts"] = path
        elif path.suffix.lower() in (".xlsx", ".xlsm"):
            found["members"] = path
    return found


def count_scripts(path: Path) -> tuple[int, str, str]:
    """How many headers, and over what dates. Measured, never loaded."""
    n = 0
    lo = hi = ""
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.startswith("INSERT INTO SCRIPTHEADER ("):
                continue
            n += 1
            when = values(line)[8][:10]
            if when:
                lo = when if not lo or when < lo else lo
                hi = when if not hi or when > hi else hi
    return n, lo, hi


def say_what_the_scripts_cannot_do(files: dict[str, Path]) -> None:
    """Named out loud on every run, because a silent gap is the dangerous one."""
    if "scripts" not in files:
        return
    n, lo, hi = count_scripts(files["scripts"])
    print()
    print("THE DISPENSING HISTORY IS NOT IN THESE FILES")
    print("-" * 44)
    print(f"  {files['scripts'].name} holds {n:,} script HEADERS, "
          f"{lo} to {hi}.")
    print("  It holds no dispensed lines at all - no stock code, no quantity,")
    print("  no medicine name - and names no patient, only a member id into a")
    print("  table that did not arrive. So it is not loaded: scripts with no")
    print("  patient and no medicine would make the history read as present")
    print("  and hold nothing.")
    print("  Ask them for the same 'Patient Item Detail' report they ran for")
    print("  Lobengula and Chinamano. It carries everything this one lacks")
    print("  and import_lobengula.py reads it unchanged.")


def standing(path: Path, *, pharmacy_id: int, branch_id: int) -> int:
    """How much of the file's shelf is on this branch's shelf.

    THE COUNTS IN THE DRY RUN DO NOT ANSWER THIS, which is worth saying
    plainly because it is why this exists. "15,905 match a product already in
    the catalogue" compares the FILE with the CATALOGUE and reads identically
    before and after a load - matching a product is not having counted its
    shelf. A run that was interrupted therefore looks untouched.
    """
    from app.database import SessionLocal
    from app.models import Product, StockBatch
    from app.tenancy import unscoped

    rows = read_stock(path)
    wanted = {r["StockCd"].strip().upper() for r in rows if r["StockCd"]}
    with_stock = {r["StockCd"].strip().upper() for r in rows
                  if r.get("_units") and r["_units"] > 0}

    db = SessionLocal()
    try:
        with unscoped():
            #: Which of the file's codes have an OPENING batch on this
            #: branch's shelf. That is what `apply` writes, so it is the only
            #: figure that says how far a run got.
            here = {str(code).strip().upper() for (code,) in
                    db.query(Product.stock_code)
                    .join(StockBatch, StockBatch.product_id == Product.id)
                    .filter(Product.pharmacy_id == pharmacy_id,
                            StockBatch.branch_id == branch_id)
                    .distinct().all() if code}
            known = {str(c).strip().upper() for (c,) in
                     db.query(Product.stock_code)
                     .filter(Product.pharmacy_id == pharmacy_id).all() if c}
            #: WHAT IS ACTUALLY ON THIS BRANCH'S SHELF, in units, against
            #: what the file says. The summary `apply` prints cannot answer
            #: this: its `units` figure sums `quantity_on_hand`, which is
            #: pharmacy-wide, so it carries Chinamano's and Lobengula's
            #: stock too and read 985,701 against a file holding 324,775.
            from sqlalchemy import func as _f
            on_shelf = db.query(
                _f.coalesce(_f.sum(StockBatch.quantity_remaining), 0)
            ).filter(StockBatch.branch_id == branch_id,
                     StockBatch.batch_number == "OPENING").scalar() or 0
            #: AND THE DATED BATCHES, which `apply` deliberately leaves
            #: alone: stock received since the count is real, somebody read
            #: its expiry off the pack, and the opening figure is reduced by
            #: it so the TOTAL agrees with the count rather than exceeding
            #: it. Comparing the file against the opening batches alone
            #: therefore shows a shortfall that is not one.
            dated = db.query(
                _f.coalesce(_f.sum(StockBatch.quantity_remaining), 0)
            ).filter(StockBatch.branch_id == branch_id,
                     StockBatch.batch_number != "OPENING").scalar() or 0
    finally:
        db.close()

    #: MEASURED AGAINST THE LINES THAT CARRY STOCK, which is the only
    #: denominator a finished load can actually reach.
    #:
    #: `apply` skips a line that counts no stock and has no batch already,
    #: and it is right to: a batch is a quantity on a shelf, and a product
    #: with none does not need an empty one to prove it. 14,589 of this
    #: file's 15,889 catalogue lines count nothing, so measuring against all
    #: of them reports a completed load as 8% done for ever. A denominator
    #: nobody can reach is worse than no denominator at all.
    loaded = with_stock & here
    print()
    print(f"{len(wanted):,} stock code(s) in the file")
    print(f"  {len(wanted & known):,} are in the catalogue, "
          f"{len(wanted - known):,} are not and would be created")
    print()
    print(f"  {len(loaded):,} of {len(with_stock):,} line(s) that COUNT "
          f"STOCK are on branch {branch_id}'s shelf")
    print(f"  {len(wanted & known) - len(with_stock):,} line(s) count "
          f"nothing, and are skipped rather than given an empty batch")
    print(f"  ({len(wanted & here):,} code(s) in all have a batch here, "
          f"including stock received since the count)")
    carried = sum(r["_units"] for r in rows if r.get("_units", 0) > 0)
    print()
    print(f"  the file counts {carried:,.0f} unit(s)")
    print(f"  branch {branch_id} holds {on_shelf + dated:,.0f}: "
          f"{on_shelf:,.0f} in the opening count and {dated:,.0f} in dated "
          f"batches")
    print("  (dated stock arrived since the count and is left alone; the "
          "opening figure is")
    print("   reduced by it so the TOTAL agrees with the count rather than "
          "exceeding it)")
    gap = (on_shelf + dated) - carried
    if abs(gap) > max(50, carried * 0.02):
        print()
        print(f"  THE TOTAL IS OUT BY {abs(gap):,.0f}. A shelf out by a pack "
              f"size is out by a hundred")
        print("  or a thousand, and it drives dispensing, reordering and the "
              "stock valuation.")
    else:
        print()
        print(f"  ok   the shelf agrees with the count, within "
              f"{abs(gap):,.0f} unit(s).")

    if len(wanted - known):
        print()
        print(f"  {len(wanted - known):,} product(s) have not been created "
              f"yet, so nothing can be counted onto their shelf.")
    if len(loaded) < len(with_stock):
        print()
        print(f"  So the load is PART DONE: {len(with_stock) - len(loaded):,}"
              f" line(s) that carry stock are still to go. The count SETS")
        print("  rather than ADDS, so running it again writes the right "
              "figure for every line,")
        print("  reached the first time or not.")
    else:
        print()
        print("ok   every line in the file that counts stock is on this "
              "branch's shelf.")
    return 0


def members_report(path: Path, *, pharmacy_id: int) -> int:
    """What the Member Address file would and would not give us.

    Measured rather than loaded. It has no first name and no ID number, so
    there is no key that identifies a person: a surname and an initial match
    several people in a catchment of this size, and attaching a telephone
    number to the wrong one of them is worse than having no number.
    """
    import openpyxl

    from app.database import SessionLocal
    from app.models import Patient
    from app.tenancy import unscoped

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = book.worksheets[0]
    people: list[tuple[str, str, str]] = []
    for n, row in enumerate(sheet.iter_rows(values_only=True)):
        if n < 8 or not row:
            continue
        initials = re.sub(r"\s+", " ", str(row[1] or "").strip()).upper()
        surname = re.sub(r"\s+", " ", str(row[2] or "").strip()).upper()
        if not (initials or surname):
            continue
        mobile = re.sub(r"\D", "", str(row[7] or "")) if len(row) > 7 else ""
        people.append((initials, surname, mobile))
    book.close()

    real = [p for p in people if re.search(r"[A-Za-z]{2}", p[1])]
    print(f"{len(people):,} row(s) in {path.name}")
    print(f"  {len(people) - len(real):,} have no usable surname at all "
          f"(digits, stars, blank)")
    print(f"  {sum(1 for p in real if p[2]):,} of the rest carry a mobile "
          f"number")
    print("  0 carry a first name. The column does not exist - only initials.")
    print("  0 carry an ID number, and there is no member number to join on.")

    db = SessionLocal()
    try:
        with unscoped():
            mine: dict[str, list[str]] = {}
            for first, last in db.query(Patient.first_name,
                                        Patient.last_name).filter(
                    Patient.pharmacy_id == pharmacy_id).all():
                key = re.sub(r"\s+", " ", str(last or "").strip()).upper()
                if key:
                    mine.setdefault(key, []).append(
                        str(first or "").strip().upper())
    finally:
        db.close()

    #: How many people a surname-and-initial would land on. This is the whole
    #: finding: anything above one is a coin toss, and a telephone number on
    #: the wrong patient is how the wrong person gets telephoned about
    #: somebody else's prescription.
    none_ = one = many = 0
    worst: list[tuple[str, str, int]] = []
    for initials, surname, _mobile in real:
        hits = [f for f in mine.get(surname, [])
                if not initials or f.startswith(initials[0])]
        if not hits:
            none_ += 1
        elif len(hits) == 1:
            one += 1
        else:
            many += 1
            if len(worst) < 8:
                worst.append((initials, surname, len(hits)))

    print()
    print(f"  matched against the {sum(len(v) for v in mine.values()):,} "
          f"people already on file at pharmacy {pharmacy_id}:")
    print(f"    {none_:,} match nobody - they would be created, with an "
          f"initial where a first name goes")
    print(f"    {one:,} match exactly one person")
    print(f"    {many:,} match MORE THAN ONE, and nothing in the file says "
          f"which")
    for initials, surname, n in worst:
        print(f"      {initials} {surname}: {n} people of that surname and "
              f"initial")
    print()
    print("  Nothing was written. The honest reading: this is an address book,")
    print("  not a patient list. Its telephone numbers are worth having and it")
    print("  carries no way to be sure whose they are. The Patient Item Detail")
    print("  report gives full names and ID numbers, and those numbers then")
    print("  attach to people we can name - which is how the 3,259 Lobengula")
    print("  numbers were loaded.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Central Avenue's catalogue and opening shelf.")
    parser.add_argument("--folder", required=True)
    parser.add_argument("--pharmacy", type=int, required=True)
    parser.add_argument("--branch", type=int, default=0,
                        help="the branch whose shelf this is. Needed for "
                             "--write")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--reprice", action="store_true",
                        help="also take the file's prices, costs, pack sizes "
                             "and spellings. These are PHARMACY-WIDE: read "
                             "the CSV first, pack sizes before prices")
    parser.add_argument("--standing", action="store_true",
                        help="how much of this branch's shelf is loaded, "
                             "against what the file holds. Writes nothing")
    parser.add_argument("--members", action="store_true",
                        help="measure what the Member Address file would do. "
                             "Writes nothing")
    args = parser.parse_args(argv)

    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"No folder at {folder}.")
        return 2
    files = which_file_is_which(folder)

    from app.database import SessionLocal
    from app.importers import carexpress_stock_on_hand as shelf
    from app.models import Branch, Pharmacy
    from app.tenancy import (reset_current_pharmacy, set_current_pharmacy,
                             unscoped)

    db = SessionLocal()
    try:
        with unscoped():
            shop = db.query(Pharmacy).filter(
                Pharmacy.id == args.pharmacy).one_or_none()
            if shop is None:
                print(f"\nCannot run: there is no pharmacy {args.pharmacy}. "
                      f"The ids are not the same on the two estates.")
                for p in db.query(Pharmacy).order_by(Pharmacy.id).all():
                    print(f"    --pharmacy {p.id:<4} {p.name}")
                return 2
            branches = db.query(Branch).filter(
                Branch.pharmacy_id == args.pharmacy).order_by(Branch.id).all()
            here = next((b for b in branches if b.id == args.branch), None)
            if args.write and here is None:
                print(f"\nCannot write: pharmacy {args.pharmacy} has no "
                      f"branch {args.branch}, and a shelf belongs to one "
                      f"branch.")
                for b in branches:
                    print(f"    --branch {b.id:<4} {b.name}")
                return 2
            print(f"pharmacy {shop.id}: {shop.name}")
            if here is not None:
                print(f"branch   {here.id}: {here.name}")
    finally:
        db.close()

    if args.standing:
        if "stock" not in files:
            print(f"No STOCK dump in {folder}.")
            return 2
        return standing(files["stock"], pharmacy_id=args.pharmacy,
                        branch_id=args.branch)

    if args.members:
        if "members" not in files:
            print(f"No Member Address workbook in {folder}.")
            return 2
        return members_report(files["members"], pharmacy_id=args.pharmacy)

    if "stock" not in files:
        print(f"No STOCK dump in {folder}.")
        return 2

    rows = read_stock(files["stock"])
    print(f"\n{files['stock'].name}: {len(rows):,} stock row(s)")

    # THE CONVERSION IS CHECKED BEFORE ANYTHING IS WRITTEN. A shelf figure
    # that is out by a pack size is out by a hundred or a thousand, and it
    # drives dispensing, reordering and the stock valuation.
    off = verify_units(rows)
    if off:
        print(f"\nRefusing to write: {len(off):,} line(s) do not survive the "
              f"units conversion.")
        for line in off[:5]:
            print(f"    {line}")
        return 2
    carried = sum(r["_units"] for r in rows if r["_units"] > 0)
    print(f"  {carried:,.0f} unit(s) on hand across "
          f"{sum(1 for r in rows if r['_units'] > 0):,} line(s) "
          f"- read as UNITS, which is what this file means")

    token = set_current_pharmacy(args.pharmacy)
    db = SessionLocal()
    # ONE PRODUCT AT A TIME, BY PRIMARY KEY, 15,905 TIMES.
    #
    # `plan` loads every product this job needs. `apply` then commits every
    # 250 rows, and a commit EXPIRES every object the session holds - so the
    # next attribute read goes back to the database for that single row. At
    # about 95ms a round trip that is most of half an hour, and it is what
    # gave a dropped Neon connection so long a window to land in: the run
    # that failed died on `SELECT products.* WHERE products.id = 8630`.
    #
    # Nothing is lost by keeping the values already in memory. This job
    # writes the shelf from a file, and the batches it compares against are
    # read once in a single query at the start of `apply` either way, so it
    # never depended on post-commit freshness.
    #
    # On THIS session only. `carexpress_stock_on_hand` is what the CareXpress
    # loads use, and changing how every session in the application behaves to
    # make one import faster is a trade nobody asked for.
    db.expire_on_commit = False
    try:
        found = shelf.plan(db, rows)
        print(f"  {len(found.matched):,} match a product already in the "
              f"catalogue")
        print(f"  {len(found.missing):,} are not in it and would be created")
        if found.absurd:
            print(f"  {len(found.absurd):,} carry a retail the file cannot "
                  f"mean and are refused:")
            for code, name, retail, cost in found.absurd[:5]:
                print(f"      {code:<14} {name[:34]:<36} {retail:,.2f} "
                      f"against a cost of {cost:,.2f}")
        if found.negative:
            print(f"  {len(found.negative):,} count below zero and are set "
                  f"to zero")

        # DECLINED BY DEFAULT, because unit_price, cost_price and
        # units_per_pack are pharmacy-wide: a price taken for Central Avenue
        # is the price at Chinamano and at Lobengula too.
        if not args.reprice:
            moved = [(p, c) for p, c, *_ in found.matched if c]
            by_field: dict[str, int] = {}
            where = HERE / f"central-prices-{datetime.now():%Y%m%d-%H%M%S}.csv"
            with where.open("w", encoding="utf-8", newline="") as out:
                w = csv.writer(out)
                w.writerow(["stock_code", "name", "field", "standing",
                            "the_file_says"])
                for prod, changes in moved:
                    for field_, pair in changes.items():
                        by_field[field_] = by_field.get(field_, 0) + 1
                        # `was`, not `standing`: there is a module-level
                        # `standing()` and a local of that name shadows it,
                        # which is an UnboundLocalError on a different branch
                        # of this same function.
                        was, says = (pair if isinstance(pair, tuple)
                                     else (None, pair))
                        w.writerow([prod.stock_code, prod.name, field_,
                                    was, says])
            if moved:
                print()
                print(f"  {sum(by_field.values()):,} change(s) to prices, "
                      f"costs, pack sizes and spellings DECLINED:")
                for field_, n in sorted(by_field.items(),
                                        key=lambda kv: -kv[1]):
                    note = ("   <- read these first: a pack size is "
                            "dispensing arithmetic"
                            if "pack" in field_ else "")
                    print(f"      {n:>6}  {field_}{note}")
                print(f"  written to {where}")
                print("  --reprice takes them, pharmacy-wide, at all three "
                      "branches.")
            for prod, changes, *_ in found.matched:
                changes.clear()

        if args.write:
            done = shelf.apply(db, found, args.branch, args.pharmacy)
            print()
            print(f"  shelf: {done}")
            if found.missing:
                made = shelf.create_missing(db, found, args.pharmacy,
                                            args.branch)
                print(f"  created {made:,} product(s) the catalogue had never "
                      f"heard of")
        else:
            print()
            print("  Nothing was written. --write loads the shelf and creates "
                  "the missing products.")
    finally:
        db.close()
        reset_current_pharmacy(token)

    say_what_the_scripts_cannot_do(files)
    if "members" in files:
        print()
        print(f"  {files['members'].name} is not loaded either. --members "
              f"measures why.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
