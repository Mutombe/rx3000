# Member lookups answer again, and the Cash Office stops going blank

## Lookups were being refused all morning

From 06:31 this morning every medical-aid member lookup came back refused.
Nothing had changed here — NH263's gateway began requiring one more thing on
the sign-in, and said so in a sentence this app was throwing away before
anybody could read it. The sign-in now asks for what they want, and lookups
answer as they did.

Two things come out of it. A refusal from NH263 now shows **their own words**
instead of a fixed sentence of ours, so the next one explains itself. And
where they turn a request away without saying anything at all, the app signs
in again and tries once more before troubling anybody.

**The patient's name is no longer part of a lookup.** NH263 match on the
membership number and the dependant code — their own specification marks the
name as not required, and their own example sends it empty. We were sending
it, so a name spelled differently here than at the medical aid could turn a
good card into "no such member". The name is still checked, against the
answer that comes back, which is what catches a dependant code that belongs
to somebody else.

## The Cash Office showed a white screen on tills that had not updated

Last week's shift-history pager changed what the server sends, and a till
still running the older app could not read it — so the Cash Office opened
blank. Fixed on the server, which means it is already fixed whether or not a
till takes this update.

## Rows in the dispensary history are all one height again

Shortfall and rejected rows had grown to double the height of the rest.
That was a side effect of the spacing fix in the last release, and it is
gone: every row in a table is the height of its neighbours.

## The Claim form button on Scripts can be reached again

It was being drawn past the edge of its column, with the column's own "..."
over the top of it. It looked like a menu and did nothing. The column is now
sized for the buttons it holds, the same way every other action column in the
product is. Three half-cut buttons on the Stock list were found the same way
and fixed with it.

## Also in this release: buttons stop touching the lines around them

**"why is the 'new quotation' set like that in relation to its outerior
border... its making me crazy, why cant we just be consitent with good design
practices"** — about New quotation, and about *Work out the split* and *Carry
last month forward* on Targets.

Every filter rail was built so its contents meet its border exactly. That is
invisible for a search box, which has no fill, and obvious for a filled
button, whose own corners went into the rail's corners with nothing between
them. Every bordered strip in the product now holds its contents two pixels
clear, which is what the dispensing console's patient/prescriber/medicine box
has always done.

Three more turned up while measuring: the scan bar sat 13px from its left
border and 9px from its right, the cash-up total hung its figure below centre,
and the dispensing finish bar was lopsided for the same reason.

## The day's work reads as one line

The hours filter and the Today/Yesterday chips were on the same row but not on
the same line — the rail sat nine pixels lower. They share a centre line now.


## The shift history has pages, and nothing is hidden behind the fiftieth

Cash office showed the most recent fifty shifts and stopped. Not "fifty of
111" — just fifty, with nothing on screen saying there was more. On this
database that is about ten weeks on a single till, and the shift before it
could not be reached from the screen at all.

The history is now paged, with the count and a way to the rest underneath it.
The pager appears only when there is more than one page.

## Two faces in the corner instead of a chip in the bar

When somebody puts their code in at a keyboard that is not theirs, the top bar
used to grow a pill reading *"Vanessa recording"*. Her face now sits beside the
corner's own face instead, half overlapping, the way a row of people is always
drawn — the session's face behind, and the person every record from here on
will be written against in front.

The name under them becomes theirs, and the line below says whose till it is.
Handing the till back has moved into that corner's menu.

## The licence names your pharmacy, and you can enter a key

A branch's settings page said **"Licensed to RX3000 Demonstration Pharmacy"**.
That name came from one installation-wide setting shared by every pharmacy on
the server, so it was another company's name on your screen under the word
"Licensed". It now names the pharmacy whose settings you are looking at.

The licence key could only ever be set on the server, which is why an
installation that had been paid for kept saying it was unlicensed with nothing
anyone could do about it. **Settings → Licence** now takes the key, who it is
licensed to, when it expires and how many tills it covers.

Nothing has ever been switched off over a licence and nothing is now.

## A gap between a label and the chip beside it

**"Environment development Simulators permitted"** — reported on a settings
page, and seen "in a lot of areas where labels, metadata and chips don't have
horizontal padding, especially in detail pages".

Ten of them across thirty screens: a card heading and its count run together
as "Orders3" and "What they supply14", a date and the chip marking it as
tomorrow, a ledger line and its category. All of them now sit apart.

## The top bar

Eight components, and four different corner shapes between them. The
notifications bell had squarer corners than the chips either side of it, and
the scanner button was drawn as a circle — which means a *person* everywhere
else in this product. They all match now, and the corner's own face no longer
draws two pixels outside the ring around it.

---

## Also in this release: tables that fit, and nothing cut in half

## You can correct a script that has already been dispensed

Altering any line that had gone out was refused outright — *"ASPIRIN 300MG
1000S has already been dispensed and cannot be altered"* — even when all you
were fixing was the **directions**. The register records the medicine and the
quantity; it has never held the words on the label, so correcting them cannot
make anything disagree. You were being sent to reverse a real dispensing, one
that goes to the funder, to fix a typo.

