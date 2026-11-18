# A script belongs to one patient

## RX261100057 was dispensed for the wrong person, and only luck stopped it

A dispensing failed at the counter with *"None of the lines on screen are on
that script any more"*, on a toast that read **"Dispensing RX261100057 for
Tasariroona Makasi"**. RX261100057 is not her script. It belongs to another
patient entirely — one line, betamethasone ointment.

The console had taken a new patient and kept the previous patient's script
attached to the screen. Choosing a patient — the ordinary way, the exact match
and the near miss both — set the patient, cleared the search, filled in the
identity number, moved the lane on, and never let go of the script that was
already open. So Finish fetched *that* script and dispensed against it.

**It was stopped by luck.** The two scripts shared no medicine, so the line
filter selected nothing and raised that message. Had they shared a single line
— a paracetamol, the commonest thing in the shop — the supply, the sale and the
claim would all have been raised against the wrong patient's record, with the
right patient's name on the bag and on the label. Nothing on the screen would
have looked wrong.

The message was never the bug. The message was the only thing working.

Three things changed, because of what it costs to miss it. The link to a script
now carries whose script it is. Changing the patient releases it, in one place
rather than a line repeated at each of the eleven places a patient can be set —
written per-site it would be missing again at the twelfth, which is how this
happened. And the dispense now refuses outright, against the server's own
answer about whose script it just handed back:

> RX261100057 is not Tasariroona Makasi's script, so nothing was dispensed. It
> belongs to another patient.

## The prescriber is chosen in Pay & Dispense

"Choose the prescriber" was a sentence beside a grey button, and the only way
to answer it was to close the dialog, scroll up the script, pick one, and open
the dialog again — with a patient waiting, for one field. The field now sits
next to the refusal, where the checking pharmacist's initials box already is: a
searchable list of the pharmacy's own prescribers, with each one's practice and
AHFoZ number beside the name, so the person choosing can see which record
carries the number a funder will adjudicate on.

Adding a prescriber nobody has on file is still the script's own job — that
reaches the national register and needs the room.

## The till can price what it sells

A cashier could not authorise a price at their own till. The rule said a
discount is money out of the business and the person taking the money should
not decide it alone, which is sound reasoning and was costing money anyway: at
a single-till shop the cashier **is** the person in the room, so refusing them
produced no second signature. It produced a queue, a telephone call to somebody
out of the building, and the price settled off-system — the exact outcome the
rule exists to prevent, because a price nobody can be named against is a price
nobody set.

**What this gives up**, plainly: the guarantee that a till discount was
approved by somebody senior to the person taking the money. That control is
gone on purpose.

What stands in its place is everything else, unchanged — every override still
writes a record naming who asked, who approved, both prices, the reason and the
script; a sale line may still quote no price except from that record; the code
is still asked for, so the record is signed; and anything over a hundred times
the shelf price is still refused as a misplaced decimal point. A pharmacy that
wants the old behaviour back takes the cashier off that action's approvers.

## A card can be taken in another currency

At a till taking one payment — not the split panel — cash had an amount
tendered and mobile money had a currency of its own. A card had the slip fields
and nothing else, and the payment method carries no currency, so a card swiped
in ZWG at a USD till was recorded in USD. The merchant statement then could not
be reconciled against the day's takings.

The card slip now asks which currency, beside the authorisation code and the
last four where it is read off the same piece of paper, and what it answers
reaches the sale. Offered only where the shop has more than one currency on
file; blank still means the base one, so a single-currency till is asked
nothing new. Where this till drives the card machine itself there is
deliberately no box — the amount goes to the machine without a currency and the
machine settles it in its own, so a box there would be the cashier guessing at
something the till never told it.

## A code says who is standing at the till

A locked till asked two questions for one answer: press "Someone else is taking
over", find yourself in a grid of staff names, tap your own name, and then type
the four digits that identify you anyway. The second act is the evidence for
the first.

Two people have not been allowed to share a code since the uniqueness rule went
in. So a code typed with no name attached is now tried against this pharmacy's
staff, and where exactly one person holds it, that is who is at the till.

**What this gives up:** the five-failure lockout on that path, because there is
no account to count against until the code has matched. Counting a wrong code
against everybody would let one mistyped PIN lock out the whole shop. The
control that replaces it already existed and was built for this — the machine
counts refusals and pauses itself, which is the only thing that ever saw
somebody trying four codes on Jane, four on Mary and four on Tendai. A till the
shop has not vouched for still honours no codes at all.

Where two people do share digits — which a demonstration tenant does, on
purpose, for every visitor — the code names nobody and the staff list opens by
itself, with the reason above it.

## The medical aid standing panel

**It was squashed.** The dialog is a fixed height and only its last panel was
allowed to grow, so the funder's record and ours took the room they needed and
the scheme's standing absorbed whatever was left — about a hundred and thirty
pixels short, a panel of eight figures crushed into a strip at the bottom. The
dialog now scrolls as one body, each panel at its natural height, and it is
taller, because it holds three panels and was sized for two.

**And all of what we hold is now corrected where it is read.** Six facts, in
the funder's own order so the two lists read down against each other: name,
date of birth, identity number, dependant code, medical aid, member number.
Double-click any of them and type. The name opens as two boxes rather than one
— splitting a typed line on its last space mangles every name the region
actually has in it.

The funder's own record stays theirs, and that is not stubbornness: their panel
is written from their next lookup, so typing over their answer would be
overwritten by them within one refresh, after making the screen agree with
itself and prove nothing. When their reply disagrees with ours, it is usually
ours that is wrong — a surname off a different card, a date of birth keyed as
this year, an identity number with a transposed pair — and those are exactly
the six that can now be fixed without leaving.

## A fingerprint nobody could give

A member was asked for a fingerprint twice, at 10:13 and 10:14, and both
captures were refused by the switch: *"No match found for biometric"*. Her own
record on this system already said she has no readable fingerprints — written
from her funder's own earlier answer, not guessed here.

A lookup that says nothing used to erase what they had already said. It no
longer does: their last answer about a person's prints stands while they are
silent, so nobody is asked to put a finger on a sensor that cannot read it.
Only in the silence — a funder who now says enrolled has changed their mind
about that member, and that is theirs to do.

The second half matters more. The dispenser was told the claim would go through
as it was, and it did not: the fund refused it, and it is one of only two of
the sixty-one that accept no override at all, with no linking window agreed.
That sentence at the counter now says so before the medicine goes out —
dispensing is safe, expect to collect from the patient, or take it as a private
sale and let them claim it back. Afterwards, the money is the pharmacy's to
chase.

**Nothing on this screen invents a refusal.** Every rejection shown is the
switch's own words, with their code and their reference, kept exactly as they
sent them.
