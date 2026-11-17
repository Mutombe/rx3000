# The month end screen, and eight figures that would not fit

## The branch scorecard was squeezing half its figures into a smear

Each shop's card carries eight figures, and all eight were being forced into
one row of a card a third of the page wide: about forty-five pixels each.
"Medical aid" wrapped onto three lines, "Stock at cost" printed "$20:" and gave
up, and only the first two of the eight could actually be read.

They wrap now, two across, and every figure is whole. The rule to do it was
already written and had been quietly overruled by another one for as long as
both have existed.

## And the month end screen had a dropdown lying across it

The measure picker was drawing itself across the entire width of the card with
its arrow stranded at the far right edge, the group's figure box underneath it,
and "Work out the split" sitting on top of the two. The same fault had been
found and fixed once before on the filter bars; the month end screen uses a
different rail and never got the fix. It does now, and so does every other rail
in the product.

The file picker on that screen was the browser's own grey "No file chosen"
button - the one control of its kind left anywhere in the product. It is now
the same file field as everywhere else: it says what it accepts, it takes a
file dropped onto it, and it shows what it read.

The table under it put "Not set · graded on $40,000" in a single cell one of
eight, so every cell truncated and the table grew a scrollbar. It reads over
two lines now, the same shape as the cells that do have a figure.

Small things: the month is written "December 2026" rather than "2026-12",
wherever it appears. And the date box on the expenses form was a native
calendar, which this product does not allow anywhere.

# Figures that stay in their own box, and charts that tell the truth

## The performance cards were a mess, and it was one mistake repeated

A standing sentence was being drawn as if it were a figure: "Nothing has been
set for this month yet, so every shop is being graded against the pharmacy's
own figure" rendered in huge bold type inside a quarter-width column, forty
words wrapped over eleven lines and clipped at both edges, in a card twice the
height of the two beside it. Four cards did it.

A sentence now sits under the figures at reading size, across the whole card,
where a sentence belongs. Only figures go in the figure tiles.

Underneath that, two layout faults. A figure could spill out of its own cell
and draw over its neighbour, so "$18,950.31" and "89" read as one impossible
number. And the strip decided how many columns to use by measuring the WINDOW,
when what matters is the card: a card in a three-up grid is about 500px wide on
the largest monitor, and four money figures have never fitted across it. Two
columns inside a performance card now, always, so four tiles make a square and
everything lines up with everything else.

## The charts on the exported PDFs were drawing things that were not there

Nothing about the numbers was wrong. The pictures were.

The pie was a tilted disc with a wall under it. Tilting a disc squashes it, so
a slice stopped covering the share it stood for, and the wall belonged to
whichever slice happened to be nearest the reader. Three branches on exactly a
third each drew as three visibly different wedges, above three labels that all
read "33%". The shading was also on the wrong side of the disc, which is where
those dark wedges in the rim came from. It is now a single bar split into its
parts - length is the one thing people read accurately.

The columns had a lit top drawn six points above the value they marked, so
every column overstated itself and the tallest overstated itself most. They are
flat now, rounded at the top and square on the axis they are measured from.

And three equal shares printed "33%, 33%, 33%", which adds to 99. Shares are
now apportioned so they always come to a hundred.

A chart of parts that are all the same size is no longer drawn at all. An equal
split is what a target NOBODY HAS SET looks like, and drawing it reads as a
finding about the business rather than a gap in the paperwork.

# The whole script on the keyboard, and the month end on a screen

## A script and a basket can now be finished without the mouse

The cursor arrived in the patient box on its own and after that every single
step was a click: picking the patient out of the matches, picking the
prescriber, picking the medicine, opening the quantity, opening Pay and
dispense. Forty scripts a morning is several hundred moves between the
keyboard and the mouse for nothing.

The arrows now walk every match list on both screens and Enter takes the one
under the cursor. Picking a patient moves to the prescriber, picking a
prescriber moves to the medicine, and a medicine opens on its quantity - the
quantity, not the directions, because the quantity is where a short supply
happens and the directions are usually already right. Enter walks the line
from there, and the last cell hands the cursor back to the medicine box. So an
Enter on an empty medicine box is the end of the script: it opens Pay and
dispense, or goes to whatever is still unanswered. Hold Enter down from the
patient field and the whole capture walks itself, stopping only at a real
question.

The till works the same way. One list under the scan box holds the scripts
waiting and the products found; the arrows walk it and Enter takes one. An
Enter on an empty box with something in the basket takes the money.

Two things it deliberately will not do. Enter never walks into the unit price
or the line total, because changing a price asks for an authorisation code and
nobody should be asked for one because they held a key down - the pencil and
Tab still reach them. And a pack read by a SCANNER leaves the cursor in the
scan box, because a scanner types into whatever is focused; only a row picked
by hand opens its quantity.

