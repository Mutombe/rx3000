# 1.8.243

## The free-typed sticker still printed in the corner

1.8.242 rewrote how a typed label is laid out, and the sticker coming off the
roll at Kwekwe did not change. The layout was not the problem. It was never
being used.

A typed label is supposed to be **one** drawing fed to whichever printer is
present — the Zebra, the Windows driver, or a PDF. There was a fourth, written
separately and long forgotten: the one the browser prints when no label printer
is attached. That is the path a till without a label printer always takes, and
it is also where the "What will print" preview comes from. So the preview
agreed with the wrong sticker, which is why it looked correct on screen and
wrong on paper.

It now draws exactly what the roll draws: the medicine large, the pharmacy
block smaller, a rule across the sticker wherever a blank line was typed, and
the whole thing filling the paper.

The preview had a second fault worth naming. Its frame was a fixed height, so a
counter on the taller 56×49 roll was shown the top of the label and never the
bottom — which is the part carrying the telephone number.

## A margin, and a product form that lines up

The product form now reads **Cost price per pack · Markup % · Sells for per
pack**, in equal thirds.

Typing a markup fills in the selling price. Typing either money figure
re-reads the markup and leaves the other one alone — so correcting a cost that
was keyed wrong can never quietly reprice a medicine on the shelf.

The margin is stated underneath rather than given a box of its own. Markup and
margin are different numbers from the same two prices, and two boxes that move
each other is how somebody charges a 40% markup believing it is a 40% margin.

The rest of the form was wrong in a way that is easy to see and hard to
describe: a field that did not say how wide it was took half the row, so every
row of three left a hole beside it. Every row now divides the width exactly,
under five headings, and the dialog is as wide as the staff form.

## Where your till talks to

This release points the application at a new address for the RX5000 service.
Nothing changes on screen and nothing is needed from you — the till takes this
update and carries on. It is recorded here because the address is shown on the
**This Till** screen, and it will read differently from today.
