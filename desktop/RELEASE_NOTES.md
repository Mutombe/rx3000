# What is new

## The till holds as many bags as the customer is carrying

Adding a second script to the till used to replace the first one. A customer
with three bags had to be served three times, or the cashier found out at the
receipt that only the last one had gone through.

The counter now holds all of them. Each bag is a row in the table with **its
own figure**, each has its own **remove** button, and the total underneath is
what the customer hands over once. Front-shop goods scanned alongside them go
onto the first bag, so there is no extra invoice for a chocolate.

**The green "Adding to RX…" bar is gone.** It named one bag, which is not a
thing that can be said about three, and the only job it had left was being the
way to take a bag off the till - which is now a button on the row itself.

**Each bag keeps its own invoice and its own claim.** They are not merged into
one sale, and that is deliberate: a bag's claim has already been priced by the
medical aid, and re-raising it would break the link between a claim number and
the medicine it paid for. What is shared is the payment, not the record.

**The change is counted once**, on the last bag settled, so it is the change
for the whole counter rather than three part-figures. If a payment is refused
part way through, it stops, says which bags were paid for, and says plainly
that no change has been given - the rest are still in Awaiting payment.

**Cards and split payments still take one bag at a time**, and this is a limit
rather than an oversight: a card is authorised against one invoice, and the
bank statement is matched to a sale by that authorisation code. One swipe
against three invoices reconciles to nothing.

## The medicine search stopped disappearing

Typing a short product code into the till's box - **AMOX500**, **ORS200**,
**VIT1000**, **BP200** - searched the *sales* and reported nothing about a pack
sitting on the shelf behind the counter. Two releases ago the box learned to
recognise script and claim numbers, and anything four letters or fewer followed
by digits looked like one.

Nothing is hidden now. Both searches run: the scripts appear, the medicines
appear under them, and whoever is holding the thing can see which it is. There
is no way to tell "ORS200" apart by its shape, so the box stops trying.

It also starts narrowing from the **first** digit rather than the third, so a
script number filters the list as it is typed instead of staying blank until
the fourth keystroke.

## The till is one screen and never scrolls

A till is a working station, not a document. The page now fits the height of
the screen whatever is on it, and the things that grow scroll **inside
themselves** - the basket list, the awaiting-payment table - exactly as the
dispensary console already worked.

Two measured constants are gone with it. The console used to subtract a fixed
212 pixels for the bars above and below it, which was right for one
arrangement of the screen and wrong the moment anything conditional appeared:
the Adding-to bar, the no-drawer notice, or the banner that says the server
needs restarting. The page was then too tall by exactly the height of whatever
was showing. Nothing is assumed now - each bar takes its own share and the
console takes the rest.

The awaiting-payment search box and the actions bar stay put while the rows
scroll under them, rather than sliding away with the list.

## The no-drawer notice is a third of the height

The card that says a drawer has not been opened was 66 pixels of a screen the
basket needs. It is 26 now, saying exactly the same thing: its sentence was
only ever one line, and almost all of its height was the button beside it,
which is now a plain link. Opening a drawer from the Cash Office and from the
payment dialog is unchanged.

## The dispensary box takes a script number too

Typing a number into the patient box now searches the **scripts**, live, a
letter at a time, the same way typing a surname searches the patients. A
script number, a **DR** number from the prescriber portal, a draft reference,
or a **claim number** off the claim copy - any of them. The arrows walk the
matches and Enter opens one, and a script opened this way behaves exactly
like one taken off the worklist.

There is **no new field**. The band asks three questions already, and a fourth
box for "which script" would mean deciding what kind of paper you are holding
before you were allowed to look it up. The box works it out.

A dispenser holding a claim copy was the last person in the building who could
not find anything by the number in their hand: the till could, the register
could, and the dispensary could not.

## Several bags, one payment

