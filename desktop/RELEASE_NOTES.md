**A claim asks for a fingerprint when the funder wants one, and not otherwise**

NH263 describe three ways a claim can carry a biometric signature, and this
dispensary's claims were all going out the same way: with the funder's
documented bypass on them, stating that no print was taken. Their own
specification says that bypass must not be a default and is enabled per
provider, and the funders differ. Generation Health accept it and say so on
the claim. First Mutual Health refuse the claim for carrying it, and their
refusal is otherwise an acceptance: the medicine, the member, the money and
the practice were all in order.

So the bypass is no longer sent to a funder who has said they will not take
it, and no list has to be kept up to date: the first refusal is enough, and
the claim after it goes without one.

Where a funder will not accept the bypass and has no fingerprint on record for
the member, there is now something to do rather than nothing. The dispensing
screen says to enrol the member on the reader and then take their print, which
is the order their specification sets out, and the claim goes once it is
signed. That case used to be sent as a bypass and refused every time.

Two further rules are now the funder's own rather than one setting for
everybody. A fingerprint matched earlier the same day stands in for a fresh
one only for the hours that funder has agreed to, and where a funder has
agreed to none, the print is taken again. A beneficiary under seven, and one
the funder records as having no readable fingerprints, are unchanged: no print
is asked for and the screen says which of their rules is carrying the claim.

Nothing here asks the counter a question it cannot answer. Which case applies
is worked out from the funder's own answer about that member, taken when the
patient was chosen.

**The patient pays what the funder says they pay**

A funder's answer carries their own figure for the patient's share, and it is
not always the bill less what they allowed. A levy is a charge they expect the
counter to collect rather than a reduction in what they pay; a generic
surcharge and a limit reached work the same way. Their dictionary defines the
field as the total due by the patient, levy and surcharge and short payment
included, and that is now the figure the till is asked for.

It can only raise the patient's share, never lower it. The field is optional
in their own specification, so a funder that leaves it out looks exactly like
one saying the patient owes nothing, and nothing the pharmacy is owed is given
away on a field that might simply be absent. What the funder allows sets the
floor and the bill sets the ceiling.

Adding something off the shelf to a dispensed bag used to work the levy back
off the bill. It no longer does: the funder's figure stands and the rest moves.

**A membership is checked against the person at the counter**

A dependant code identifies one beneficiary on a policy, and NH263 do not
refuse a code that belongs to somebody else on that same policy. They answer
it, truthfully, about whoever holds it - so a card read as 00 when the patient
is 01 comes back as a live membership belonging to a relative, and the claim
that follows carries that relative's date of birth, gender and ID number.

Every lookup reply already lists the whole policy. The name at the code asked
for is now compared against the name on the patient's record, and where the
two disagree the funder is asked again under the code that does match. The
patient's record is not written from a reply about another person, and the
corrected code is kept so the next dispensing goes out right.

Two different cards fail in two different ways and the counter is now told
which. Where the membership number is right and the dependant code is not, the
screen names the codes the policy actually has and the right one is settled
without reading anything. Where no beneficiary on the policy is this patient,
the number itself is somebody else's: nothing is written, nothing is guessed,
and the screen says so instead of reporting a stranger's cancelled cover as
this patient's.

**A claim is converted into the currency its fund settles in**

The same scheme in two currencies is two funds at NH263, and their claim
request carries no currency field: the fund code alone decides what a claim
settles in. A dispensing is a dollar document - the price list is in dollars,
the lines are totalled from it, and the till takes dollars - so where the fund
behind the patient's scheme settles in another currency, the claim is now
converted into it at the rate on record and the sale itself is left alone.

That matters to more than the claim. The till book is opened per currency and
the fiscal receipt publishes the currency beside the total, so what a sale is
in has to stay what was actually charged.

