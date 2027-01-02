# 1.8.259

**The screen is measured against itself.** The dispensary console's top row
— Patient, Prescriber, Medicine — is what the counter points at when it
says something looks right: three fields of one height, sitting 3px inside
the card that holds them, on all four sides. Everything in this release is
that row applied somewhere it had not been, and two new guards hold the
rest of the product to it rather than to a number typed in a test.

## The bar along the foot of the console

Four controls at three heights: the delivery tick 19, the initials field
32, Hold 26, Finish 26 — inside a 38px bar, so **Finish stood 6px off the
top and bottom while the fields directly above it stood 3px off theirs**.
All four now take the one height that leaves the same 3px the reference
keeps, above, below and at the end of the row.

## The worklist's search box

Its rows ran to the panel's edge and the box stopped 36px short of them,
because the options button was sitting *outside* the frame and taking the
last of the row. The refresh was already inside. Both are inside now, side
by side, and the frame fills its row edge to edge.

## The cursor starts where the work starts

Reported more than once **with the fix already in place**, and the guard
was what broke it both times. The test was "is anything focused? then leave
it alone" — which is right for a dispenser mid-word and wrong for every
real way of arriving: click Dispensary in the rail and the focus is on the
link just clicked; press New script and it is on the button just pressed.
Both are focus, so both bailed, and the counter was asked to click into the
patient box on every single script.

A link is not a field and a button is not a field. Only somebody part-way
through typing into one of the console's own boxes is protected now, and
the cursor lands in the first empty field on both paths.

## Where a column starts

A table inside a card is pulled back out by the padding its own outer cells
carry, so the first column's text lands on the card's rail rather than
12px inside it. Right for months — and it named the table's wrapper, so
**any div between the card and the table cancelled it**, and several
screens have one: a div that carries a loading tint, a div that carries an
overflow. Neither is a box anybody can see.

Measured across twelve list screens: the same table carried `-12px` on
Debtor Accounts, Suppliers, Orders, Cash Book, Quotations, Will Call and
Dispensing History, and `0` on Patients, Scripts, Repeats and Till
Expenses. A twelve-pixel step in where a column begins, between screens
read one after another. One answer on all twelve now.

## Dispensary performance

The seven figures were laid out by wrapping, which fills a short last row
by **growing** what is on it — so the first row's columns began at 105,
487, 869 and 1251 and the second's at 105, 614 and 1124. Every row full,
no row lining up with the row above it. They are columns now: four across,
every row the same height.

And the page's filters stood at two heights — the month, the exports,
Targets, Refresh and both hour selects at 40, the six day chips and their
Export at 32. One height across all twenty-six.

## The sidebar, and every document that leaves the building

Also in this release, from the work before it.

**A rail name fits on one line.** Of 80 names, 44 were already one word, so
length was never the fault: `.nav-label` had no layout rule at all, and a
long name held its width and shoved the pin and the count off the end of
the row. The budget is smaller than it looks, too — every row carries a pin
at `opacity: 0` which is still 20px wide and in the flow, taking 36px off
every name whether anybody hovers it or not. Eleven names were cut to fit
what is left. One screen had been listed twice under two different names;
the supplier quote screen sat one section from the customer quote screen
under near-identical words.

**Every document is drawn in one palette.** `brand.py` has held one sampled
from the wordmark for months and eight generators were not using it. Not
one stray was a bad colour — every one was a near-miss of a tier that
already existed, which is why nobody saw it. The workbooks were worse:
all three declared their own near-black header, in three different
near-blacks, none of them ours. They carry the wordmark navy now.

## Guards

Four new ones, each catching its own plant: the console's edges and
heights, a list table's rail, a rail name's width, and a document's
palette. The first reads its reference off the screen rather than from a
number in the file, so the day the console's top row moves, everything
measured against it is required to move with it.
