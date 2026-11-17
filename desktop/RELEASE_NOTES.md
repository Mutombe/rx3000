# One box, one working area

## Inventory searches and scans in the same box

There were two fields stacked above the product list: a scan bar, and a
search bar under it. They take the same gesture into the same kind of box,
and an operator standing at the shelf with a pack in one hand had to pick
the right one of them first. A wedge scanner makes that worse — it types
into whatever has the cursor, so the pack landed in the search box and
filtered the table to nothing instead of opening the adjustment.

Now there is one box. **Every keystroke narrows the list; Enter on something
code-shaped resolves it as a pack** and opens the adjustment. Nothing to
choose, switch or aim at first.

Enter on a name does nothing, deliberately: resolving "amoxicillin" against
the catalogue's barcodes misses, and a miss here offers to create a product.

The rule that decides which is which now lives in one file, because the
dispensing bench asks the same question and two answers to "is this a
barcode" on two screens is two behaviours.

## Correcting a script: the dialog is the search

It opened as two panes, and the right-hand one held a sentence — "Choose a
script on the left. Its lines appear here." That is the dialog describing
itself to somebody already using it, and it was taking half the width from
the results to do it.

The right-hand pane is no longer drawn until there is a script to put in it.
Until then the search and what it found have the dialog to themselves, in a
single column **centred by the grid rather than by a nudge** — so the gap is
the same number on both sides at every width, measured rather than eyeballed:
171 pixels each side, and the search box lines up with the list under it to
the pixel.

## The console takes its working area back

The console has one working area and lends it to whatever is being done — a
typed label, the claim it just made, or the script's own lines.

What it did not do was take it back. Pressing **New script**, **New quote**
or **Alter script** with a label on the table cleared the script underneath
and left the label sitting where the lines belong, so the screen answered a
different question from the one just asked. Asking for a job now releases the
one before it.

## Print was being pushed off its own row

The label's bottom row holds a tick, Keep for next time, Copies and Print.
It does not wrap, so on the console it ran past the right-hand edge — and
**Print was the one pushed out of sight**, because it is last. A button that
is off the screen is a button that is not there.

The tick reads "Pharmacy details" instead of "Add the pharmacy's details",
and it no longer carries a button's worth of indent it never needed. The row
now fits on one line at every console width down to 26rem, with Print inside
the right-hand edge — measured at three widths, not assumed.

One thing tried and rejected on the evidence: letting the row wrap, with
Print held right by an automatic margin. An automatic margin inside a
wrapping flex line eats all the free space, so Print went onto a line of its
own and the footer became **three** rows — further from one line than what it
replaced.
