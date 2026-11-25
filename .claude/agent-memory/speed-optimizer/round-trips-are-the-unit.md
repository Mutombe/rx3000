---
name: round-trips-are-the-unit
description: In rx3000 the only performance number that matters is how many database round trips a request makes; local SQLite milliseconds are meaningless.
metadata:
  type: project
---

The app server and the Neon Postgres database are in different regions. One
round trip costs ~283ms measured against the live deployment; the queries
themselves are fast and indexed. So the figure for any endpoint is the COUNT
of statements + COMMITs + ROLLBACKs, never the local milliseconds.

**Why:** a 40-statement request is ~11s of pure wire time, and that is what
the counter feels. Optimising SQL or adding indexes changes nothing.

**How to apply:** measure with a `before_cursor_execute` listener plus a stack
walk that attributes each statement to the deepest frame under
`/rx3000/backend/app/`, and add the engine's `commit`/`rollback`/`begin`
events. See [[sqlite-hides-the-advisory-locks]] for what that method still
misses.

Measured counts (1 line, Postgres, blocking path only):

| endpoint | round trips |
|---|---|
| `POST /api/pos/sales` (settle) | 43 |
| `POST /api/prescriptions` (write the script) | 18 |
| `POST /api/prescriptions/{rx}/dispense` cash | 51 |
| `POST /api/prescriptions/{rx}/dispense` with a claim | 98 |
| `POST /api/dispensing/otc` | 23 |
| `GET /api/dispensary/worklist` | 12 |

Marginal cost per extra script line: +13 cash, +17 claimed. Nothing on the
dispense path is batched — each line re-locks its own product, re-reads it,
re-reads its batches, and flushes its own INSERTs one statement at a time.
