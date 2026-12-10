# -*- coding: utf-8 -*-
"""Teach the catalogue what a pack is, from Propharm's own stock sheet.

WHAT IS WRONG TODAY, AND WHY IT IS NOT A SMALL THING
----------------------------------------------------
`Product.units_per_pack` is how this system knows a box of thirty from a
tablet. It defaults to 1, and the product form on the Stock screen has never
collected it - it offers a free-text "Pack size" ("30s", "500ml") which the
model's own comment calls "useless for arithmetic". So every product created
or edited there has `units_per_pack = 1`, whatever the pharmacist typed.

With 1, the pack IS the unit and the whole system stays self-consistent by
accident: it simply counts and prices in packs everywhere. It breaks the
moment somebody expects otherwise, which is what was reported:

    "a pharmacist added this product and its metadata [Fexofenadine 180mg,
     Pack size 30, Cost $9 per pack, Retail $14 per pack] and when she tried
     dispensing it, when she put quantity it was dispensing packs instead of
     units, and was using the price of packs on units"

Exactly that. `per_unit()` is `unit_price / units_per_pack`, so with 1 it
returns the whole pack price for one tablet, and receiving a pack adds one
unit to a shelf instead of thirty.

WHAT THE SHEET MEANS, DECIDED BY ARITHMETIC AND NOT BY READING THE HEADINGS
---------------------------------------------------------------------------
Propharm's export carries PACKSIZE, PACKS, STOCKOH, RETAIL, COST and
TOTALCOST. Which of those are packs and which are units is the entire
question, so it was settled against the file itself, on all 478 rows that
have stock and a pack of more than one:

    STOCKOH == PACKS * PACKSIZE      478 of 478    ->  STOCKOH is UNITS
    TOTALCOST == PACKS * COST        478 of 478    ->  COST is PER PACK

and PACKS is fractional - AVAK0010 holds 2.10 packs of 100, which is 210
units at 12.50 a pack, totalling 26.25. Every row agrees. So:

    units_per_pack   <- PACKSIZE     a number, not the free text
    quantity_on_hand <- STOCKOH      already in units, which is our unit too
    unit_price       <- RETAIL       the PACK price, which is what our
    cost_price       <- COST         misleadingly named columns hold

THE TWO MUST MOVE TOGETHER, AND THAT IS THE WHOLE DANGER
---------------------------------------------------------
Setting `units_per_pack` to 30 without touching `quantity_on_hand` silently
reinterprets a shelf: 119 stops meaning 119 boxes and starts meaning 119
tablets, and four thousand pounds of paracetamol evaporates. Setting the
quantity without the pack size does the reverse.

So this never writes one without the other. Both come off the same row of
the same sheet, which is internally consistent, and a product the sheet does
not mention is left alone entirely.

WHAT IT DELIBERATELY DOES NOT DO
---------------------------------
It does not touch `name`, and it does not try to split a description into a
generic and a brand. The bracket at the end of a Propharm description is not
reliably either one:

    AMARIL 1MG TABS 30S(GLIMEPIRIDE)    the generic
    LOSARTAN 100MG TABS (VALOSAR)       the brand - the other way round
    ACYCLOVIR 200MG 100S (APOTEX)       the manufacturer, neither of them

975 of 16,468 rows have a bracket at all. Guessing would put manufacturers
into a generic-name column on thousands of medicines, which is a worse lie
than the one being fixed.

HOW TO RUN IT
-------------
    cd backend
    python -E adopt_the_pack_sizes.py --sheet <path.xlsx> --pharmacy <id>
    python -E adopt_the_pack_sizes.py --sheet <path.xlsx> --pharmacy <id> \
        --by <username> --yes

Without `--yes` it writes nothing and prints what it would do, including
every disagreement between the sheet's shelf and ours. Read that before
running it for real: the sheet is a snapshot, and anything that moved since
it was taken is movement this would overwrite.
"""
from __future__ import annotations

import argparse
import re
import sys

#: A dose in a description, for the strength column where it is empty.
DOSE = re.compile(r"\b(\d+(?:[.,]\d+)?)\s?(MG|MCG|G|ML|IU|%)\b", re.I)