The rate is the one thing that has to be on record first. Admin, Currency and
rates is where it goes, and a currency with no rate reads "schemes in this
currency cannot claim" rather than a conversion. That covers 275 insured
patients at CareXpress whose administrator settles in ZiG: Flimas, Maisha,
Cellmed ZWL, Cimas ZWL, First Mutual and three smaller funds. Put the rate on
record and they claim.

**The patient's share is always in the shop's own money**

When a funder allows part of a claim, the figure they allow is in their
currency and the money the till collects is in the shop's. The allowance is
brought across first and taken off the real bill, so the two halves add up to
exactly what was charged with nothing left over - two dollars of medicine part
paid at forty ZiG leaves 49 cents at the till, not a rounded cent more.

A remittance that later pays less than was allowed stays where it belongs, as
money the funder still owes in the funder's currency. It does not reach the
till, because the sale was closed and receipted on the day.

**The currency screen says what a missing rate costs**

Admin, Currency and rates, already listed each currency and said "No rate
set" where there was none. It described what a rate governs - display and the
till - which was the whole of it until a dispensing began taking its currency
from the fund behind the patient's scheme.

Now a scheme that settles in a currency with no rate on record is billed in
the base currency instead, and its claims are refused for a currency mismatch
every time. That was 275 insured patients at CareXpress until the ZiG rate
went on, and nobody reading the old sentence would have guessed it.

So the card says it where it matters: a currency with no rate reads "schemes
in this currency cannot claim" rather than "per 1 USD", and the paragraph
above adds the one line that explains why the screen is worth visiting.

Nothing else changed. The screen already had the form, the history of the last
twenty-five rates, and the rule that a rate is never edited - a correction is
a new entry, so what a past sale was settled at stays true.

**A held claim no longer says the scheme is paying it**

The claim result panel headed a held claim correctly - "Nothing has been sent
yet. This sale is in USD and the switch knows this scheme only in ZWG" - and
then printed "Generation Health pays USD1.28" underneath it. Both sentences
were on the same panel, about the same claim, and only one of them was true.

The figure is real. It is what the scheme's own recorded terms carry and it is
what decides the patient's share. But naming the scheme as the payer of a
claim no funder has seen is the one thing that screen must not do, so where no
funder has answered the figure is headed "To claim" instead.

The row beside it already read "Patient pays", and still does: the patient is
the only person in the transaction who has agreed to anything.

**The provider number on a claim belongs to the pharmacy it is for**

NH263 adjudicate and settle a claim against the AHFoZ number on it. That
number is read from the company profile, and it was read by its settings key
alone - one row per pharmacy, all under the same key.

Inside a request the tenant filter supplies the rest, so no claim ever left
this building with the wrong number. But anything running with the filter off,
which is how a background job runs, took whichever row the database offered
first. It is asked for by pharmacy now.

What it cost: a day's investigation into NH263's soft launch. Every member
lookup from a maintenance script came back "NH263 have not enabled this
pharmacy for that fund yet" - twelve funds and 3,385 patients apparently
unclaimable, and a list drawn up to send to the switch. Asked under the right
number, eighteen of nineteen funds are launched and one is not.

**A claim nobody was asked is held, and the patient owes the bill**

This software was adjudicating claims. For a scheme with no fund code at
NH263, it had no terms to work from, so it reached for a house constant that
covered medicine in full: the claim came out **approved**, the patient owed
**nothing**, and the sale completed with nothing taken at the till - against a
claim that could not be sent to anybody, ever.

Eight of those at CareXpress by 24 October 2026. 381.89 of stock handed over
against a promise no funder had made, 320.00 of it on a single dispensing.

The adjudication is gone. There is no house rule any more. Where the pharmacy
has recorded a scheme's terms, the bill is split by those terms, because that
is a real agreement somebody here wrote down. Where it has not, there is no
figure at all: the patient owes the whole amount. Either way the claim is
**held**, never marked settled and never dated as sent, and it lands on the
deferred-claims screen where one press sends it the moment a fund code or a
currency is corrected.

