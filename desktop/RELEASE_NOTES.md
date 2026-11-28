# One row height everywhere, one top bar, and names in capitals

## Read this one first: the row height now reaches every screen

The last release set the standard row height and **missed Will Call**, which
is one of the screens a counter watches all day. Measured, its rows were
**67 pixels** against the dispensary history table's 32.

The reason is worth saying plainly, because it was the same mistake twice. The
rule listed the names of the things it applied to - and Will Call's second
lines are called something else. Counted properly there are **265** second
lines and sub-values sitting inside table cells across this product, and that
list of names reached 179 of them. The rest kept their tall rows, so the
product disagreed with itself and the disagreement looked deliberate.

The rule no longer asks what a thing is called. **Anything sitting under a
value in a table cell is a continuation of that value**, whatever its name,
and a cell written next week cannot escape it by being new. Eleven genuine
structures are exempt - the ones that lay their contents out in a grid or a
column, which inlining would destroy - and they were found by asking the
stylesheet what each one does rather than by reading its name.

Checked across the product: **no table outside this rule has the problem at
all.** Every tall row in the software was one of the 265.

## The top bar

Eight things sit on it. They stood at **five different heights** - the search
box at 40 pixels, the bell at 34, the three chips and your account menu at 32,
the light/dark switch at 26 - inside a 56 pixel strip. Nothing was crooked,
which is why it was easy to miss: the bar centres whatever it is given, so a
short control just floats in the middle with its edges lining up with nothing.

They are all one height now, on one centre line, with one gap between them.
The thin rule before your account menu stays shorter on purpose: it divides
the bar rather than standing on it.

## Names in capitals

The software has been storing product, patient, prescriber, medical aid,
funder, company and supplier names in capitals on every save for a while, and
showing capitals as you type them. **Five fields were not doing the second
part** - dosage form, manufacturer, a supplier's contact, an account name and
a prescriber added at the dispensing console. On those five you typed a name
in normal case, saved it, and the software appeared to change it afterwards.
They now show capitals as you type, like the other sixteen.

**And every name already on file has been put into capitals**, which is the
other half: the rows written before the rule existed.

# Also in this release: the rail and the button

## Read this one first

**Every table row in the product is one line high now, and that line is the
dispensary history table's.** Measured, it is 32 pixels. What broke it was a
second line tucked under a value inside a cell — the customer's own reference
under their name, "its date has passed" under a standing — 184 of them across
70 screens, each turning a 32px row into 44 or 49. A list of mixed rows has no
height at all, and that is what you were reading.

**Nothing has been deleted.** Every one of those second lines is still there,
set after the value it qualifies with a `·` between them rather than under it.
"HARARE CENTRAL · Their ref PO-99214" reads as the sentence it always was. Where
a cell genuinely needs its own second line it keeps it, because the page now
has to say so.

A long pair will run out of room and end in an ellipsis — the same way a long
single value already did.

## Then this: the call-to-action button had no colour of its own

Around sixty buttons across the product are marked as the primary action of
their screen. **None of them had been drawn that way.** The style for it was
never written, so each one came out as an ordinary button — the same fill, the
same ink, in both light and dark. On the quotation screen, "Back / Preview /
PDF / Word / Mark as sent" drew as a ghost and four identical black blocks, and
the one the screen exists for was the fourth black block from the left.

It is the brand navy now, white on it, and a lighter brand blue with dark ink
in dark mode. The one button that matters looks like it.

## The quotations screen, which asked for all of this

- **The filters now sit in a rail.** They were loose on the page: no gap
  between the Standing dropdown and the New quotation button at all, and the
  list starting **2 pixels** under them. It is a proper rail now — hairlines
  between the controls, 12px either side of each, and 21px of air above the
  list.
- **The quotation sheet's own tools were nearly invisible in dark mode.** Move
  up, move down and take-off on every line took the app's light-mode-flipped
  ink onto paper that stays white — measured at 2.2:1, and hovering one painted
  a near-black block on the page. They are the paper's own colours now, the
  same in both themes, because the paper is.
- **"Take it off" was styled as an ordinary tool.** Its class named a style
  that does not exist, so the one control on a quotation that destroys
  something looked exactly like the two that reorder it. It turns red on hover
  now. The same fault was on the staff screen and is fixed there too.
- **Add-a-line is square.** The quantity box, the product search, the free-text
  box and the two buttons were on four different lines at four different
  widths — the row asked for four columns while the fields inside it asked for
  twelfths, so the browser invented six columns, two of them nothing. The two
  text boxes are the same width now and everything in the row sits on one line.

## What is guarded

`a-rail-exists-and-a-row-is-one-line` measures all of it on every run: that
every filter control on seven screens is inside a rail, that each rail stands
clear of the list below it and separates the controls in it, that a row with a
second line in a cell is still one line, that a cell asking to keep its own
line keeps it, and that the add row draws twelve equal columns with everything
on one line.