Three things still cannot change once medicine has left the shelf, and each
now says which one is in the way:

- the **medicine** on the line
- a **quantity cut below what has already gone**
- **removing** the line

The directions, the diagnosis, the days of supply and a quantity *raised* can
be corrected on a dispensed line like any other. The line's badge now says how
much has gone rather than just that something has.

## Tables fit the window

**A narrow window now shows fewer columns instead of hiding them behind a
sideways scroll**, and says which ones: *"4 columns hidden: Price, Cost, On
hand, Stock value"*, with a press to show them all again. The first column and
the row's buttons never go.

**A price is never shortened.** The inventory was showing `$189...` and
`$110...` on the two products costing over a hundred dollars — every figure
right except the two that mattered. A shortened name can be hovered; a
shortened price just reads as a smaller price. Money and counts are now
measured on their longest value and are never squeezed.

**A column heading is never cut inside a word.** It wraps onto two lines
instead. The inventory was headed `SCHED.` where the column says *Schedule*,
and the targets table `FRONT-SHOP GROSS P`.

**Filter bars stack properly on a narrow window** instead of collapsing into a
column with the record count floating beside them.

Three hand-written tables — on the dashboard, suppliers and targets — still
squeeze their headings at 1024px and below. They are next.

## Focus rings are never clipped

Press Tab anywhere and the ring showing where you are was being cut off by
whatever box the control sat in: every pen icon in the patients table, every
row in the dispensing worklist, every "what is this" button in the product.
It is now drawn inside the control, where nothing can cut it.

## Smaller things

1. The alter-script window has space between the medicine on the script and
   the field offering to replace it.
2. On the dispensary figures, the hours filter sits between the heading and
   the day buttons instead of on a row of its own below everything.
3. The branch scorecard PDF was printing headings broken down the middle —
   `Uncollect / ed`. It now prints the eleven columns a page can hold and
   says so; the spreadsheet still carries all twenty-one.
4. The account ledger could not be exported from the reports sweep at all.

## Earlier in this release

## The quotation preview, and every PDF button

**Preview the PDF said "This content is blocked".** That was our own security
policy in the desktop app refusing to show a generated file. Fixed. The same
rule was hiding the PDF thumbnail on filed documents.

**The PDF and Word buttons did nothing at all.** They were saving the file the
way a web page does, which in the desktop app saves nothing and reports
nothing — the press lands, the file is built, and no one is told. Five more
places had exactly the same fault:

- the quotation PDF and Word
- the debtor statement
- **the payroll bank file**
- **the database backup**
- the claims aging export
- every "export the ticked rows" button on every table

All six now go through the same route as the working export buttons: a job on
the download list with its progress, and a message saying where the file
landed.

## The preview sits beside the quotation now

It used to be the last thing on the page, so pressing Preview put the real
document a scroll and a half below the quotation it is a preview of. They are
now level with each other — the sheet you edit on the left, the file the
customer receives on the right.

## New quotation opens straight away

It was making two requests before it could open the new quotation, so the
button sat there working while you waited. Now it opens immediately and the
editor fills itself in.

## Every filter bar is square

A filter bar held its controls 1 pixel from the top and bottom and **13 from
each end**, so every button in one looked like it had half fallen out. You
named New quotation, Work out the split and Carry last month forward, and
said it was happening on a lot of pages — it was happening on all of them,
from one rule. Every control now sits the same distance from all four edges,
and a check runs over ten screens to keep it that way.

## Refresh buttons actually respond

**No Refresh button in this product has ever spun.** Nineteen of them asked
for a turning icon and the stylesheet had no such rule, so a refresh that
answered in a twentieth of a second moved nothing on screen — which is
indistinguishable from a dead button.

Every Refresh button is now the same button, and it:

- turns the moment you press it, and says **Reloading…**
- refuses a second press while the first is still going
- stays visible long enough to be seen, even on a fast answer
- **tells you it reloaded** — every time, including when nothing changed,
  because "nothing changed" is usually the answer you were looking for
- says why if it fails, instead of leaving old figures on screen looking
  current

## Earlier in this release

## Your suppliers cannot be emailed, so now they can be messaged

**190 of your 190 suppliers have no email address and no telephone number on
file.** The Send button emails the order to the address on the supplier and
refuses without one — so it can reach none of them, and no purchase order has
ever actually been transmitted from RX5000.

Every order now carries **Send it yourself**: the same order written out three
ways, ready to paste, with one tap to copy.

- **WhatsApp** — one line per item, no columns. Where a telephone number is on
  file, Open WhatsApp carries the message with it.
- **Email** — exactly the document the Send button would have sent, so the two
  cannot drift apart.
- **SMS** — the order number, the line count, the total, and that the list
  follows. An SMS cannot carry fourteen medicines, and pretending it can sends
  half an order.

**Copying does not mark the order sent.** Only the Send button does that. An
order log that says "transmitted" because some text reached a clipboard is
worse than one that says nothing — you stop chasing an order that never left,
and the stock does not arrive.

