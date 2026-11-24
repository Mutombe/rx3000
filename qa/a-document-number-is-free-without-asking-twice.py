# -*- coding: utf-8 -*-
"""A document number is still free, and it costs one question instead of two.

WHAT THIS IS ABOUT

`helpers.next_number` is how nineteen numbered documents get their number -
every sale, dispensing, claim, waybill, purchase order, lay-by and transfer.
It did three things: take the lock, read the highest issued, then ASK THE
DATABASE WHETHER THE NEXT ONE IS FREE.

On Postgres each of those is a round trip of about 95ms, and the third is
almost always asking a question the first has already answered: `serialise`
holds its lock until the transaction ends, so nobody else in this pharmacy can
issue a number in between, and the highest issued plus one is free by
definition.

Almost always. Two cases it is NOT, and both are why the check existed:

  THE WIDTH RAN OUT - five digits exhausted, so the candidate is wider than
    the numbers the comparison was drawn against; and

  THE WIDTH CHANGED - this is the one that bites. `max` on a STRING is not
    numeric ordering, so a legacy four-wide run sorts above a current
    five-wide one: `INV26114999` beats `INV261100012`. The highest string is
    then not the highest number, and plus-one can be a number already issued -
    which is a duplicate against a per-pharmacy UNIQUE index, which is a 500
    on an ordinary sale.

Both are decidable in Python from what the first read already returned, so the
check now runs only when one of them is true.

WHAT THIS GUARD HOLDS

That the saving is real (one statement, not two), and that the case it would
be unsafe in still walks forward and still hands back a free number.

    python -E qa/a-document-number-is-free-without-asking-twice.py
    python -E qa/a-document-number-is-free-without-asking-twice.py --plant
"""
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-numbers.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from sqlalchemy import event                                   # noqa: E402

from app import branch_scope, helpers, models, tenancy         # noqa: E402
from app.database import Base, SessionLocal, engine            # noqa: E402

Base.metadata.create_all(engine)

#: The stamp `next_number` builds for a sale this month, so the fixtures below
#: land in the run it will actually read.
STAMP = f"INV{datetime.now(timezone.utc):%y%m}"

_NTH = 0
_COUNT = {"n": 0, "on": False}


@event.listens_for(engine, "before_cursor_execute")
def _count(conn, cur, statement, params, context, many):
    if _COUNT["on"]:
        _COUNT["n"] += 1


def shop_with(numbers):
    """A pharmacy whose sales already carry `numbers`."""
    global _NTH
    _NTH += 1
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    # The shop is the one row that cannot be written with a shop in force.
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name=f"Numbers Pharmacy {_NTH}")
        db.add(shop)
        db.commit()
    tenancy.set_current_pharmacy(shop.id)
    with branch_scope.every_branch():
        for number in numbers:
            db.add(models.Sale(sale_number=number, pharmacy_id=shop.id,
                               status="paid", subtotal=1.0, vat_amount=0.0,
                               total=1.0))
        db.commit()
    return db, shop


def taken(db):
    with branch_scope.every_branch():
        return {s for (s,) in db.query(models.Sale.sale_number).all()}


def faults() -> list[str]:
    bad: list[str] = []

    # ---- 1. an ordinary run: one question, and the right answer ------------
    db, _ = shop_with([f"{STAMP}00001", f"{STAMP}00002"])
    _COUNT.update(n=0, on=True)
    got = helpers.next_number(db, models.Sale, "INV", "sale_number")
    _COUNT["on"] = False
    asked = _COUNT["n"]

    if got != f"{STAMP}00003":
        bad.append(f"the next number is {got}, not {STAMP}00003")
    if asked != 1:
        bad.append(f"an ordinary number cost {asked} statement(s), not 1 - the "
                   f"second question is the one this change removed, and on "
                   f"Postgres it is about 95ms on every numbered document")
    if got in taken(db):
        bad.append(f"{got} was handed out and is already taken")
    db.close()

    # ---- 2. no issued number at all ---------------------------------------
    db2, _ = shop_with([])
    first = helpers.next_number(db2, models.Sale, "INV", "sale_number")
    if first != f"{STAMP}00001":
        bad.append(f"the first number of the month is {first}, "
                   f"not {STAMP}00001")
    db2.close()

    # ---- 3. THE WIDTH CHANGED, which is the case the check is for ----------
    #
    # `{STAMP}4999` sorts ABOVE `{STAMP}05000` as a string, so the highest
    # string is the four-wide one and plus-one is 5000 - which is already
    # issued. Walking forward is the only way to a free number here.
    db3, _ = shop_with([f"{STAMP}4999", f"{STAMP}05000"])
    was = taken(db3)
    mixed = helpers.next_number(db3, models.Sale, "INV", "sale_number")
    if mixed in was:
        bad.append(f"{mixed} was handed out on a run whose width changed, and "
                   f"it is already issued - the per-pharmacy unique index "
                   f"refuses it and an ordinary sale answers 500")
    db3.close()

    # ---- 4. the width ran out ---------------------------------------------
    db4, _ = shop_with([f"{STAMP}99999"])
    over = helpers.next_number(db4, models.Sale, "INV", "sale_number")
    if over in taken(db4):
        bad.append(f"{over} was handed out with five digits exhausted and is "
                   f"already issued")
    if not over.startswith(STAMP) or not over[len(STAMP):].isdigit():
        bad.append(f"the number past five digits is {over}, which is not "
                   f"{STAMP} and digits")
    db4.close()

    # ---- 5. another pharmacy's numbers are not this one's ------------------
    #
    # The unique index is per pharmacy, and `max` is read through the tenancy
    # filter. A shop whose neighbour is on 00400 still starts at 00001.
    db5, _ = shop_with([f"{STAMP}00400"])
    db6, _ = shop_with([])
    mine = helpers.next_number(db6, models.Sale, "INV", "sale_number")
    if mine != f"{STAMP}00001":
        bad.append(f"a new pharmacy's first number is {mine}, which has read "
                   f"another pharmacy's run")
    db5.close()
    db6.close()
    return bad


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a document number is free without asking twice")
        for line in bad:
            print("       " + line)
        return 1
    print("ok   a document number costs one question, is free when the lock "
          "says so,\n     and still walks forward when the width changed")
    return 0


PLANTS = {
    "the check skipped even where the width changed": (
        "backend/app/helpers.py",
        "    sure = (n < 10 ** width\n"
        "            and (not highest or len(str(highest)[len(stamp):]) == width))",
        "    sure = True"),
    "the saving given back, so every number costs two questions": (
        "backend/app/helpers.py",
        "    if sure:\n        return f\"{stamp}{n:0{width}d}\"",
        "    if False:\n        return f\"{stamp}{n:0{width}d}\""),
    "another pharmacy's run read as this one's": (
        "backend/app/helpers.py",
        "    highest = (db.query(func.max(column))\n"
        "               .filter(column.like(f\"{stamp}%\")).scalar())",
        "    with tenancy.unscoped():\n"
        "        highest = (db.query(func.max(column))\n"
        "                   .filter(column.like(f\"{stamp}%\")).scalar())"),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print("  ?? %s: the line to break was not found once (%d)"
                  % (name, text.count(old)))
            missed.append(name)
            continue
        try:
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print("  MISSED " + name)
                missed.append(name)
            else:
                print("  caught " + name)
        finally:
            path.write_bytes(original)
    print("%d/%d plants caught" % (len(PLANTS) - len(missed), len(PLANTS)))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