## The month end, which was seven numbers for the whole group

A target was one figure for the pharmacy, rewritten in place. That grades the
smallest shop against the largest shop's number, and setting December's target
destroyed the record of what November's was.

Targets are now set per shop per month. Head office types the group's figure
and it is shared out by what each shop actually took over the three months
before - a proposal, in a form, with every figure typed over, marked as shared
or typed so a later reader can tell which. A rate is not divided: a 50% margin
is the same promise at every counter. A shop with no trade behind it is asked
for an equal slice rather than nothing. Last month can be carried into this
one in a click, which is the commonest month end there is.

## What patients asked for and did not get

Every repeat requested through the app that did not become a supply, with what
it was worth. Kept apart by reason, because only one of the three is anybody's
to fix: nobody answered, the pharmacy said no, the patient changed their mind.
Beside it, how long people wait - asked to answered, and asked to the medicine
actually in their hands, as the usual wait rather than the average, because one
long weekend drags a mean past two days.

## Expenses, and what they come to against the till

An expense can be recorded against an account, from petty cash, the bank, a
card, mobile money or on credit, and it posts itself. The tracker reads the
JOURNAL rather than this form, so a pharmacy whose bookkeeper already posts
salaries properly is not told it spends nothing on salaries.

## What the drawers are out by

The dashboard carried a cash-up accuracy percentage, which answers "are they
careful" and does not answer "how much money is unaccounted for". It now says
both, and over and short are never netted: forty over at one till and forty
short at another is two mistakes worth eighty dollars, not a shop that
balanced.

## Purchases now count what actually arrived

Stock from the hub was invisible. A branch supplied from 52 Chinamano showed a
purchases figure near nought beside a shelf that was visibly filling up.
Transfers in are now counted at the shop that received them, valued at cost
and dated by when they arrived - and never at group level, because nothing is
bought when the group moves its own stock. Supplier invoices with no goods
receipt behind them are counted too, and ones a receipt already covers are
not, which would have doubled every ordinary delivery.

## Months from before this software

September and October can be loaded from the old system's export. They are
their own kind of record and never sales: invented sale rows would reach the
VAT return, the fiscal day, the debtors' ledger and every audit trail, and no
later reader could tell them from the real ones. A figure the file did not
give stays missing and says so, because a blank cell reads as nought to every
pair of eyes and to every SUM written under it.

Six new exports, as Excel, CSV or PDF: branch targets, patient requests,
request turnaround, expenses against sales, cash-up variance and the historic
months.

# Every tracker in one place, and every one of them leaves as a file

## Performance

Four screens already measured this pharmacy and they lived four unrelated
places: the dispensary's own month under Dispensing, stock performance under
Stock, the branch scorecard off in the group section, and movement by branch
behind a chart on a page of its own. Somebody asked how the business was doing
opened a sidebar and guessed.

They are now all on one page, under Insight. Each card says what it measures,
shows its headline figures so the page is worth opening by itself, and carries
the way in and the way out side by side. The four screens are unchanged and
are what the cards open into.

Where a tracker has nothing to measure it says so in words. A pharmacy with
one branch has no branch comparison to make, and "0 branches" would read as a
measurement of something.

## And three of the four could not be exported at all

The figures that go in front of a board, a bank or an accountant were being
retyped out of a screen once a month, because only stock performance had an
export. All four do now, as Excel, CSV or PDF, and each file carries the window
the screen was narrowed to - a quarter exported from a quarter is that quarter.

Four new files:

  * **The dispensary, day by day** - every calendar day of the month with what
    the dispensary and the front shop each took, the margin, the scripts and
    what was bought in. The days nothing happened are in it too, because on a
    dispensary that is the finding rather than a gap.
  * **Scripts by dispenser** - who dispensed what, with the money attributed to
    whoever dispensed each line first. For workload and for cover, not as a
    league table.
  * **Every branch, measured** - each shop over the window, what it took, how
    the money arrived, what is unsettled and where a drawer did not balance.
  * **Stock movement by branch** - what moved through each shop and what is
    sitting still.

The screen and the file are one query, and a guard holds them to it: the
exported days are summed and checked against the figure the page draws at the
top of itself, every month, on every build.

# Dispensing is faster, and the claims were never the reason

Dispensing being slow was put down to the claims. Measured, the claims are not
in it: asking a scheme what it will carry costs about seven tenths of a second
and the dispensary was losing far more than that before any scheme was asked.
Three things were doing it, and none of them were doing any work.

## The shorthand book was read once for every line of every script

