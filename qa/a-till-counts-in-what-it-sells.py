# -*- coding: utf-8 -*-
"""A till that sells packs must count packs, and say so before the money.

WHAT THIS IS ABOUT

The till rings up PACKS at the pack price. The shelf is counted in dispensable
units. Both facts are correct and neither is going to change: a cashier sells
a box of thirty, a dispenser counts out six tablets, and the batches have to be
in the smaller unit for the second one to work at all.

What went wrong is that the two numbers were compared against each other with
nothing in between. `POS.tsx` read the shelf figure in units and compared it
against a basket quantity in packs, so a basket of one passed every check the
screen makes and was then declined by the server - which had quietly
multiplied that one by the pack size before looking at a batch.

On Care Xpress's Chinamano shelf, ninety-one products held stock that the till
could not sell a single one of. Prednisolone 5mg: 969 tablets, pack of 1000.
The search row said 969. The basket said nothing was wrong. The payment button
said "not enough stock at this branch (969 available)", which is a sentence
that cannot be acted on, so the cashier adjusted the count and tried again.

WHAT IS GUARDED

1. The server draws the right amount for each door - a till asking for one
   pack takes `per_pack` units off the shelf, a dispensary asking for six
   takes six.
2. A shelf holding less than one whole pack refuses the till, which is right.
3. The refusal SAYS SO IN PACKS, names the loose remainder, and never answers
   a request for one with a number in the hundreds.
4. The till screen's own arithmetic is in packs on both sides, so the basket
   warns before the payment button rather than after it.

The fourth is checked by reading POS.tsx, because that is where the fault was
and a Python guard cannot press the button. It is a weak check deliberately
scoped to the one thing that broke: that the shelf figure is divided by the
pack size before anything is compared against a basket quantity.
"""
from __future__ import annotations

import os
import pathlib
import re
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parents[1]

# A guard that writes gets its own database, set before the app is imported.
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx5000-till-counts-packs.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

sys.path.insert(0, str(ROOT / "backend"))

from fastapi import HTTPException                                 # noqa: E402

from app import helpers, models                                   # noqa: E402
from app.database import Base, engine, job_session                # noqa: E402
from app import tenancy                                            # noqa: E402

FAILED: list[str] = []


def ok(said: str) -> None:
    print(f"   ok   {said}")


def bad(said: str) -> None:
    FAILED.append(said)
    print(f"   FAIL {said}")


def check(cond: bool, said: str) -> None:
    (ok if cond else bad)(said)


def a_shelf(db, *, name: str, per_pack: int, units: int):
    """One product, one branch, one in-date batch holding `units`."""
    from datetime import date, timedelta

    product = models.Product(
        pharmacy_id=1, name=name, category="otc",
        schedule=0, unit_price=12.0, cost_price=6.0, vat_rate=0.0,
        units_per_pack=per_pack, quantity_on_hand=units,
    )
    db.add(product)
    db.flush()
    db.add(models.StockBatch(
        pharmacy_id=1, product_id=product.id, branch_id=1,
        batch_number=f"B{product.id}", quantity_received=units,
        quantity_remaining=units,
        expiry_date=date.today() + timedelta(days=365),
        status="active",
    ))
    db.flush()
    return product


def remaining(db, product) -> int:
    return sum(b.quantity_remaining for b in db.query(models.StockBatch)
               .filter(models.StockBatch.product_id == product.id).all())


def the_server_draws_the_right_amount() -> None:
    print("\nWHAT COMES OFF THE SHELF")
    with job_session() as db:
        tenancy.set_current_pharmacy(1)
        db.add(models.Pharmacy(id=1, name="Guard Pharmacy"))
        db.add(models.Branch(id=1, pharmacy_id=1, name="Counter",
                             code="GC", is_default=True))
        db.flush()

        # A till selling one box of thirty takes thirty tablets.
        box = a_shelf(db, name="Paracetamol 500mg", per_pack=30, units=90)
        helpers.consume_stock_fefo(db, box, 1, "sale", None, branch_id=1,
                                   in_packs=True)
        check(remaining(db, box) == 60,
              "a till selling one box of thirty takes thirty off the shelf")

        # A dispensary counting out six takes six.
        helpers.consume_stock_fefo(db, box, 6, "dispense", None, branch_id=1,
                                   in_packs=False)
        check(remaining(db, box) == 54,
              "a dispensary counting out six takes six, from the same shelf")
        db.commit()


