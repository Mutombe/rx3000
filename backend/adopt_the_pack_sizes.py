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


def untangle_totals(pharmacy_id: int, sheet: str, apply: bool, backup: str,
                    show: int, models, tenancy, job_session) -> int:
    """A product's total is what its batches add up to. Never more.

    THE REST OF THE SAME MISTAKE. The first run of this script set
    `quantity_on_hand` from the sheet for every matched product. Where the
    product had no batch at all, `--recount-at --only-invented` has since
    put the stock on the shelf it belongs to. Where the product had SOME
    batches but fewer units than the sheet claimed, the total was simply
    left standing above them - 269 products claiming 728,654 units that no
    shelf anywhere carries.

    `helpers.receive_stock_batch` keeps the two in step by construction:
    it writes the batch and moves the total by the same number. Only a
    direct assignment can separate them, and that is what the first run
    did. This puts them back together.

    ONE DIRECTION ONLY. A total BELOW the sum of its batches is left
    alone: raising it would be a claim that stock exists, made by a script
    that has already been wrong about exactly that. Lowering a total to
    what the shelves actually hold can only ever stop somebody being
    promised medicine that is not there.
    """
    import csv as _csv

    from sqlalchemy import func

    rows = read_sheet(sheet)
    codes = {str(r.get("STOCKCD") or "").strip().upper() for r in rows
             if str(r.get("STOCKCD") or "").strip()}

    from app.config import settings as _s
    where = str(getattr(_s, "DATABASE_URL", "") or "")
    print("database:", where.split("@")[-1].split("/")[0] or "(local)")

    db = job_session()
    try:
        tenancy.set_current_pharmacy(pharmacy_id)
        anywhere = dict(
            db.query(models.StockBatch.product_id,
                     func.sum(models.StockBatch.quantity_remaining))
            .filter(models.StockBatch.quantity_remaining > 0)
            .group_by(models.StockBatch.product_id).all())

        work = []
        for product in db.query(models.Product).all():
            if str(product.stock_code or "").strip().upper() not in codes:
                continue
            total = int(product.quantity_on_hand or 0)
            real = int(anywhere.get(product.id, 0) or 0)
            if total > real:
                work.append((product, total, real))

        print(f"\n  {len(work):>6}  product(s) claim more than their batches "
              f"hold")
        print(f"  {sum(t - r for _, t, r in work):>6}  units that no shelf "
              f"carries")
        for product, total, real in sorted(
                work, key=lambda w: -(w[1] - w[2]))[:show]:
            print(f"    {str(product.stock_code or '')[:12]:<12} "
                  f"{(product.name or '')[:38]:<38} "
                  f"{total:>7} -> {real:>7}")

        if not apply:
            print("\nNOTHING WAS WRITTEN. Add --yes and --backup <file>.")
            return 0
        if not (backup or "").strip():
            print("\n--backup <file> is required with --yes.")
            return 1

        with open(backup, "w", newline="", encoding="utf-8") as fh:
            out = _csv.writer(fh)
            out.writerow(["product_id", "stock_code", "name",
                          "quantity_on_hand_before", "batches_hold"])
            for product, total, real in work:
                out.writerow([product.id, product.stock_code or "",
                              product.name or "", total, real])
        print(f"\nundo written to {backup} ({len(work)} row(s))")

        for at in range(0, len(work), 400):
            for product, _total, real in work[at:at + 400]:
                product.quantity_on_hand = real
            db.commit()
        print(f"{len(work)} total(s) brought down to what the shelves hold")
        return 0
    finally:
        db.close()


