# 1.8.239

## The products page never asked what was on the shelf

A delivery of 424 lines went onto the Kwekwe shelf, and the screen that
exists to show it said nothing had arrived. Every row read **0**.

The stock was there the whole time. The browse list — the one the products
page actually calls — worked out which branch the reader belonged to, used it
to filter the search and to find their hidden products, and then never asked
how much of anything was in that branch. The figure is not a database column,
so nothing complained: it simply came back empty and the screen drew nought.

Its twin, the list behind the dispensary search, has reported that figure for
months. The comment explaining why sits four lines above the endpoint that was
not doing it, and describes the day somebody read "0 on hand" over 287,935
units and ordered more of what was already on the shelf. **One of two was
fixed and the other was not**, and nothing in between would ever have said so.

Both figures are reported now — what can be handed over, and what is present
but cannot go out yet. Reporting only the first is the other way a full shelf
reads as an empty one.

## Correcting a delivery line left the goods behind

Found while proving the first fix, and older than it.

Taking a mis-keyed line off a delivery wrote the reversal, took the total
down, and **left the stock on the shelf**. It only ever removed the goods when
the line recorded which batch it had filled, and that was not being written at
all. So the branch held goods no paperwork accounted for, its total and the
group total disagreed, and nothing on any screen looked wrong.

Any counter correcting an older delivery hit this. The goods come off now
whether or not the line knows where they went — newest batch first, since
they were booked in moments ago and taking them off the oldest would age the
shelf by consuming stock that has been there for months. Where the shelf holds
less than the line claims, it says so in the log instead of quietly rounding
the difference away.

Thirty products at one branch had drifted, 2,496 units in all.

## Two downloads that looked like two words

A delivery offers its receival note and its goods received voucher. Both were
drawn as plain text beside the one solid button in the row, so nobody could
tell that two of the three things in front of them were pressable — and a
stray dot sat in front of the group.

The dot and the flat text were the same fault. A row of buttons in a table
cell was being flattened into a line of prose, which took away its layout and
then put a separator in front of it, the way a cell carrying two sentences
gets one.

Both are fixed, and so is the wrapper that caused the next problem: the column
sizes itself by counting buttons that follow buttons, which a wrapper hides,
so three controls were squeezed into room for one and "Carry on" wrapped onto
its own line — every draft row taller than the row above it. The controls are
the cell's own children now, the column sizes itself for them, and the two
downloads are drawn as what they are.
