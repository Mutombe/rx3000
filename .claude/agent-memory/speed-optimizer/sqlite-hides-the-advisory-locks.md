---
name: sqlite-hides-the-advisory-locks
description: concurrency.serialise is a free BEGIN IMMEDIATE on SQLite and a real round trip on Postgres, so a local measurement always undercounts.
metadata:
  type: project
---

`app/concurrency.py:39 serialise()` branches on the dialect. On SQLite it runs
`BEGIN IMMEDIATE` on the raw DBAPI connection, which `before_cursor_execute`
never sees. On Postgres it sends
`SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))` through the session —
one more round trip, every time.

**Why:** every local harness therefore reports a floor, not the production
count. It is the only dialect-conditional code in the app outside migrations.

**How to apply:** when counting round trips, monkeypatch
`concurrency.serialise` and add its call count to the statement count. Callers
on the hot paths: `prescriptions_router.py:702` (`dispense:{rx_id}`),
`helpers.py:71` (inside every `next_number`), `helpers.py:393` (`lock_product`
inside `consume_stock_fefo`, once per line).

The locks are `pg_advisory_xact_lock`, so they are held until the transaction
COMMITs — see [[the-claim-holds-the-sale-number-lock]].