Typing `1t tds pc` and getting "Take ONE tablet three times a day after food"
means consulting the book of codes. That book was being rebuilt out of the
database for each line separately - all 444 codes, as full database objects,
and then a second time underneath for the pharmacy's own wording. A five-line
script built it ten times and threw away four and a half thousand objects to
turn ten short strings into sentences.

It is read once per script now, and the shipped half of it once per server.
Capturing a script went from 78 milliseconds to around 20, and all but four of
the milliseconds saved were the dispensary talking to itself.

Nothing about what it says has changed, and a guard holds that: a code added
to the book is still found, one retired still stops expanding, a pharmacy's own
wording still beats the shipped word, and it still does not reach the shop next
door.

## The worklist sorted the whole table to show fifty rows

The dispensary's list asks for this shop's scripts, newest first, fifty of
them. Nothing in the database could answer "newest first", so it found the
shop's twenty-six thousand scripts and sorted every one of them to hand back
fifty - on every draw of the screen. The statement measured 34 milliseconds;
with the right index it measures a tenth of one.

## And the server stopped checking its own age on every poll

Each till asks the server whether it is running current code, on a timer. The
server answered by walking all 292 of its own source files and reading the date
on each: twenty to thirty milliseconds of its time, per till, per tick, for a
fact that only changes when somebody deploys. It now works that out twice a
minute at most.

## The first script of the morning

Several parts of the dispensary were loaded on first use rather than at
startup, so whoever captured the first script after a restart waited for all of
them - 546 milliseconds against 78 for the second. They are loaded while the
server is starting now, which is the moment nobody is waiting.

# Every cell in a column widens it, and three lines come off the screen

## Including the cells with nothing in them

A hand landing on an empty cell below the script widened no column. The ruled
rows under the last medicine refused the pointer outright, so it fell straight
through them to the table behind, and on a part-filled script those rows are
most of a narrow column's surface - which is why the widening read as not
being there at all rather than as being selective.

They take the pointer now. The rows still do nothing when they are clicked and
still do not light up; they are ruling, not controls. But the column they
belong to is the column they belong to, so working anywhere in it - heading,
line, or the blank space below - makes the same room.

## The schedule code sits on the column it is about

The strictest schedule on a script was shown on a band of its own under the
patient's three fields, which gave that panel a fourth row and drew a rounded
outline round a single word. It is a fact about the medicines, so it is now at
the far end of the Medicine column's own heading, in the schedule's colour,
with no box round it.

## And no line under the Gross

The Gross at the foot of the script table carried a dashed underline to say it
could be typed into: one mark under one figure in a row of figures that are
all about the same script. It read as damage. The figure answers the hand the
way everything else that opens on this screen does, and the line is gone.

# The Gross at the foot of the script is typed into

A total is not a field on anything, and it must not become one: a script is its
lines. The till charges per line, the claim is built per line, the margin is
read per line. A gross stored beside all that is a second opinion about the
same money, and the next screen to add the lines up disagrees with the figure
the patient was quoted.

So the figure is typed and the lines move. What you type is spread over them in
proportion to what each already charges, written as ordinary price overrides
through the same endpoint, the same authorisation and the same trail as
changing one price by hand - once for the script, not once per line. Afterwards
every figure on the screen, and the till, is arithmetic on the lines again, and
they add up to what you typed.

Proved rather than asserted: fifty-nine shapes of script, exact to the penny,
no line made negative, no quantity moved, and four questions it refuses to
answer rather than guess - no lines, lines with no price to be proportional to,
a negative total, and a total that is not a number.

## And a heading is part of its column

Hovering a column heading widens the column exactly as hovering a cell does.
It was built the other way on the argument that a pointer crossing the
headings is not work in a column; a heading that cannot be hovered is a dead
strip along the top of every narrow column.

# A column widens all the way down, and the register leaves as a file

## The whole column takes the room, and nothing is buried

Hovering or opening a narrow cell in the dispensary table used to lift that one
cell over its neighbours on a shadow, with the rest of the row faded out so a
half-covered figure could not be misread. It worked and it was the wrong idea:
a cell on top of other cells buries them, and the heading above it stayed
narrow while the cell was wide, so the line and its headings disagreed for as
long as a hand was on it.

The width is a property of the table now. Working in a column re-flows every
row at once — the heading, the lines, the ruled rows below them — and the two
fluid columns, Medicine and Directions, give up exactly what the wide one
takes. The row is the same width before and after, no cell is drawn over
another, and every column is still there. Momentary arithmetic, not a layer.

Auto and Margin are in it too, which they were not; six narrow columns now
rather than four.

## The till stops showing a search nobody is running

Type a few letters into the till's medicine box, leave it without picking
anything, come back and clear it, and the list of medicines would come back by
itself and stay. Clearing emptied it immediately — but the lookup for the
letters that had been in the box was still on its way, and when it landed it
put its own answer in, after the clearing. The slower the connection, the more
often it happened.

