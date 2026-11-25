---
name: dispense-path-waste
description: The specific avoidable round trips on POST /api/prescriptions/{rx}/dispense, with file:line.
metadata:
  type: project
---

Measured on a 1-line script. See [[round-trips-are-the-unit]] for the method.

**Duplicates (the same rows, same parameters, asked again).** 1 of 46 on the
cash path; 21 of 90 on the claimed path. Almost all of the claimed ones come
from `claim_switch.route()` being computed twice: once inside
`claim_switch.send` (`claim_switch.py:1515`) and again as `stayed` in
`claims_engine.submit_claim` (~line 613) when `send` returned None. The route
chain is 8 sequential reads — funders ×3, medical_aids, pharmacies, settings ×2
— and it is paid twice.

**Probes that can only come back empty**, because the row they look for was
created in the same transaction moments earlier:
- `prescriptions_router.py:1324` `SELECT claims WHERE sale_id=` — sent even
  when `body.claim` is absent, so every cash dispensing pays for it.
- `supply_facts.py:77` `SELECT waybills WHERE sale_id=` — once per dispensing
  row, i.e. per line.
- `dispense_attempts.py:118` `UPDATE dispense_attempts` — matches nothing
  unless a previous attempt was refused.

**Reads that depend on nothing and could be one statement or none:**
- `settings_router.py:327 get_value` ×3 — three single-key reads of `settings`.
- `branch_scope.py:334 the_only_branch` — same query up to 3× in a request.
- `auth.py:191 get_current_user` `SELECT users` — the tenant already comes from
  the token (`middleware_tenancy.py`), so this read gates the handler without
  being a data dependency of it.
- `helpers.py:85` — `next_number` probes the candidate after reading the max,
  a second serial read.

**The way out costs ten trips.** After `db.commit()` the sale is refreshed
(`prescriptions_router.py:1412`) and then serialised, and every relation lazy
loads: sale_items, prescription_items, prescriptions (a genuine 3-deep chain in
`models.py:2331-2333` for `rx_number`), users, sale_tenders, batch_allocations,
stock_batches, claims, patients, medical_aids.

**`claim_copy.for_sale` renders a 158KB PDF inside the request**, ~205ms of
CPU, for a document `_documents` only queues — `claim_documents.work` uploads
it later anyway.