The list of bags awaiting payment has had tick boxes for a long time and
nothing to do with them. Ticking five and being offered a spreadsheet is not
what anybody was ticking them for.

They now carry three actions, and each one is a single decision that honestly
covers every bag ticked:

- **Take the money.** One method, chosen once, for a customer collecting
  several bags. Each bag is settled for what IT owes and prints its own
  receipt, so the register and the medical aids see exactly what they would
  have seen had you taken them one at a time.
- **Round each.** Every ticked bag moves to **its own** nearest round figure,
  inside this pharmacy's rounding limit, each recorded as rounded with who
  asked and when. Five round figures do not add up to a round total: this
  makes each bag easy to hand over, not the sum. A bag with no rounding
  within the limit is left alone and named rather than quietly skipped.
- **Hand over.** For bags a scheme covers in full, where there is no money to
  take and what the patient is waiting for is the slip.

**Card is deliberately not offered for several bags at once.** A card payment
is authorised per sale, with its own authorisation code, and the card
reconciliation matches a bank statement line to a sale by it. Five bags on one
swipe is one statement line against five sales, which reconciles to nothing.
Card stays on the bag's own row.

A till with no receipt roll gets one sentence instead of a print dialogue for
every bag, and every receipt can still be printed again from the register.

## A second script no longer ends the first one

Putting a bag on the till to ring more goods onto it, and then doing the same
with a second bag, **replaced the first silently** - and the basket stayed
where it was, so goods rung up against one bill became goods on another. The
first bag left the counter with nothing said about it.

It now asks, says which bag is being put down and what happens to the items
in the basket, and only asks when there is something to lose. To take the
money for two bags at once, tick them both in Awaiting payment instead.

## The till finds a bag by any number you are holding

Four pieces of paper reach a counter, and which one somebody is holding is not
a question they should have to answer before they are allowed to look it up:

- the **invoice** number off the slip
- the **patient's name**
- the **script number** off the bag's label
- the **claim number** off the claim copy

The claim number was missing, and it is the one that arrives by telephone -
a patient asking about a claim, or a medical aid querying one. The only route
from a claim number to its sale was to open the claim, read the sale number
off it, and type that in instead.

It was also missing twice: the awaiting-payment list and the register each had
their own copy of the search, which is how the register came to answer about
three of the four. There is now one definition and both screens use it.

**And the till's box no longer only understands "RX".** Scripts written by the
prescriber portal carry a **DR** number, and typing one found nothing at all -
the box searched the medicine catalogue for it and said it could not be read.
Any script, claim or invoice number is recognised now.

## Rounding switched off is switched off

A pharmacy that sets its rounding limit to **zero** - which is how rounding is
turned off - still had the counter able to ask for up to **ten units more**
than the figure the arithmetic produced. Only upward, so nothing on any screen
looked wrong and the money came in, which is the direction nobody checks.

Zero now means off in both directions. No pharmacy currently has a limit set,
so nothing changes today for anybody; the setting binds from now on, which is
what reading it is supposed to mean.

## A claim is billed in the money of the fund it reaches

A medical aid that trades in both currencies is **two funds** at the switch,
and the fund a claim is sent to is what decides what its figures mean - the
claim format carries no currency of its own at all.

A claim was being **sent** to the fund the medical aid itself names for that
membership, and **priced** off the fund linked to the patient's scheme row.
Where those two disagreed, the claim asked the right vault for the wrong
money. A US dollar card sitting on a ZiG scheme row: a **26.00** script was
multiplied by the ZiG rate and a **US dollar** fund was asked for **910.00**.

Both halves now read the same fact. The fund the medical aid named for that
membership decides where the claim goes **and** what money it is in. Where
they have named nothing, or named a fund this pharmacy does not hold, the
routing and the money fall back to the scheme's own fund together.