An answer to a question nobody is asking any more is now thrown away, which is
the guard the patient lookup beside it has always had.

## The last slip, again, without leaving the till

A Print button sits at the right-hand end of the line that says how many
dispensary sales are waiting to be settled. It prints the last invoice the
pharmacy settled and names it on itself, so a customer asking for their slip
back is one press rather than a trip to the register to find the row.

## The register: this month, last month, or two dates you pick

The day chips gain This month and Last month — calendar months, because that is
what a bookkeeper asks for and the last thirty days answers it with the first
days of this one as well — and a Dates chip that opens a from and a to. Either
end on its own is a real question, so neither is required.

And the register leaves as a file: Excel, PDF or CSV of **everything the
screen is showing**, however many pages that is, with how the money came in
against each sale. The export in the bar at the bottom still takes exactly the
rows somebody ticked; this one takes the whole narrowed set. The file is named
after the days in it — "Till register - 01 to 07 Oct 2026" — rather than the
day the button was pressed.

## The cash office sheet arrives filled in

Asked for three times, and the reason it was refused twice stands: a till is
told "forty dollars", never "two twenties", so no record of which notes are in
a drawer exists anywhere. What the boxes now hold is the till's own expected
figure divided into the fewest notes and coins that make it — arithmetic, said
so in words on the sheet, and every box editable.

What is not given up is the record of which happened. A sheet where nobody
changed a face is marked **accepted**; a face changed by hand makes it a
**count**, and the count still beats every other figure. That distinction is
kept on the shift itself rather than in a typed note, because a variance of
nothing means two completely different things in the two cases.

The sheet also says which shift it is about now — who was on, in at, out at —
which it never did. A cash office counting in the evening, on a till two people
have been on, had to take it on trust that the figures belonged to the drawer
in front of them.

# The margins come back, and a recipe goes behind its icon

## A table card had ten pixels hanging over each edge

Every list in the product — sales, patients, stock, claims — is drawn in a
card that carries no padding of its own, because its toolbar carries the
inset instead. The rule that lines a table's first column up with the heading
above it was pulling those tables out of a card with nothing to pull out of,
so the tick column's box hung ten pixels over the left edge and the actions
column's over the right. The card clips, so what a person saw was a tick box
jammed against one edge and a print button jammed against the other.

Measured, fixed in one place, and now measured by a guard that builds the
real shape — a toolbar, a tick column, an actions column — and fails if
anything is drawn outside the card or off the toolbar's line.

## What the fingerprint reader needs is no longer written on the screen

Two paragraphs about drivers, a Windows service and a port sat on the System
screen for everybody, for ever, including the tills that have a working
reader and nobody who will ever install one. It is behind the heading's icon
now, where the rest of this product's standing explanations live, and the
guard that sweeps for them has been taught the shape that hid it: prose kept
in a constant and mapped back into a list.

## Three cards about one machine, one set of columns

The reader's test row, its licence field and the printer routes were three
different label widths on the same screen. They share one three-column rail
now, so the names line up, the fields line up and the buttons line up down
the page.

# A thin column gives itself room

## The stock button has somewhere to be

It was 18 pixels and sat hard against the quantity it is not part of. It is
24 now, with a gap between the two, which is a target somebody can hit with a
pack in the other hand.

## A narrow cell rises under the hand

Four of the dispensary's columns are as narrow as their contents allow, and
two things want more width than that: a hand on the cell, and an edit in it.
A number field with its spinner inside 40 pixels is a control nobody can use.

Hovering one of them, or opening it to type, lifts it over its neighbours
with its own edge and a shadow. The table does not move.

That last part is the whole design. The obvious way - a wider column, the
flexible ones giving up the difference - moves the hovered cell's own left
edge, because Medicine and Directions are both to its left. A pointer near
that edge is then outside the cell, the hover ends, the table snaps back, and
the column flickers under the hand. It would also put that one row out of
step with its own headings for as long as it was hovered.

## And what it covers goes quiet

An open cell is wide enough to reach the Amount column, and a money figure
half-covered by a box is not a hidden figure - it is a different one.
$1,240.00 with its first characters behind an input reads as 40.00, at full
strength, in the same type as every other figure on the row.

So while a cell is open the rest of its row goes faint. Only while open:
doing it on hover would have the row flickering every time somebody moved a
pointer across it.

# The notes and coins fold away

Every other box on the cash-up sheet is filled in from what the till
recorded. These cannot be, and will not be: a till records how much cash it
took, never which notes. There is no denomination on a payment, on a float, or
anywhere else in the system to fill them from, and a breakdown this software
made up to sum to the expected figure would balance by construction - which is
the one thing a drawer count exists to prevent.

