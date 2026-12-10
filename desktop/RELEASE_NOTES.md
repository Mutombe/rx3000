# What is new

## Notification rows no longer sit on top of each other

Reported on the notifications page, and true of the bell's dropdown as well.
One cause for both, and it was never about the notifications.

Both lists draw a row as a button, and a button in this product is a control
40 pixels tall whose label does not wrap. Neither row ever said it was not
one. So every row was **40 pixels tall holding 49 pixels of text**, centred —
and a row's own words began four pixels above its top edge and ended five
below its bottom one, painting over the row underneath. In the dropdown the
same rule stopped long sentences wrapping, so a body laid itself out at its
natural 575 pixels inside a 368-pixel panel and **ran 217 pixels past the
right-hand edge**.

A row now grows to hold what is in it. A title is one line with an ellipsis,
a body is clamped — two lines in the dropdown, three on the page, which has
the room — and both ends of every row keep the same margin.

## The left edge says how serious it is

Three colours now, the product's own: **red** where it has already gone
wrong, **amber** where somebody must look, **blue** for something worth
knowing. Square at that end on purpose, so the colour reads as an edge rather
than a sliver.

**And a third of it had never worked.** The overnight HR diary raises a
lapsed practising certificate, an unrun payroll, an unanswered leave request
and a contract ending this week as *urgent* — and both screens were testing
for one other word, so every one of them drew exactly like a routine notice.
They are red now. Where each kind of notice sits is one word at the place it
is raised, so it stays the pharmacy's judgement rather than a screen's.

A notification you have read keeps its colour at reduced strength: how
serious a thing is does not change because somebody has looked at it.

## The dropdown holds only what is still waiting

Opened one, dealt with it, and it stayed in the list under a badge that no
longer counted it. The badge and the list are the same set now: read it, and
it leaves the dropdown.

Each row also has its own **mark as opened** button, for the notice you have
seen and do not need to go anywhere about. That is one person saying they
have looked — it is not the same as the work being finished, which clears the
notice for the whole branch and only the work itself can do.

Nothing is lost either way. The notifications page keeps everything, read or
not, which is what the page is for.

## A notification goes away when the work is done

The bell could only say "you have read this". It could not say "this is
finished", and those are different facts: the branch counts a transfer in, the
job is over, and the bell went on offering it to everybody else in the group —
and to the person who did it, because they had never opened the list.

Now, when the work is done, the notification **goes for everybody at once**:
off the number in the top bar and out of the list. Counting a transfer in
clears it. Agreeing to send one, or turning it down, clears the request.
Settling the last difference on a note clears the disagreement.

**The record is kept.** A cleared notification remembers who finished it and
when, because "Lobengula counted it in" is the answer to "what became of that
transfer".

**And the number updates as you move**, rather than on its own timer. Do the
work, go back to what you were doing, and the badge is already right.

## Standing warnings now stop as well

This one nobody had reported, and it was the worse half.

The overnight sweep writes one line per kind — "14 products are below reorder
level" — and rewrites it when the figure changes, so it could say fourteen and
then nine. It could not say **none**. Once every one of them had been
reordered, there was nothing left to count, so nothing rewrote the line and it
sat on the bell indefinitely.

The same was true of a practising certificate that had been renewed, a leave
request that had been answered, and a payroll that had been run.

All of those now clear themselves the next time the sweep runs. A warning that
is no longer true stops being shown, which is the whole point of a bell
anybody still reads.

## Awaiting payment reads in one line

The Due column explained itself in full sentences — "The scheme refused this.
It is all the patient's." — under every figure in a list that is read by
scanning down it. The verdicts are now two words: **Scheme refused**, **Claim
reversed**, **Not claimed yet**. The full explanation is still there if you
hover.

And the scheme split reads **"Scheme pays 12.30 · Claimed 13.80"** instead of
"of 13.80 · 12.30 on the scheme" — the figure that matters first, and each one
named rather than left to be worked out from its position.

## The dialogs know when you are holding more than one bag

Rounding a bag that is sitting on the till now says **"Bag 2 of 3 on the till.
The other 2 are not touched, and the till asks for 31.80 in all"**. Before
this, the dialog looked exactly the same whether the counter held one bag or
five, while the figure in it was one bag's and the figure the customer is read
is the sum of all of them.

And pressing **Pay** on a row in Awaiting payment while three are ticked says
so, and points at Add to the till — which takes all three at once.

## A bag on the till can be rounded where it stands

Each bag on the counter has its own **Round** button now, and it opens the
same dialog the row in Awaiting payment opens: the exact figure, your own
rounding limit, and the panel for a claim the medical aid has not answered.

Before this, rounding a bag already on the till meant taking it off, going
back to the list, rounding it there and fetching it again.

## The transfer note and its receipt are files

Both were printed and nothing else, so a branch that needed to send one
printed it and scanned it back in.

Both are **downloads** now — proper PDFs, built with the pharmacy's
letterhead, carrying the same columns in the same order as the printed note:
stock code, description, pack size, quantity, cost, retail, nett. A line with
no price recorded says so in words rather than showing 0.00, because a nought
in a money column reads as free.

The receipt still prints sent and counted side by side with the verdict in
words — **agrees**, **2 short**, **not counted yet** — and it is offered only
once somebody has actually counted, because before that every line would read
as a disagreement with nothing.