def recount_at(pharmacy_id: int, branch_like: str, sheet: str, by: str,
               apply: bool, backup: str, show: int,
               models, tenancy, job_session,
               only_invented: bool = False) -> int:
    """Make one branch's SHELF match the sheet, the way the product does it.

    WHY THIS EXISTS, AND WHAT IT IS REPAIRING.

    The first run of this script set `Product.quantity_on_hand` from the
    sheet and nothing else. That is the pharmacy-wide total. What a
    dispensary shows as "N here" is `branches.stock_at`, which sums
    `StockBatch.quantity_remaining` FOR THE BRANCH somebody is standing in
    - so hundreds of products carried a confident group figure and read
    "0 here" on every screen that matters. 416 products ended up claiming
    738,073 units that no shelf anywhere held.

    `stocktake_router.close` says the rule in one line: "It goes back as a
    batch, because on-hand is counted from batches." So this does not
    assign a number anywhere. It works out the difference between the
    sheet and the branch, and puts it through `receive_stock_batch` and
    `consume_stock_fefo` - the same two calls that close a stock take.
    Each one writes the batch AT THE BRANCH, moves the group total in
    step, and leaves a stock movement with the balance after it.

    THE SHEET IS ONE BRANCH'S. That was the other half of the mistake: a
    Chinamano count was written into a figure covering three shops. After
    this the branch holds what it counted, and the group total is the sum
    of the branches again rather than one of them standing in for all.

    A product the sheet does not mention is NOT touched. The sheet is
    taken as a count of what it lists, not as a declaration that
    everything else is gone.
    """
    import csv as _csv
    from datetime import datetime

    from sqlalchemy import func

    from app import helpers

    rows = read_sheet(sheet)
    want: dict[str, int] = {}
    for row in rows:
        code = str(row.get("STOCKCD") or "").strip().upper()
        if not code:
            continue
        units = whole(row.get("STOCKOH"))
        if units is None:
            continue
        want[code] = units
    print(f"{len(rows)} row(s) in the sheet, {len(want)} usable code(s)")

    from app.config import settings as _s
    where = str(getattr(_s, "DATABASE_URL", "") or "")
    print("database:", where.split("@")[-1].split("/")[0] or "(local)")

    db = job_session()
    try:
        tenancy.set_current_pharmacy(pharmacy_id)
        branch = next((b for b in db.query(models.Branch).all()
                       if branch_like.lower() in (b.name or "").lower()), None)
        if branch is None:
            print(f"No branch matches {branch_like!r}.")
            return 1
        who = (db.query(models.User)
               .filter(models.User.username == (by or "").strip()).first()
               if (by or "").strip() else None)
        if who is None:
            print(f"--by must name a real user; {by!r} is not one. The "
                  f"movements are recorded against them.")
            return 1
        print(f"branch: {branch.name} (#{branch.id})   by: {who.username}")

        here = dict(
            db.query(models.StockBatch.product_id,
                     func.sum(models.StockBatch.quantity_remaining))
            .filter(models.StockBatch.branch_id == branch.id,
                    models.StockBatch.quantity_remaining > 0)
            .group_by(models.StockBatch.product_id).all())

        # STOCK THAT EXISTS NOWHERE AT ALL, which is the signature of the
        # first run: a group total with no batch behind it at any branch.
        # Everything else the sheet disagrees with is the shop's own
        # trading history disagreeing with a snapshot, and choosing between
        # those two is a stock take somebody does with the shelf in front
        # of them.
        anywhere = dict(
            db.query(models.StockBatch.product_id,
                     func.sum(models.StockBatch.quantity_remaining))
            .filter(models.StockBatch.quantity_remaining > 0)
            .group_by(models.StockBatch.product_id).all())

        work = []
        for product in db.query(models.Product).all():
            code = str(product.stock_code or "").strip().upper()
            if code not in want:
                continue
            target = want[code]
            if target < 0:
                continue
            now = int(here.get(product.id, 0) or 0)
            if only_invented and (int(anywhere.get(product.id, 0) or 0) > 0
                                  or int(product.quantity_on_hand or 0) <= 0):
                continue
            if target != now:
                work.append((product, now, target))

        up = [w for w in work if w[2] > w[1]]
        down = [w for w in work if w[2] < w[1]]
        print(f"\n  {len(work):>6}  line(s) where this branch disagrees with "
              f"the sheet")
        print(f"  {len(up):>6}     to put on the shelf "
              f"({sum(t - n for _, n, t in up):,} units)")
        print(f"  {len(down):>6}     to take off it "
              f"({sum(n - t for _, n, t in down):,} units)")

        for product, now, target in sorted(
                work, key=lambda w: -abs(w[2] - w[1]))[:show]:
            print(f"    {str(product.stock_code or '')[:12]:<12} "
                  f"{(product.name or '')[:38]:<38} "
                  f"here {now:>7} -> {target:>7}")

        if not apply:
            print("\nNOTHING WAS WRITTEN. Add --yes to apply, and --backup "
                  "<file> to keep an undo first.")
            return 0
        if not (backup or "").strip():
            print("\n--backup <file> is required with --yes. This rewrites "
                  "live shelves.")
            return 1

        with open(backup, "w", newline="", encoding="utf-8") as fh:
            out = _csv.writer(fh)
            out.writerow(["product_id", "stock_code", "name",
                          "here_before", "group_before", "target"])
            for product, now, target in work:
                out.writerow([product.id, product.stock_code or "",
                              product.name or "", now,
                              int(product.quantity_on_hand or 0), target])
        print(f"\nundo written to {backup} ({len(work)} row(s))")

        ref = f"RECOUNT-{datetime.utcnow():%Y%m%d-%H%M}"
        done = 0
        for product, now, target in work:
            delta = target - now
            if delta > 0:
                helpers.receive_stock_batch(
                    db, product, delta, who.id, branch_id=branch.id,
                    batch_number=f"{ref}-COUNT",
                    unit_cost=product.cost_price or None, reference=ref)
            else:
                helpers.consume_stock_fefo(
                    db, product, -delta, "stocktake", who.id,
                    branch_id=branch.id, reference=ref, allow_expired=True)
            done += 1
            if done % 250 == 0:
                db.commit()
                print(f"    {done}/{len(work)}")
        db.commit()

        # AND THE GROUP TOTAL IS THE SUM OF THE BRANCHES AGAIN.
        #
        # Not an assignment standing in for a count: the helpers above moved
        # it by each delta, but it started from a figure the first run had
        # put there by hand. This sets it to what the batches actually add
        # up to, for the products touched and no others.
        touched = [w[0].id for w in work]
        fixed = 0
        for at in range(0, len(touched), 500):
            chunk = touched[at:at + 500]
            sums = dict(
                db.query(models.StockBatch.product_id,
                         func.sum(models.StockBatch.quantity_remaining))
                .filter(models.StockBatch.product_id.in_(chunk),
                        models.StockBatch.quantity_remaining > 0)
                .group_by(models.StockBatch.product_id).all())
            for product in (db.query(models.Product)
                            .filter(models.Product.id.in_(chunk)).all()):
                real = int(sums.get(product.id, 0) or 0)
                if int(product.quantity_on_hand or 0) != real:
                    product.quantity_on_hand = real
                    fixed += 1
            db.commit()
        print(f"\n{done} shelf line(s) adjusted under {ref}")
        print(f"{fixed} group total(s) set to the sum of their batches")
        return 0
    finally:
        db.close()