**This corrects what the last release said.** 1.8.164 reported that the funder
had started answering ZiG funds with "USD", and that nothing was wrong with
the money. The funder was right and we were wrong: those claims really had
gone to US dollar funds. The claim panel still shows this pharmacy's own
record - which is now the correct one - and a disagreement with the funder's
answer is written to the support log rather than quietly overruled.

**Thirty-nine insured patients were affected.** A claim already answered by
the funder in the wrong money has to be reversed and re-claimed by hand; this
release cannot do that retrospectively. Three were still standing when it was
found.

## The till takes the money sooner

Ringing up a sale wrote the lines, the stock movements, the batch allocations
and the shelf figures **one medicine at a time**, and read the shelf once per
line on top of that. A five-item basket spent about **forty** separate
journeys to the database doing work that only has to happen once.

The whole basket's stock is now read in one go, every medicine is locked
together before any of it is read, and the writing happens once for the
basket instead of once a line. A five-item sale is **a little under half**
the journeys it was; an eight-item one is **not much over a third**. Nothing
about what is recorded has changed - the same lots, in the same rotation, with
the same allocations behind every line, which is what a void and a recall are
read out of.

Two other things that were quietly costing a cashier time now happen after the
receipt rather than before it: the ledger posting was already moved, and the
note that records how a bag was paid for has joined it.

## Asking whether your drawer is open is instant again

The till asks that when it opens, and again before it will take money. The
answer carried the drawer's running totals, and those were worked out by
asking the database about **each sale in the drawer separately** - so the
question got slower all morning, and by mid-afternoon "is my drawer open" cost
more than ringing a sale up. It is now one question whatever the drawer holds.

## The till opens on two questions instead of nine

Opening the till asked for eleven things at once: the currencies, the drawer,
the bags awaiting payment, what is out with a driver, the last receipt, and
more. None of them was slow on its own; there were simply eleven of them, each
with its own trip to the server, with the first customer of the morning
already at the counter.

They are now two: what this till **is**, and what is **on** it. The second one
is re-read every twenty seconds all day, by every till in the shop - so that
alone is three quarters fewer requests, for as long as the shop is open.

Each part still answers for itself. If one of them cannot be read, the screen
says so about that part and the rest of the till carries on exactly as before:
a reprint that cannot be offered still says so on the button, a delivery
marker that cannot be fetched still lets the bags at the counter be settled,
and a list that could not be read is never drawn as an empty one.

## A reversed dispensing says so, and offers nothing

In Dispensing History, a claim you had taken back still showed its full set
of buttons — file the script, print the label, and a menu offering to add it
to a bill or withdraw it. There is nothing left to do to a reversed claim,
and every one of those either refuses or does something nobody meant.

The row now carries a single word in that column:

> **Reversed**

Only the Reverse icon itself used to be withheld. The other three stayed.

**The column has not moved.** The label spans the whole of the controls cell
rather than sitting in one of its slots, so the paperclip, the printer and
the dots on every other row stay exactly in their tracks, and the rows stay
the same height. Measured, not eyeballed: every row's controls end on the
same edge, to the pixel.

The row is still a link to the dispensing, and still exports with the rest.
The reversal itself — what went back, when and why — is on the **Reversed**
tab, as before.

## "The shelf holds it" — and now the console agrees

Pay & dispense refused scripts with the medicine visibly on the shelf:

> 3 lines want more than the shelf holds, starting with ELTROXIN 50MCG.

**The quantity column was showing the wrong shelf.** A script opened from
the worklist carried no branch figure, so the console fell back to the
whole pharmacy's count — every branch added together. ELTROXIN 50MCG reads
**870** that way. Central Ave holds **15**. The Finish check was asking the
right question of the right shelf and getting the right answer; the number
printed beside it was a different shop's.

Every figure in the dispensary is now this branch's, on a script opened
from the worklist as much as one typed in from scratch. The whole-pharmacy
count cannot stand in for a shelf anywhere on the screen.

**And a short line now tells you where the medicine is**, because it is
almost always somewhere:

> There are 15 of ELTROXIN 50MCG on this shelf and this line wants 30.
> Care Xpress Chinamano has 750.

That is a transfer you can raise in a minute instead of a sentence with
nothing to do about it.

**Two things this was not**, both checked against your own stock before
either was believed: it was not pack sizes — the dispensary counts units on
both sides of the comparison — and it was not stock without an expiry date,
which still goes out exactly as it did, by your decision. The console's
count and the Finish check now agree to the unit on all three branches.

## A dispensing says which part of it is taking the time

Pressing **Dispense** used to show one word for four seconds. It now names
the stage:

> Writing the script…
> Asking First Mutual Health to settle the claim…

**This does not make it faster, and it is worth saying why.** Measured
against the switch: the claim takes **3.2 seconds on average** and up to
7.7, and that is the medical aid deciding what they will pay. It cannot be
shortened, and it must not be guessed at — a verdict reported before they
give one is the wrong money taken off a patient. What changes is that you
can see what is being waited for, and bag the medicine while it happens.

The supporting documents and the fingerprint check were already off this
path; they do not add to the wait.

## One warning about the fingerprint, not two

A scheme that verifies members by fingerprint said so twice in Pay &
dispense, one line under the other, each with its own warning triangle —
the second four times longer than the first. The short one now carries the
warning colour and the long one has gone.

Nothing about what is allowed has changed: the **Take the print** button
and **Going without a print** are where they were, and the dispensing is
still held until you do one or the other.

## A membership number finds the patient, even one you have never seen

Type a membership number into the patient search. If they are on file, you
get them — including when the card is written down differently to how you
typed it. A quarter of this book stores the dependant code glued onto the
number (`2015582351-00`), and searching `2015582351-01` used to find
nobody and invite you to add a patient who was already there.

**And if the card really is new, the search keeps going.** It offers the
sixteen medical aids; tap the one on the card and it asks them who holds
that membership:

> **FIRST MUTUAL HEALTH holds this membership. Add whoever is collecting:**
> TAKUDZWA MASANGO   00 · active   **Add**
> PRISCA MASANGO     01 · active   **Add**

Tapping **Add** creates the patient from **their** answer — their spelling
of the name, their date of birth, their national identity number, the
dependant code they know the member under, and the fund they settle on. No
name to type, no card to re-read, and no lookup to run afterwards: it has
already happened.

**Why it asks which medical aid.** NH263 answer one administrator at a
time — there is no question that means "who, anywhere, holds this number".
One tap is the whole difference, and it beats asking sixteen of them while
somebody waits.

**Nothing is written until you tap Add.** Asking costs nothing and changes
nothing.

**And Add does not keep you waiting.** The list closes, their name goes
into the patient box, and the record is made behind you - a message tells
you when it is done, or names them and says nothing was saved if it could
not be. The pause that used to sit on that button was the system asking
the medical aid a second time to confirm the details, which it still
does; you simply no longer watch it happen.

**Somebody else on the same card?** The people you already have on file
are listed first, as normal, and the offer to ask their medical aid sits
underneath them - because one membership is a household. A father on file
no longer hides the daughter who is standing at the counter.

> A medical aid does not send allergies or chronic conditions. A patient
> added this way has none on file, and the check at Finish reads exactly
> those — so add them before dispensing.

## The console says who, who prescribed it, and who pays — by colour

The three fields across the top of the dispensing console now carry the
colours this product already uses for those things everywhere else: the
patient's blue, the prescriber's green, the money's amber. **Empty or
filled** — the placeholder takes the colour too, which is the state you are
looking at while deciding where to type.

**The medical aid field now shows the currency instead of the membership
number.** The number is on the card in your hand and on the patient's
record; standing in that field it told nobody anything. The currency is
what that field is for — and it is **the medical aid's own answer**, so it
appears when the lookup lands and shows nothing before then. A currency
guessed from a scheme's name is exactly the guess that had counters asking
patients "USD or ZiG?" while holding their card.

