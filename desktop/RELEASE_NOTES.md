# Taking money says what was taken

## The till stopped guessing how people pay

The collect-payment dialog opened with **Cash** already chosen. Not because
anybody had said cash: every button on the till that opened it passed the
word "cash" through, hard-coded, and the counter call fell back to it
whenever the dispensary had made no note. A cashier pressed the one green
button, and a mobile payment went into the books as cash.

So the method is now the first question, and it opens blank. The one
exception is where somebody really did say - the dispensary's note of what
the patient agreed to - and then the dialog opens on it **and says on screen
where that came from**.

This costs a press on a cash sale. It buys a day's takings that can be
counted against the drawer.

## Three choices of equal weight, and no doubt which is chosen

Cash, Mobile and Card are the same size as each other, each about twice the
height of an ordinary button so a thumb finds them beside a queue. The one
chosen carries a heavier border, a different border colour, a tinted
background **and the word "Selected"** - four signals, because a till screen
is read at an angle in daylight by somebody in a hurry.

Press **1**, **2** or **3** to choose one without reaching for the mouse.

## What is owed, at the size of the decision

It used to be small grey print beside the invoice number. It is now the
largest thing on the dialog. It is the one figure there that cannot be put
right afterwards, because by then the money has moved.

Underneath, one running tally instead of three separate notices: a bar, what
is still to collect or what change to hand back, amber while something is
outstanding and green when the sale is settled. Change is **not** shown as
an error - handing change back is an ordinary thing a till does.

## Recording a payment is not the same as having been paid

Cash is in the drawer. A card has been approved by the machine. A mobile
payment is a message that may not have arrived yet, and the gap between "I
have sent it" and "it is here" is where a counter loses money.

So the dialog asks, separately, for the cashier to say they have seen the
confirmation **on the till's phone or the merchant line, not only on the
customer's screen**. The Confirm button will not fire until they do.

## Paying with two things at once

Add another payment and the new row opens on whatever is still outstanding,
so a customer paying forty in cash and the rest on EcoCash does not have to
do the subtraction. The method on that second row stays blank for the same
reason as the first.

Two rows that say exactly the same thing - same method, same wallet, same
amount - are called out as probably one payment entered twice. Called out,
not blocked: somebody can genuinely hand over two twenties.

The wallet last used at this till is remembered, so a pharmacy whose
customers are mostly on one wallet stops picking it forty times a day. Only
the wallet. Never the method.

## A statement you can send

The creditor's statement now has a **Download PDF** button beside Print.
Printing is right at the counter; a statement is read three weeks later in
another building, and what the pharmacy needs is a file to attach to an
email rather than a page to print and scan back in.

Every unpaid bill is on it, the ageing, anything the pharmacy is holding
that was paid in advance, and anything carried over from the previous system
shown separately with the date it was true.

## Account names go somewhere

A credit account had no page of its own, so its name was the only thing on
its row that was not a link. It has one now, and the till's account panel
links to it too.

The accounts table also says what **kind** of money each balance is - over
the limit, how many days past terms, within terms, or nothing owed - instead
of leaving somebody to check forty amounts against forty different payment
terms.

## Square corners on rounded ones

A table's header row was painted square over the rounded frame it sat in, so
the top two corners looked like two layers that disagreed. It affected every
table inside a dialog. The corners are drawn on the cells now.

# Settings, and a wait that looks like something is happening

## A password was on screen, and is not any more

The settings screen carried a row called **Database**. On a till keeping its
own file it read `./rx5000.db`, which is harmless, and that is how it was
written. Against a hosted database it printed the whole connection string -
the server, the user and **the password** - in a row anybody standing at the
counter could photograph.

The server no longer sends it. It reads two things out of the setting and
sends those: what kind of database this is and what it is called. The row
naming the server this till talks to has gone the same way; which machine a
till is on is a support question and the station id on the same screen
answers it without handing anybody an address to try.

If that screen has been photographed or shared, **the database password
should be changed.** Nothing else here is affected.

## This Till is now called Settings

Your account menu has called it Settings all along, while the navigation
called it This Till and the page itself said "This till" - three names for
one screen. It is Settings everywhere now, and every message in the product
that used to send you to "This Till, Printers" sends you to "Settings,
Printers".

## And it is laid out

It was eight cards in one tall column, each opening with a paragraph
explaining what it was. The question people actually arrive with - *is
anything wrong here* - took a scroll and a read to answer.

Now the first thing on the screen is four states in four words and four
colours: **backups**, **whether a copy leaves this machine**, **the
licence**, and **whether this pharmacy can trade**. Below them things that
answer the same kind of question sit side by side at the same width - the
licence beside the updates, the printers beside the reader - and the full
width of the screen is spent only on the two cards that hold a table.

