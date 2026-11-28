# Staff, payroll, leave — and a stock take that knows which shelf

This release adds the part of running a pharmacy the software had nothing for
at all: the people it employs and what it pays them. The stock take screens
were rebuilt in the same release, because they had the same fault for the same
reason.

## Read this one first: your practising certificates

**Staff file → Needs attention** warns you sixty days before a practising
certificate expires, and tells you plainly when one already has.

This is the first thing on the list for a reason. A pharmacist on a lapsed
certificate may not dispense — and it is **the pharmacy** the regulator acts
against, not the individual. Certificates here run to the calendar year, so
every one of them expires on the same day. The risk was never one person
forgetting; it was the whole dispensary lapsing at once over a public holiday.

Put the expiry date on each person's record and you will not be caught by it.

## Who the pharmacy employs

**Staff file** is a new screen, and it is not the Staff screen you already
have. That one is about logins: who may sign in and as what. This one is about
employment — the contract, the certificate, the bank details, the next of kin.

The difference matters because **half the people a pharmacy pays never touch a
till.** The cleaner, the driver, the locum who came for a fortnight, the
attachment student. None of them had a record anywhere in this software, so
their contracts sat in a drawer and their salaries in somebody's spreadsheet.

Only a first and last name is required. Everything else can be filled in
later, because the alternative is that somebody who started this morning gets
no record at all until the file is complete.

## Payroll

**Payroll** works out a month's pay, lets you read it, correct it and work it
out again, and then asks for your password before anything is final.

A few things worth knowing about how it works:

**Salaries are never overwritten.** Setting a new one adds it with the date it
starts from and keeps the old one. So when you are asked in March why
February's payslip said what it said, the answer is on the record — and a
back-dated payroll is right without anybody having to remember to put the old
figure back first.

**Every payslip carries its own workings.** In words, one tap away: *"Taxed on
1,150.00: the gross of 1,200.00 less 50.00 pension."* Answering "why is mine
less than last month" is most of the job, and a payroll that cannot answer it
sends you to a spreadsheet.

**It tells you what the month costs you,** not just the gross. The cost is the
gross plus the pharmacy's own NSSA and pension, which is a tenth or more on
top of the figure your staff see. No payslip shows it and it is the figure you
plan around.

**Nobody is left off in silence.** Somebody with no salary on record is named
on the run with the reason, because being quietly missing off a payroll is how
a person finds out on pay day.

**A negative net stops the run.** If the recoveries against somebody come to
more than they earn, the payroll says so and refuses to be approved rather
than paying them nothing. A bank file would simply have dropped them.

## The PAYE tables are yours to enter

**Payroll → PAYE tables.** Enter the bands off ZIMRA's own circular, in the
rate-and-deduction form they are printed in, so you can check them line by
line against the paper.

They are not built into the software on purpose. ZIMRA publish them every year
and separately for USD and ZWG, and they have changed in every recent budget.
A figure compiled into the product would mean waiting for an update to pay
people correctly in January — and worse, a payroll in February quietly using
last year's bands. So **the payroll refuses to work out tax when the table for
that currency and period is missing**, and tells you exactly what to enter. A
payroll that is wrong and confident is worse than one that stops: nobody finds
out until an audit.

The AIDS levy sits on each table because it is charged **on the tax**, not on
income. Three per cent of somebody's tax and three per cent of their income
differ by a factor of thirty, and both produce a payslip that adds up.

## Salaries are not shown to everybody

Two separate permissions, deliberately:

- **Keep the staff file** — contracts, certificates, leave, next of kin.
- **See and run payroll** — salaries and payslips.

A manager who needs to renew a certificate or approve a day off does not need
to know the wage bill, and if finding a person required the payroll permission
then everybody would end up with the payroll permission. Where a salary is
withheld the screen says so, rather than leaving a blank that reads as an
employee nobody has got round to paying.

Approving a payroll asks for your password. It is the largest single payment
the pharmacy makes each month, and it should not rest on a session left open
on the dispensary counter.

## Leave

**Staff file → Leave.** Requests, and who answered them.

The list is ordered by **when the leave starts**, not by when it was asked
for. A request for next March can wait; one for Monday cannot — and a request
answered on Tuesday for a Monday has been refused in practice while everybody
involved still thinks it is open. Anything unanswered stays in **Needs
attention** until somebody decides.