The press on that screen now sends to the funder. It used to run the same
local adjudication and stamp the claim as submitted, so a pharmacist clearing
the deferred list was manufacturing approvals one at a time.

The dispensary's estimate already said this - "The claim decides what the
patient pays" - and the engine contradicted it three seconds later. They
agree now.

Claims raised before today keep the status they were written with. On the
claim result screen they read "Nobody was asked" rather than "Accepted".

**The routing note in pay and dispense is one line**

A claim that cannot reach a funder has said so in that modal for a while, and
it said it in four sentences. In a panel where every other row is a single
line, it wrapped to five: the prints section went under the fold and the
dispense button moved down the screen while somebody was reading the line
above it, at the counter, with a patient waiting.

It now takes one line - the fact and the reason, which are what decide
anything - and ends in an ellipsis if even that is too long for the panel.
The whole of the sentence, including what to do about it, is on the hover.
Nothing was shortened and nothing was dropped.

The cover note beside it, which runs just as long, is drawn the same way.

**A claim this pharmacy worked out no longer says a funder accepted it**

Where a scheme has no fund code at NH263, the claim is worked out here and no
funder ever sees it. The claim result screen said so plainly, in a sentence
under the heading, and then headed the whole thing **Accepted** in green, with
the transaction number showing "None recorded" right beside it.

The badge was the one place on that screen that did not ask whether a funder
had answered. Everything else did: the sentence, the table head, the test tag.
So a dispenser read the green word, which is what a badge is for, and believed
Generation Health had accepted a claim Generation Health has never been shown.

It now reads "Settled here", in the same amber a held claim wears, because
nobody has agreed to pay anything yet. A part-payment worked out here reads
"Part settled here", and a claim refused here rather than by a funder reads
"Refused here". The figures are unchanged - they are what the scheme's
recorded terms carry - and the only thing that changes is whose decision the
screen says they are.

**A claim now goes to the fund held in the currency the sale is in**

The switch keeps one scheme's dollar fund and its ZWG fund apart, because
NH263 do: they carry different codes, claim separately and settle separately.
The rule that stops a ZWG fund being billed in dollars has been in the
software for a while, and it could not run on the one path that files claims.

A sale took its currency at the till, when the money was counted. The claim
leaves earlier than that, at Finish, so it was asking which fund to use before
anything had said which currency it was in - and with no answer, a scheme with
a single fund got the claim whatever currency that fund was held in. A dollar
shop was billing ZWG funds and nobody was told.

The sale now names its currency when it is dispensed. It is the same figure
the till would have written; it is simply written while the claim can still
use it. Where a patient's scheme is held only in the other currency, the claim
stops at the counter and says so, naming the currency it is held in, instead
of going to the wrong fund.

**The claim result reads in the colours the rest of the product uses**

A pharmacy assistant learns five colours once: navy is who it is for, bottle
green is who wrote it, violet is the document, raspberry is the medicine and
bronze is money. Every link in the product has worn them for a while. The
claim capture console — which names a patient, a sale, a funder, a claim, a
membership and a list of medicines, and is the screen with the most to tell
apart — wore none of them. It does now. The membership takes the patient's
navy rather than the claim's bronze, because it is how the funder names the
person.

Where a number is missing, the words saying so stay words. "Not given" in
bronze would dress a missing claim number as a claim number.

**The claim number, the transaction and the membership read as a dictionary**

They are three facts and were drawn as six lines, the label above each value.
Each is now one line, the name then the number, one under the next — which is
how they are spoken when one is read down a telephone to a funder.

**And the top of that console stays on one line**

The funder, the patient, the sale and the time the answer came back wrapped
onto two and three lines, pushing the medicines and the funder's refusal below
the fold on the one screen a dispenser opens to find out whether the claim
went through. Nothing there takes a second line any more: a name too long for
the space is shortened where it sits. The time the answer arrived has moved to
the far end, away from the patient's name, where a date is looked for.