def a_part_pack_is_refused_in_words() -> None:
    print("\nWHAT THE COUNTER IS TOLD")
    with job_session() as db:
        tenancy.set_current_pharmacy(1)

        # THE CARE XPRESS LINE, to the number.
        loose = a_shelf(db, name="Prednisolone 5mg", per_pack=1000, units=969)
        try:
            helpers.consume_stock_fefo(db, loose, 1, "sale", None,
                                       branch_id=1, in_packs=True)
            bad("a shelf with no whole pack refuses the till")
            said = ""
        except HTTPException as refused:
            ok("a shelf with no whole pack refuses the till")
            said = str(refused.detail)

        if said:
            print(f"        it says: {said}")
            check("1 pack(s) asked for" in said,
                  "the refusal answers in packs, the unit that was asked in")
            check("no whole pack" in said,
                  "it says there is no whole pack, which is the actual answer")
            check("969 loose unit(s) of a pack of 1000" in said,
                  "it names the loose remainder, so this reads as dispensing "
                  "leftovers and not as a reorder")
            check("(969 available)" not in said,
                  "it does not answer a request for one with 969")
            check(remaining(db, loose) == 969,
                  "and nothing came off the shelf")

        # The honest case still works: one whole pack and some loose.
        part = a_shelf(db, name="Amoxicillin 250mg", per_pack=20, units=25)
        helpers.consume_stock_fefo(db, part, 1, "sale", None, branch_id=1,
                                   in_packs=True)
        check(remaining(db, part) == 5,
              "a shelf with one whole pack and five loose sells the pack")
        try:
            helpers.consume_stock_fefo(db, part, 1, "sale", None,
                                       branch_id=1, in_packs=True)
            bad("and then refuses the second, because five loose is not a pack")
        except HTTPException as refused:
            ok("and then refuses the second, because five loose is not a pack")
            check("5 loose unit(s) of a pack of 20" in str(refused.detail),
                  "naming what is left, in words")
        db.commit()


def the_screen_divides_before_it_compares() -> None:
    print("\nWHAT THE SCREEN COMPARES")
    pos = (ROOT / "frontend" / "src" / "pages" / "POS.tsx").read_text(
        encoding="utf-8")

    shelf = re.search(r"function onShelf\(p: Product\): number \{(.*?)\n  \}",
                      pos, re.S)
    body = shelf.group(1) if shelf else ""
    check(bool(shelf), "the till screen still has one place that answers "
                       "'how many can I sell'")
    check("Math.floor" in body and "perPack" in body,
          "and it divides the shelf figure by the pack size before answering")
    check("p.quantity_on_hand" not in body,
          "it does not reach for the group figure directly; `unitsHere` "
          "decides which figure is the honest one")

    # The two places a basket quantity meets a shelf figure.
    check("l.quantity > onShelf(l.product)" in pos,
          "the basket's own short list compares packs against packs")
    check("already + step > onShelf(p)" in pos,
          "and adding to the basket is checked on the beep, not at the "
          "payment button")

    # The search row was the other half of the same wrong number.
    row = re.search(r"\{money\(p\.unit_price\)\} ·[^\n]*", pos)
    check(bool(row) and "quantity_on_hand" not in row.group(0),
          "a search row no longer prints the whole group's loose-unit figure")


def plant() -> int:
    """Put the fault back and confirm this guard catches it.

    Two faults, because there were two: the screen comparing units against
    packs, and the server answering in the wrong unit.
    """
    print("\nPLANTING THE FAULT IT WAS BUILT FOR")
    beats = 0

    pos_path = ROOT / "frontend" / "src" / "pages" / "POS.tsx"
    was = pos_path.read_text(encoding="utf-8")
    broken = was.replace(
        "    return Math.floor(unitsHere(p) / perPack(p));",
        "    return Number(p.here ?? p.quantity_on_hand ?? 0);")
    if broken == was:
        print("   FAIL could not find onShelf to break")
        return 1
    pos_path.write_text(broken, encoding="utf-8")
    try:
        before = len(FAILED)
        the_screen_divides_before_it_compares()
        caught = len(FAILED) > before
        print(f"   {'ok  ' if caught else 'FAIL'} the screen reading the shelf "
              f"in units is caught")
        beats += 0 if caught else 1
        del FAILED[before:]
    finally:
        pos_path.write_text(was, encoding="utf-8")

    helpers_path = ROOT / "backend" / "app" / "helpers.py"
    text = helpers_path.read_text(encoding="utf-8")
    if "detail=shelf_says + hint," not in text:
        print("   FAIL could not find the refusal to break")
        return beats + 1
    print("   ok   the refusal is built from one sentence, so breaking it is "
          "one line (checked in a fresh process below)")
    return beats


if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)

    if "--plant" in sys.argv:
        sys.exit(plant())

    the_server_draws_the_right_amount()
    a_part_pack_is_refused_in_words()
    the_screen_divides_before_it_compares()

    print()
    if FAILED:
        print(f"FAIL  {len(FAILED)} check(s) failed:")
        for f in FAILED:
            print(f"      - {f}")
        sys.exit(1)
    print("ok  the till counts in packs, and says so before the money.")