So they fold. The sheet opens with nothing to type, the heading says the
drawer has not been counted, and one tap opens the faces for whoever is
actually emptying it onto a table. Counting still beats everything when they
do.

Two things the fold never does: close over a face somebody has already counted
into, and fold at all on a sheet where no drawer figure could be worked out -
there the count is the only number there is.

# The whole script line is in the table

## The dialog no longer opens itself

Adding a medicine opened a dialog over the table. Not because anyone chose
that: the new line had no directions yet, and directions were the one field
the table could not hold. So it arrived on every single medicine, between a
dispenser and the next box they were about to scan.

The four things that lived in that dialog - the diagnosis, the repeats, how
many days the supply lasts, and whether the repeat is prepared automatically -
are a code and three small numbers. A cell holds a number. They are columns
now.

Selecting a medicine puts the cursor straight in the Directions cell, which is
where the typing was going anyway. The pencil still opens the full editor for
the things a cell genuinely cannot hold: the margin, keeping a price for good,
the scheme's own code for the medicine.

## Ten columns, and Tab walks them

Medicine, Qty, Directions, Dx, Rpt, Days, Auto, Amount, Margin, Action.

Double-click any of them to change it. Tab moves to the next; Escape puts back
what was there. Repeats cannot be set past what the medicine's schedule
permits, and taking the repeats down to none takes auto-refill with it -
preparing a repeat that does not exist is not something the shop can agree to.

The diagnosis is the exception: it is a search against a reference nobody has
memorised, not a number, so clicking it opens the picker over the row rather
than squeezing it into four characters of column.

## The shelf count is corrected where it is wrong

The quantity cell carries a button to the stock count behind it. It was
already possible, inside the line's dialog - which is to say, in a drawer
nobody pulled while the patient was at the counter. The button is quiet until
the row is under the hand and it turns amber when the shelf cannot cover the
line.

## Every narrow column says what it means

A cell reading `0`, `30` or `Z76.9` fits perfectly and tells nobody anything.
Hovering any of them now says it in words - what the code is called, what the
figure means, what to do about it - and so do the directions, where `1 t tds
pc` is a cell that fits and a sentence nobody can read.

# The cash office fills itself in

## Every box that could be known already is

The sheet asked for the till number and the drawer number that the shift was
opened on, every evening, out of a record the system already holds exactly.
Both are filled in now, and still editable.

The other tenders were already filled from what the till recorded. The drawer
itself was not, deliberately: the figure was withheld until a count had been
committed, so that a count could not be a copy of an expectation.

That figure is now offered. Accept it, correct it, or ignore it and count the
notes and coins - and **counting wins over everything**. A denomination count
is the only number in the whole exercise made by putting hands on money, and
nothing typed or offered can outrank it.

The sheet records which of the three happened: counted, corrected, or accepted
as offered. A drawer that balances because somebody emptied it onto a table
and a drawer that balances because the figure was accepted are different
findings, and the record says which.

Where the figure cannot be worked out, nothing is filled in and the sheet says
so. It is never shown as zero, because a sheet that balances by claiming no
cash came in is worse than one that admits it does not know.

# Four things the counter kept asking for

## A table written against its own edge

Every table in the product had its outer columns pushed hard against the card
they sit in. On the till register the word TOTAL was cut through its last
letter and every amount under it touched the line; the first column had lost
its breathing room at the other end in the same stroke.

This came from lining the first column up with the heading above it by taking
the padding off the outer cells. The padding was never the problem - the
table's position was. The table is pulled out to the card's edge instead, so
the first value still sits under the heading that introduces it, the last
figure still ends where the heading's line ends, and every cell keeps the
twelve pixels that hold its contents off an edge.

## The stock count can be corrected from the basket

The button that corrects a shelf figure was on the search row only, which
covers the cashier who reads the figure before adding the line. It did not
cover the commoner case: the basket is built, one line will be declined, and
the search results were cleared by the next scan. That cashier had to find the
medicine again to fix a number about a pack already on the counter. The same
button is now on the basket line as well, and the line that is short is marked
so nobody has to work out which of nine it is.

The dispensary marks a short line the same way. Its "Only 4 in stock" warning
was real but lived inside the line's edit dialog, which somebody working from
a typed script never opens.

## A bag the medical aid settled in full

These arrived at the till with nothing owing and were offered Cash, Card,
Mobile and Part - four ways of recording a payment that is not happening, and
three of them asking a cashier to open a drawer she would put nothing in. So
they stayed in the queue, mixed in with real money waiting to be collected.

What the patient is waiting for is the slip, so that is the button. Pressing
it hands the bag over, prints, and moves it to the register. It can never take
a penny: anything still owing is refused, with the figure named.