**A medicine no funder can identify now costs one decision, not a refused claim**

A line carrying no drug code does not fail on its own. NH263 refuse the whole
document, so every other medicine on the script is refused with it, in words
that name no product. There was no way to fix one except to wait for it to be
dispensed and stop whoever was dispensing it.

Claiming now has **Codes to decide**: every medicine on the shelf still
waiting for a code, the ones a funder has already answered first and the
busiest after them. Each one shows what it carries today, every code the
national book offers, the funders' own description of each — so "ACYCLOVIR
200MG TABS 30S" against "...100S" is the pack size, read side by side — and
which funders publish it. One press takes it, for every funder and every
script from then on. The code off the box can be typed instead, and a code
that could not be a drug code is refused with the reason rather than stored.

**Six hundred medicines were coded from the funders' own lists**

Where the national book names a medicine and lands on the code the pharmacy
already held, or names it at the strength on the label with one code for it,
the code is now on the record without anybody being asked.

**A code is no longer offered as certain when nothing was certain about it**

The strongest thing the book can say is that the name and every dose figure
agree. It was being said of labels carrying no dose at all, matched against
entries equally silent — a bag of cough drops was offered a cough syrup's
code under the system's highest confidence. Those are name matches now, and
say so.

**Two things a funder said in one answer are no longer read as one sentence**

NH263 answer a claim with a list of messages, not a message. A rejection and
a warning arrive side by side, and the words of all of them were being run
together before anything looked at them — so a claim refused over the
prescriber's number, with a separate note that the referral provider "does
not match a valid provider", was read as a fingerprint that had failed to
match. The screen then denied the funder had seen the claim at all, while
quoting the amounts the funder had just sent back for it.

Each message is now read on its own, and only a refusal decides what the
claim was refused for. A funder's answer that was refused keeps every figure
it came with, so the medicines, the amounts and the reason stay on the screen
together instead of the reason arriving without them.

**Every reason is numbered, on the screen and on the printed copy**

More than one thing stops a claim at once, and they were being joined into a
paragraph by semicolons. They are listed 1, 2, 3 — in the same order, with
the funder's own refusals before the warnings, and the same numbers on the
printed claim sheet, so a telephone call about a claim can name point 2.

**A claim can be corrected where it was refused, without starting again**

A claim the funder holds can be amended and a claim they refused can be sent
again, from the result itself. Medicines the funder would not pay for can be
dropped from the table first, each with the funder's own reason for that line
one press away, and what is left goes as an amendment against the claim
number already filed rather than as a second claim for the same medicine.
Their specification links the two through the field reserved for it; without
it a funder reads a correction as a duplicate.

The dispensing is deliberately left alone. The medicine was handed over and a
correction to a claim does not un-hand it; what the patient takes home is
changed at the counter, not on this screen.

**The prescriber is corrected on the claim they were refused on**

When the number on the claim is not one their register knows, the doctor's
record opens from the claim itself, the number is corrected, and the claim
goes again — instead of leaving the console, finding the prescriber in a
list, and coming back to a screen that had been cleared in the meantime.

**A membership a funder has never heard of says which roster was asked**

Their rehearsal service holds a sample of members rather than a funder's own
roster, so a card that is perfectly valid can still come back unknown. The
screen said to check the number on the card, which sent a dispenser to
re-read a card that was right. It now names the rehearsal service and says
who can point the pharmacy at the live one, in each of the wordings the
funders use for it.

**Every claim and every call says whether it was real or a rehearsal**

NH263 carry one character on each call: Y if the request is a test, N if it
is going straight to production. There is one set of addresses, so that
character is the whole difference between a rehearsal and a claim - and a
claim marked as a test is accepted, answered with a transaction number and
approved amounts, and paid by nobody. Nothing in this product said which was
happening.

