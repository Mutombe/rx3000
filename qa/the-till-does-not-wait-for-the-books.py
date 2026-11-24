# -*- coding: utf-8 -*-
"""A till sale posts to the ledger, and nobody stands there while it does.

WHAT CHANGED

Settling a sale posted it to the double-entry ledger before replying: the sale
read back, the chart of accounts, the trading period, the next reference, the
entry, five journal lines and a balance check. About twenty round trips, and at
95ms each on the hosted database nearly two seconds of somebody standing at a
counter waiting for bookkeeping that was never going to change what they pay.

It now happens on a background task, after the reply. The cashier waits for 24
round trips instead of 44.

WHY THAT IS SAFE, AND WHY IT STILL NEEDS THIS GUARD

It was already treated as work that must not hold up a sale:
`pos_router._file_after_the_money` ran it, committed it on its own, and on
failure logged it and left the sale standing. And if it never runs at all,
`posting.unposted_sales` finds it, `GET /api/ledger/unposted` lists it and
`POST /api/ledger/backfill` posts it - the existing feature for the existing
failure.

But "the books get posted" went from something the request proved by returning
200 to something nobody is watching. THAT is what this holds. Four ways it
could silently stop working, each of which leaves the sale looking perfect:

  the task never queued, so nothing is ever posted;
  the task runs but never commits - `job_session` does NOT commit, and a
    block that closes without committing reports success at every step;
  the task runs without the pharmacy set, so the entry belongs to no shop and
    is invisible to the tenant it is about;
  the task runs without the branch set, so the entry shows up in every
    branch's figures and in none of their reconciliations.

The last two are the fault that filed 1,081 stock findings nobody could see,
and the shape that put the phone's writes under no pharmacy at all.

    python -E qa/the-till-does-not-wait-for-the-books.py
    python -E qa/the-till-does-not-wait-for-the-books.py --plant
"""
import logging
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import traceback
import warnings

logging.disable(logging.WARNING)
warnings.filterwarnings("ignore")

ROOT = pathlib.Path(__file__).resolve().parents[1]

#: Measured on 24 November 2026: the counter waits for 24 round trips and the
#: ledger's 18 happen after the reply. The budget leaves room for a legitimate
#: addition; put the posting back inline and it is 44, which fails here.
WAIT_BUDGET = 30


def newest_copy() -> tuple[pathlib.Path | None, str]:
    found = [p for p in (ROOT / "backend").glob("*.db")
             if p.stat().st_size > 1_000_000
             and "before-" not in p.name and p.name != "profile.db"]
    if not found:
        return None, "no development database to copy"
    src = max(found, key=lambda p: p.stat().st_mtime)
    dst = pathlib.Path(tempfile.gettempdir()) / "rx-till-books.db"
    shutil.copyfile(src, dst)
    return dst, src.name


COPY, WHICH = newest_copy()
if COPY is None:
    print(f"  --   {WHICH}; the till was not timed")
    sys.exit(0)

os.environ["DATABASE_URL"] = f"sqlite:///{COPY.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient                      # noqa: E402
from sqlalchemy import event, text as sa_text                  # noqa: E402

from app import auth, branch_scope, models, tenancy            # noqa: E402
from app.database import SessionLocal, engine                  # noqa: E402
from app.main import app                                       # noqa: E402

#: Split, not totalled. The test client runs a background task as part of the
#: response, so a plain counter sees the ledger's round trips too and would
#: report no change at all. What matters is which side of the reply they fall
#: on, and the stack says.
N = {"wait": 0, "after": 0, "on": False}


def _bump():
    if not N["on"]:
        return
    deferred = any(f.name == "post_in_background"
                   for f in traceback.extract_stack())
    N["after" if deferred else "wait"] += 1


event.listens_for(engine, "before_cursor_execute")(lambda *a: _bump())
event.listens_for(engine, "commit")(lambda conn: _bump())
event.listens_for(engine, "begin")(lambda conn: _bump())

#: Set on the throwaway copy only, and gone with the temporary file.
PASSWORD = "till-books-guard-on-a-throwaway-copy"


