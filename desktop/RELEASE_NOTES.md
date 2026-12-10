# What is new

## A price you set by hand now stays set

Until now, changing a price in the dispensary fixed it for **one script**.
The next dispenser met the same wrong shelf price and changed it again, and
the catalogue never learned anything.

**Keep this price for good** is now ticked by default. Set a price, and the
catalogue carries it: every script after this one is priced at it, the change
is recorded against the medicine with your name on it, and nobody has to do
it a second time.

The tick is still there. A price rounded off for the person at the counter is
nobody else's business, so untick it and it stays on that one script — and the
sentence under the tick always says which of the two is about to happen.

## Or type what the whole line comes to

The dialog only ever took the price of **one**. What a counter agrees with the
person standing in front of them is usually the other number: *"the two of
them are twelve dollars."*

So there is a second box. Type **12.00** for a quantity of two and each
becomes **6.00** — the only per-unit price at which the line adds up to what
was agreed. Each box keeps the other two honest as you type, including the
margin.

It divides properly rather than to the nearest cent: ten dollars over three is
3.3333, and rounding that to 3.33 would quietly bill 9.99 for something
agreed at ten.

## The price can be changed while altering a script

**Alter a script** could correct the medicine, the quantity, the directions
and the days of supply — everything except the one figure a patient actually
queries. It now shows what the line is priced at, and **Change the price**
opens the same dialog the dispensary uses.

It is deliberately the same dialog and not a new field. A price costs your
code and leaves a record of who authorised it; altering a script is a
different permission. Changing one through the other would have been a way
round that rather than through it.

Where a script has already been dispensed the price is shown and cannot be
moved, and the modal says so — those prices are what it was dispensed at.