It is written onto the claim and onto the call as they are made, not worked
out afterwards: the setting behind it changes, and a claim filed as a
rehearsal last week would otherwise start reading as real the day it is
turned off. The capture result, the printed copy of it, the switch log, and
the list of calls on a dispensing all say which it was. The claims routing
screen says which the pharmacy is doing right now, before anything else on
the page.

Claims raised before this all read as rehearsals, which is what they were.

**A claim says who decided it, and no funder is quoted unasked**

A claim raised for a scheme with no fund behind it is worked out in this
software. That is how most schemes in Zimbabwe are claimed and there is
nothing wrong with it - but the claim then carried the sentence "Approved in
full by Cimas (CIM)", or "Partially approved by Cimas", on a claim no funder
had been shown. That sentence is read back weeks later, printed, and quoted
to a patient. It now says the claim was settled in this pharmacy, on whose
terms the figures came from, and that no funder was asked. Where no terms are
recorded for the scheme and a house rule produced the figure, it says that
too, because a figure from a house rule must not read like a figure from an
agreement.

**A claim somebody meant to send is held, not filed as settled**

A scheme with no fund against it was never set up to claim through a switch.
A scheme that is pointed at a fund and still would not carry the claim - the
fund is held in the other currency, the switch has no adapter, the funder is
pointed at the simulator - is a different thing: somebody meant that claim to
go. It did not, and nothing downstream picks it up, because the batch list
leaves out real-time schemes precisely because they are supposed to have gone
already. It was filed as approved, counted as money a funder owed, and no
funder had ever heard of it.

Those are now held with the reason on them, and land on the held claims
screen, where one press sends every one of them the moment the setting is
corrected. The amounts are left exactly as they were worked out: the sale was
settled around it and the patient paid what they paid, and moving the figures
afterwards would misstate what was taken at the till.

**What funders owe leaves out what nobody has been asked for**

The ledger counted every claim that had not been reversed, which included the
ones worked out in here and shown to nobody - so the book carried them as
debt, and chasing them means telephoning a funder about a claim they were
never sent. They are left out and stated as their own figure, so the ledger
and the recovery screen still reconcile in one line.

A claim that did reach a switch before a setting was changed still counts as
the debt it is: both tests have to hold, the scheme reaching no funder today
and the claim carrying no call behind it.

**And the routing screen's own numbers agree with each other**

The headline counted the schemes with no fund and not the ones pointed at a
fund they cannot claim from, which are in exactly the same position. The
second tab said "Reaching a funder" over a list that included them; it says
"Linked to a fund" now, with the ones that still would not carry a claim at
the top, and the reason on each.

**A scheme that cannot claim is found before a patient is standing there**

"Nobody was ever asked" is a configuration fault, not an event. Every reason
a claim stops in this pharmacy rather than going to a funder is a field in
this pharmacy's own setup, and every one of them was true before anybody
walked in: the scheme carries no NH263 fund code, the fund it points at is
held in the other currency, the switch has no adapter, or a funder was left
pointed at the claims simulator. All four were found the same way - a
pharmacist told at a counter, with the medicine already bagged, that the
claim had stayed here.

The claims routing screen now shows the whole verdict on every scheme,
decided by the same function the counter itself asks, and puts what would be
refused today at the top. It had written one of those four tests out again by
hand, so a funder pointed at the simulator read there as a scheme that
claims and refused every claim at the counter.

Finish says it while the script is being built, not afterwards. The estimate
worked out what the scheme covers and never asked whether the claim could
reach anybody, so it answered with a confident split for schemes that would
reach nobody. It now says the claim will not be sent, and why, with the
medicine still on the counter.

And the number goes looking for a person: the sidebar carries a count on
Claims routing, because a fault visible only on a screen nobody has a reason
to open is a fault that waits for a counter to find it. Schemes nobody
carries a card for are left out of it, so the badge means something.

**What the funder was asked is on the dispensing it belongs to**

