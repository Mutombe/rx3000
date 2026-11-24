"""Listing sales must not cost a query per row.

`/api/pos/sales?status=paid&limit=50` ran 266 queries to return 50 rows. On
SQLite that is invisible, which is why it survived: the whole list came back in
under two hundred milliseconds locally. Against a hosted Postgres at roughly
ninety milliseconds a round trip it is the better part of half a minute, and
the front shop's billing history simply appeared to hang.

The cause is worth stating because it is the trap in every ORM: eager loading
has to reach as deep as the *schema* does, not as deep as the query looks like
it needs. SaleOut carries the tenders, the lines, the claim and the patient;
SaleItemOut carries the batch allocations; AllocationOut carries the batch;
PatientOut carries the medical aid. Serialisation walks all of it, so every
level not named in the loader is a round trip per row.

This asserts a budget rather than an exact number — a legitimate change may add
a query, but a budget low enough that a reintroduced lazy load fails it
immediately rather than in production three weeks later.

AND TAKING THE MONEY, WHICH IS THE ONE A CASHIER WAITS ON.

THE ROUND-TRIP COST, AND A CORRECTION THAT MATTERS.

This file said 283ms, measured on 24 November 2026 by differencing
`/api/health` (no query, 240ms) against a failed login (exactly one query,
523ms) from OUTSIDE the server. **That was wrong.** Differencing two endpoints
carries the server's own CPU with it, and on a small instance the login path's
work was most of the gap.

Measured the same day from INSIDE the server - `GET /api/health?db_probe=N`,
which times `SELECT 1` with nothing between the two timestamps but the network
and Postgres parsing it - ten samples, three runs:

    ONE ROUND TRIP IS 95ms.

The ninety milliseconds this file opened with, and the comment in
`database.py`, were right all along.

It matters beyond the arithmetic. 283ms made the distance between the app and
the database look like the whole story, and it is not: at 95ms the causes are
the COUNT of round trips - 43 for a sale, up to 131 for a claimed dispensing -
and a shop-wide lock that used to be held across a sixty-second funder call.
Those are our code. The distance only multiplies them.

At 95ms `POST /api/pos/sales` sending 47 statements for a one-line cash sale
is not a detail, it is the complaint. Eleven of them were duplicates and
are gone:

    the freeze middleware asked twice, on every write request, and the
      answer is now one join held for ten seconds
    the response was assembled by seven lazy loads AFTER the sale was
      already paid for - see `_one_sale_fully`
    the trading period was read twice for one fact
    the chart of accounts was read and backfilled on every single sale

The budget below is what stops them coming back one at a time.
"""
import os
import pathlib
import sys

BACKEND = pathlib.Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import event                           # noqa: E402
from fastapi.testclient import TestClient              # noqa: E402
from app.database import engine                        # noqa: E402
from app.main import app                               # noqa: E402

# Per endpoint: the path, how many rows it should be asked for, and the most
# queries it may take. Deliberately generous — the point is the shape, not a
# golden number.
BUDGETS = [
    ("/api/pos/sales?status=paid&limit=50", 15),
    ("/api/pos/sales?status=pending&limit=20", 10),
    ("/api/pos/owed", 15),
    ("/api/dispensary/worklist", 15),
    ("/api/dispensing/will-call?limit=400", 15),
]

client = TestClient(app)
token = client.post("/api/auth/login",
                    json={"username": "admin", "password": "admin123"}).json()["access_token"]
headers = {"Authorization": f"Bearer {token}"}

count = {"n": 0}


def _waited_for() -> bool:
    """Whether this round trip happens before the counter gets its reply.

    The ledger posting runs on a background task; under the test client that
    runs inside the response, so the stack is what distinguishes the work
    somebody waits for from the work that follows it. See
    `qa/the-till-does-not-wait-for-the-books.py`.
    """
    import traceback

    return not any(f.name == "post_in_background"
                   for f in traceback.extract_stack())


@event.listens_for(engine, "before_cursor_execute")
def _tick(conn, cursor, statement, params, context, executemany):
    if _waited_for():
        count["n"] += 1


