# -*- coding: utf-8 -*-
"""The till's lists stop at twenty rows instead of sorting the whole shop.

    "we need to speed up the till billing excecution, it takes far too long,
    i feel like if we study all the sub actions that happening we can find a
    way to cut the speed"

WHAT WAS MEASURED

Against a copy of a real database - 51,297 sales, 56,922 dispensings - with
each statement captured off the wire by a `before_cursor_execute` listener
rather than read off the ORM, best of five, and run again in reverse order so
the page cache could not be what was being measured:

    GET /api/pos/sales/history            270.2ms -> 34.2ms
    GET /api/pos/sales/history &method=   266.9ms -> 55.2ms
    GET /api/pos/sales?status=pending     82.5ms  -> 44.1ms
    GET /api/shifts/current               45.2ms  -> 18.1ms

WHY IT WAS SLOW, WHICH IS ONE SHAPE REPEATED

The till asks for one shop's sales of one status, newest first, twenty of
them. `ix_sales_status` could answer the status and nothing could answer
"newest first", so the database found EVERY PAID SALE IN THE SHOP and sorted
all of them to hand back twenty - `USE TEMP B-TREE FOR ORDER BY` on every
draw, and it gets worse every month the pharmacy trades.

The drawer's own takings had an index on `shift_id` and the planner would not
use it: asked for one drawer's paid sales it took the status index and read
every paid sale in the shop.

WHAT THIS GUARD HOLDS

The plan, not the milliseconds, because a timing threshold on a laptop that is
also building something fails for reasons that are nothing to do with the
product. A temp b-tree over a whole table IS the fault, and it is visible in
`EXPLAIN QUERY PLAN` whatever the machine is doing.

    python -E qa/a-till-list-does-not-sort-the-whole-shop.py
    python -E qa/a-till-list-does-not-sort-the-whole-shop.py --plant
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-till-plans.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import models                                      # noqa: E402,F401
from app.database import Base, engine                       # noqa: E402
from app.migrate import run_migrations                       # noqa: E402

Base.metadata.create_all(engine)
run_migrations(engine)

#: The statements, exactly as the application sends them. Captured with a
#: before_cursor_execute listener and reduced to the shape that decides the
#: plan: the column list does not change which index is chosen, and a
#: hundred-column SELECT in here would hide what this file is about.
STATEMENTS = {
    "the till's paid history": ("""
        SELECT sales.id FROM sales
          LEFT OUTER JOIN patients AS p ON p.id = sales.patient_id
                                        AND p.pharmacy_id = ?
          LEFT OUTER JOIN medical_aids AS m ON m.id = p.medical_aid_id
          LEFT OUTER JOIN claims AS c ON sales.id = c.sale_id
                                      AND c.pharmacy_id = ?
         WHERE sales.status = ? AND sales.pharmacy_id = ?
         ORDER BY sales.created_at DESC LIMIT ? OFFSET ?
    """, (1, 1, "paid", 1, 20, 0)),
    "the till's awaiting-payment list": ("""
        SELECT sales.id FROM sales
         WHERE sales.status IN (?, ?) AND sales.pharmacy_id = ?
         ORDER BY sales.created_at DESC LIMIT ? OFFSET ?
    """, ("pending", "part_paid", 1, 20, 0)),
    "the drawer's own takings": ("""
        SELECT sales.id, sales.total FROM sales
         WHERE sales.shift_id = ? AND sales.status = ? AND sales.pharmacy_id = ?
    """, (106, "paid", 1)),
    "one shop's dispensings, counted": ("""
        SELECT count(*) FROM (
          SELECT dispensings.id FROM dispensings
            JOIN prescription_items ON
                 dispensings.prescription_item_id = prescription_items.id
                 AND prescription_items.pharmacy_id = ?
           WHERE dispensings.pharmacy_id = ?) AS a
    """, (1, 1)),
    "one shop's dispensings, newest first": ("""
        SELECT dispensings.id FROM dispensings
         WHERE dispensings.pharmacy_id = ?
         ORDER BY dispensings.dispensed_at DESC LIMIT ? OFFSET ?
    """, (1, 50, 0)),
}

#: The index each one must be answered by. Named, not merely "some index":
#: `ix_sales_status` is an index too and it is the one that was reading the
#: whole shop.
MUST_USE = {
    "the till's paid history": "ix_sales_shop_status_newest",
    "the till's awaiting-payment list": "ix_sales_shop_status_newest",
    "the drawer's own takings": "ix_sales_shop_shift_status",
    "one shop's dispensings, counted": "ix_dispensings_shop_newest",
    "one shop's dispensings, newest first": "ix_dispensings_shop_newest",
}


#: The one statement whose sort cannot be indexed away, with the reason given
#: at the check below. Everything else must come back in order already.
SORT_IS_FINE = {"the till's awaiting-payment list"}


def faults() -> list[str]:
    bad: list[str] = []
    with engine.connect() as conn:
        for name, (sql, args) in STATEMENTS.items():
            plan = [row[-1] for row in conn.exec_driver_sql(
                "EXPLAIN QUERY PLAN " + sql, args).fetchall()]
            whole = " | ".join(plan)
            wanted = MUST_USE[name]
            if wanted not in whole:
                bad.append(f"{name} is not answered by {wanted}: {whole}")
            # A SORT IS ONLY A FAULT WHEN IT IS A SORT OF EVERYTHING.
            #
            # The awaiting-payment list asks `status IN ('pending',
            # 'part_paid')`, which is two ranges of one index, and no single
            # index can hand back two ranges already merged in date order. So
            # the temp b-tree stays there - but it now sorts the result of a
            # covering seek on (pharmacy_id, status), which is the bags
            # actually waiting to be paid for, a handful at any counter,
            # instead of all 51,297 sales. Measured 82.5ms -> 44.1ms.
            #
            # Named one at a time rather than switched off generally, because
            # "a sort appeared on the paid history" is exactly the regression
            # this file exists to catch.
            if "TEMP B-TREE" in whole and name not in SORT_IS_FINE:
                bad.append(f"{name} sorts the whole table to hand back a "
                           f"page: {whole}")
            # A SCAN of the table this statement is about means every row in
            # the shop's history is read. A SCAN of a small joined lookup is
            # not the same thing, so the table is named.
            subject = "dispensings" if "dispensings" in name else "sales"
            if f"SCAN {subject}" in whole:
                bad.append(f"{name} reads every {subject} row in the "
                           f"database: {whole}")

        # AND THE ONE THAT WAS MEASURED AND LEFT OUT, so a later reader does
        # not add it on the strength of how obvious it looks. See the note in
        # migrate.py.
        rows = [r[0] for r in conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='shifts'").fetchall()]
        if any("shop_user" in r for r in rows):
            bad.append("an index was added to shifts; it measured 0.0ms "
                       "against 0.0ms, so either the measurement changed and "
                       "the note in migrate.py should say so, or it is "
                       "weight on every write for nothing")
    return bad


PLANTS = {
    "the till's history index is dropped": (
        "backend/app/migrate.py",
        '''    ("sales", "ix_sales_shop_status_newest",
     ("pharmacy_id", "status", "created_at")),''',
        "",
    ),
    "the drawer's index is dropped": (
        "backend/app/migrate.py",
        '''    ("sales", "ix_sales_shop_shift_status",
     ("pharmacy_id", "shift_id", "status")),''',
        "",
    ),
    "the dispensary's index is dropped": (
        "backend/app/migrate.py",
        '''    ("dispensings", "ix_dispensings_shop_newest",
     ("pharmacy_id", "dispensed_at")),''',
        "",
    ),
    "the history index loses its date, so the sort comes back": (
        "backend/app/migrate.py",
        '''     ("pharmacy_id", "status", "created_at")),''',
        '''     ("pharmacy_id", "status")),''',
    ),
    "the shifts index is added after all": (
        "backend/app/migrate.py",
        '''    ("dispensings", "ix_dispensings_shop_newest",''',
        '''    ("shifts", "ix_shifts_shop_user", ("pharmacy_id", "user_id")),
    ("dispensings", "ix_dispensings_shop_newest",''',
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a till list is still reading the whole shop")
        for line in bad:
            print(f"  - {line}")
        return 1
    print("ok   every till and dispensary list is answered by its own index, "
          "with no sort of the whole table")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print(f"  ?? {name}: the line to break was not found once "
                  f"({text.count(old)})")
            missed.append(name)
            continue
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