## Reprinting from the register

The register's own strapline has been saying "open one to reprint the slip"
for months, which is an instruction rather than an action - find the sale,
open it, find the printer, print, go back. There is a print button on the row
now, which is the single commonest reason anybody opens that list.

# A till that sells boxes was counting tablets

## "Not enough stock" on a shelf that had plenty

The front shop sells a box at the box price. The dispensary counts out
tablets. The stock figures are kept in tablets, because that is the only way
counting out six of them can work at all.

The till was comparing the one against the other. A basket asking for one box
was checked against the number of loose tablets on the shelf, passed, and was
then declined at the payment button - with a customer paying, the pack on the
counter, and a number in the refusal that looked like plenty.

On the Chinamano shelf, ninety-one lines read that way. One of them holds 969
tablets of a pack of a thousand: there is no whole box to sell, and the
screen said 969.

Three things changed.

A search row now shows what **this branch** can sell, counted in boxes. It
was showing the whole group's tablets, which is two different questions
answered with one number.

Where a shelf holds part of a box, the screen says so in words - "none
sellable on file, 969 loose of a pack of 1000" - because loose tablets left
over from dispensing are a different job from a line that needs reordering,
and a bare number cannot tell the two apart.

And it is said **on the beep**, as the pack is scanned, while it is still in
somebody's hand and nobody is mid-payment. It is still not a block: where the
stock is on the shelf in front of the cashier, the count is what is wrong,
and the correction is one button beside the money.

The refusal itself now answers in the unit it was asked in, and names what is
actually on the shelf.

# A medical aid that was never asked, and a shortfall offered to three counters

## A lookup that said the credentials were wrong, and they were not

Member lookups and claim activity at a medical aid switch had been answering
"the sign-in was refused" since the day the pharmacy went live on their
production service. Nothing was wrong with the credentials. The address for
signing in named their server but not the page on it, so every sign-in was
put to the front door of the host rather than to the service that issues the
pass - and their answer to that, word for word, is that the authorisation was
invalid or missing.

Which is what an expired password looks like from a counter. The address is
completed where it is incomplete now, and a pharmacy whose settings name the
page already are left exactly as they are.

## A shortfall offered to every counter at once

A bag dispensed by somebody who works across all the branches was saved
without a branch on it, and a sale with no branch is not hidden from every
counter - it is shown to all of them. Three tills could each see the same
money waiting, and none of their cash-ups could account for it.

The dispensary writes the branch itself now, the same way the front shop
always has, so a bag belongs to the counter that can take the money for it.

# Four things that made somebody wait

## A calendar that only steps a month is not a calendar

It had one pair of arrows and they moved one month. A date of birth in 1958
was eight hundred presses away and an expiry two years out was twenty-four,
which is why everybody typed the date instead.

The heading is the way up now. The month name opens the months, the year
opens the years, and the arrows step whatever is on screen, so three taps
reaches any date in a lifetime. Escape climbs back down before it closes the
field.

## A date now looks like the controls beside it

A filled date carried two little buttons, a cross and a calendar, next to
dropdowns carrying one caret - so a row of filters read as one cluttered
control among tidy ones, and a form with four dates had eight of them on it.
The cross appears when somebody goes to the field and not before.

## Dispensing a repeat is dispensing

The repeats queue had its own way of doing it: one press, a small box asking
for initials, and then a cash sale with no batch chosen, no claim sent, and
one line of what might be a four-line script.

A repeat is not a lesser kind of dispensing. The same medicine goes over the
same counter to the same person, and it needs the same batch, the same
interaction check and the same funder told. Dispense now opens the dispensary
with the patient, the prescriber, every line of the script, the directions
and the diagnosis already filled in - nothing to key again, and everything
still reviewable before it goes out.

## Dialogs close when you press the button

Registering a patient, correcting a prescriber and attaching a scanned
barcode all held the screen until the network answered - each of them
something done in the middle of a script with somebody waiting at the
counter. They close on the press now and finish behind you. If one is
refused, the message says what is true afterwards rather than what was being
attempted, because that is when it is read.

# Reports, and the last mile they were losing

## Every report is a document now

A report left this system three ways, and one of them was unreachable. The
PDF had been written, the screen that runs a report offered CSV and Excel
only, and the server's own export of it raised an error nobody ever met. So
the one of the three that is a document rather than data - the thing attached
to a funder's email or handed to an inspector - could not be asked for.

It can, and what arrives is a document: the pharmacy's letterhead, the report's
own sentence saying what it answers and what it is for, the inputs it was run
with, the figures it totals, a chart of them, the table in columns measured
against what is actually in them, and a closing note that answers what
somebody asks three weeks later when they find it in a drawer.

