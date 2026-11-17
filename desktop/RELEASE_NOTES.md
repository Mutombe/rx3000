# The patient who says no, the sheet that goes with the bag, and the pad

## A dispensing can be undone when the patient walks away

The commonest reason is the shortfall. The scheme pays what the scheme pays,
the figure comes back larger than the patient expected, and they say no at the
counter. It happens on cash scripts too, and on people who came in only to find
out what it would cost.

There was no way to say so. The sale sat in Awaiting payment for ever, the
stock stayed off the shelf, and a claim stood against a patient who had taken
nothing — and the only way out was a void at a till the dispensary cannot
reach.

**Dispensing history now has a Not dispensed button** on any bag that nobody
has paid for and nobody has collected. It shows what it is about to do, then
does four things at once: the bill is withdrawn so it leaves the till's queue,
the medicine goes back to the batches it came from, the claim is cancelled, and
the dispensing is removed.

Removed, not flagged — medicine that never left the counter did not go out, and
a row saying otherwise would put a supply into the controlled register and onto
the will-call shelf. **What stands in its place is the trail**: the script, the
figure that was refused, who did it and why, written to the script's own change
record and to the audit log.

The repeat that dispensing used is given back. The script is cancelled unless
you say otherwise, in which case it goes back to not dispensed, ready for
another go on Friday.

Two things it refuses, each with the route to use instead: a bag that has been
paid for (that is a return or a credit note, so the receipt and the refund both
exist) and a bag that has been collected (the medicine left, so it comes back
through Reverse a supply, which keeps the register honest).

Where the funder is holding the claim, the dialog says so before you act. That
reversal is a separate conversation with the switch and this does not have it.

## The quote prints on one label, not one per medicine

It used to print a sticker per line: a ten-line script came off the roll as ten
stickers, each saying PRICE QUOTE and one figure, handed over as a fistful with
no total anywhere.

A quote is a statement about a script, not about a box. It is now **one label**
— the three figures across the top, the scheme, the patient, the script number,
every line numbered with its quantity and price, and the pharmacy's name and
telephone at the foot. A long script runs onto a second label rather than
dropping lines seven to ten, and each label carries its own number, date and
shop block because they get separated in a bag.

It also carries the date the prices stop holding, and who priced it — neither
of which could be reconstructed from the old sticker, and both of which get
asked for at the counter a week later.

And it is priced through the same endpoint the till charges on, so the label
and the printed quotation can no longer disagree about the same script.

## The cash-up is a document now

A cash-up is handed from one person to another at the moment it is made: the
counter counts, the money goes in a bag, and the bag goes to whoever banks it.
What travelled with the bag was a screenshot or a figure written on it.

**Print the sheet** sits beside Done on the cash-up, and **Sheet** on any run
that has been counted. One page: the run, the till, the counter and the times;
every instrument on its own row, counted against expected; the variance in
words as well as in figures; the denomination count; voids and credits raised
on the drawer; money that is deliberately *not* counted against it, like a
driver's round; the counter's note; and two signature lines.

Nothing on it is recomputed. Every figure is the one that was committed, not
what the same arithmetic would produce today against a database that has moved
on.

## And the claim form can go to the dot-matrix printer properly

The pharmacy's pad is pre-printed, multi-part and continuous, and it feeds
through an Epson LX-350. Sending that machine a PDF means sending it a bitmap:
forty seconds a form instead of three, and — the part that actually bites — a
driver that is entitled to scale the page. "Fit to page" at 97% moves the foot
of the form six millimetres while the pre-printed boxes stay where they are.
The result looks correct and has every figure in the wrong box.

Setting **Claim form paper** to `matrix` sends characters on the printer's own
grid instead: 10 to the inch across, 6 to the inch down, raw, with nothing in
the path that can scale it. Every placement still comes from the same
measurements the PDF uses, so the two cannot drift apart.

It is calibrated in **whole lines and whole characters**, which is the unit the
machine works in — set the top of form with the printer's own Micro Adjust, and
put what is left into the two new settings.

Plain paper is still the default.

## Smaller

- A rounding at the till or the dispensary is now written to the audit log with
  the figure and the person, not only to the server's own log. A cent a
  transaction, taken by the same person, is only ever found by reading a list of
  who did it.
