# The till's history is a register

It showed the newest fifty sales and did not mention that there were any
others. On the pharmacy this was measured against there were 4,292 — so the
screen covered about two and a half hours of a trading day and looked like a
complete record of it. There was no count, no total, nothing beyond the fifty,
and no way to ask for a particular day or a particular kind of payment.

It is now a register. It says how many sales there are and what they came to,
it pages through all of them, and it can be narrowed to **today**,
**yesterday**, **the last seven days** or **the last thirty**, and to **cash**,
**card**, **mobile money**, **medical aid** or **points**. The total at the top
is the total of everything the filters have left in, not of the page you happen
to be looking at — so narrowing to today and cash answers how much cash came in
today.

Searching it reaches the invoice number, the customer's name and the script
number, which it always did, and now searches all of them rather than the fifty
in hand.

# "Taken" says when, in words

Every row read `1 Nov 2026, 09:46`. That is correct, it is the same nineteen
characters on every line, and it leaves the reader doing the arithmetic to
find where Friday ends and Monday begins.

The column now says **Today 09:46**, **Yesterday 16:02**, **Tue 11:04**, **Last
week, 25 Oct**, or the date for anything older. The time of day survives where
the time of day is the question — which shift, before or after the float was
counted, whether this is the sale the customer is standing there about. The
whole timestamp is still there on hover, because a word is easier to read and
harder to quote down a telephone.

# `cash_usd`

That is what the column headed **How** said, on every sale settled with a
recorded payment. It appeared on the till's history, on the shift screens, on
the teller's cash-up panel, and on printed receipts and slips.

Every payment records what it arrived on, and a pharmacy names those itself —
Cash (USD), Cash (ZiG), EcoCash, Omari, InnBucks, Swipe. The name was being
kept and never sent, so the screens printed the internal code instead and had
no way of knowing better. They are named now, everywhere money is described,
and the three places that each worked this out separately now ask the same
question in the same place.

A teller reconciling a drawer reads the wallet's name rather than a code, which
is the whole point of recording which wallet it was.

# A value a table could not fit is now one hover away

Data tables in RX5000 cut a value off rather than wrapping it, deliberately:
the alternative is cells growing into five-line towers and a list nobody can
read down. A cut is a promise that the rest is obtainable, and that promise was
only kept where somebody had remembered to make it by hand.

Measured on a 1366-wide laptop across 51 tables on 56 screens, **twenty-one
screens were cutting something off with no way to see the rest**, and three of
them were cutting a *link* in half — so the half you could click was the half
that happened to fall inside the column. A batch number, a scheme's full name,
a supplier's email address, a reason a batch was quarantined: all stopped
mid-word.

Every table in the product now shows that it has shortened something, and
hovering the cell gives the whole value. Nothing else changed about the
layouts — this is the safety net under them, and the columns themselves are the
next piece of work.

# One way of turning a page

There were four. The registers had numbered pages; the claims screens stepped
one page at a time with no way to reach the end of a list; a dispensing history
had buttons reading Newer and Older; and the page-size menus disagreed with
each other — one of them offered 250 rows a page against a server that will
only ever send 200, so it quietly gave you 200 and the figures beside it said
250.

Every list in the product now pages the same way, with numbered pages and the
first and last of them one press away. The oldest sale in a 172-page register
was 171 presses away and is now one.

# A list that is still loading now looks like the list

The grey placeholder rows that stand in for a list while it loads were being
drawn at one flat width per column, which is right for the shape of the table
and wrong for every cell in it: a quantity was ghosted as wide as a medicine
name, a total was ghosted at the left-hand end of a right-aligned column and
then jumped across it when the figure arrived, and a cell that really holds two
lines was ghosted as one, so the whole table lifted at the moment its data
landed.

Each column now says what kind of thing it holds, and the placeholder is drawn
from that. The rows that arrive land where the grey ones were.

# At the counter

The register's own heading says what it is and how many sales are in it, the
filters and the search sit on one rail across the top of it, and there is room
under the last row — the page control used to sit on the very last pixel of the
window.
