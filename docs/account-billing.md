# An account is a payer

## What was asked for

> there is a thing i'd call "Account Billing", when hospital and known people
> come to take things either medicine or OTC and then pay later, their account
> [here] will reflect how much they [owe] ... that account should have a name
> and if its a person, that person will be called an account holder, and
> whatever thay take will be paid at the till with whatever type of payment
> they have at the time they pay.

and then, on the workflow:

> all i know is that some of the things account people want may be in
> dispensary and somtimes they might be at the till, we need to consider their
> whole work flow, just like how we know the customer journey from dispensary,
> shortfalls, shortfalls+OTC, etc

## What is already here, and what it is actually worth

This was designed once and never finished. Six pieces exist:

| Piece | Where | State |
|---|---|---|
| `Sale.transferred_at`, `transferred_by_id` | `models.py` | the on-account flag |
| `POST /sales/{id}/transfer-to-account` | `pos_router.py:1853` | works, requires a patient |
| The "Put it on account" button | `SaleDetail.tsx:86` | shipped |
| Aged analysis | `reports/definitions.py:4155` | reads `transferred_at` |
| `HOW_PAID["account"]` | `pos_router.py:1523` | *"No tender is ever written for this: the pharmacy is owed"* |
| `METHOD_LABELS["account"] = "On account"` | `instruments.py:56` | a label for the ledger |

**And none of it has ever run.** Asked of production:

- **0 sales** anywhere are stored as `payment_method = "account"`.
- **0 sales** anywhere have `transferred_at` set. The endpoint has never fired.

So there is nothing to migrate and nothing to break — and equally, **the data
says nothing about what the pharmacy needs**, so this design rests on the
description above rather than on evidence. Worth saying plainly.

Three further findings that shape the work:

1. **A till cannot take "on account" at all.** There is no `account` instrument
   in `instruments.DEFAULTS` — the list is cash, ecocash, omari, innbucks,
   swipe, medical_aid, cod, delivery_fee, voucher, direct. `HOW_PAID` can
   *filter* for a state nothing can *produce*.
2. **The flag makes a debt less visible, not more.** `/api/pos/owed`
   (`pos_router.py:928`) filters `Sale.status == "part_paid"` and nothing else.
   A sale put on account stays `pending`, so it appears in **no** collection
   list — only in a report nobody opens daily. The one screen whose job is to
   say who to chase would not show it.
3. **The name `Account` is taken twice.** `models.py:4478` is the chart of
   accounts; `models.py:6298` `PatientAccount` is the patient's phone-number
   login for the mobile app. Neither is a credit account. The new model is
   **`CreditAccount`**, and that is not a style choice — reusing either name
   would be a genuine trap for the next reader.

One more, found in passing: `importers/carexpress_invoices.py:202` already
writes `payment_method="account"` for invoices flagged on-account in Care
Xpress's old system. The branch has never fired on real data, but it says
plainly that **the pharmacy already does this today, outside the product.**

### The one idea everything below follows from

> **An account is a payer. It is not a patient, and it is not a way of paying.**

A sale already records who received the goods. It has never recorded **who is
being billed**, because until now those were always the same person. A hospital
account is the case where they are not, and that single separation —
`patient_id` is who took it, `account_id` is who owes for it — is what makes
every journey below work without a special case.

"On account" is then not a payment method in any real sense. It is the absence
of one: the goods leave, no tender is written, and the money is collected later
by whatever means the payer has then. That is exactly what `HOW_PAID` already
says, and it is why no `account` instrument should ever be added to the
drawer — an instrument is a thing you count at cash-up, and this is the one
thing there is nothing to count.

### Decisions already taken

- **A limit warns; it does not block.** A refusal at the counter with the
  medicine in a bag and the patient in front of you gets worked around, and
  the pharmacy's own judgement about a hospital's credit is better than a
  number typed in once.
- **The till finds an account in the customer field it already has.** No second
  search box.
- **Opening an account is an Admin act; charging to one is a counter act.**
  Different people, different frequency, different risk.

---

## Phase 1 — The payer, and the till can say it

### 1. `CreditAccount`

