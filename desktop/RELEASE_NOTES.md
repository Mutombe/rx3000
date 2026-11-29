# Payslips, a bank file, and a cash-up slip from the shift list

Last release built a payroll that works the tax out correctly. This one adds
the two things a payroll is actually *for*: **a payslip to hand the employee,
and a file to give the bank.** Until now the figures were right and stayed on
the screen.

## A payslip for each person

**Payroll → open a run → the printer beside any row.** One sheet, on your
letterhead, with the earnings on the left and the deductions on the right.
There is a **Print all payslips** button in the header for the whole run.

The sheet says in plain words what was taxed and why:

> Taxed on USD 1,250.00 — the gross of USD 1,300.00 less USD 50.00 pension,
> which is deductible. NSSA is not deductible and has not been taken off
> before tax.

That sentence is on the payslip because it is the question every employee
asks, and the one a spreadsheet payslip never answers. It also states what the
pharmacy paid on top — the employer's NSSA and pension — and says those are
**not** deductions and **not** part of the net.

A payslip is a **copy as at the day it was issued.** If somebody changes bank
in April, March's payslip still says what March's payslip said. Reprint one in
a year's time and it comes out identical.

## A file for the bank

**Bank file**, in the header of any run that has been approved.

It is a CSV with the six fields every bank here asks for — account name,
account number, bank, amount, currency, reference — which you paste into
whichever template your bank gave you. **It is deliberately not any one bank's
own layout.** Every bank in Zimbabwe wants something different, several want a
fixed-width file generated from their own portal, and a file labelled with a
bank's name that the bank then rejects is worse than no file.

The reference on each line is what the *employee* sees on their statement:
their employee number and the month, not an internal run number.

### The part that matters most

**Anybody with no bank account on record is named in the file, not skipped.**

This is the failure the whole feature is built around. A transfer list that
quietly leaves somebody out is accepted by the bank, totals up plausibly, and
one person is simply not paid — and nobody finds out until pay day. So:

1. The screen warns you **before** you ask for the file, and names them, and
   each name is a link straight to their record.
2. They are written into the file itself, commented, at the foot.
3. The downloaded file is **named** `…-1-UNPAID.csv`, so it cannot be opened
   without noticing.

And the transfer pays **the account on the person's record now**, not the one
copied onto the payslip when the run was built. So if somebody's account was
missing at the time, you add it to their record and take the file again — you
do not have to reopen an approved payroll.

## The cash-up slip, from the list of shifts

**Cash office → any closed shift → the printer button in its row.**

The cash-up slip could already be printed, but only for the shift you had just
closed. Reprinting last Tuesday's meant finding another way round. It is now
beside the Z read on every closed shift in the history.

## Smaller things

- **Editing a staff record now changes only what you changed.** It previously
  wrote every field back, so saving a bank account could blank the practising
  certificate expiry on the same record. If you have edited anybody since the
  last release, it is worth checking their **Needs attention** entries.
- The summary strip on a payslip is headed **Summary** rather than *Ageing* —
  a word about overdue debts, on a document where nothing is overdue.
- The shift history table now scrolls inside its card on a narrow window
  instead of running past the edge of it.
