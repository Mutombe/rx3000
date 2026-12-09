# -*- coding: utf-8 -*-
"""Every medicine on a script is locked, once, lowest id first.

WHAT CHANGED AND WHY THIS GUARD IS THE PRICE OF IT

`concurrency.lock_product` is three things - take the lock, flush, re-read that
one row - and `consume_stock_fefo` called it per medicine. A six-line script
flushed six times and re-read six single rows: twelve round trips, about 1.1
seconds on the hosted database, for work that only has to happen once. So the
dispensary now takes every line's lock up front through
`concurrency.lock_products`, and tells the stock walk the lock is already held.

THAT IS A CHANGE TO THE LOCKING ON THE STOCK PATH, which is the most expensive
thing in this product to get wrong: a medicine drawn without its lock is two
counters reading ten units, each drawing one, and both writing nine. So this
guard holds the three properties that make the change safe rather than fast.

ONE. EVERY MEDICINE IS STILL LOCKED. The walk no longer locks for itself when
it is told not to, so if the caller's batch missed a line, that line is drawn
with no lock at all and nothing anywhere would say so.

TWO. IN A FIXED ORDER, which fixes a fault that was already there. The locks
used to be taken in whatever order the lines happened to be in, so two
dispensings of the same two medicines in opposite orders could each hold what
the other was waiting for. `pg_advisory_xact_lock` does not time out, no
`lock_timeout` is set anywhere in this application, and both requests would
have sat there until something else gave up. Sorted by id, that is impossible.

THREE. `already_locked` IS FAIL-SAFE. A caller that does not pass it locks
again - one wasted journey, still correct. The guard holds that direction,
because the opposite arrangement loses a stock update the first time somebody
forgets.

    python -E qa/every-medicine-is-locked-and-in-one-order.py
    python -E qa/every-medicine-is-locked-and-in-one-order.py --plant
"""
import ast
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-lock-order.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from sqlalchemy import event, text as sa_text                    # noqa: E402

from app import branch_scope, concurrency, helpers, models, tenancy  # noqa: E402
from app.database import Base, SessionLocal, engine              # noqa: E402

Base.metadata.create_all(engine)

#: What the locker was asked to hold, in the order it was asked.
ASKED: list[str] = []
#: Statements, so "one flush and one re-read" can be counted rather than hoped.
SEEN: list[str] = []
WATCH = {"on": False}

# RECORDED AT `serialise_all`, WHICH IS WHERE THE LOCKS NOW GO DOWN.
#
# They used to be taken one key at a time, and this guard wrapped
# `serialise`. On 9 December 2026 the batched callers moved to
# `serialise_all`, which sends every key in ONE statement - a lock was a
# round trip a medicine, and six medicines was six of them - so a wrapper on
# `serialise` alone saw nothing and reported that no medicine had been
# locked. `serialise` is wrapped too, because a caller that locks one thing
# still goes through it, and this rule is about what was locked rather than
# how many statements it took.
_real_serialise_all = concurrency.serialise_all


def _recording_serialise_all(db, keys):
    keys = list(keys)
    if WATCH["on"]:
        ASKED.extend(str(k) for k in keys)
    return _real_serialise_all(db, keys)


concurrency.serialise_all = _recording_serialise_all


def _recording_serialise(db, key):
    return concurrency.serialise_all(db, [key])


concurrency.serialise = _recording_serialise


@event.listens_for(engine, "before_cursor_execute")
def _statements(conn, cur, statement, params, context, many):
    if WATCH["on"]:
        SEEN.append(" ".join(statement.split())[:90])


def shop():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    with tenancy.unscoped(), branch_scope.every_branch():
        p = models.Pharmacy(name="Lock Order Pharmacy")
        db.add(p)
        db.commit()
        tenancy.set_current_pharmacy(p.id)
    return db


def four_medicines(db):
    """Four products, handed back in an order that is NOT their id order."""
    with branch_scope.every_branch():
        made = []
        for n in ("Amoxicillin 500mg", "Paracetamol 500mg",
                  "Metformin 850mg", "Omeprazole 20mg"):
            row = models.Product(name=n, quantity_on_hand=100,
                                 unit_price=1.0, active=True)
            db.add(row)
            made.append(row)
        db.commit()
    # Deliberately shuffled, and deliberately with a repeat: a script can name
    # the same medicine on two lines, and that must be ONE lock, not two.
    return [made[2], made[0], made[3], made[1], made[2]]


