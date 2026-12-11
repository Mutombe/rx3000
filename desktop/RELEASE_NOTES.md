# What is new

## The shortlist shows scripts, and pressing one opens it

Each row of the dispensary history is now **a script, not a drug**. Four
medicines handed over on one script read as one row, headed by **the
patient's name**, with the medicines beneath it and the script number
under that.

**Pressing a row opens it into the console** — the patient, the
prescriber and the lines — through the same loader a queued script uses.
Repeating a script no longer means typing it again.

The list pages, like every other list on that rail.

## Whose money it was, and the correction that fits

Every row says whether a medical aid paid for it:

- **On a medical aid** — the funder is named, and the **reverse** icon
  beside it is the same one the Dispensing history page uses.
- **Cash** — a **Not dispensed** button instead.

They are not two halves of one control. Reversing a claim is a
conversation with a funder; taking a line back is an entry on a till
slip, and offering the wrong one is how the wrong thing gets undone.
Where a script was several handovers, the button names the one it acts
on.

## The ⋯ can be seen

It had no fill and wore the soft ink, so against the rail's own heading
it read as part of the background in the light theme and vanished
outright in the dark one. A control nobody can see is a control nobody
presses, and it is the only way to the other seven lists.

## Fixed while building it

The row that opens a script is a button, and every button here is given a
fixed height — so a row holding three lines of text had its middle line
crushed to six pixels and the medicines were drawn through the script
number. The same fault as the notification rows, found by measuring the
row rather than looking at it.