def read_sheet(path: str) -> list[dict]:
    """The export's rows, with the heading row found rather than assumed."""
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    sheet = book[book.sheetnames[0]]
    head: list[str] | None = None
    out: list[dict] = []
    for raw in sheet.iter_rows(values_only=True):
        if head is None:
            # Five lines of letterhead sit above it, so it is found by its
            # first column rather than by counting.
            if raw and raw[0] == "STOCKCD":
                head = [str(c).strip() if c else "" for c in raw]
            continue
        if raw and raw[0] not in (None, ""):
            out.append(dict(zip(head, raw)))
    if head is None:
        raise SystemExit(f"{path} has no STOCKCD heading - is it the "
                         f"Daily Stock Totals export?")
    return out


def number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def whole(value) -> int | None:
    got = number(value)
    return None if got is None else int(round(got))


def restore_from(path: str, pharmacy: int, by: str, confirmed: bool,
                 models, tenancy, job_session) -> int:
    """Put back exactly what a `--backup` file recorded.

    THE UNDO HAS TO BE A THING THAT RUNS, not a file somebody could in
    principle read. A backfill that rewrites thousands of live shelves is
    only reversible if reversing it is one command, and the figures it
    overwrote exist nowhere else.

    Matched on `product_id`, not on the stock code: the code is the thing
    that turned out to be duplicated 49 times, and a restore that wrote one
    row onto three products would be a second fault on top of the first.
    """
    import csv

    db = job_session()
    tenancy.set_current_pharmacy(pharmacy)
    with open(path, newline="", encoding="utf-8") as fh:
        saved = list(csv.DictReader(fh))
    print(f"{len(saved)} row(s) in {path}")

    # ONE QUERY, NOT 8,386 OF THEM.
    #
    # `db.get` per row is a round trip per row, and this database is in
    # Frankfurt: at ~95ms each that is thirteen minutes to read back a file
    # somebody is running because something has gone wrong. An undo that
    # takes thirteen minutes is not an undo anybody reaches for.
    wanted = [int(r["product_id"]) for r in saved if r.get("product_id")]
    held = {p.id: p for p in db.query(models.Product).filter(
        models.Product.id.in_(wanted),
        models.Product.pharmacy_id == pharmacy).all()}

    changes = []
    missing = 0
    for row in saved:
        product = held.get(int(row["product_id"]))
        if product is None:
            missing += 1
            continue
        was = {
            "units_per_pack": int(float(row["units_per_pack"] or 1)),
            "quantity_on_hand": int(float(row["quantity_on_hand"] or 0)),
            "unit_price": float(row["unit_price"] or 0),
            "cost_price": float(row["cost_price"] or 0),
            "strength": row["strength"] or "",
        }
        differs = any(
            str(getattr(product, field)) != str(value)
            for field, value in was.items())
        if differs:
            changes.append((product, was))
    print(f"{len(changes)} product(s) differ from the saved state"
          + (f", {missing} no longer here" if missing else ""))

    if not confirmed:
        print("\nNothing was written. Add --by <username> --yes to put it "
              "back.")
        db.close()
        return 0

    actor = (db.query(models.User)
             .filter(models.User.username == (by or "").strip(),
                     models.User.pharmacy_id == pharmacy).first())
    if actor is None:
        print(f"\nNo account {by!r} at pharmacy {pharmacy}.")
        db.close()
        return 1

    from app import audit

    for product, was in changes:
        for field, value in was.items():
            setattr(product, field, value)
    audit.note(db, actor,
               f"Restored {len(changes)} product(s) to the state saved in "
               f"{path}")
    db.commit()
    print(f"\nPut back: {len(changes)} product(s) by {actor.username}.")
    db.close()
    return 0