def faults() -> list[str]:
    bad: list[str] = []
    db = shop()
    rows = four_medicines(db)
    ids = sorted({r.id for r in rows})

    # ---- 1. every one locked, once, lowest id first -------------------
    ASKED.clear()
    SEEN.clear()
    WATCH["on"] = True
    concurrency.lock_products(db, rows)
    WATCH["on"] = False

    products = [k for k in ASKED if k.startswith("product:")]
    locked = [int(k.split(":", 1)[1]) for k in products]

    missing = [i for i in ids if i not in locked]
    if missing:
        bad.append(
            f"medicine(s) {missing} were never locked, though a line named "
            f"them. The stock walk is told the lock is already held, so a "
            f"line the batch missed is drawn with NO lock: two counters "
            f"reading ten units each draw one and both write nine")
    if locked != sorted(locked):
        bad.append(
            f"the locks were taken in the order {locked}, not lowest id "
            f"first. Two dispensings of the same medicines in opposite orders "
            f"can then each hold what the other waits for, and "
            f"pg_advisory_xact_lock neither times out nor has a lock_timeout "
            f"set anywhere in this application")
    if len(locked) != len(set(locked)):
        bad.append(f"a medicine was locked twice ({locked}) - a script can "
                   f"name one on two lines and that is one lock")

    # ---- 2. one flush and ONE re-read, not one per medicine ----------
    reads = [s for s in SEEN if s.upper().startswith("SELECT")
             and " products" in s.lower()]
    if len(reads) != 1:
        bad.append(
            f"the locked medicines came back in {len(reads)} statement(s), "
            f"not 1. That is the whole saving: four lines meant four flushes "
            f"and four single-row re-reads, eight round trips, about 0.76s on "
            f"the hosted database for work that happens once")

    # ---- 3. and the re-read actually re-reads -------------------------
    #
    # Changed behind the object's back, the way another till's committed
    # change would be. `populate_existing` is what makes this pass; without
    # it the query hands back the cached copy and the lock protects a figure
    # that is already stale.
    first = db.query(models.Product).filter(
        models.Product.id == ids[0]).one()
    with branch_scope.every_branch():
        db.execute(sa_text("UPDATE products SET quantity_on_hand=7 "
                           "WHERE id=:i"), {"i": ids[0]})
        db.commit()
    concurrency.lock_products(db, [first])
    if first.quantity_on_hand != 7:
        bad.append(
            f"after locking, the medicine still reads "
            f"{first.quantity_on_hand} units where the table says 7 - the "
            f"re-read handed back the cached copy, so the lock is protecting "
            f"a figure that was already out of date")

    # ---- 4. and a caller that does NOT batch still gets locked -------
    #
    # The fail-safe direction. `consume_stock_fefo` must lock for itself
    # unless it is told otherwise, so forgetting the batch costs a journey
    # and never a stock update.
    ASKED.clear()
    WATCH["on"] = True
    try:
        helpers.consume_stock_fefo(db, first, 1, "sale", None)
    except Exception:                                      # noqa: BLE001
        pass          # no batches on the shelf; the LOCK is what is on trial
    WATCH["on"] = False
    if f"product:{first.id}" not in ASKED:
        bad.append(
            "the stock walk did not lock the medicine it was about to draw "
            "from, and nobody had locked it for it. `already_locked` must "
            "default to locking: a caller that forgets the batch should pay "
            "a journey, not lose a stock update")

    db.close()
    return bad + structural()


#: The batched locking entry points, either of which satisfies the rule.
#: `lock_products` is for a caller already holding the rows, and re-reads
#: them under the lock; `lock_product_ids` is for one holding only the ids
#: from a request body, and locks BEFORE reading, which is a round trip
#: cheaper. The rule is that SOMETHING in the function took every line's
#: lock - not which of the two did it - and a check naming only one of them
#: failed the till the day it moved to the other.
TAKES_THE_LOCKS = {"lock_products", "lock_product_ids"}


def structural() -> list[str]:
    """`already_locked=True` only where something took the locks.

    Behaviour cannot hold this one: a future caller that passes the flag
    without batching is a new code path, and it would be found by a patient
    out of stock rather than by a test. So it is read off the source.
    """
    bad: list[str] = []
    for rel in ("backend/app/routers/prescriptions_router.py",
                "backend/app/routers/pos_router.py",
                "backend/app/routers/dispensing_router.py"):
        path = ROOT / rel
        if not path.exists():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            claims, batches = [], []
            for node in ast.walk(fn):
                if isinstance(node, ast.keyword) and \
                        node.arg == "already_locked" and \
                        isinstance(node.value, ast.Constant) and \
                        node.value.value is True:
                    claims.append(node)
                if isinstance(node, ast.Call) and \
                        isinstance(node.func, ast.Attribute) and \
                        node.func.attr in TAKES_THE_LOCKS:
                    batches.append(node.lineno)
            if claims and not batches:
                bad.append(
                    f"{rel}:{claims[0].lineno} {fn.name} tells the stock walk "
                    f"the lock is already held, and nothing in that "
                    f"function takes them ("
                    + " or ".join(sorted(TAKES_THE_LOCKS))
                    + "). Whatever it draws is drawn unlocked")
            for c in claims:
                if batches and c.lineno < min(batches):
                    bad.append(
                        f"{rel}:{c.lineno} {fn.name} claims the lock is held "
                        f"before line {min(batches)} where it is taken")
    return bad


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL every medicine is locked and in one order")
        for line in bad:
            print("       " + line)
        return 1
    print("ok   every medicine on a script is locked, once, lowest id first,\n"
          "     in one re-read - and a caller that does not batch still locks")
    return 0


PLANTS = {
    # THE ONE THAT MATTERS: the batch removed while the walk is still told
    # not to bother. Every medicine then moves with no lock at all.
    "nothing takes the locks, and the walk is told not to": (
        "backend/app/routers/prescriptions_router.py",
        "    concurrency.lock_products(db, [i.product for i in items])",
        "    pass  # locks not taken"),
    "the locks taken in line order, so two tills can deadlock": (
        "backend/app/concurrency.py",
        "    for p in sorted(rows, key=lambda r: r.id):",
        "    for p in rows:"),
    "the re-read handing back the cached copy": (
        "backend/app/concurrency.py",
        "       .populate_existing()\n       .all())",
        "       .all())"),
    "a medicine locked twice where a script names it twice": (
        "backend/app/concurrency.py",
        "        if p.id not in seen:",
        "        if True:"),
    "the till telling the walk a lock it never took is held": (
        "backend/app/routers/pos_router.py",
        "    _concurrency.lock_product_ids(db, [l.product_id for l in items])",
        "    pass  # locks not taken"),
    "the walk trusting a lock nobody took": (
        "backend/app/helpers.py",
        "    if not already_locked:\n        concurrency.lock_product("
        "db, product)",
        "    if False:\n        concurrency.lock_product(db, product)"),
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
