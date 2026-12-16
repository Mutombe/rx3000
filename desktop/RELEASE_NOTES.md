# What changed

## A medicine you add after reversing a claim now actually goes on the claim

Reversing a claim brings the script straight back to the console so you can
fix it with the patient still at the counter. The console let you change
anything and add medicines, and drew all of it on the table — and sent one
kind of change to the server: a swapped medicine. A changed quantity, changed
directions, a corrected diagnosis, a line moved off the aid and any medicine
you added were held on the screen and never sent. The second claim went out
carrying the first claim's lines.

An addition was worse than ignored. With one untouched row left on the table
there was no error at all: the medicine you added simply was not there.

Everything on the table now goes back to the script in one step, additions
included, and it asks for your code once rather than once per line.

## A draft no longer has a second button, and finishing one no longer fails

"Finish capturing" is gone. There is one **Finish (F12)**, and a draft is
finished on the way through it.

Saving a draft used to delete every line and write the list again. If you had
agreed a price on a line while capturing, that delete failed outright and you
got "Something went wrong at our end" on the button meant to finish the
script. Lines are now matched up and corrected in place, so a line that stays
keeps everything attached to it, and a price somebody authorised is never
thrown away.

## An old script number no longer stops you

"None of the lines on screen are on that script any more. Reopen it and try
again." — the message that made you copy the lines, press New script, and
paste them back.

If the console is holding an old script number and none of the medicines on
the table belong to it, it takes a new number by itself and tells you which
one. The old script is left exactly as it was. Correcting one line of six is
still the same script; that has not changed.

## Billing a combination as its ingredients now reaches the funder

A combination the aid has no code for can be billed as the two medicines it is
made of, which the aid does have codes for. The console has offered this for
weeks and the claim never carried it — the one call that bills a script was
the one that left the ingredients out.

Tested live against fourteen schemes: every funder that reached the medicines
recognised both ingredient codes and paid on both, where the combination
itself had been refused.

## What a claim was recorded as, in the money you typed it in

When you record a claim you raised on the funder's own platform, the figures
now travel with the currency you read them in. For four days in December a
dollar figure could be read as ZiG, which asked the patient for far more than
they owed.

## The medicines that went to the till are on the result page

A script part on the aid and part in cash used to list only the claimed half.
The rest are now at the bottom of the same table under **At the till**, each
marked Cash, with **Full** in the column that asks what the patient pays.

A cash dispensing gets the same table — every medicine, what each one cost,
and what the patient pays — instead of a bare list of names and quantities.

## And the reverse itself

Reversing a claim returns you to the console immediately rather than after the
funder answers, and says **Reverse Successful** or **Reverse Unsuccessful**.