Where a supplier cannot be reached at all the card says so, and says to put
their details on the supplier record so the next one can just be sent.

## Who approves a purchase order: nobody, and that is a setting

Asked and answered. The control is **built and enforced** — above a value you
set, an order needs a second person, the person who raised it cannot approve
their own, and the order's value is kept so that approving a small order and
then adding lines to it does not get anything signed off.

It is **switched off**, which is the default, and no order has ever been
approved at any pharmacy. Turn it on in Control Panel → Global settings:
*Orders needing approval over*. Nought means off.

**An unapproved order cannot be sent to a supplier** — Send refuses and says
why. So nothing reaches a wholesaler before it is signed off locally.

## Lay-bys have been removed

Both screens, the reports, the settings and the menu entry. Nothing real was
lost: no pharmacy had a single lay-by with a deposit on it.

## Money owed is now called Debts

Same screen, same list. Not to be confused with **Debtor accounts** below it —
those are the companies and schemes you bill; Debts is a patient who paid part
and took the medicine.

## Labels printed again has moved

Off the Controlled register, where it sat as a second table under a statutory
record, and into **Control Panel → Label reprints**, beside the audit log and
the switch log. Nothing about it changed.

## Reports read like reports now, not essays

Twenty reports opened their exported document with three or four sentences of
explanation above the figures. The longest ran to 379 characters. Each is now
one sentence saying what you are holding.

Nothing was thrown away — the explanations are kept in the code for whoever
changes the report next. They were in the wrong place, not wrong.

**On charts:** 31 of the 39 reports that have data already draw one. The other
eight say, where the chart would be, why there isn't one — amounts that run
both ways, or every figure belonging to a single row. Those refusals are right,
and drawing a chart anyway would make a claim the figures cannot support.

## Earlier in this release

## Repeats: 128 patients the system could already see

**Patient Adherence and Repeats both run off a repeats number typed at the
counter — and it gets typed on four script lines in every thousand.** So the
repeat book was empty, truthfully, while a quarter of a million dispensings
sat in the same database saying exactly who collects what and how often.

The Repeats screen now has a second list: **Looks overdue, going on how they
collect.** It reads the history instead of asking for the intention — a
patient who has collected the same medicine at least three times at a steady
interval and is now past the next one. On the live data that is **165 overdue
collections across 128 patients**, where the recorded list had none.

**It is an observation, not a record.** Nothing on that list writes a repeat
against a script, and nothing on it is texted to anybody automatically. A
patient may have been told to stop, switched medicine, moved or died, and
none of that is visible from dispensing history. It is a list worth
telephoning, and a person decides.

Three collections is the minimum, gaps that disagree with each other are
treated as collecting-when-you-remember rather than a cycle, and a gap over
six months ends a habit instead of extending it.

## A short supply is now a promise instead of a refusal

**If the shelf could not cover one line of a four-line script, the whole
script was refused — with the patient at the counter.**

The server has always been able to do the right thing here: hand over what
there is, record the balance as a to-follow, and let the patient be told when
to come back. The dispensary console never told it what was actually on the
shelf, so that path had not run once since it was written. Four to-follows
exist at the live pharmacy against twenty thousand dispensed lines, and those
four were raised by hand from a button inside a line's drawer.

Now the script goes out, the balance is written down against the patient, and
**the dispenser is told in words what was owed** — because they are the one
who has to say it to the patient.

It can only ever hand over *less* than was written, never more.

## Will call was fine

Checked rather than assumed: **265,008 of 265,740 dispensings are marked
collected**, so the 730 bags on the shelf are three in a thousand and none
has been there over 90 days. Nothing needed fixing and nothing was changed.

## A row-height miss, found and fixed

Last release said every table was on one row height. One was not: the shared
table component still ghosted its loading rows at 44, 59 or 72 pixels
depending on density — the numbers that predate the single height — so the
Stock screen drew a 59px skeleton over a 51px table. Every screen built on
that component was affected.

## Every table in the product now has the same row height

Measured off **Dispensing history** — the busiest table here — and applied
everywhere: **45 pixels**. Nothing has got taller; the tables that were
drawing short rows have come up to match.

More usefully, **the loading rows are now exactly the same height as the real
ones.** They were not. Skeleton rows defaulted to 41px and thirty-five screens
overrode that to twenty different numbers between 38 and 84, so almost every
table in the product jumped the moment its data arrived, by a different
amount on each screen. That is the movement a loading state exists to
prevent.

A row still grows past 45px where a cell genuinely runs to a second line — a
long medicine name on the Stock screen, for instance. Holding those to one
line would cut the strength off a drug name, which is worse than an uneven
table.

## Smaller things

- **Leave decisions land immediately.** Approving eleven requests in a
  sitting no longer means waiting for the screen between each one. If the
  server refuses — someone else answered it in another window — the row comes
  back and says so.
- The same for marking a holiday open or closed.
- **Editing a staff record changes only what you changed** (from the last
  release) — if you have edited anybody since, check their **Needs attention**
  entries.
- The open-drawers table in the Cash office had no styling at all and drew
  short rows. It matches everything else now.
