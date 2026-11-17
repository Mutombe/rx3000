# A sticker now goes out in the language the roll speaks

## The fault

The dispensing label always asked the roll what language it speaks, and sent
ZPL to a Zebra, a picture to a page printer, text only where text was wanted.

Every other sticker — the price quote, the delivery label, the barcode — asked
nothing. They were always sent as ESC/POS text.

On a roll driven as ZPL that is not a language the printer has. It takes the
job, prints nothing, and says nothing. Worse, an unfinished command can leave
it waiting for the rest of something that is never coming, and then every job
behind it waits too — the dispensing label included, and the test label in the
printer settings.

So printing one price quote could stop the dispensary printing altogether,
with a success message on screen every time, because the spooler had accepted
all of it.

## The fix

A sticker kind now resolves the roll's language before it sends anything, the
same way the dispensing label always has. The price quote, delivery label and
barcode are drawn and sent as the roll expects.

A receipt is deliberately untouched: a receipt printer speaks ESC/POS and
there is no ambiguity about it. Nor is a slip that carries a drawer kick — the
pulse is bytes riding on the end of that stream, and a picture has nowhere to
put it.

`qa/a-sticker-speaks-the-rolls-language.py` fails if any sticker kind stops
asking.

## The quote label is back

One label for the whole script, every line numbered, the scheme's position
across the top and the shop's name at the bottom, running onto a second label
where the script is long — their old system's layout, which the counter staff
can already read at a glance.

## And the print message names the printer

"Printed." claimed something the app cannot know: the shell only learns that
the spooler accepted the job. It now says **"Sent to _[printer]_."** If nothing
appears, that name is where to look.

## If a till is still silent

A printer left mid-command stays stuck until it is reset. Power-cycle the label
roll, or clear its queue, once — after that this cannot happen again.