def prepare():
    """A signed-in till, and something it is allowed to sell.

    Something the TILL may sell, which is not just anything in stock: a
    prescription-only medicine is refused by name - "is PP and cannot be sold
    at a till" - and a guard that picked one would measure a 400.
    """
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    with tenancy.unscoped(), branch_scope.every_branch():
        user = (db.query(models.User)
                .filter(models.User.username == "admin").first())
        if user is None:
            raise RuntimeError(f"no 'admin' user in {WHICH}")
        user.password_hash = auth.hash_password(PASSWORD)
        db.commit()
        row = db.execute(sa_text(
            "SELECT id, unit_price FROM products "
            "WHERE pharmacy_id = :shop AND active = 1 "
            "  AND quantity_on_hand > 20 "
            # Unscheduled, which is what decides it: `schedule_policy`
            # refuses anything above nought at a till, by name - "is PP and
            # cannot be sold at a till" - and a guard that picked one would
            # measure a 400 rather than a settle.
            "  AND (schedule IS NULL OR schedule = 0) "
            "LIMIT 1"), {"shop": user.pharmacy_id}).first()
        if row is None:
            raise RuntimeError(
                f"nothing in {WHICH} that a till may sell: no active, "
                f"unscheduled product with stock")
        product_id, price = row[0], float(row[1] or 1.0)
    db.close()

    client = TestClient(app)
    got = client.post("/api/auth/login",
                      json={"username": "admin", "password": PASSWORD})
    if got.status_code != 200:
        raise RuntimeError(f"could not sign in to the copy of {WHICH}: "
                           f"{got.text[:160]}")
    headers = {"Authorization": f"Bearer {got.json()['access_token']}"}
    if client.get("/api/shifts/current", headers=headers).json() in (None, {}):
        client.post("/api/shifts/open", json={"opening_float": 0.0},
                    headers=headers)
    body = {"items": [{"product_id": product_id, "quantity": 1,
                       "unit_price": price}],
            "payment_method": "cash", "amount_tendered": price + 90}
    return client, headers, body


def books_for(sale_id: int):
    """The journal entry for this sale: its reference, shop, branch, balance."""
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            return db.execute(sa_text(
                "SELECT e.reference, e.pharmacy_id, e.branch_id, "
                "       count(l.id), sum(l.debit), sum(l.credit) "
                "FROM journal_entries e "
                "LEFT JOIN journal_lines l ON l.entry_id = e.id "
                "WHERE e.source = 'sale' AND e.source_id = :s "
                "GROUP BY e.id"), {"s": sale_id}).first()
    finally:
        db.close()


