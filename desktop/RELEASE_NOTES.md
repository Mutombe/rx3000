# What is new

## The controlled register is a page per dangerous drug

The book in a dispensary is headed **Name of Drug**, and every line under
it is that one substance — what came in, what went out, and the running
stock on hand. This screen was a single list of every controlled movement
in date order, across two different schedules at once.

Now it opens on **the drugs**, and pressing one opens that drug's page.

- **Dangerous drugs only.** Schedule 6 is DD, the Dangerous Drugs Act the
  category is named for. Schedule 5 is PP10, the Tenth Schedule — also a
  statutory record, and a *different* one. Pregabalin and tramadol were
  sitting in what a pharmacist calls the DD register. PP10 is still there,
  one choice away in the schedule picker.
- **Every addition and every deduction.** A delivery is a line on the page
  just as a hand-over is, and **a line that brought stock in is tinted and
  carries a green bar** — the screen's version of the book's two columns.
- **A drug held and never dispensed still has a page**, showing no
  entries. Leaving it out would make the register look like the shelf.

> **Worth knowing before you open it:** at Chinamano the DD register will
> read **empty**. Seventeen schedule-6 medicines are stocked and none has
> ever been dispensed. The entries that used to fill this screen were all
> schedule 5, and they are under PP10 now.

## The claim form carries the pharmacy's number

The **PHARMACY No.** box has been on the printed claim form all along, and
it has been printing **blank** — it read a stationery setting nobody had
filled in, while the pharmacy's AHFoZ number sat under another name and
every live claim was filed under it.

It now reads the same number the claim itself uses, so the paper and the
wire cannot disagree. Both the PDF and the dot-matrix print carry it.

## Loading looks like loading again

Several screens were drawing a **grid of lines and boxes** while they
waited — Staff, the People list, Quotations, Leave, Payroll, the claim
screens, the Command Centre and the dispensary shortlist among them.

The cause was one mistake made eleven times: a skeleton that brings its
own `table` or `tbody` was being placed inside one, which is invalid
markup, and a browser draws anonymous table boxes around it rather than
refusing. There was no rows-only skeleton to reach for, so people reached
for a wrong one. There is now.

Where the content was never a table — figure tiles, lists — those now use
the right shape, and the tiles draw their **real labels** at once so only
the figures pulse.
