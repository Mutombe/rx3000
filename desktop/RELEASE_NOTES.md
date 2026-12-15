# What is new

## Correcting a script is now something the counter does, not something it is refused

Press Alter on a script that has already gone out and the console used to stop
you with this:

> COTRIMOXAZOLE: no repeats remaining (0/0). A fresh prescription is required.

That rule exists to stop a script being issued a **second** time. A correction
is not a second issue — it is the same supply described properly — and every
script worth correcting has already been dispensed, so the rule refused all of
them. On a one-off script, 0 of 0 could never improve, so there was no way
through at all.

The console now knows which kind of visit it is on, and says so: **"Correcting
RX…— it keeps its number, and the shelf follows."** In that state the repeats
question is not asked, and **nothing else changes** — the schedule, the holds,
the stock and the claim are all checked exactly as before. Dispense an
ordinary script past its repeats and it is still refused.

## The medicine on a dispensed line can now be changed, and the shelf is put right

This used to be refused outright, with a sentence telling you to reverse the
dispensing or capture a new script. The refusal was right that the register
would stop matching the shelf — and wrong that refusing was the answer.
Nobody reverses a real dispensing to fix a line; they keep a script that says
something untrue.

So the stock moves instead. **The medicine that was recorded as leaving goes
back on the shelf, and the one that actually left comes off it.** Both are
written as proper stock movements naming the script, under a reason of their
own — *A script was corrected* — which writes nothing off, because nothing was
lost. It was recorded against the wrong product.

The sale line is corrected too, so the receipt and the claim built from it
name the medicine the patient actually received.

## A medical aid holding a claim that is no longer true is told, under the same number

Correct a claimed script and the dialog now says, for example, *"CIMAS is
holding claim CLM… — it describes what this script said before the
correction"*, with the button to put it right beside the sentence.

What goes to the funder is an **amendment** linked to the original claim, not
a reversal and a fresh claim. Reversing leaves two documents at the funder for
one dispensing and a window in between where a pharmacy that has handed over
medicine is owed nothing. **The script keeps its number throughout.**

The test is what the funder was *told* — the medicine, how much, what it cost.
A medicine swapped for another at exactly the same money still leaves their
record naming a drug the patient never received. Correcting the directions or
a diagnosis typo sends nothing, because the funder was never told those.

## The price now follows the medicine

Swap a medicine on a line that had an agreed price and the old figure was
carried onto the new product as an authorisation of its own. A price agreed
for one medicine is a statement about *that* medicine; put on another it bills
a different product at a number nobody agreed for it — and the server said so,
with *"That price authorisation was given for a different medicine."*

A swap now clears the agreed price and the incoming medicine is priced as
itself. Agreeing something different is still one press away, and nothing
stops you.

## Each line of a script now carries its own edit and its own bin

The alter dialog had quantity, supply days and directions laid out under the
list of lines, belonging to whichever line happened to be selected. On a
four-line script that reads as a guess.

Each row now shows what it is and what it costs — **METFORMIN 850mg ×1 $4.50
each 30d** — with an edit button and a red bin beside it. The pencil opens one
small dialog holding everything about that one medicine: quantity, supply
days, **the price as a plain field** already filled in, and the directions.

The price here is a box you type in, not the pricing screen with cost and
margin — that screen is for *deciding* a price, and this is for correcting
one. A reason is asked for **only** when the figure actually moves, because
only the price costs an authorisation.

Where a swap has been chosen, the editor is about the medicine **coming in** —
the one the patient is going to get.

## And the same script can be taken to the console instead

Beside *Correct it* there is now **Open in the console**. The dialog corrects
one line at a time, which is right for a typo and wrong for a script that
needs three things changed and then handing over. The console opens already
knowing it is a correction.

## A line of the dispensary console that has never been visible

*"Ready. Finish, or press F12."* has been drawn on every dispensing and seen
on none of them. The slot it lives in was allowed to give up all of its width
to the buttons beside it, and at an ordinary window size it was being squeezed
to nothing — with no cut-off word and no scrollbar to give it away. That strip
now keeps enough room for a sentence, and wraps to its own line when it has
to.

## Every fund of a society is now asked by name

Asked with the administrator and no fund code, the funder's service does not
resolve the fund the way their specification says. It picks one of that
administrator's funds, and a different one from one moment to the next: one
membership, asked sixteen times in an afternoon, landed thirteen times on a
fund holding nobody, twice on one holding the member in force, and once on one
holding them terminated.

So the same card answered *unknown*, *active* and *terminated* inside an
afternoon, and a counter was told there was no beneficiary on a membership
that funder holds and calls active.

Asked with each fund **named**, the same calls answer the same way every time.
A blank now opens a walk of that administrator's funds rather than ending the
question — and it no longer takes the first fund that holds the member, since
one person can be terminated on the fund that comes first and in force on the
next.

## Patient messages have been going nowhere for ten weeks

The five-minute job picked up messages whose patient it could not read,
threw on the first one, and committed nothing — so the same rows were at the
front of the queue again five minutes later, every five minutes, for ten
weeks.

It now never picks up a message it cannot read, and one bad row can no longer
stall the rest. **This does not send the backlog.** Whether ten-week-old
reminders should go out at all is not a decision for a background job.

## Three counter faults, each from an empty column nobody expected

* **No sticker on a script would print** if one text column on it was empty —
  not the blank one, not the other three.
* **Taking money failed** for any patient whose loyalty balance was empty
  rather than nought, which is every patient brought in from a previous
  system.
* **The repeats call sheet never drew at all**, because it compared the shelf
  to a quantity that can be missing. Worse, two other screens made the same
  comparison in a way that always succeeded, so a repeat that never said how
  many quietly reported as ready to supply. There is now a third answer, said
  in words and counted apart, and dispensing refuses such a line with the way
  out in it.

That sheet's totals also added up only the first four hundred rows while
claiming to be everything due. They are now the real figure.
