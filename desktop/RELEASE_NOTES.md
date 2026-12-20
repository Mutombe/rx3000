# 1.8.234

Six things asked for on one pass.

## Scripts open on the newest

This was a real fault, not a preference. The list ordered on `created_at`
and its docstring said "newest first" — but every **imported** script has
`created_at` empty, and the database sorts empties *first*. So the page
opened on **April 2025** and the recent scripts were pages away. 103,541 of
179,601 scripts sat in the wrong place.

It sorts on the date the row actually shows now.

## Suppliers are paged

212 wholesalers were all drawn on open. Paged at 25. The supplier dropdowns
on the ordering screens still see the whole list — it was the drawing that
needed bounding, not the data.

## The distribution category is off the label

HR, P and PIM say how a medicine may be **distributed** — who may sell it,
and whether a pharmacist must be involved. That is decided long before the
box reaches the counter, so on a sticker it tells the patient nothing and
costs the medicine's name its width. Off all three label paths.

*This takes it off every sticker, including the controlled ones. Say the
word and it comes back for those alone.*

## Every claim state is coloured, not just the bad ones

The dispensary history washed rejected, reversed and shortfall rows and left
the rest bare — and a bare row reads as "nothing to see". Every state has
its own subtle wash now: **fully claimed** green, **manual** blue,
**shortfall** amber, **rejected and reversed** red, **cash** grey.

When every row is coloured, none of them is emphasis — the colour stops
meaning "look here" and starts meaning "this is what happened".

## The console rail swaps its default and its hover

The border was only there under the pointer, so the rail looked unfinished
until you touched it. It is there always now, and **hovering washes the card
in its status colour** — the same colours the history table carries, read
from one definition so the two can never disagree.

## Manual claims have their own three chips

A claim the switch answered and a claim somebody keyed off a printed advice
read identically once both say "approved". They are not the same thing: one
is the funder's word, the other is ours. **59 of this pharmacy's claims are
hand-keyed.**

Three chips: **Manual claims**, **Manual (Rx linked)** and **Manual (Rx
unlinked)** — linked meaning the prescription is on file, the same sense the
four chips beside them use.

Blue outranks the good news and never the bad: a hand-keyed claim that went
well shows blue rather than green, but a rejected one stays red.