New model, `TenantMixin` (a pharmacy's debtors are its own):

`name` (the account, e.g. *Parirenyatwa Group of Hospitals* or *Mr T. Moyo*),
`holder_patient_id` (nullable — set when the account **is** a person, which is
what "account holder" means), `account_number` (unique per pharmacy, generated
like every other reference here), `credit_limit` (nullable: null means no limit
rather than a limit of nothing), `terms_days`, `contact_name`, `contact_phone`,
`contact_email`, `notes`, `active`, `opened_by_id`, `opened_at`, `closed_at`.

**`closed_at` rather than a delete.** An account with history cannot be removed
without taking the history with it, and a closed account must still be
collectable.

### 2. `Sale.account_id`

One nullable column, indexed. Null is every sale that exists today, which is
why this migration cannot break anything.

**`patient_id` keeps its meaning exactly.** A hospital patient has both: the
patient who took the medicine and the account that pays. A walk-in account
purchase has only `account_id`. This is the whole of the data model change.

### 3. The till can settle on account

`_settle_payment` (`pos_router.py:251`) gains an `account` branch **before**
the general one, because the general one ends at `sale.status = "paid"`
(`:354`) and that is precisely wrong here: it would write the debt off at the
moment of creating it.

The branch writes **no tender**, sets `payment_method = "account"`, stamps
`transferred_at` and `account_id`, leaves the status `pending`, and still calls
`bill_the_stock` — the goods have gone either way, and stock is not waiting
for the money.

**No new status.** `pending` + `transferred_at` already means this, the aged
report already reads it, and a new status would need every report revisited.

### 4. The part-payment guard widens

`pos_router.py:166` and `:377` both refuse a part payment with
*"A balance has to be owed by somebody. Link the patient before taking a part
payment."* The rule is right and the test is too narrow: an account is
somebody. The condition becomes `patient_id or account_id`, and the wording
gains the second way to satisfy it.

### 5. Money owed shows account debt

`/api/pos/owed` filters `status == "part_paid"` only. It gains the on-account
case (`transferred_at` is not null), and each row says which account it is
against. This is the fix that stops Phase 1 from making things worse: without
it, "on account" is a hole a sale falls into.

**And the till's awaiting-payment list must stop asking for this money.** A
sale on account is not a customer about to pay; it is a debt with a due date.
`till.STILL_OWED` is `("pending", "part_paid")` and a transferred sale is
`pending`, so it would sit in both lists saying two different things.

---

## Phase 2 — The two counters

### 6. The till: the customer field finds an account

The field at `POS.tsx:3718` reads *"Link a patient (optional)…"*. It gains
accounts in the same list, visually distinguished, and selecting one sets the
payer. A person who is both a patient and an account holder appears once.

When an account is selected, **On account** becomes available as a way to
settle, showing the balance and the limit.

### 7. The dispensary: intent, not collection

The dispensary does not take money, so it does not put anything on an account.
What it does is **know**, earlier than anyone else, that this script is
Parirenyatwa's — and that knowledge is useless if it arrives at the till as a
guess.

So: the `agreedPay` intent row gains **On account**, and when the chosen
patient has a `CreditAccount` the dispensary says so without being asked. The
sale arrives at the till already carrying the payer, and the cashier confirms
rather than discovers.

This answers *"should the Account-new credit be done in the dispensary or just
the till?"* — **charging is a till act, identifying is a dispensary act**,
which is how every other part of this product already splits the two counters.

### 8. The limit warns, at both counters

At the point of charging, in words and not a number alone: what is already
owed, what this adds, and that it passes the limit. The act goes through. A
pharmacy that wants a hard stop has `active = false`.

### 9. Capabilities

- **`account.open`** — open, edit, set a limit, close. Default `admin, manager`.
- **`account.charge`** — put a sale on an account. Default
  `admin, manager, supervisor, pharmacist, cashier`.

`account.charge` joins `permissions.BOUNDED` with *"the value going onto the
account"*, so the same ceiling-and-allowance machinery that bounds a void
bounds this. A cashier may charge fifty dollars to an account and not five
thousand, with no new mechanism.

---

## Phase 3 — Collecting, which is what makes a hospital practical

### 10. One payment across many sales

A hospital does not pay a sale. It pays an amount against a statement, and the
pharmacy decides what it clears. Today Money owed collects one row at a time,
which for a month of ward issues is unusable.

`AccountPayment`: `account_id`, `amount`, `currency_code`, `amount_in_base`,
`instrument`, `reference`, `taken_by_id`, `shift_id`, `taken_at`, `notes`.
`AccountPaymentAllocation`: `payment_id`, `sale_id`, `amount`.

**Oldest first by default, and changeable before it is taken.** A payer who
says "this is for September" must be able to say so, or the pharmacy's books
and the hospital's stop agreeing and no one can tell why.

**The payment is a real tender in a real drawer.** It is money arriving at the
till on a day, counted at that day's cash-up, in whatever currency it came in —
the same `SaleTender` shape, the same `amount_in_base`, the same rate rules.
This is the part that must not be invented twice: a payment that does not reach
the cash office is a payment that does not exist.

A remainder stays on the account as credit rather than being forced onto a sale.

### 11. The statement

Per account: opening balance, what was taken and when, what has been paid,
closing balance, and the aged buckets. Printable through `document.ts`, which
already does letterhead, addressee, meta strip, columns, totals and a note.

The aged analysis report already exists and already reads `transferred_at`; it
gains the account as a grouping.

---

## Guards

Each with a `--plant` that passes only if the fault is caught, run in a fresh
subprocess with bytecode writing off, per `a-plant-needs-a-fresh-process` and
`a-plant-must-not-write-bytecode`.

1. **`qa/a-debt-is-owed-by-somebody.py`** — the headline. A sale put on account
   is not `paid`, writes no tender, appears in Money owed against the right
   account, and does **not** appear in the till's awaiting-payment list.
   **Plant: the `account` branch falls through to `status = "paid"`** — which
   is today's behaviour and looks entirely normal on screen.
2. **`qa/an-account-payment-reaches-the-cash-office.py`** — a payment against an
   account lands in the drawer in the currency it arrived in, with
   `amount_in_base` right, and clears the oldest sales first. Plant: the
   allocation written without a tender.
3. **`qa/a-limit-warns-and-does-not-block.py`** — charging past the limit
   succeeds and says so; a closed account refuses. Plant: the warning made a
   refusal.

Re-run rather than rewrite: `a-till-can-actually-take-the-money`,
`every-cancelled-sale-is-on-the-report`, `the-days-work-counts-only-what-counts`,
`a-migration-runs-on-postgres-too` (before and after `migrate.py`),
`a-report-never-prints-a-dash` and `dead-classes`.

## Verification

Dev API on 8177, dev UI `vite preview` over `frontend/dist` on 5180 (so every
front-end step needs a build first), `npx tsc --noEmit` from inside `frontend/`.
**Writes go to the demo tenant; Care Xpress stays read-only**, and the demo
tenant is seen by real prospects, so the account is a plausible hospital with
plausible names.

- **Phase 1.** Open an account, charge a sale to it: the sale is `pending` with
  `transferred_at` and `account_id` set, no tender exists, stock has moved, and
  the row is in Money owed and not in awaiting payment.
- **Phase 2.** Find the account in the till's customer field. Dispense to a
  patient whose account is set and watch the payer arrive at the till without
  being typed. Charge past the limit and read what it says.
- **Phase 3.** Take one payment covering three sales; check the cash office for
  that shift holds it in the right currency; check the statement and the aged
  buckets agree with the sales.

## The honest costs

- **A sale that is `pending` for ever is the failure mode.** The whole design
  rests on Money owed and the statement being looked at. Phase 1 fixing the
  `/owed` filter is therefore not optional polish — without it this feature
  creates invisible debt, which is worse than no feature.
- **A limit that only warns will be passed.** That is the decision taken, and
  the mitigation is that it is visible at the moment of charging and on the
  statement, not that it is enforced.
- **Two payers on one sale is not supported** and is deliberately out of scope:
  a scheme pays its part and the remainder goes to one account, not split
  across two. A hospital patient with medical aid is the case to watch.
- **Allocation is where books diverge.** Oldest-first is a default, not a
  truth, and the moment a payer disputes an allocation the pharmacy needs to
  see and change it. Hence changeable before it is taken, and recorded after.

## Not in this plan

- Interest, dunning letters, or credit scoring.
- Statements emailed on a schedule. Printed and handed over first; sending is a
  separate question with its own consent problem.
- A patient-facing view of what they owe in the mobile app. `PatientAccount` is
  the login and would be the route, but the question of showing somebody a debt
  on their phone is not a technical one.
- Writing off bad debt, which is a ledger act and belongs with the chart of
  accounts, not here.
