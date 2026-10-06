"""A list costs a handful of queries, not a query per row.

WHAT WENT WRONG

Two claims screens were slow enough to be complained about, and both for the
same reason.

The unpaid scripts list cost **665 queries for 442 rows**. `Sale.rx_number` is
derived rather than stored — one sale can settle more than one script, so a
column would have to pick one and be quietly wrong about the rest — and it
walks `items → prescription_item → prescription`. Its own docstring says the
caller should eager load. This one did not, so 442 claims cost 442 queries on
sale_items and 110 each on prescriptions and prescription_items: 1.24 seconds
of a 1.65 second screen spent asking the same question four hundred times.

The before-sending list cost **353 queries for 50 claims**. `check` reads the
patient, the scheme and the sale behind each claim with `db.get`, which is the
right way to write one rule — and three queries per claim over a batch.

AND THE FIX FOR THE SECOND ONE WAS WRONG THE FIRST TIME, which is worth
recording. `db.get` consults the session's identity map before the database,
so loading the same rows in bulk first makes those lookups free. But the
identity map holds WEAK references: loading the rows and discarding the list
leaves nothing holding them, Python collects them, and the map is empty again
before the loop reaches it. Measured exactly that way — 353 queries before and
353 after, plus three more for the priming that achieved nothing. The caller
has to hold what it loaded.

WHAT THIS CHECKS

Every list service, run against the dev database, costs fewer queries than it
returns rows. Counted at the driver, so a lazy load nobody wrote on purpose is
caught the same as one somebody did.

Run: python qa/a-list-does-not-ask-per-row.py [--plant]
"""
from __future__ import annotations

import collections
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import event                                   # noqa: E402

from app.database import SessionLocal                          # noqa: E402
from app import tenancy                                        # noqa: E402
from app.models import Claim                                   # noqa: E402
from app.services import (claim_matching, claim_recon_sheet,    # noqa: E402
                          claim_rules)

#: How many queries a list may cost per row it returns.
#:
#: Not one: a list legitimately asks a few questions about the whole set — the
#: payments against it, the schemes, what has been chased. It is asking one
#: question PER ROW that turns a screen into a minute.
PER_ROW = 0.5

#: Below this many rows the ratio means nothing, because the fixed questions
#: dominate.
WORTH_COUNTING = 20


def _count(db, run):
    """Run something and count what it asked the database."""
    seen = collections.Counter()

    @event.listens_for(db.get_bind(), "before_cursor_execute")
    def _watch(conn, cur, statement, params, ctx, many):        # noqa: ANN001
        table = re.search(r"FROM\s+([a-z_]+)", statement, re.I)
        seen[table.group(1) if table else "?"] += 1

    try:
        started = time.time()
        rows = run()
        return rows, sum(seen.values()), seen, time.time() - started
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", _watch)


def main() -> int:
    plant = "--plant" in sys.argv
    db = SessionLocal()
    faults = []

    with tenancy.unscoped():
        claims = (db.query(Claim).filter(Claim.status == "submitted")
                  .limit(50).all())

        def unpaid():
            return claim_recon_sheet.unpaid(db, days=400)

        def before_sending():
            if plant:
                # THE FAULT: priming the identity map and dropping what it
                # loaded, so the rows are collected and every lookup goes to
                # the database anyway. This is the shape that measured
                # identical before and after.
                original = claim_rules._prime
                claim_rules._prime = lambda d, c: (original(d, c) and None)
                try:
                    claim_rules.check_many(db, claims)
                finally:
                    claim_rules._prime = original
            else:
                claim_rules.check_many(db, claims)
            return claims

        def waiting():
            return claim_matching.queue(db, days=400, limit=200)["lines"]

        for name, run in (("the unpaid scripts list", unpaid),
                          ("the before sending list", before_sending),
                          ("the payments waiting to match", waiting)):
            rows, queries, by_table, took = _count(db, run)
            count = len(rows) if hasattr(rows, "__len__") else 0
            if count < WORTH_COUNTING:
                continue
            ratio = queries / count
            if ratio > PER_ROW:
                worst = ", ".join(f"{t} x{n}" for t, n
                                  in by_table.most_common(3))
                faults.append(
                    f"{name}: {queries} queries for {count} rows "
                    f"({ratio:.1f} per row, {took:.2f}s). Something is being "
                    f"asked once per row — {worst}. A list that asks per row "
                    f"is a screen that gets slower as the pharmacy gets "
                    f"busier, which is the opposite of how it should behave")

    if plant:
        if faults:
            print("ok  planted fault caught: a primed cache whose rows were "
                  "dropped, so every lookup went to the database anyway")
            return 0
        print("FAIL  a query per row went unreported")
        return 1

    if not faults:
        print(f"ok  every list costs fewer than {PER_ROW} queries per row it "
              f"returns")
        return 0

    print(f"\nFAIL  {len(faults)} list(s) asking per row\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
