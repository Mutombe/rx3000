# The dispensary's price label is back on what it was printing

## What happened

1.8.18 changed the dispensary's price label from one sticker per medicine to a
single whole-script quote. The dispensary then stopped printing, so the price
label has been put back to exactly what it printed before — the same builder,
the same bytes, the same roll.

The whole-script quote is still in the build and still type-checked. It is not
wired to anything until the printing fault is settled, which is stated in the
source where somebody will find it rather than left to be discovered.

## And the print toast now names the printer

This is the change that should have been there all along, and the reason the
fault was hard to see.

The shell reports success when the **spooler accepts** a job. That is not the
same as paper coming out: a roll that is paused, offline, or routed to a
different device takes the bytes and says nothing at all. "Printed." asserts
something the app cannot know, and when nothing appears it leaves the dispenser
with no way to tell a missing label from a missing printer.

So it says **"Sent to _[printer]_."** The label sheet's own message has named
the printer for a while; the price and delivery labels did not, and those are
the two that go out of the dispensary.

If nothing comes off the roll, that name is the answer: it is either a printer
you did not expect, or the right one with a queue that is holding the job.

## Unchanged from 1.8.18

Not dispensed, the cash-up sheet, the rounding at the till and the dot-matrix
claim form all stand as they shipped.