**The truncated identity number has gone from the patient field.** `ID
63-19284…` cannot be read off, checked or typed — it is the shape of an
identity number, not one — and it was taking half the width of the one
field whose job is to say who this is. The whole number is on the hover and
in the patient's record.

**The performance shortcut has gone from the console's toolbar.** That
screen is unchanged and still in the navigation, where a manager reaches
it; the dispenser's toolbar is for the patient in front of them.

## Nobody presses anything to work out a dependant code

The **Work out the code** button has gone from the patient form. The moment
you leave the membership number — Tab, or Enter — the medical aid is asked,
and a small spinner appears **on the dependant code field itself**, which is
the thing being worked out and the box you are about to land in.

**You can type the code yourself while it spins.** The two do not fight. If
you finish first, yours stands until the answer arrives; if the medical aid
disagrees with it, theirs replaces it when you leave the field or save,
because theirs is the one the claim is adjudicated against. Nothing is ever
snatched out from under you mid-keystroke.

**Enter now moves to the next field** anywhere in the patient form, instead
of saving. Working down the fields by keyboard used to post a half-finished
patient from the second box. Save is still a press on Save.

The button stays in the dispensary console, where the code comes off a
record somebody may have set deliberately.

## One gesture for taking something off

The patient field in the dispensary console carried five small buttons —
allergies, repeats due, prescription history, patient details and change
patient. Four of them opened panels that **F2**, **F9** and the lane already
open, so they are gone, and in their place is a pencil that opens the full
patient record for editing.

The cross stays, because it is not a shortcut: it takes the patient off the
script.

**And a line is now removed from the dispensing table with that same
cross**, not a bin — one shape for "take this off", wherever you meet it,
in the same red it has always turned on hover.

> Allergies no longer show as a count on the patient row. They are still on
> the patient's details, and the check at Finish still blocks a line the
> patient is allergic to.

## Two fields are the whole of a lookup

Measured against a live card: asked with **only the medical aid and the
membership number**, a medical aid answers with the administrator, the fund
code, and every beneficiary on that membership — each one's dependant code,
their standing, and whether they hold a fingerprint.

So the dependant code and the fund are **answers, not questions**. Nobody
should be reading a suffix off a card, and nobody should ever have been
asking a patient whether their card is in US dollars or ZiG.

**The patient form is arranged around that.** Medical aid, member number and
Dep. now sit directly under the last name, before the identity fields,
because those four together are the whole of a lookup — and the dependant
code can be watched filling itself instead of being discovered further down
a form.

The medical aid field no longer flashes "No schemes are on file yet" while
the list loads.

## A spelling mistake no longer fails a lookup

If the name on file is a letter or two out, or the first and last names are
in each other's boxes, the medical aid's answer used to be thrown away and
the counter was told the aid had nobody on that membership.

**The name is now corrected to the medical aid's spelling.** Theirs is the
one a claim is adjudicated against, so a difference is a typo waiting to
refuse a fingerprint, not a second opinion. It happens only where the aid's
answer matches that person, and the line that appears says so.

**And where nobody matches, the people are offered instead of a refusal:**

> **This membership belongs to:**
> 00 — TAKUDZWA MASANGO (active)
> 01 — PRISCA MASANGO (active)

Tapping one fills that person in — their name, their dependant code, their
date of birth, identity number and telephone number. Not just a two-digit
code.

Every field remains typeable. Anything filled in can be typed over, and the
next lookup keeps helping.

## A membership is found even where the name on file is misspelt

A medical aid answered a membership enquiry correctly four times in a row —
naming the beneficiary, their dependant code, their date of birth and their
telephone number — and the screen said:

> FIRST MUTUAL HEALTH have nobody on this membership number under 00, 01,
> 02, 03, 04, 05.

