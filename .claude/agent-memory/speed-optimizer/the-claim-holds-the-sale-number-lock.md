---
name: the-claim-holds-the-sale-number-lock
description: A claimed dispensing waits on NH263 while still holding the per-pharmacy sale-number lock and the product lock, so one slow funder queues every other sale in the shop.
metadata:
  type: project
---

`_dispense` takes the sale number at `prescriptions_router.py:922`, which takes
`pg_advisory_xact_lock("{pharmacy}:number:sales:sale_number:INV")`, and
`consume_stock_fefo` takes `pg_advisory_xact_lock("{pharmacy}:product:{id}")`
per line. Both are transaction-scoped. The `db.commit()` is at
`prescriptions_router.py:1411` — AFTER the claim block at ~1240.

So the outbound NH263 calls happen inside that transaction, holding both locks:
- `claim_switch.beneficiary` → `adapter.eligibility` → `nexus_member` lookup
- `adapter.claim` → `nexus.call` → the claim POST
- conditionally `fund_discovery.ask_the_funder` when `route_in` finds no fund

Each has a 60s timeout (`gateway.SWITCH_TIMEOUT_SECONDS`, `nexus.CALL_TIMEOUT`),
and they are serial.

**Why:** this is head-of-line blocking per pharmacy. While one claim waits on
the funder, no other sale in that shop can take an INV number, and nobody can
sell or dispense the same medicine. It is the mechanism behind "sale delays and
slow execution and dispensing posts".

**How to apply:** any fix has to move the funder call out of the transaction
(commit the dispensing first, claim after) or take the number without a
transaction-scoped lock. Do not treat it as a query-tuning problem.