The two guards that should have caught the loose filters both measure rails
that exist. Neither asked whether a screen had one — so on the one screen with
no rail, both found nothing and said nothing. That is why this one is written
from the control outwards.

# Also in this release: the day's work takes the hours, and takes a person

## Read this one first

The band at the top of the dispensary performance screen — **The day's work** —
now has a time-of-day window and a **Dispensed by** selector, and **every
figure on it moves.**

Ask for 08:00 to 12:00 and the takings, the invoicing, the customers, the
claims, the shortfalls, the dispensary/front-shop split, the scripts and the
gross profit are all that morning's. A shift that runs past midnight is a
shift: 22:00 to 02:00 gives you those four hours, not an empty band.

Pick a person and you get their day.

## Two things about a person, and they are not the same thing

**The money is the sales they served.** A sale records who rang it up, and who
settled it where your till records that separately — so their takings, their
customers, their claims and their share of the split are all real, recorded
figures. One sale has one owner, which is why the people's figures add up to
the day exactly: nine people served the ninety-four sales on a Thursday in
October, and the nine columns come to the ninety-four.

**The scripts are what they dispensed**, which is a different record and is
deliberately not added to the first. A pharmacist's scripts are often rung up
by whoever was on the till, so the two halves of a person's day genuinely
belong to different counts. The band says which is which, and the table under
it shows both side by side.

**There is still no money against a dispensing.** A dispensed line carries no
price of its own — it is worked out at the counter from an override or the
shelf — so putting a figure on it here would be a second place that prices a
dispensary line, and the first time the two disagreed this is the one nobody
could defend.

## Who was on, not who dispensed

The table under the band used to list the dispensers. On that Thursday that was
two people, while **nine** served sales — so seven of the nine people who
worked were not on the screen and could not be picked. It now lists everybody
who was on, with their sales and takings beside their scripts and items.

It is never narrowed when you pick somebody — their row is **marked**. "25 of
the day's 29" is the question being asked, and one row on its own cannot answer
it.

**Scripts can be shared and the column says so.** A script dispensed by two
people counts for both, so that column adds to more than the day's total: 11 of
that Thursday's 29 scripts were handled by both pharmacists, which is why the
column comes to 40. Items are one event each and do add up.

## The profit tile was reporting turnover

Found while checking whether profit could be narrowed, and it is the most
important thing in this release.

Gross profit was read off the **ledger** — and the ledger's cost of sales is
0.00 every day, because nobody posts one. So "gross profit" was the whole of
turnover: **781.30 of sales shown as 781.30 of gross profit.** On the band
somebody reads at a handover.

It now comes off the sale lines themselves, each line's own cost as it was rung
up. That same day is **328.48 of gross on 781.30 of turnover — a 42% margin**,
which is a pharmacy. Because it is made of the same lines as the takings beside
it, the two cannot disagree, and it narrows by hour and by person.

**If your Profit tile drops sharply after this update, it was wrong before, not
now.** Post a cost of sales and net profit appears beside it.

The tile also stops leading with a net profit for a shop that has never said
what it spends. With no running costs posted it shows **gross**, says it is
gross, and gives you the stock figure and the margin.

## The one figure no filter can reach

Running costs — rent, wages, electricity, bank charges — come off the ledger,
and a journal entry carries a date with no hour on it and no person at all.
There is no honest share of a month's rent belonging to the morning, or to one
pharmacist. So that one line says *running costs are the whole day's* and
everything else just answers.

## What the screen says is what the screen did

The words under the controls are built from **what the server actually
applied**, never from what is in the pickers. A time it could not read is no
filter, and the band then says "the whole day, everybody" — which is what it is
really showing.

A person who **neither served nor dispensed** in the window you asked about is
told apart from one who was simply quiet. A band of noughts cannot say which.

## The export is the band

A file taken with an hour window and a person showing is that window and that
person, and the sheet carries **Hours covered** and **Narrowed to** rows on its
face — with the same plain note about which figures are the sales they served
and which are what they dispensed. A printed sheet is the one somebody argues
from, and it cannot rely on remembering what was on screen.

---

# Also in this release: the accounts module grows up

## Debtors and creditors are called that

The two reports titled "Who owes us" and "Who we owe" are now **Debtors** and
**Creditors**. The sidebar already said it properly, the incumbent system's own
file is called "Debtors Age Analysis", and the ledger reconciles control
accounts named `debtors` and `creditors` — a report list that renamed them was
a report list you searched twice.

The ledger's reconciliation cards said it worse: they printed the stored column
value, so the four control accounts read "debtors", "creditors", "stock" and
"vat" on the one screen an accountant opens to argue with the books. They are
Debtors, Creditors, Stock and VAT, each with a way through to the control
account behind the figure — which a card showing a difference never had.

## The journal can be searched

The journal had **no filters at all**. Two thousand entries, forty-three pages,
and the only way to reach the one somebody was querying was to turn pages until
it appeared.