def audit_only(pharmacy: int, models, tenancy, job_session) -> int:
    """What the catalogue says about itself, with nothing written.

    Run after a backfill to see whether it landed, and run before one to see
    what is already wrong. Every line here is an invariant somebody at a
    counter depends on without knowing it.
    """
    db = job_session()
    tenancy.set_current_pharmacy(pharmacy)
    products = (db.query(models.Product)
                .filter(models.Product.pharmacy_id == pharmacy).all())
    total = len(products)
    print(f"{total} product(s) at pharmacy {pharmacy}\n")

    def say(count: int, what: str, bad: bool = False) -> None:
        mark = "   X  " if bad and count else "  ok  "
        print(f"{mark}{count:>7}  {what}")

    # THE SHELF CANNOT BE BELOW ZERO. Nothing can be dispensed from it and
    # every valuation that includes it is wrong by that much.
    negative = [p for p in products if int(p.quantity_on_hand or 0) < 0]
    say(len(negative), "shelves below zero", bad=True)
    for p in negative[:6]:
        print(f"           {(p.stock_code or '?'):<12} "
              f"{(p.name or '')[:34]:<34} {p.quantity_on_hand}")

    # A PACK IS AT LEAST ONE. `per_pack` floors it anyway, so a zero here is
    # silently read as one and the record disagrees with the arithmetic.
    bad_pack = [p for p in products if int(p.units_per_pack or 1) < 1]
    say(len(bad_pack), "pack sizes below one", bad=True)

    # AND HOW MANY NOW KNOW WHAT A PACK IS, which is the thing that was
    # broken: a catalogue where every pack is one unit cannot dispense a
    # tablet out of a box.
    real = [p for p in products if int(p.units_per_pack or 1) > 1]
    say(len(real), f"products that know their pack size "
                   f"({len(real) * 100 // max(total, 1)}% of the catalogue)")

    # A PRICE ON A PACK NOBODY CAN BUY ONE OF.
    priced = [p for p in products
              if float(p.unit_price or 0) > 0 and int(p.units_per_pack or 1) > 1]
    say(len(priced), "priced products with a real pack, so a unit price "
                     "can be worked out")
    nothing = [p for p in products if float(p.unit_price or 0) <= 0
               and int(p.quantity_on_hand or 0) > 0]
    say(len(nothing), "products on the shelf with no price at all", bad=True)

    # THE MATCHING KEYS, because an import can only ever be as good as these.
    codeless = [p for p in products if not (p.stock_code or "").strip()]
    say(len(codeless), "products with no stock code", bad=True)
    seen: dict[str, int] = {}
    for p in products:
        code = (p.stock_code or "").strip()
        if code:
            seen[code] = seen.get(code, 0) + 1
    shared = {c: n for c, n in seen.items() if n > 1}
    say(sum(shared.values()), f"products sharing {len(shared)} stock "
                              f"code(s) between them", bad=True)

    blank = [p for p in products if not (p.strength or "").strip()]
    say(len(blank), "products with no strength recorded")
    db.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet", required=True, help="the .xlsx export")
    ap.add_argument("--pharmacy", type=int, required=True)
    ap.add_argument("--by", default="",
                    help="the username authorising it. Required to write.")
    ap.add_argument("--yes", action="store_true",
                    help="actually write. Without it, nothing is changed.")
    ap.add_argument("--prices", action="store_true",
                    help="also take RETAIL and COST off the sheet")
    ap.add_argument("--shelves", action="store_true",
                    help="also overwrite shelf counts that differ "
                         "while the pack size already agrees. This "
                         "writes a snapshot over live movement.")
    ap.add_argument("--show", type=int, default=25,
                    help="how many rows of each kind to print")
    ap.add_argument("--restore", default="",
                    help="put back the before state from a --backup file. "
                         "Needs --by and --yes, like any other write.")
    ap.add_argument("--audit", action="store_true",
                    help="check the catalogue's own consistency and stop. "
                         "Reads nothing from the sheet.")
    ap.add_argument("--backup", default="",
                    help="where to write the BEFORE state of everything "
                         "this touches. Written before any change, and "
                         "required for --shelves.")
    args = ap.parse_args()

    from app import models, tenancy
    from app.database import job_session

    if args.audit:
        return audit_only(args.pharmacy, models, tenancy, job_session)

    if args.restore.strip():
        return restore_from(args.restore.strip(), args.pharmacy, args.by,
                            args.yes, models, tenancy, job_session)

    rows = read_sheet(args.sheet)
    print(f"{len(rows)} row(s) in the sheet")

    # One row per stock code. A code appearing twice is the sheet's problem
    # and taking either silently would be ours, so it is reported and skipped.
    by_code: dict[str, dict] = {}
    twice: set[str] = set()
    for row in rows:
        code = str(row.get("STOCKCD") or "").strip()
        if not code:
            continue
        if code in by_code:
            twice.add(code)
        by_code[code] = row
    if twice:
        print(f"  {len(twice)} stock code(s) appear more than once and are "
              f"skipped: {', '.join(sorted(twice)[:6])}"
              + (" ..." if len(twice) > 6 else ""))

    db = job_session()
    tenancy.set_current_pharmacy(args.pharmacy)
    products = (db.query(models.Product)
                .filter(models.Product.pharmacy_id == args.pharmacy).all())
    print(f"{len(products)} product(s) at pharmacy {args.pharmacy}")

    # CAN THIS SHEET BE MATCHED TO THIS CATALOGUE AT ALL?
    #
    # Asked before anything is changed, because both answers below decide
    # whether a row CAN be applied safely, and neither is visible from the
    # sheet's side. A stock code held by three products matches all three,
    # and writing one row's figures onto three shelves is three wrong
    # answers from one right one.
    ours: dict[str, list] = {}
    codeless = 0
    for product in products:
        code = (product.stock_code or "").strip()
        if not code:
            codeless += 1
            continue
        ours.setdefault(code, []).append(product)
    shared = {code: rows for code, rows in ours.items() if len(rows) > 1}
    if shared:
        print(f"  {len(shared)} stock code(s) are held by more than one "
              f"product here, covering "
              f"{sum(len(v) for v in shared.values())} products. "
              f"They are skipped:")
        for code, rows in sorted(shared.items(),
                                 key=lambda kv: -len(kv[1]))[:6]:
            names = " | ".join((p.name or "")[:26] for p in rows[:3])
            print(f"     {code:<14} x{len(rows)}  {names}")
    if codeless:
        print(f"  {codeless} product(s) have no stock code, so nothing in "
              f"the sheet can be matched to them")
    already_negative = sum(1 for p in products
                           if int(p.quantity_on_hand or 0) < 0)
    if already_negative:
        print(f"  {already_negative} product(s) already hold a negative "
              f"shelf, which no import caused")

    changes: list[tuple] = []
    unmatched = 0
    shelf_moved: list[tuple] = []
    #: THREE KINDS OF CHANGE, AND THEY ARE NOT EQUALLY SAFE.
    #:
    #: Counted apart because they want three different decisions. Filling an
    #: empty strength cannot hurt anybody; rewriting a shelf from a snapshot
    #: can lose a week of movement. One number covering both invites a yes
    #: to the wrong thing.
    tally = {"pack": 0, "shelf": 0, "price": 0, "strength": 0,
             "drift": 0}
    #: Which products the shelf rewrite applies to, decided in the
    #: survey above and obeyed by the write below, so the two readings
    #: cannot drift apart.
    plan_shelf: dict[int, bool] = {}

    refused: list[tuple] = []
    for product in products:
        code = (product.stock_code or "").strip()
        # Skipped where the code is ours twice as well as theirs: see above.
        if code in shared:
            continue
        row = by_code.get(code) if code and code not in twice else None
        if row is None:
            unmatched += 1
            continue

        size = whole(row.get("PACKSIZE"))
        on_hand = whole(row.get("STOCKOH"))
        if not size or size < 1 or on_hand is None:
            continue
        # A SHEET THAT SAYS A SHELF IS BELOW ZERO IS NOT DESCRIBING A SHELF.
        #
        # 297272082 SYRINGES 10ML comes through at -120. Propharm will have
        # its own reason for that; it is not a count of anything, and
        # writing it would put the catalogue into a state the counter can
        # only read as "none, and worse". Refused by name rather than
        # clamped to nought, because a nought here would be this script
        # inventing a figure.
        if on_hand < 0:
            refused.append((product, on_hand))
            continue

        was_size = int(product.units_per_pack or 1)
        was_hand = int(product.quantity_on_hand or 0)
        edits: list[str] = []

        # THE PAIR, NEVER ONE OF THEM. See the note at the top.
        # TWO DIFFERENT FACTS, AND ONLY ONE OF THEM IS THE REPORTED BUG.
        #
        #   the pack size is wrong    the unit is being misread, and the
        #                             shelf figure means something else as a
        #                             consequence. The pair MUST move
        #                             together - see the note at the top.
        #   the pack size is right,   nothing is misread. Our count and the
        #   the count differs         sheet's simply disagree, because the
        #                             sheet is a snapshot and the shop has
        #                             been trading since. That is not this
        #                             script's bug to fix, and overwriting
        #                             it loses real movement.
        #
        # So the second needs `--shelves` said out loud, separately.
        pack_wrong = was_size != size
        if pack_wrong:
            edits.append(f"pack {was_size} -> {size}, "
                         f"on hand {was_hand} -> {on_hand}")
            tally["pack"] += 1
            tally["shelf"] += 1
            do_shelf = True
        elif was_hand != on_hand:
            tally["drift"] += 1
            do_shelf = bool(args.shelves)
            if do_shelf:
                edits.append(f"on hand {was_hand} -> {on_hand}")
                tally["shelf"] += 1
        else:
            do_shelf = False
        plan_shelf[product.id] = do_shelf

        # AND WHAT THAT SAYS ABOUT THE SHELF, which is the figure a person
        # has to agree to. Under the old reading our number meant packs;
        # the sheet says how many units are really there. Reported whether
        # or not it is being written, because "we disagree with the sheet
        # by 2,700 units of a cardiac drug" is worth knowing either way.
        was_units = was_hand * was_size
        if was_units != on_hand:
            shelf_moved.append((product, was_units, on_hand, size,
                                do_shelf))

        if args.prices:
            retail, cost = number(row.get("RETAIL")), number(row.get("COST"))
            if retail is not None and abs(float(product.unit_price or 0) - retail) > 0.004:
                edits.append(f"pack price {product.unit_price} -> {retail}")
                tally["price"] += 1
            if cost is not None and abs(float(product.cost_price or 0) - cost) > 0.004:
                edits.append(f"pack cost {product.cost_price} -> {cost}")

        # The strength, ONLY where we hold none. A value somebody typed is
        # never overwritten by one parsed out of a supplier's description.
        if not (product.strength or "").strip():
            found = DOSE.search(str(row.get("DESCR") or ""))
            if found:
                edits.append(f"strength -> {found.group(0).upper()}")
                tally["strength"] += 1

        if edits:
            changes.append((product, row, edits))

    print(f"\n{len(changes)} product(s) would change, "
          f"{unmatched} not in the sheet and left alone")
    if refused:
        print(f"  {len(refused)} refused: the sheet gives a negative shelf")
        for product, said in refused[:6]:
            print(f"     {(product.stock_code or '?'):<12} "
                  f"{(product.name or '')[:34]:<34} sheet says {said}")
    print("\nBy kind, because these are three different decisions:")
    print(f"  {tally['strength']:>6}  strength filled in where we hold none"
          f"   (additive, overwrites nothing)")
    print(f"  {tally['pack']:>6}  pack size corrected"
          f"                      (the reported fault)")
    print(f"  {tally['price']:>6}  pack price changed"
          f"                     (only with --prices)")
    print(f"  {tally['shelf']:>6}  shelf count rewritten"
          f"                  (forced by a wrong pack size)")
    print(f"  {tally['drift']:>6}  shelves differ, pack size already right"
          + ("  (INCLUDED: --shelves)" if args.shelves
             else "  (left alone)"))

    for product, row, edits in changes[:args.show]:
        print(f"  {product.stock_code or '?':<12} "
              f"{(product.name or '')[:38]:<38} {'; '.join(edits)}")
    if len(changes) > args.show:
        print(f"  ... and {len(changes) - args.show} more")

    # ---- THE ONE THING TO READ BEFORE SAYING YES -------------------------
    if shelf_moved:
        print(f"\n{len(shelf_moved)} shelf/shelves disagree with the sheet.")
        print("Our figure read as packs, times the pack size, against what "
              "the sheet counts in units:")
        for product, ours, theirs, size, writing in shelf_moved[:args.show]:
            gap = theirs - ours
            print(f"  {product.stock_code or '?':<12} "
                  f"{(product.name or '')[:30]:<30} "
                  f"ours {ours:>8} units, sheet {theirs:>8} "
                  f"({gap:+d}){'  <- WRITING' if writing else ''}")
        if len(shelf_moved) > args.show:
            print(f"  ... and {len(shelf_moved) - args.show} more")
        print("\nThe sheet is a snapshot. Anything dispensed, received or "
              "transferred since it was taken is movement this would "
              "overwrite.")

    if not args.yes:
        print("\nNothing was written. Add --by <username> --yes to apply it.")
        db.close()
        return 0

    if not args.by.strip():
        print("\nRefusing to write without --by. Rewriting every shelf in a "
              "pharmacy is an act somebody is answerable for.")
        db.close()
        return 1

    actor = (db.query(models.User)
             .filter(models.User.username == args.by.strip(),
                     models.User.pharmacy_id == args.pharmacy).first())
    if actor is None:
        print(f"\nNo account {args.by!r} at pharmacy {args.pharmacy}. "
              f"Attributing this to somebody who did not do it would be "
              f"worse than not recording it.")
        admins = (db.query(models.User)
                  .filter(models.User.pharmacy_id == args.pharmacy,
                          models.User.role == "admin",
                          models.User.active.is_(True))
                  .order_by(models.User.username).limit(10).all())
        if admins:
            print("Administrators at this pharmacy: "
                  + ", ".join(a.username for a in admins))
        db.close()
        return 1

    # AN UNDO, WRITTEN BEFORE ANYTHING IS CHANGED.
    #
    # `--shelves` resets thousands of live shelf counts to a snapshot. That
    # is a legitimate thing to want - it is a stocktake - but it is not a
    # thing to do without a way back, and the figures it overwrites exist
    # nowhere else once they are gone. So the before state of every column
    # this touches goes to a file first, and the run refuses if it cannot
    # be written.
    if args.shelves and not args.backup.strip():
        print("\nRefusing --shelves without --backup. This overwrites live "
              "shelf counts that exist nowhere else; name a file to put "
              "them in first.")
        db.close()
        return 1
    if args.backup.strip():
        import csv

        try:
            with open(args.backup, "w", newline="", encoding="utf-8") as fh:
                out = csv.writer(fh)
                out.writerow(["product_id", "stock_code", "name",
                              "units_per_pack", "quantity_on_hand",
                              "unit_price", "cost_price", "strength"])
                for product, _row, _edits in changes:
                    out.writerow([product.id, product.stock_code or "",
                                  product.name or "",
                                  product.units_per_pack,
                                  product.quantity_on_hand,
                                  product.unit_price, product.cost_price,
                                  product.strength or ""])
        except OSError as exc:
            print(f"\nCould not write the backup to {args.backup}: {exc}. "
                  f"Nothing has been changed.")
            db.close()
            return 1
        print(f"\nBefore state of {len(changes)} product(s) written to "
              f"{args.backup}")

    from app import audit

    for product, row, edits in changes:
        size = whole(row.get("PACKSIZE"))
        on_hand = whole(row.get("STOCKOH"))
        if size and size >= 1 and on_hand is not None:
            product.units_per_pack = size
            # ONLY WHERE THE SURVEY SAID SO. A pack size that was already
            # right leaves the shelf alone unless --shelves was given.
            if plan_shelf.get(product.id):
                product.quantity_on_hand = on_hand
        if args.prices:
            retail, cost = number(row.get("RETAIL")), number(row.get("COST"))
            if retail is not None:
                product.unit_price = retail
            if cost is not None:
                product.cost_price = cost
        if not (product.strength or "").strip():
            found = DOSE.search(str(row.get("DESCR") or ""))
            if found:
                product.strength = found.group(0).upper()[:60]

    audit.note(db, actor,
               f"Adopted pack sizes and shelf counts for {len(changes)} "
               f"product(s) from the Propharm stock sheet"
               + (", prices included" if args.prices else ""))
    # `job_session` does NOT commit. See database.py.
    db.commit()
    print(f"\nWritten: {len(changes)} product(s) updated by {actor.username}.")
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