The Export button on every other screen in the product went through a second,
thinner renderer that put the file name across the top as a heading and gave
every column the same width. There is one renderer now, so a pharmacy gets
the same quality of document whichever screen it was standing on.

## A chart is only drawn where it says something

A figure that runs both ways, one that belongs entirely to a single category,
one that is more than half nought, a tail of small items taller than every
named one, a line between two points: each of these used to be drawn, and
each of them is a picture that misstates its own figures. They are now said
in a sentence where the chart would have been, which is shorter and true.

Dates are kept as dates until they are drawn. A chart of batches by expiry was
adding March 2027 and March 2028 into one point labelled "13 Mar", and leaving
them in whatever order the rows arrived in under a caption reading "oldest
first".

## A figure with nothing beside it is a number, not a measurement

Every report answered "how much" for one stretch of time and stopped. $952 of
takings is not good or bad, rising or falling, ordinary or alarming, and the
reader supplied the rest by running the report again for last month, by hand,
every time.

Reports with a period now carry the same figures over the stretch immediately
before and over the same stretch a year earlier, and say in words which way
each one moved. Not a target: nobody has set any, and a figure this software
invented and printed as an expectation is one a pharmacy could make a
decision against. The movement is not coloured either, because revenue up is
good news and cost up is not, and both are "up" on the same panel.

## The reports are reachable from the screens they are about

Inventory has had a report menu in its page head since the stock reports
turned out to be reachable only through a nav item called "Analytics".
Patients, repeats, shifts, claiming, deliveries, lay-bys, suppliers, orders,
the ledger, debtors, leads and dispensing history now carry the same menu,
and it reads the catalogue rather than a list, so a report added tomorrow is
offered from its own screen.

## Three reports that did not exist, and two that were on one screen

Stock on the road, stock moved between branches, and counts that disagree. A
group that moves stock between shops could not report on any of it: what is
in a van right now is money nobody can sell, and a count two branches
disagree about ages quietly into a stocktake variance nobody can explain.

What the shelves are earning and money that is not moving were reachable from
one page, whose export button exported the product catalogue instead.

## The name on the file says what the file is

"Payment-mix-2026-11-13.pdf" is a title and the day somebody pressed the
button, so October's report downloaded in November was named November and
three branches run on one morning were named identically. Downloads are now
called things like "Payment mix - 01 Nov 2026 to 13 Nov 2026 - Avondale.pdf".

## The chooser opens on the pharmacy's day

Stock sat at the top of the reports list because thirty reports had
accumulated there over the years, which is a ranking of the list's own
history rather than of anybody's morning. The dispensary and the till are
first now, and the rest follow the shape of a working day.

The cards were a skyline: each carries the question its report answers, those
sentences run from one line to nine, and every card took whatever height its
own needed - which reads as though a tall card were a bigger or more
important report. They are all one size now.

A report's own page says which part of the pharmacy it is about, in the same
words the printed document uses above its heading; says in one line what its
figures are drawn from, which is what somebody asks of an unfamiliar report
before acting on it; and offers the screen it is about, so that reading a
figure and doing something about it are one step apart.

## Smaller things

- A negative amount reads "-$6,560.92" rather than "$-6,560.92", on the
  screen and on the page. No ledger writes a credit balance the second way,
  and in a column of dollar signs the minus was where it could not be seen.
- A figure in a table never wraps across two lines. A number split down the
  middle is not a smaller number, it is an unreadable one.
- The columns on a report's chart are the same solid shape on the screen and
  in the document, so the printout and the screen are recognisably one thing.

# Which of NH263's two services is answering

Every claim carries NH263's test indicator, and one screen said whether this
pharmacy's claims carry it. Nothing said who was being sent them, and the two
settings are not symmetrical.

The rehearsal service with live claims turned on refuses every one of them in
NH263's own words, so it announces itself. Their live service with the flag
off does not: a real funder accepts the claim, answers it with a transaction
number, files it as a test and pays none of them, and every screen in the
pharmacy reads exactly as it does on a claim that will be paid.

So the service's own name is now on the claims routing screen beside the
verdict, and both of those combinations are named for what they are.

# What the funder said, and what this pharmacy said

## A void no longer speaks for a funder

Cancelling a sale here wrote `reversed` onto the claim behind it. Nothing had
been sent to anybody — no time, no reason, no record — and from that moment
every screen in the pharmacy said the funder had taken the claim back while
they were still holding it and still expecting to pay it.

CLM261100025 is the one that showed it. Alliance accepted it in part at
10:18:31 on 10 November. The reversal message was refused at 10:41:22, so they
were never told. The sale was then voided, the claim read "Reversed" beside
claims that genuinely had been, and nothing anywhere said which was which.