It now takes a date range, a source, a period, a status and a search over the
reference and the description — and it is narrowed on the **server**, so you are
filtering the whole journal rather than the fifty rows that happened to be in
front of you. The dropdowns are built from what the books actually hold, so a
source the system starts posting next month is filterable next month.

**The file follows the screen.** Export on the journal used to hand over an
arbitrary five thousand entries in no particular order, ignoring every filter
above it: narrow to October, press Export, get every period back in insertion
order. The screen and the file now go through one piece of code, so a file you
take to a meeting answers the question you asked.

## The trial balance can be searched too

Eighty accounts and no way to reach one. There is a search and an account-type
filter now.

And the footer tells the truth under a filter. It used to print the whole
ledger's totals and the word "Balances" whatever was on screen above it, so four
expense accounts sat under a claim about the entire ledger and a pair of figures
that did not add up to the column they footed. Narrowed, it re-adds what is
shown and says it is a subtotal. A trial balance balances; a slice of one does
not, and it no longer pretends to.

## One account, and the month you asked about

The page you reach from a figure that looks wrong showed the latest two hundred
movements and nothing else — so "what moved this account in October" could not
be asked once October was two hundred movements ago. It takes a date range and
a source now, and it exports, with the running balance beside each line.

The balance column is right under a window, which is the part that took the
care: the column is worked backwards from the closing figure, so a closing
figure taken as at today while the window ends in October would have shifted
every balance in the column by everything posted since.

## Reconciliation

**The period is a control.** Every figure on the reconciliation screen was
"over the last thirty days" and nothing said so or could change it, though the
server has taken a period since the screen was written. Seven days, a
fortnight, a month, sixty days or a quarter — and it is in the address, so
"what did not tie up last quarter" is a link you can send somebody.

**The grid is square.** The four control accounts were drawn in a grid built
for the six cards on the screen above, which gave them three columns and an
orphan underneath; and because each card carried a card's own bottom margin
inside the grid's own gap, the rows sat thirty-one pixels apart and the columns
sixteen. Four across, one row, equal gaps. On the screen above, the six cards
drew at two different heights depending on whether they carried a "worst
single" line, so there was a step halfway down a grid of otherwise identical
boxes. They share a height.

## Dropdowns stand as tall as the boxes beside them

Product-wide, in every filter bar: the dropdown drew at 28 pixels against 40
for the search box, the date fields and the filter toggles. Three filter
controls in one row at two different heights, on every list screen in the
system. One rule did it, and it is fixed on the rails rather than on the screen
that noticed.

## Pagination where there was none

Creditors drew every supplier with a balance, every open invoice, every payment
and every unbilled delivery into the page at once. Debtor accounts drew every
account. All five are paged now — the figures above them are still summed over
everything, which is why they are fetched whole; only the drawing is bounded.

---

# And these, finished earlier and shipping now

## The quotation screen is the document

Open a quotation and you are looking at the thing the customer will receive:
the letterhead, the reference row, the sections with their own headings and
subtotals, the total in its navy bar, the banking block at the foot. It is set
in the same typeface the printed quotation uses.

Everything you can change is changed where it sits. The customer's name is
typed where the customer's name is printed; a price is typed in the price
column; a section heading is typed on the heading. The subtotals and the tax
line appear while you are building rather than for the first time on the
customer's desk.

**Preview still gives you the actual PDF.** The sheet is a faithful likeness;
the Preview button is the file itself, unchanged.

## The same hours on the dispenser panel lower down

This is the panel the filters landed on first, and it keeps them. It is a
different question from the band at the top - that one is a day, this one is a
stretch of days inside the month - so the two take their own periods.

The panel already let you pick a stretch of days and one pharmacist. It now
takes the hours as well — the morning, an afternoon, a late shift — so
"who was on when it was busy" is a question the screen can answer.

A shift that runs past midnight is a shift: ask for 22:00 to 02:00 and you get
those four hours, not an empty table. The hours narrow the takings as well as
the script counts, which is the part that matters: a morning's scripts beside a
whole day's money would have made every morning look extraordinarily
profitable.

## Nothing spins any more

Waiting is said one way in this product: where a value is on its way, a
skeleton stands in its place, at its size, and breathes. Buttons and controls
now do the same thing on the same beat instead of turning a small icon.

A button also keeps its icon and its words while it works. The price
authorisation button in the dispensary used to swap both for a spinner, which
changed its width — moving every button beside it under a hand already reaching
for the next one — and took the price off the screen at the moment you were
reading it.

## Smaller things

- The filter bar on every list screen has the page's own spacing under it
  rather than a card's, so it no longer crowds the table it filters.
- The quotation list's filter bar has room between it and the table.
- The reconciliation period is clamped on the server, so a nought or a
  hundred thousand in the address cannot ask for an empty window or walk the
  whole table of shifts.
