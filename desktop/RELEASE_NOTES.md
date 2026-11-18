# The day's work, in figures you can defend

## What today came to, on the dispensary performance screen

A new band at the top of the screen, defaulting to **today**, with chips for
yesterday, the last 7 or 30 days, this month, or a pair of dates you choose.
It answers the question the people doing the work actually ask:

- **Taken at the till** — money handed over, net of change, with what was
  invoiced and what is still to collect beside it.
- **Medical aids allowed** — what the schemes agreed to pay.
- **Shortfalls** — what patients owed on top of their scheme.
- **Customers served**, split into named patients and walk-ins.
- **Scripts dispensed** and items that went out.
- **Dispensary / front shop**.

**Export** gives the same figures as a PDF, spreadsheet or CSV, each line with
a sentence saying what it means — because these get questioned at a handover,
and that is the moment they have to be arguable.

## Two figures on that screen were wrong

**A refused claim was counted as income.** The month's claim figure summed
what was *asked for*, across every claim, whatever the scheme had said back.
On one real day that is fifteen claims counted where ten were answered and
five were refused outright — and the refused ones carried the larger amounts.
Now only **approved** and **partial** claims put money in the figure, and the
refused and still-waiting ones are counted as exactly that and said out loud
rather than folded in or quietly dropped.

**A credit note was counted as a sale.** The day's money excluded voided sales
and not credited ones, while every other screen in the product excludes both.
No credit notes exist in the data yet, so no past report moves — this was a
wrong figure waiting for the first refund.

A script that was never handed over has never been in these counts: a script
is counted from the dispensing, and there is no dispensing without one.

## The authorisation prompt no longer lists your colleagues

It drew **"Who is approving this?"** over a list of staff on every prompt —
and the code typed underneath it already answers that question, which is the
whole point of a code. It was also a list of the wrong people: everyone whose
*role* may approve, which at a counter is mostly colleagues who are not in the
building.

Type your code and it names you. Nothing else is asked.

**What this removes:** the name list on the code path, and with it the extra
tap. It is still there when authorising with a **password**, because a
password identifies nobody by itself. A second person is still required where
a second person was always required.

## A dropdown is as wide as the names in it

The prescriber picker in the dispensing dialog took its width from the box
that opened it — a narrow box, so a narrow list, with every name cut off and
the practice number under it cut off too. Dropdowns now grow to fit what is in
them and stop at the edge of the window. This applies everywhere, not just
there.

## The demonstration pharmacy has invented staff

Its roster was seeded with real names off a client's invoices, so anyone being
shown the software was reading another pharmacy's staff list. The seed now
plants made-up people, with the same shape of workload — two people carrying
most of the counter — because that part is about how a counter works and not
about who was standing at it.