def faults() -> list[str]:
    bad: list[str] = []
    client, headers, body = prepare()

    # Warm: the first settle in a process seeds the chart of accounts and
    # opens the trading period, which are one-off and not budgeted.
    client.post("/api/pos/sales", json=body, headers=headers)

    N.update(wait=0, after=0, on=True)
    made = client.post("/api/pos/sales", json=body, headers=headers)
    N["on"] = False
    if made.status_code != 200:
        return [f"the till refused the sale, so nothing was measured: "
                f"{made.text[:200]}"]
    sale_id = made.json()["id"]

    ok = N["wait"] <= WAIT_BUDGET
    print(f"  {'ok  ' if ok else 'FAIL'} {N['wait']:4d} round trips the "
          f"counter waits for (budget {WAIT_BUDGET})")
    print(f"       {N['after']:4d} more after the reply, which is the ledger")
    if not ok:
        over = N["wait"] - WAIT_BUDGET
        bad.append(f"the counter waits for {N['wait']} round trips, budget "
                   f"{WAIT_BUDGET} - at 95ms each that is {over * 0.095:.1f}s "
                   f"more of a customer's time than it should be")
    if N["after"] == 0:
        bad.append("nothing at all happened after the reply, so the ledger "
                   "posting is either back on the request or not running")

    # ---- AND THE BOOKS ARE POSTED, which is the half that matters -----
    entry = books_for(sale_id)
    if entry is None:
        bad.append(
            f"sale {sale_id} settled and has NO journal entry. The posting "
            f"moved off the request, so nothing returns an error when it "
            f"stops happening - the sale looks perfect and the books are "
            f"simply not kept. Check `background.add_task` is still queued "
            f"and that `post_in_background` commits: `job_session` does not")
        return bad

    reference, shop, branch, lines, debit, credit = entry
    if not reference:
        bad.append(f"sale {sale_id} was posted with no reference")
    if shop is None:
        bad.append(
            f"the journal entry for sale {sale_id} belongs to NO pharmacy. A "
            f"background task does not inherit the tenant of the request that "
            f"queued it, so `post_in_background` must set it by hand - and a "
            f"row with no pharmacy is invisible to the tenant it is about")
    if branch is None:
        bad.append(
            f"the journal entry for sale {sale_id} belongs to NO branch, so "
            f"it appears in every branch's figures and reconciles against "
            f"none of them. `branch_scope.stamp` has nothing to write with "
            f"unless the task narrows the scope to the sale's own branch")
    if not lines:
        bad.append(f"the entry for sale {sale_id} has no journal lines")
    elif round(float(debit or 0), 2) != round(float(credit or 0), 2):
        bad.append(f"the entry for sale {sale_id} does not balance: "
                   f"{debit} debit against {credit} credit")
    else:
        print(f"  ok   posted as {reference}: {lines} lines, "
              f"{float(debit):.2f} debit = {float(credit):.2f} credit, "
              f"shop {shop}, branch {branch}")
    return bad


def report(bad: list[str]) -> int:
    print()
    if bad:
        print("FAIL the till and the books")
        for line in bad:
            print("       " + line)
        return 1
    print("ok   the counter does not wait for the books, and the books are "
          "kept")
    return 0


PLANTS = {
    # Each of these leaves the sale looking perfect.
    "the posting never queued, so the books are never kept": (
        "backend/app/routers/pos_router.py",
        "    background.add_task(posting.post_in_background, settled_id,\n"
        "                        settled_pharmacy, settled_branch, user.id)",
        "    pass  # not queued"),
    "the task running with no pharmacy in force": (
        "backend/app/services/posting.py",
        "        tenancy.set_current_pharmacy(pharmacy_id)",
        "        tenancy.set_current_pharmacy(None)"),
    # Back in front of the customer, which is the regression this exists for.
    "the books put back in front of the customer": (
        "backend/app/routers/pos_router.py",
        "    background.add_task(posting.post_in_background, settled_id,\n"
        "                        settled_pharmacy, settled_branch, user.id)",
        "    posting.post_sale(db, sale, user.id)\n    db.commit()"),
}

# TWO PLANTS WERE WRITTEN AND REMOVED, and what they taught is worth more than
# they were.
#
# ONE: "the task does not commit". It passed with `db.commit()` planted out,
# because `ledger.post` commits for itself - ledger.py:210, :323 and :353. The
# commit in `post_in_background` is belt-and-braces rather than the thing that
# saves it, and a plant removing it tests nothing. It stays, because the day
# `ledger.post` stops committing the task must not silently discard a posting;
# but it is not what this guard proves.
#
# TWO: "the task runs with no branch". It passed too, and the reason matters.
# Starlette runs a background task AFTER the response but inside the same
# context as the request, so the contextvars set while handling it - the
# pharmacy and the visible branches - are still in force. Setting them by hand
# in `post_in_background` is defensive, not load-bearing, and the plant could
# not make the entry lose its branch. The ASSERTIONS above stay: that the entry
# carries a pharmacy and a branch is what actually has to be true, and they
# would catch the day this moves to a real queue where the context is gone.
# The pharmacy plant still bites because setting it to None overrides what was
# inherited.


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
            env.pop("DATABASE_URL", None)     # the child makes its own copy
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
    if "--plant" in sys.argv:
        sys.exit(plant())
    try:
        sys.exit(report(faults()))
    except RuntimeError as exc:
        print(f"FAIL the till could not be measured: {exc}")
        sys.exit(1)