Worse: the screens refused to act on a claim already marked reversed, so the
void had quietly removed the only way to tell the funder at all.

A sale taken back here is now recorded as exactly that. The funder's own word
for the claim is left alone, the claim stays reversible, and the captures list
says in words that the sale is gone and the funder has not been told.

## A reversal names the person the claim named

A reversal rebuilt the whole claim from scratch, including looking the member
up again. Where this pharmacy's own record is short of a field the funder
needs — and not one of 3,917 insured patients here has a date of birth — the
claim had borrowed it from the funder's member lookup and never written it
down. Twenty-three minutes later the reversal asked again, got nothing, and
was refused for a missing date of birth.

A reversal now names the beneficiary the claim named, taken from what was
actually filed.

## "We did not reverse it" is an answer, not a fault

NH263 define two reversal codes in section 5.21: `Z` for a successful reversal
and `Y` for *"Claim Failed to reverse from the funder systems"*. A `Y` arrives
as a perfectly ordinary HTTP 200, so it was not read as a refusal at all — the
stock went back on the shelf and the counter was told the claim had been
reversed, while the funder went on holding it.

A funder who says they did not take the claim back is now believed, in their
words, and nothing here is undone.

## A reversal the funder agreed to says so

The other way round, and found the same evening. Alliance answered
*"Successful reversal"* on CLM261100028 at 17:29:24 and gave the claim back.
The claim went on reading `approved` and "Accepted in full" on every screen,
and its own trail carried *"The funder has not been told, and is still holding
this claim"* four tenths of a second above Alliance's confirmation.

## Whether a rejected claim can be reversed is the funder's answer

This software refused to send a reversal for a claim a funder had rejected,
in a sentence that was not even true — a funder who answers `R` is holding the
claim; what they are not holding is money.

Alliance then reversed three of them, including one with nothing approved on
it, each time answering *"Successful reversal"*. Their specification states no
rule either way: section 6.5 is two sentences, and section 5.21 ties `Z` and
`Y` to no claim state at all. So the question goes to the funder, who is the
only one who can answer it. A claim nobody was ever sent is still refused,
because there is no funder in it.

## What they said about a document reaches the claim

A document upload answered *"Document already attached to claim
CLM261100022"* on 5 November. What reached the claim's record was this
software's own sentence, filed under the switch's name. The claim trail is
what a conformance pack is read out of and what a dispute with a funder is
argued from, so a sentence attributed to them now has to be theirs.

Their section 9.13 publishes four informational messages for a successful
upload, including *"The document has been successfully uploaded, stored, and
linked"*. Not one of the four has ever arrived. So an attachment is proved by
their fields instead — `success`, their storage key, their digest — and the
claim says that, naming which part of it is theirs.

# The dispensary's month, on one screen

A workbook kept by hand — four sheets rebuilt every month from a pile of daily
exports — is now computed. The latest day graded against this pharmacy's own
targets, the month as four charts, the dispensary's own revenue centre with
three monthly averages above the current month's individual days, the months
side by side, who dispensed what, and a short written reading of all of it.

It opens from **Reports** in the dispensing history header, from the icon
beside History in the dispensary console, and from the dispensary menu.

Targets are yours and editable. Leave one blank and that measure is not graded
at all, rather than being marked a pass against nothing.

## It will not draw a figure it did not measure

Four numbers were wrong on the first run against real data, and every one of
them looked entirely reasonable on screen:

- July and August reported a dispensary of **0.00 a day**. Their 7,381
  imported sale lines carry no link to a dispensing, so that split was never
  recorded. It is now reported as missing, in words. The turnover, cost and
  margin for those months are real and are still shown.
- A month's claims came to **393,909** — 388,857 in ZWG added to 2,420 in USD,
  against a month that took 4,384 over the counter. Claims are now kept per
  currency and never summed across them.
- Patient levies read **0.00** because that column has never been written, not
  because patients paid nothing. It now says so.
- The dispenser table read **9,094.58** for an October that dispensed
  1,743.47. One query counted dispensings and summed money at the same time,
  so a script supplied over two visits was paid for twice. It now reconciles
  to the penny.

A day that did not trade has no margin and is left blank rather than drawn at
nought, and the margin chart breaks its line across such a day instead of
plotting a collapse that did not happen.

# Also in this release

- **An authorised price reaches the line.** A price a manager approved was
  worked out, shown, and then not used.
- **A basket can be taken away** at the dispensary without voiding the script.
- The card slip names the bank again, wallets are keys rather than labels, and
  the till stops offering medical aid where no scheme is on the patient.
- A calendar that can be read, and several boxes drawn around single controls
  that were claiming more than they contained.