The request and the answer to every call this software makes have always
been kept, word for word, and the only screen that read them was the switch
log on the Admin tab. So the question a pharmacist actually asks - this one
did not go through, what happened? - was asked on a dispensing and answered
on somebody else's screen, by somebody else, if at all. A funder query
arriving months later is answered from the dispensing record, and the call
that produced it was not beside it.

The dispensing now carries a panel listing every call behind it, each with
what was sent and what came back in full, one press away. The captures tab
on the dispensing history gains a line per row saying whether a switch was
reached at all - which the claim's own status cannot say, because "they
refused it" and "nobody was ever asked" both arrive there as a status.

How a call was tied to the handover is said on the row. A claim call carries
the claim number, so that link is exact. A fingerprint is asked before any
claim exists, so there is nothing to join on but the membership number and
the clock: those are matched inside a twenty minute window and the row says
they were matched that way, because a call that merely happened at the same
minute must not be presented as part of the dispensing.

**A fingerprint that was not checked now says who stopped it**

"Not checked with the scheme. It goes on the claim." was one sentence
standing in for four entirely different faults, and it is the commonest
answer the whole funder integration gives. Nobody at a counter could tell
whether this pharmacy's own setup stopped the call, the funder refused the
request we sent, the switch could not be reached, or the fingerprint vault
had looked and declined. The reason was known all along and sat in a hover
tooltip, which on a touch screen at a counter is nowhere at all.

The row now leads with whose side the fault is on, and the funder's own
words follow on a line underneath it. The distinction that matters most is
the funder refusing the REQUEST, which is this software's fault and not the
patient's: NH263 answered the first fingerprint ever sent them with a
complaint about the format of the minutiae, and the old screen showed that
as "not checked", indistinguishable from the switch being down.

**The switch log keeps the calls that were refused before they were made**

A claim or a fingerprint that could not be routed - no NH263 fund code on
the scheme, a fund held in another currency, a funder pointed at the
simulator, no adapter for the switch - returned silently and wrote nothing
anywhere. The switch log held only the calls that got as far as a socket,
so the most likely outcome of either returned a counter saying nobody was
asked and a log with nothing in it. There was no screen in the product that
could say why.

Both now write a row the moment they refuse: not sent, not routed, no HTTP
status because there was no HTTP, and the sentence naming the exact field to
fix. Two tests had been asserting the silence; they now require the row and
still prove that nothing went out over the wire.

**The claim result shows every figure the funder gave, and invents none**

A claim answered by NH263 comes back with twelve amounts on each medicine —
the levy, the discount, the surcharge for dispensing the brand, the amount
above their own price, the fees. Two of the twelve were being kept, so a line
could be shown as short paid and never as short paid BY WHAT, and the way to
find out was NH263's own portal. All of them are kept now and the ones they
put a figure in are printed under the medicine they belong to, with their
price for the line beside ours where the two differ.

The practice number on that screen was always blank. It was read from a key
the claim has never carried; it is the first thing a pharmacist matches
against NH263's own screen, and it reads 270822 now.

**A claim this pharmacy answered says so, and says why nobody was asked**

Where a scheme has no NH263 fund code, or the fund is held in another
currency, the claim is worked out here and no funder sees it. The screen said
"settled here rather than at a funder" and stopped — naming no reason, no
screen and no field. The routing has always worked out which of those it was
and written it as a sentence naming the one field that would change it; that
sentence was being thrown away and is now kept on the claim's own trail.

The two funder columns are no longer ruled on such a claim. They carried
"not said" on every row, which reads as a fault rather than as a claim nobody
was asked about; what this pharmacy worked out is the claim's total, which is
at the top, and one line under the table says so. The levy is charged on the
claim and not per medicine, so a per-medicine column would have been made up.

**No group practice number box, because no pharmacy has one**