The explanations are behind the small info icons. A paragraph telling you
what a backup is becomes furniture by the third visit; the verdict does not.

## The wait now looks like work

Dispensing is slow, and on a medical aid it is slower: the claim goes to a
switch, the switch goes to the administrator, and the answer comes back when
it comes back. The spinner beside *Dispensing RX38117 for Kudzai Musarurwa*
looked exactly the same at second one as at second six, so the longer it
turned the more it looked like nothing was happening.

It is now an orb of dots that **changes what it is doing every second and a
half** - shaping, solving, working, connecting, weaving - and the line at the
bottom of the chip now **travels all the way round it**, meets its own tail
and starts again, instead of sweeping along the bottom edge and vanishing off
the side.

Both are in the medicine pink. The edge down the side of the chip takes the
same colour, so a stack of them reads at a glance: pink is still out, green
has landed, red was refused.

**None of this makes a dispensing faster, and none of it pretends to know how
far along one is.** It is honest about being a wait. It just stops looking
like a stall.

# Ask the dispensary history a question

## The rejected claims were always there; nothing asked for them

The dispensing history had eleven filters along the top - not paid for, not
collected, reversed only, settled too, rated, unhappy, how it was supplied,
how it was paid, a schedule, a period and a search. Each one was put there
for a real question somebody had asked.

Together they made the real questions hard to ask. To see the rejected
claims you had to know which three of the eleven to set and which eight to
leave alone, which meant nobody set them, which meant the rejected claims
were not looked at.

So the question is now picked by name, in its own row above everything else:

**Everything · Rejected · Shortfalls · Fully claimed · Reversed · Rx linked
(claims) · Rx linked (cash) · Not dispensed**

and each one carries its own count. A tab that says nothing has to be opened
to find out it is empty, and ruling things out is most of what this screen is
for. Everything below the row still works exactly as it did, and now it does
one job: narrowing the answer to the question above it.

At Care Xpress, on your own data, that row reads: 290 dispensings, **62
rejected**, 47 shortfalls, 48 fully claimed, 159 against a medical aid and
131 cash.

## Some of them have a filter underneath

Under the four claim views - rejected, shortfalls, fully claimed and Rx
linked (claims) - there is a second, smaller row: **whether the prescription
behind the claim is on file**. It appears only there, because "is the paper
on file" is a question about a claim and means nothing about a cash sale, and
a control that cannot do anything where it is shown teaches people to stop
reading the controls. The schedule, the supply, the payment and the ratings
disappear the same way on **Not dispensed**, where none of them can act.

That second row answers a question that could not be asked before. Of the 62
rejected claims at Care Xpress, **all 62 have no prescription on file.**

## Not dispensed is its own table

A line on a script that was never supplied has no dispensing behind it, so it
has no time, no dispenser, no money and nothing to collect. Rather than a row
of eight empty cells, it has its own columns - the script, the date, the
patient, the medicine, the quantity and why it was not supplied - and a
button back into the dispensary to supply it now. Where no reason was
recorded it says so in words.

## And it is faster, which was the point of doing it properly

Measured against the live database rather than estimated:

- **The eight counts are one query**, not eight. Written the obvious way they
  took 7.2 seconds, nearly all of it waiting on round trips and on four table
  joins that no count ever needed.
- **A page of rows costs the same wherever you are in it** - page 1 and page
  40 of any view are the same seven queries. Nothing in it costs a query per
  row.
- **The counts are fetched separately from the rows**, so the list you are
  waiting to read never queues behind them.

# The picture is what was in the box

Three things about photographing a script, all of them reported from the
counter, and one of them was quietly costing claims.

## What you framed is what you get

> "The picture result has longer height than what I would have originally
> captured, it also looks too zoomed out comparing to what I was seeing when
> I was capturing."

Exactly right, and the arithmetic says why. In Prescription mode the phone
asks its camera for a 2560×1440 frame — **landscape** — and shows it in a
**portrait** viewfinder, which fills the box and throws away what will not
fit. On a handset you were looking at the middle 39% of the frame. The
shutter then saved the *whole* frame.

So a script lined up inside the corners came back as a photograph of the
counter with a script somewhere in the middle of it — and the reading that
followed had a third of the pixels on the handwriting it was trying to make
out.

The shutter now saves exactly the rectangle the viewfinder was showing: same
shape, same centre, nothing extra. On the measurements above that is a sheet
arriving **996 pixels across instead of about 620**, so this is a better
reading as well as an honest one.

## Putting the picture away no longer loses it

Asked directly: *after I have taken the lines I want, if I press "Put it
away" and then dispense, is the photograph still filed?*