**The medical aid was right and we were throwing their answer away.** The
record held the patient's given name in the surname box and with one doubled
letter. The swapped boxes were already forgiven; the spelling was not, so the
answer was discarded and the screen reported it as the aid having nobody on
the card. Changing the dependant code by hand asked again and failed again,
for the same reason — a loop with no way out, and the message blamed the
medical aid's records for a typo in ours.

**A misspelling no longer loses the answer.** A doubled or dropped letter, or
a middle name the aid carries and we do not, still finds the person.

**It stays narrow on purpose, because this decides which member of a family
is at the counter.** A near miss is never taken as the aid's word: it is
accepted only where exactly one person on the card is close and nobody is an
exact match, and the line then says so and asks you to check the spelling
against the card. Where two people on one membership are both close, neither
is chosen — that is a family, and which of them is collecting is yours to
say.

## The medical aid fills in what it already knows

A membership enquiry comes back with the member's **date of birth, national
identity number and telephone number** — the medical aid's own record of
their own member. Those were read off one screen and typed into another.

They now fill themselves in on the patient form, and the line that names the
dependant code says which fields arrived that way.

**Only ever into an empty field.** Anything already typed was put there by
somebody holding the card, and a card beats a medical aid's file — people
move house and change their number long before their aid is told. The
patient's name is deliberately left alone: where the match was a near miss
the two spellings disagree, and that is not ours to settle.

So adding a patient on a medical aid is now: choose the aid, type the
membership number. The dependant code, the fund, the date of birth, the
identity number and the telephone number all come from the aid.

## The medical aid list is medical aids, not currencies

Choosing a medical aid used to mean choosing from thirty-eight entries, and
most of them were not medical aids. They were one medical aid several times
over, split by currency and by mechanism:

> CIMAS Medical Aid · Cimas Usd Manual · Cimas Zwl Manual ·
> Cimas Usd Biometric · Cimas Main Biometric · Cimas Healthguard Biometric

Six entries, one society. There was nothing on the screen to choose between
them on, so the only way to settle it was to ask the patient which currency
their card was in - while holding their card.

**The list now has fourteen entries, one per medical aid.** Which fund
underneath it a claim is paid on is the medical aid's own answer, asked when
the membership is looked up, and it was never a question for the counter.

**Nothing has become harder to find.** Each entry is still searched by every
row it stands for - the old names, their codes and their funds - so typing
"Cellmed Zwl Manual", as you may have for years, still lands on Cellmed.

**And nobody has been moved.** A patient already on a particular fund stays
on exactly that one; the screen simply now shows the medical aid's name
instead of the variant's. Saving a patient without touching the field changes
nothing about them.

This is on the patient form, the dispensary console and the cover panel.
Price rules still name a specific fund, because that is what a price rule is
for.

## A fingerprint now goes to the same fund the lookup was answered on

A medical aid's fingerprint vault is per fund, so a print sent under the wrong
fund of the right society is refused with no reason given - and that refusal
was being shown to the pharmacist as though the patient's finger were the
problem.

The fund the medical aid itself names is recorded when a membership is looked
up, and claims, enrolments and fingerprint checks all prefer it. That only
worked for a medical aid somebody had already mapped to a fund by hand. For
the 27 of 38 that were never mapped, nothing was recorded and every print went
out on a guess. Now the administrator is found the same way the counter's new
**Work out the code** button finds it, and where that administrator runs only
one fund it is filled in without asking anybody.

## The dependant code is worked out, not guessed

**On the patient modal, nobody has to ask.** Type the medical aid and the
membership number and the aid is asked by itself a moment after the typing
stops, because the patient's name is already filled in above. In the ordinary
case the dependant code fills itself and a line says whose answer that was.
Where the aid names several people, each one is offered by name and tapping
the right person sets the code.

In the dispensary console there is a **Work out the code** button instead,
because there the code comes off a record somebody may have set on purpose, so
it is asked for rather than assumed.