NH263's claim carries the field beside the practice number, optional, and this
build briefly offered it on the company profile. The funder has since confirmed
it is issued to multi-practitioner clinical practices - a surgery of several
doctors or dentists - and never to a pharmacy, which is given an AHFoZ number
instead. A practice number is a doctor's, an AHFoZ number is the pharmacy's,
and the three are not one number under different names. The box is gone rather
than left for somebody to guess at, and the claim sends nothing in the field.

**The till's call keeps clear of the locked-till strip**

"Take payment" is pinned to the bottom centre of the screen, and so is the
reminder that a till is locked. The call sat on top of it. Both that strip and
the dispensary's key bar are now cleared from one place.

**Why a claim was refused, readable here instead of in the funder's portal**

When NH263 turn a claim down they say which code, which line and why. All of
that was thrown away the moment the one-line message was made, so the only way
to find out more was to sign in to their own portal and look the transaction
up. Their whole answer is now kept against the call, and **Admin → Switch log**
opens any call on "What was said" — what was sent and what came back, side by
side. Both have been in the database since the first claim; nothing showed
them.

**The till's queue no longer interrupts the dispensary**

A pharmacist who had covered the till earlier in the day was being prompted to
take payment for the bag she had just dispensed, over the claim buttons she
needed next. The prompt now goes to whoever's post the counter actually is. A
cashier is called wherever they are, exactly as before. Somebody covering a
till is answered when they stand at the till and nowhere else — they can still
take the money, and the dispensing console's own "Take payment" link is how
they get there. And when nobody else is on a counter, a drawer open in your
name makes you the counter and the prompt interrupts as it always did, because
otherwise the money is never collected.

**The prescription is attached from the claim buttons themselves**

On the dispensing console, beside Reverse claim, Claim copy and Print claim:
Attach script. It says how much paper is already on the claim, so "not done
yet" reads differently from "done", and what is filed goes to NH263 by itself
— inside the hour they allow before an undocumented claim is reversed. The
same dialog opens from the claims screen, the captured-claims history and the
claim's own page.

**A search that finds nothing can now make it**

Type the name of the wholesaler on the delivery note in your hand. If the list
has never heard of it, the last row of the list offers to add it — there, in
the field you searched in, without leaving the form. The same for a department
a product belongs in, a driver taking the round, a company or a contact in the
CRM, and a customer group a price rule is being written against.

It asks for what the record cannot be written without and nothing else. A
driver needs a name and a telephone number, because half of what a driver
record is for is ringing them. Everything else that record carries is added
later on its own screen, which has not moved.

**The dialog shuts the moment you press Add, not when the server answers**

The cursor goes back to the field you came from, that field already reads as
the thing you just named with a small "adding" beside it, and the writing
happens behind you while you fill in the next three fields. If it fails, the
field goes back to what it was and says so, because a value that silently did
not save is one somebody will swear they entered.

**Allergies and chronic conditions keep up too**

They have offered to add a term for a while, and they waited for the server
before showing it. They do not any more: that field stores the words
themselves, so the allergy is on the record the instant you press. If the
catalogue spells it differently, its spelling replaces yours when it lands —
that is the spelling the dispensing warning matches against.

**What is deliberately not offered, and why**

A funder, a ledger account, a user, a branch, a currency, a statutory document
type, a medicine. Each of those is a decision with consequences somewhere else
— a funder has a scheme code and a claim route, and a half-made one claims
wrongly in silence for months. Those are made on their own screens, where the
form asks for all of it.

**A price rule switched off says so on its own row**

It used to look exactly as it had until the server answered, and the second
press switches it back on — at the till, on every sale, until somebody
notices.

**And the prescriptions NH263 are sent now carry the one field their
specification asks for in a table of its own**

Their document upload lists a required document identifier in a table beneath
the section that documents the upload, in neither of their own examples. A
required field left out is a refusal inside the one hour they allow before an
undocumented claim is reversed, and it would have read as a fault in the
upload.
