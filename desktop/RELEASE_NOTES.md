# 1.8.241

## A price change smaller than fifteen cents was thrown away in silence

"The system will not let us change the price" came from every branch, on
nifedipine and on doxycycline, and it looked like a permissions fault for a
day. It was arithmetic.

The check that decides whether a typed price is worth sending compared the
**per-unit** price and ignored anything under half a cent. The counter does not
type a unit price — they type what the line comes to, and the cell shows two
decimals of it. On a 30-tablet line, half a cent a unit is **fifteen cents on
the line**.

So $2.88 typed up to $3.00 vanished. So did $2.91 to $3.00. Not refused — the
cell simply closed, the old figure came back, no code was ever asked for and
nothing was said. Any change the cell can show a difference in is now sent.

## The till on a small screen

On a short laptop panel the search results were sliced through the middle of the
fourth product, the payment panel sat on top of the remains, and there was no
scrollbar anywhere to reach the rest.

Nothing had overflowed. The two columns stack on a narrow screen, but the layout
went on holding the page to one screenful — and a box made shorter than its
contents does not spill, it crushes what is inside it.

The till now releases that hold on any screen too narrow **or too short** to
carry it, and becomes an ordinary page: everything at its natural height, one
scrollbar, nothing clipped. A counter PC is unchanged.

## Transfers can be written without sending them

A goods receipt has always been a draft until somebody signs it off. A branch
transfer was sent the moment the first line was typed — the stock left the shelf
on screen while the van was still in the yard, and there was no way to compose
one.

There is now **Keep as a draft** beside Send it, and closing the dialog keeps the
work rather than throwing it away. Your drafts are listed above the queues, with
**Carry on**, **Send it** and **Delete** on each. Nothing leaves a shelf until
it is sent, nobody is asked to approve a draft, and only the person who wrote one
can see it.

## A delivery you will not finish can be thrown away

Receive Stock already kept your work as you typed it. What it never had was a way
to be rid of an abandoned delivery — only its lines, one at a time — so the list
grew a tail of half-keyed ones with no way to tell unfinished from forgotten.
Draft deliveries now carry a Delete. Anything already signed off does not: that is
the record of what arrived, and it is corrected line by line.

## Kwekwe prints its own address

Till receipts, dispensing labels and free-type labels at Kwekwe were carrying head
office's address and another branch's telephone number, because the branch's own
details had never been filled in. They are there now.