def shelf_report(pharmacy_id: int, branch_like: str, sheet: str,
                 models, tenancy, job_session) -> int:
    """What a branch can SEE of what this script wrote. Writes nothing.

    WHY IT EXISTS. This script set `Product.quantity_on_hand` and nothing
    else. That is the GROUP total. The dispensary's "N here" is
    `branches.stock_at`, which sums `StockBatch.quantity_remaining` for the
    branch somebody is standing in - so a product can hold a correct group
    figure and still read "0 here" on every screen a dispenser uses.

    The audit this script already had checked the numbers it had written.
    It could not have caught this, because the figure it checked was the
    one being written. This asks the other question.
    """
    from sqlalchemy import func

    rows = read_sheet(sheet)
    # STOCKCD, the sheet's own heading, which is what the rest of this file
    # reads. `read_sheet` zips the export's headers through unchanged.
    codes = {str(r.get("STOCKCD") or "").strip().upper() for r in rows
             if str(r.get("STOCKCD") or "").strip()}
    print(f"{len(rows)} row(s) in the sheet, {len(codes)} distinct code(s)")

    # WHICH DATABASE, SAID OUT LOUD. A dry run of this script once went to a
    # retired host and read like a clean answer about the live one.
    from app.config import settings as _s
    where = str(getattr(_s, "DATABASE_URL", "") or "")
    print("database:", where.split("@")[-1].split("/")[0] or "(local)")

    db = job_session()
    try:
        tenancy.set_current_pharmacy(pharmacy_id)
        branches = db.query(models.Branch).all()
        branch = next((b for b in branches
                       if branch_like.lower() in (b.name or "").lower()), None)
        if branch is None:
            print(f"No branch matches {branch_like!r}. "
                  f"Have: {', '.join(b.name or '?' for b in branches)}")
            return 1
        print(f"branch: {branch.name} (#{branch.id})")

        here = dict(
            db.query(models.StockBatch.product_id,
                     func.sum(models.StockBatch.quantity_remaining))
            .filter(models.StockBatch.branch_id == branch.id,
                    models.StockBatch.quantity_remaining > 0)
            .group_by(models.StockBatch.product_id).all())
        anywhere = dict(
            db.query(models.StockBatch.product_id,
                     func.sum(models.StockBatch.quantity_remaining))
            .filter(models.StockBatch.quantity_remaining > 0)
            .group_by(models.StockBatch.product_id).all())

        products = [p for p in db.query(models.Product).all()
                    if str(p.stock_code or "").strip().upper() in codes]
        print(f"{len(products)} of them matched on stock code\n")

        blind = [p for p in products
                 if int(p.quantity_on_hand or 0) > 0
                 and int(here.get(p.id, 0) or 0) == 0]
        nowhere = [p for p in blind if int(anywhere.get(p.id, 0) or 0) == 0]
        elsewhere = [p for p in blind if int(anywhere.get(p.id, 0) or 0) > 0]
        agree = [p for p in products
                 if int(here.get(p.id, 0) or 0) == int(p.quantity_on_hand or 0)
                 and int(p.quantity_on_hand or 0) > 0]

        print(f"  {len(blind):>6}  read \"0 here\" despite a group total")
        print(f"  {len(nowhere):>6}     ... and hold no batch at ANY branch, "
              f"so the group total is the only record of them")
        print(f"  {len(elsewhere):>6}     ... but DO hold stock at another "
              f"branch, so this branch is genuinely out")
        print(f"  {len(agree):>6}  where this branch's shelf already equals "
              f"the group total")

        # AND WHETHER THE GROUP TOTAL ITSELF IS STILL TRUE.
        #
        # The sheet is ONE BRANCH's stock. This script wrote it into
        # `quantity_on_hand`, which is the whole pharmacy's. Where other
        # branches hold the same product, the group total is now one
        # branch's figure standing in for three.
        off = [p for p in products
               if int(p.quantity_on_hand or 0) != int(anywhere.get(p.id, 0) or 0)]
        over = [p for p in off
                if int(p.quantity_on_hand or 0) > int(anywhere.get(p.id, 0) or 0)]
        print(f"\n  {len(off):>6}  group total disagrees with the sum of all "
              f"batches everywhere")
        print(f"  {len(over):>6}     ... of which the group total is the "
              f"HIGHER figure, so stock is claimed that no shelf holds")
        gap = sum(int(p.quantity_on_hand or 0) - int(anywhere.get(p.id, 0) or 0)
                  for p in over)
        print(f"  {gap:>6}  units claimed in total that no batch carries")

        shown = sorted(nowhere, key=lambda p: -int(p.quantity_on_hand or 0))
        if shown:
            print("\nthe largest holdings that no shelf anywhere carries:")
            for p in shown[:20]:
                print(f"    {str(p.stock_code or '')[:12]:<12} "
                      f"{(p.name or '')[:40]:<40} "
                      f"group {int(p.quantity_on_hand or 0):>7}   here 0")
        return 0
    finally:
        db.close()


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
    ap.add_argument("--untangle-totals", action="store_true",
                    help="READ ONLY unless --yes. Set a product's group "
                         "total back to the sum of its batches, but ONLY "
                         "where the total is the HIGHER figure - stock "
                         "claimed that no shelf holds. Never raises one.")
    ap.add_argument("--only-invented", action="store_true",
                    help="With --recount-at: touch ONLY the products that "
                         "carry a group total and hold no batch at any "
                         "branch. Those are the ones the first run invented; "
                         "everywhere else the sheet and the shop's own "
                         "history are two records that disagree, and that is "
                         "a stock take, not a repair.")
    ap.add_argument("--recount-at", default="",
                    help="Name a branch and make ITS SHELF match the sheet, "
                         "through the same calls closing a stock take uses. "
                         "Shows the work unless --yes is given.")
    ap.add_argument("--shelf-report", default="",
                    help="READ ONLY. Name a branch and say, for every row of "
                         "the sheet, whether that branch can actually SEE "
                         "the stock - the dispensary reads batches at a "
                         "branch, not the product's group total.")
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

    if args.untangle_totals:
        return untangle_totals(args.pharmacy, args.sheet, args.yes,
                               args.backup, args.show,
                               models, tenancy, job_session)

    if args.recount_at.strip():
        return recount_at(args.pharmacy, args.recount_at.strip(), args.sheet,
                          args.by, args.yes, args.backup, args.show,
                          models, tenancy, job_session,
                          only_invented=args.only_invented)

    if args.shelf_report.strip():
        return shelf_report(args.pharmacy, args.shelf_report.strip(),
                            args.sheet, models, tenancy, job_session)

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