**It works before the patient is saved.** That was the whole problem. Until
now the only membership enquiry needed a saved patient record, so every check
happened after the form was submitted: save, see a red mark, go back, edit,
save again.

**And the funder underneath the medical aid is no longer the user's problem.**
Every fund a society runs shares one administrator code, and the administrator
is who answers an enquiry - so choosing between two rows for the same medical
aid could never have changed the answer. The administrator is now found from
the medical aid itself, from a sibling row where that one was never set up, or
from the shipped funder list by name. The fund, which is the part that decides
the verdict and the currency, is asked of NH263 instead of guessed at.

Nothing is written while this is being used. A form that is abandoned leaves
no record behind.

## The medical aid's own beneficiaries are no longer withheld

When a medical aid names the other people on a membership, the membership
panel now shows them - the dependant code, the name and their status word, as
the aid sent them. Their answer was being read, counted, and the names thrown
away unless they disagreed with the patient's, which meant the one question a
counter cannot answer from the card in their hand was the one piece of the
reply we discarded.

Birth dates, identity numbers and telephone numbers come back in the same
reply, and as of this release they are kept — see **The medical aid fills in
what it already knows** above. Addresses are still not.

## A dependant code of one digit is now asked the way the funder writes it

Medical aids number a dependant with two digits: 00 for the member, 01, 02 and
so on for a family. A record that held the code as a single digit — "3" rather
than "03" — was asked under "3", then under "01", then under "00", and **never
under "03"**, which is the one form that is actually that patient's. Three
questions to the funder, a blank from all three, and a counter told the medical
aid has no beneficiary on a membership the aid knows perfectly well.

Half this product already knew the rule: the code lifted off the end of a glued
membership number has always been padded to two digits. The dependant code
field itself was read exactly as typed. Now both follow the same rule.

Nothing was reordered. What is on the record is still asked first and the two
fallback codes still come last, so every lookup that works today works
identically; the extra form is asked only where the record holds a single
digit.

## Every member lookup now says which beneficiary it asked about

A lookup can put several questions to a medical aid before one is answered —
different dependant codes, and the membership number both with and without a
code glued to its end. When it failed, it said so. When it **succeeded** it
said nothing, so a green tick that answered on the card's own details looked
exactly like one that answered on the third guess.

That is the first thing worth knowing when the aid then refuses a fingerprint
without giving a reason, because it usually means the print and the beneficiary
the aid was asked about are two different people. Answering it used to mean
asking the medical aid for their own switch log.

The membership panel now ends with it in plain words — which dependant code and
membership number they answered about, and which earlier attempts drew a blank.

## The card follows the funder's own answer

When a funder answers a membership lookup, they often answer on a different
card from the one on file: the dependant code they really know the member
under, or the membership number with the glued suffix taken off — 958 of
CareXpress's 3,950 patients are held as "2015582351-00", which their platform
matches nobody on. The record was being corrected to match. **The dispensing
console was never told.**

So the database was right and the screen went on sending the old card — on
every claim, every enrolment and every fingerprint verification after that.
The funder's vault was asked about a beneficiary the finger did not belong
to, held a print for that member, and refused it with no score and no reason.
Which is why the counter saw *"has rejected the patient's fingerprint for no
stated reason, please use index finger or wipe your sensor"* on the very next
patient they had just claimed for. Nothing was wrong with the finger or the
sensor.

The console now takes the correction, says which card changed and why, and
asks for the print again — because one taken against the old card is not
evidence about the new one.

This is what removing the patient and searching for them again was working
around: that re-fetches the record and unfreezes the card fields. Re-adding a
patient changes nothing at the funder, which is what proved the fault was on
our side.

## A fingerprint belongs to one claim, and now ends with it

Four things about a print stayed on the dispensing console after a script
was finished: the print itself, the funder's verdict on it, the decision to
go without one, and a waiting recapture. None of them was ever cleared by
finishing.

