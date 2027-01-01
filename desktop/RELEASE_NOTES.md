# 1.8.251

Alignment, mostly — the kind that is invisible until somebody points at it
and then cannot be unseen. Plus a filter rail that now reads the same way
on every screen that has one.

## Detail pages line up down their left edge

Every record page in the product — a supplier, a patient, a product, a
script — put its breadcrumb and the words inside its cards on one left
edge, and the record's own type, name and identifiers on a different one.

Measured on a supplier at 1600px: the trail above read from 105, the first
words inside the card below from 105, and the name between them from 88.
Seventeen pixels, on the one column the eye runs straight down.

The head's identity block now sits on the same rail as everything else, in
the one place that decides it, so it is right on every detail page at once.
A record with a copyable number puts that mark on the rail too, rather than
replacing the rail with its own gutter.

The right-hand side was already correct and is untouched: the back link,
the last action button and a card's words all end on the same pixel.

## The shortlist's own edge

- **The options button is no longer a black box when it is open.** Pressed,
  it filled with full-strength ink and went white inside — the loudest
  thing on a quiet rail, announcing the least important state on it. It
  darkens instead, which is what every other toggle here does.
- **It is as narrow as its mark**, and the width it gives up goes to the
  search beside it. It was taking 40px for a 16px glyph, next to the field
  that has to hold a patient's name.
- **The head no longer overhangs the list beneath it.** The rows reserve
  ten pixels for the scrollbar and the head did not, so the panel's right
  edge was ragged — measured at 1600px, the head ended at 1553 and every
  row at 1543. That is also what made the History button above look out of
  line: it was the head overhanging, not the button falling short.

## One filter rail, everywhere

The day book, the cash book, the dispensary performance panel and the
day's work each drew a date or time range in their own way, and the
supplier statement's rail was the only one that read well. What made it
better was general, so it is now the house rail rather than one screen's:

- **A word in front of the range.** *Period*, *Days*, *Hours* — a rail that
  opens on "dd mmm yyyy to dd mmm yyyy" with nothing naming it is a riddle.
- **Room inside the range**, so two date fields and the word joining them
  are not three controls shoved together.
- **The whole width used.** What is being chosen sits on the left and what
  is done with it — Export, Refresh, the count — is pushed to the right,
  instead of everything huddling at one end of a rail as wide as the card.

## Sending stock to another branch

The two ends of the note are now the same field — the same width, the same
height, the same shape — whether an end is a choice or the branch you work
at. Before, one side was a dropdown and the other a sentence, and no amount
of spacing makes those read as a pair.

The colour is the direction, in the money language the product already
speaks: stock leaving wears the spent colour, stock arriving the gained
one, and the arrow between them takes the arriving colour. The sentence
that hung off the settled end — "where you work, so it is where the stock
leaves from" — is gone; it explained the obvious to somebody who had
already read the word in front of it.

## Smaller

- **A medical aid member is added by pressing the row**, not only the small
  button at the end of it. The row already carried the pointer and the
  hover of every other pickable row in the product, and did nothing.
- **A supplier's Orders and Payments tabs have their own action** — Raise
  an order, Record a payment. The Invoices and Contacts tabs always had
  one; these two had none, so the record that knows what a creditor is
  owed sent you elsewhere to pay them.
- **A script's controls on a patient's record sit in a column.** They
  trailed the prescriber's name inside the same cell, so where they landed
  depended on how long that name was and no two rows agreed.
