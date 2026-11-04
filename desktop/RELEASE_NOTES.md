# The corner, properly this time

## Every dialog closes from the top right, and only from there

The last release put an X in the corner of all 113 dialogs. In ten of them it
was not in the corner at all — it was at the **top left**, above the heading,
in the widest dialogs in the system: Pay & dispense, the line editor, the line
check that opens when you pick a medicine, the medical-aid panel, the patient
card and the patient history.

The reason is worth stating, because it is why it was not noticed. Those ten
dialogs are laid out as a column, and the rule that pushed the X to the right
is one that layout ignores outright. Every dialog had identical, correct
markup; a rule two thousand lines away decided which ones worked. The X is now
placed by a method that behaves the same in all three layouts this product
uses, so there is nothing to remember the next time a dialog is written.

Also settled in the same pass:

**Pay & dispense had no way out.** The most-used dialog in the system was the
one dialog that was never given a corner, and the two **Back to the script**
buttons at the bottom are gone with it — that was the Cancel this design
decision removed, written in words.

**Fourteen dialogs had two.** Enrol fingerprints, the till reading, the
claim-paper picker and eleven others already carried their own small ✕. The
sweep that added corners could not see them, because it looked for a button
with a word in it and theirs had only an icon. One way out each now.

**Three X buttons did nothing when pressed.** On the hold-a-script dialog, the
medical-aid panel and the formulary one, the corner had been wired to a
different dialog's state. They closed nothing and gave no sign of it.

**Six more dialogs never got a corner at all** — transferring stock between
branches, recording a claim payment, raising a lay-by, taking a payment on
one, and both label dialogs.

This is now measured rather than reviewed. Every shape of dialog in the
product is mounted and the corner's distance from the top right is checked, so
a layout rule that moves it fails on the spot instead of being found by
somebody opening a dialog.

## The funder's record of the member, on the screen

When a patient is chosen, their medical aid is asked who the member is. Their
answer carries the member's name, date of birth, identity number, dependant
code, whether the membership is in force and whether a fingerprint is on
record — and until now every field of it was read, used to colour a small
shield, and discarded.

**Open the medical aid panel on the dispensing screen and it is all there**,
as the funder stated it, above the panel about whether that scheme pays its
bills. The check a counter actually performs — is this card the person
holding it? — needs the funder's record visible to the person holding it.

Only the beneficiary that was asked about: the rest of a family's birth dates
and identity numbers are not what was asked for. Their telephone number and
email came back too, and are not shown, because a till that displays somebody's
number because it happened to arrive is a record turning into a liability.

The reference of the call it came from is printed under it, so what is on the
screen can be read back against what came off the wire.

## Fingerprint enrolments appear where they happened

Every enrolment this pharmacy sends has always been recorded in full — what
was sent, what came back, and how long it took. Neither place that reads those
records could show them.

**The switch log can now be filtered to them.** The list offered Claim,
Eligibility, Authorisation, Reversal and Fingerprint, and the last of those is
the fingerprint *check*. Enrolments were written, kept, and reachable only by
scrolling through everything. The two are now named apart, because enrolling a
member happens once in their life and checking them happens on every claim.

**A dispensing now lists the enrolment that preceded it.** It matched only the
check, so the enrolment done at that counter ninety seconds earlier — the
reason the check had anything to match against — did not appear on the
dispensing it belongs to.

## Enrolling somebody stops asking you to enrol them

After taking six prints off a patient standing at the sensor and the funder
confirming they were filed, the screen kept saying this member has no
fingerprint enrolled, with the same button under it.

Their membership lookup does not catch up for a few minutes. Both facts are
the funder's, and **the one they gave in answer to what this pharmacy just
did now outranks the one that has not caught up yet** — for three days, after
which their lookup is the only authority again.

A member the funder records as having no readable fingerprints is never
overruled by this. That is a statement about the person, not about their
vault.

## One table can no longer take the system down

A housekeeping step that runs at startup could fail on a duplicate record and
stop the whole system from starting, with nothing on screen but a database
error. It now does what it can, says in the log what it could not, and the
system serves.