So on the next dispensing for the same patient the row still read
"**matched this print**" about a claim that had already gone — reported from
the counter, and right: that line is the one piece of reassurance on the
screen that must never be stale.

The quieter half mattered more. The **template** was still in hand, so the
next claim travelled carrying the previous claim's fingerprint under a row
that looked answered, and nobody was asked for a new one. And a claim one
dispenser deliberately sent on the funder's bypass put the **next** claim on
that bypass too, with no reason given and nobody told.

All four now end when the claim event does — a new script, a changed card, a
changed patient, or a dispensing that has been sent. A dispensing that was
**refused** keeps them, because a refusal is not a claim event and the
patient should not be asked to put a finger down again for our retry.

This is also why removing the patient and searching for them again made the
reader work on the next try: blanking the card fields was the only action in
the product that cleared any of it.

## A swipe taken in ZiG can be put right

A dual-account card machine decides the currency when the customer taps —
after the cashier has already pressed the green button on a tender that
opened in US dollars. So a 665.00 ZWG swipe went into the shift as a USD
swipe of 19.00, the cash-up sheet asked for nineteen dollars nobody had
taken in dollars, and the cashier was short at the cash office for money
that was never missing.

**How it was actually paid** now moves the currency as well as the
instrument. The same money is written down again in the currency it really
arrived in, at the rate of the day the sale was taken — 19.00 becomes 665.00
ZWG, which is the slip to the cent. What the sale is worth, what was
tendered, what the funder was told and what the books say do not move. Only
the column the cash-up files it under.

A manager opens the sale, presses **How was this actually paid?**, chooses
the card and then ZiG, and says what happened.

## The cash-up sheet shows both currencies at once

An instrument that took money now shows **every** currency it can take, side
by side: how much was a USD swipe and how much was a ZiG swipe, together, in
front of whoever is counting. A currency that took nothing used to be folded
away with the wallets nobody used that day, so a cashier holding a ZiG slip
had nowhere on the sheet to put it.

Each of those boxes says, on the row, that the figure goes in US dollars —
typing the ZiG figure off the slip would otherwise report a variance of six
hundred and sixty-five against a row worth nineteen.

## Taking a dispensing back, from the list

Every claim row in the dispensary history carries a reversal control, in
front of the filing icon, and it asks for the reason exactly as the console
does. Not on a cash sale, and not on one already reversed.

## A shorter dispensary history

The Money column has gone. It held the invoice number, what was owed, what
the scheme pays and the claim's verdict in one cell, and the counter reads
this screen for what went out rather than for what it cost. The sale is a
click away on the row's own menu, where it always was.

The Unhappy filter has gone with it — it narrowed on a rating only a review
link can set. The date and script columns were sized for text they never
hold, and that width is now with the buttons at the end of the row, which
sit on one line again.

## Undated stock is stock

A branch loaded from a stock export has no expiry dates on its opening
shelf — Lobengula has 287,935 units like that. The dispensing table counted
those as **not there**, so every line drew as out of stock and the dispenser
was asked to override the shelf to hand over medicine sitting in front of
them. The check at Finish had always counted it, so the two screens
contradicted each other about the same shelf.

The quantity column now shows everything the branch may hand over, undated
included, with a note saying how much of that total still needs a date. The
date is asked for once, at Finish, off the pack.

## A typed label stays inside its border

A typed label was fitted to the sticker down the paper only, so a long line
ran out through the border. The widest line is now measured too.

## A manager may do anything a pharmacist may do

Twenty-three places that named a pharmacist — claims, payables, price rules,
the ledger, the approvals — now name a manager too.

## Underneath

A report export built the whole spreadsheet in memory at about three
kilobytes a row. On a long report that was more than the server had, and it
took the server down with it — three times in one morning, with every till
reading "No connection to the server". Exports now stream, and a report too
large to put in one file says how many rows it found and asks for narrower
dates instead of failing.