It was not, and that was a real fault. One button carried two meanings. On a
reading nobody had accepted, "Ignore it" threw the capture away — correct. On
a reading whose lines were already on the script, "Put it away" did the same
thing, so the dispensing was sent with no photograph: nothing was filed
against the script, and the funder received the generated claim copy alone.
No warning, and the only sign of it would be a refused claim weeks later with
no prescription behind it.

Now "Put it away" means only that you are finished looking at the picture.
The photograph stays attached and goes to the funder with the claim, whether
the claim is paid, short-paid, or the patient is paying cash — in which case
there is no funder, and it is still filed as the pharmacy's own record of the
paper. "Ignore it", on an offer you never accepted, still discards it.

A new script clears it, as it should: the photograph belongs to the script it
was read onto, and leaving it behind would file one patient's prescription
against the next one's claim.

## A medicine spelt the way the camera read it still finds its shelf

Until now, finding the medicine a photograph had read meant looking for your
catalogue name *inside* the words that came back. One wrong letter and the
shelf went quiet. Measured against your own 2,940 medicine lines, that found
the right row first **4 times in a hundred**, and found nothing at all **75
times in a hundred** — which is also why the suggestions underneath a line
were often thin or empty.

Your catalogue is now kept in a small index the reading can ask properly.
It files every name four ways — the word, its first four letters, the word
with its vowels taken out, and that again with any one letter missing — so
the ways a camera and a doctor's hand actually go wrong all land in the same
drawer:

- **AMOXYCILLIN** finds AMOXICILLIN, **FRUSEMIDE** finds FUROSEMIDE,
  **SULPHATE** finds SULFATE.
- **ANTALGIC** written ATALGIC, **CONCERTA** written CONERTA — a letter lost
  in the middle of the word no longer hides the row.
- **LASIX** finds the furosemide you stock and **DIAMET XR** finds the
  metformin, because a name in brackets is indexed as the medicine it is.
- **SODIUM** or **HCL** left off the paper costs nothing.
- The strength on the paper decides between two rows of the same medicine —
  a 200mg line is not answered with the 400mg tablet.

On the same measurement: the right row first **47 times in a hundred**, in
the first three **68**, and the right medicine in the first three — allowing
a different pack size or flavour, which is a question for you and not a
mistake — **83**.

### Then we tested it on your own handwriting instead

The measurement above misspells your catalogue names on purpose, so it only
proves the index handles the mistakes we thought of. The real test is the 23
photographs of real scripts already on file here, scored against the 43
medicines **your own dispensers then chose off those same pieces of paper**.

That test found two things that mattered far more than the matching:

- **The index was only looking at the medicine shelf.** Of the 305 lines ever
  dispensed on a script here, **187 — 61% — are rows your catalogue files as
  front shop**: PREGABALIN 165MG, TENORIC 50MG, PREDNISOLONE 5MG and
  SULPIRIDE 200MG among them. `category` says where a thing sits in the shop,
  not whether anybody is prescribed it, so the reading now searches
  everything you stock. It is 16,622 rows rather than 2,940.
- **It gave up on the page too early.** It read the lines from the top and
  stopped once it had enough rows — and a prescription begins with a
  letterhead, a patient, an address and a date. The medicines at the bottom
  were never looked up at all. Every line is read now, and every line's best
  guess is put forward before any line's second.

Against those 23 real photographs, before and after:

| | the dispensed row was offered | it was chosen |
|---|---|---|
| before | 23 in a hundred | 4 in a hundred |
| after | **53** | **25** |

Allowing any row of the same medicine at the same strength — which is as much
as anything can be held to on a catalogue that holds eight rows of
`CIPROFLOXACIN 250MG 100S` differing only in punctuation — it is offered **62
in a hundred**.

**That is not good enough yet and we are not pretending otherwise.** Most of
what is still missed is the photograph rather than the matching: pages where
the camera returned `Ohyasure 15mg` for TENORIC and `Encab day po cleft th`
for a whole line. The next piece of work is to give the reading the patient's
own last dozen medicines and the prescriber's usual ones, because a chronic
patient repeats and that is a stronger clue than any spelling.

It is still a proposal and still asks. **What this does not do is choose** —
it never puts a medicine on the script, and a strength is never guessed. And
it only ever offers something your own shop stocks.

Reading a whole page against all 16,622 rows takes about half a second.

## Waiting looks like waiting

While a script is being read, the patient box, the prescriber box, the
medicine box and the first three table rows now stand there as skeletons —
the same way every other screen in this product waits. The line that used to
sit under the fields saying "Reading the script that was just photographed"
is gone: it said in words what the skeletons above it were already saying, in
a box that then vanished and was replaced by a different box.

The notice when somebody's phone moves your screen stays. That is the part
you need if you were looking somewhere else.

## Smaller things in this build

- On a photograph that could not be read, "Put it away" now sits under the
  picture, the same arrangement as every other state of that strip.