Who approved it and any note they left is kept against the request. Leave is
the commonest source of a labour dispute in a small business, and *"she said I
could"* against *"I never agreed to that"* is unanswerable a month later
unless it was written down at the time.

Leave builds up month by month from the start date rather than being granted
in full on the first of January, because somebody who started in October has
not earned a month off by Christmas.

You set up the kinds of leave yourself — annual, sick, maternity, study,
compassionate — as this pharmacy actually grants them. The statutory minima
are a floor, not the answer, and your own contracts sit on top of them.

## Also: what to remit, and when

**Needs attention** chases the PAYE and NSSA you have withheld, by the tenth
of the following month.

These are two different deadlines and they are easy to confuse. Paying your
staff is a date they know. Remitting what was deducted from them is a date
only ZIMRA knows, it falls after pay day, and unless somebody set the money
aside it has already left the account by then. The notice says plainly that
the money was taken from the staff weeks ago — nobody is short except the
pharmacy, which owes the penalty on top.

It also chases contracts about to end and probations about to finish. A fixed
term that lapses without a decision **is** a decision, and usually not the one
anybody meant to take.

Every one of these notices goes to whoever holds the permission to act on it,
not to a named person — a pharmacy's payroll is done by whoever is in on
Friday, and naming one person means the notice stops when that person is on
leave, which is exactly when it matters. And each fact arrives once and
updates in place, rather than landing in the bell again every night until
nobody reads the bell at all.

# The stock take

## The count sheet is now the shelf you are counting

The sheet you printed was built from the product list rather than from the
count. Four complaints, one cause:

- It printed **the whole catalogue**, whatever you had chosen to count.
- It printed in **alphabetical order**, so counting it meant walking the shop
  back and forth instead of along one shelf.
- It printed **the figure the system thinks you have**, which is the one thing
  a count must not tell you beforehand.
- The **batches and their expiry dates were not on it**, so short-dated stock
  could only be found by picking every box up twice.

The sheet is now the scope you asked for, in **shelf order**, blind, with each
line's batches and dates beside it.

## Plan a count

**Count** now lets you choose what you are counting before you start: a
department, a shelf, the controlled cabinet, or anything not counted in the
last so-many days. It tells you how many lines that is before you commit, and
says the scope back to you in words — *"the Antibiotics department, shelf A3,
and nothing counted in the last 90 days."*

## What to count next

**Count → What to count next** is a new screen, and it is the one that was
missing.

Everything about counting was about the count in progress; nothing said which
shelves had been **missed**. So what happened — and nobody decided it, it is
just what happens when "do a stock take" is one button — is that the front
shop got counted every month because it is easy and well lit, and the back of
the dispensary had not been counted since the shop opened.

This lists the shop oldest-first, so the top of the list is what to count
next, and every row opens a count already scoped to it. Choosing what to count
is no longer a decision anybody has to make.

Three states, and the middle one is the dangerous one: **never counted** is
honest and sits at the top; **part counted** is the worst, because the
paperwork says that shelf was done and nobody walks back to a shelf that has
been signed off; and **counted**, with how long ago in words.

## Out-of-date stock is counted, not written off

When you count a line you can record how many of those units are expired. It
is part of the figure you counted, never a separate number beside it, and
recording it writes nothing off — it tells you what is on the shelf and what
of it cannot be sold.

## Counting something twice before you close

**Recounts.** Set a value in Settings and any line whose variance is worth
more than that has to be counted again before the take can close. It ships
switched off.

It **holds** the close rather than banning it: if you have counted it twice
and the shelf really is short, you can close anyway and the reason is kept on
the take. A wall just sends somebody looking for a way round it.

# Smaller things

- **A price you typed in by hand now survives every route onto the console.**
  Dispensing again, copying a script, opening a draft, a reversed claim, the
  worklist, a repeat — a hand-set price was being quietly dropped on some of
  these and kept on others.
- **Claims that came back paid but not matched** now have three screens to
  clear them: where the payment names a claim but the scheme, the currency or
  the membership disagrees. Each one shows the evidence and asks you, rather
  than guessing.
- **Claims aging** shows what is owed and for how long, in four buckets, with
  the figures exportable.