failures = []
for path, budget in BUDGETS:
    count["n"] = 0
    response = client.get(path, headers=headers)
    queries = count["n"]
    body = response.json() if response.status_code == 200 else None
    rows = len(body) if isinstance(body, list) else (
        len(body.get("items", [])) if isinstance(body, dict) else 0)
    ok = response.status_code == 200 and queries <= budget
    print(f"  {'ok  ' if ok else 'FAIL'} {queries:4} queries for {rows:4} rows "
          f"(budget {budget})  {path}")
    if not ok:
        failures.append(f"{path}: {queries} queries, budget {budget}")

# ---- AND THE SETTLE ITSELF ------------------------------------------------
#
# A budget, like the reads above, and generous: the point is that a lazy load
# or a second lookup cannot creep back in unnoticed. 36 statements at the time
# of writing, measured; 42 left room for a legitimate addition and still
# failed the moment a duplicate returned.
#
# NOW 30, AND COUNTING ONLY WHAT THE CASHIER WAITS FOR.
#
# The ledger posting moved off the request onto a background task - about
# eighteen round trips of chart, period, reference, entry, five journal lines
# and a balance check, which nobody should stand at a counter for. Measured
# after that: 24.
#
# The test client runs a background task as part of the response, so a plain
# counter still sees those eighteen and would have reported no change at all.
# `_waited_for` below asks the stack which side of the reply each one falls
# on. Without that split this budget would have stayed at 42 and quietly
# permitted the posting to be put back in front of the customer.
SETTLE_BUDGET = 30
#: Tables that must not be read twice in one settle. Each of these WAS, and
#: each cost about 95ms of a cashier's time for an answer already in hand.
AT_MOST_ONCE = ("trading_periods", "accounts")

sent: list[str] = []


@event.listens_for(engine, "before_cursor_execute")
def _which(conn, cursor, statement, params, context, executemany):
    one = " ".join(statement.split())
    if one[:6].upper() == "SELECT" and " FROM " in one:
        sent.append("SELECT " + one.split(" FROM ", 1)[1].split(" ")[0])


# A till cannot take money without a drawer somebody opened, which is the
# rule `one-drawer-one-count` exists to protect. So open one, rather than
# reaching past it.
if client.get("/api/shifts/current", headers=headers).json() in (None, {}):
    client.post("/api/shifts/open", json={"opening_float": 0.0},
                headers=headers)

line = client.get("/api/products?limit=60", headers=headers).json()
rows = line.get("items", line) if isinstance(line, dict) else line
pick = next((r for r in rows
             if (r.get("category") or "") == "front_shop"
             and (r.get("quantity_on_hand") or 0) > 20), None)
if pick is None:
    print("  --   no over-the-counter stock on this database, settle not timed")
else:
    body = {"items": [{"product_id": pick["id"], "quantity": 1}],
            "payment_method": "cash",
            "amount_tendered": float(pick.get("unit_price") or 1) + 50}
    # Warm: the first settle in a process seeds the chart of accounts and opens
    # the trading period, which are one-off costs and not what is budgeted.
    client.post("/api/pos/sales", json=body, headers=headers)
    count["n"] = 0
    sent.clear()
    made = client.post("/api/pos/sales", json=body, headers=headers)
    queries = count["n"]
    ok = made.status_code == 200 and queries <= SETTLE_BUDGET
    print(f"  {'ok  ' if ok else 'FAIL'} {queries:4} statements to take the "
          f"money (budget {SETTLE_BUDGET})  POST /api/pos/sales")
    if made.status_code != 200:
        failures.append(f"the settle was refused: {made.text[:160]}")
    elif queries > SETTLE_BUDGET:
        failures.append(f"POST /api/pos/sales: {queries} statements, budget "
                        f"{SETTLE_BUDGET} - at 95ms each that is "
                        f"{(queries - SETTLE_BUDGET) * 0.095:.1f}s more than "
                        f"it should be")
    for table in AT_MOST_ONCE:
        seen = sum(1 for q in sent if q == f"SELECT {table}")
        if seen > 1:
            failures.append(f"{table} was read {seen} times in one settle; "
                            f"one answer was already in hand")
        else:
            print(f"  ok   {table} read {seen}x")

print()
if failures:
    print(f"{len(failures)} over budget")
    for f in failures:
        print(f"  {f}")
    sys.exit(1)
print("listing rows does not cost a query per row")
