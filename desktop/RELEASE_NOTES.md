# What is new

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
