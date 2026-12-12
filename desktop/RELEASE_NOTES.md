# What is new

## The ⋯ on the dispensary shortlist can be seen

It was never missing. It was **nought pixels wide**.

Every button in this product is given sixteen pixels of side padding. On
a thirty-two pixel square that leaves a content box of exactly zero, and
the three dots — a shrinkable thing inside a flex box — were squeezed
away to nothing, leaving the bordered white square that was reported
three times.

The same fault was found on **two more controls** by the check written
for this one: the menu button that only a phone ever shows, which was
losing its glyph the same way, and the scanner chip beside the bell,
which was drawing two pixels wider than it asked for.

## The claim form downloads again

Downloading a claim form from the dispensing history was failing outright
with "Something went wrong at our end". Yesterday's change to print the
pharmacy's number on it put an import on the wrong one of two
similar-looking lines, and the download has been broken since. Fixed and
checked against the exact prescription that failed.

## Download the claim form, rather than print it

On the result page after dispensing, **Claim form** is now **Download
claim form**. Printing ends at a printer, and the printer is the thing
that breaks: a dead claim pad, a till with nothing routed for claims, or
a funder who wants it by email all left a dispenser stuck. The file
always works, and can still be printed from wherever it lands.

## Labels stands clear of the rest

It is the one button on that row pressed while the patient is still at
the counter, and it sat in an even rank with Attach script, Download
claim form and Not dispensed — three things done afterwards, one of them
destructive. It now has a gap of its own.

## A pharmacist can open the reports and the expenses

Both sat behind the capability for margin, cost and profit figures — and
so did the ledger and head office. Rather than hand those over to answer
a question about the dispensary, the two screens asked for have a
permission of their own: **Open the reports and see what the shop spent**,
which a pharmacist now has. Who could see the books before is unchanged.
