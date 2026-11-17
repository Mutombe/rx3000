# Linking paper is one press, and a sentence stays in its row

## Link

A claim with nothing attached wants one thing done to it: a file chosen and
sent. That used to be open a dialog, find the drop zone, choose the file, press
Upload, close the dialog — four pieces of furniture around one act of work,
repeated down a list.

The button **is** the file picker now. Choose the file and it goes; the button
says **Linking…** while it does, and the row redraws from the server as
attached.

The dialog is kept for the second press, when there is something to look at:
what is attached, what the funder said about it, and the chance to link a page
that is already here instead of sending it again. So a row with paper still
reads **View and link** and opens it.

Both paths send through the same upload, so there is no second place for the
field names to drift out of step with the server.

Cancelling the picker says nothing and changes nothing — the browser gives no
event for it, so the button waits until a file actually exists rather than
sticking on "Linking…" because somebody changed their mind.

## The fingerprint message that ran off the edge

> Cimas Usd Manual hold a fingerprint for this member and refused this one wit—

Cut mid-word into the panel's border, with no ellipsis — beside an identical
row, two states away, that truncated perfectly. The difference was never the
message.

Each of these rows is an icon and a sentence, and each already said it was
allowed to shrink. But the sentence is never a bare piece of text: it is a
`<div>`, a `<b>`, a link or a button holding the words, and **that** is the
thing the row is laying out. Its minimum size is its own content, so the row
shrank and the thing inside it did not.

Measured rather than argued about: **1104px of sentence in a 498px row,
painting 752px past the panel.** A first attempt at this was reasoned through
and reported as fixed, and the browser showed it made no difference — the first
two ways of measuring it both said "fine", because a box does not grow when its
contents spill out of it and a clipped box does not look too wide. Only asking
"is the thing being cut the thing that draws the ellipsis?" finds this.

Fixed for eleven of these rows at once, and `a-sentence-stays-inside-its-row`
now measures all of them in a real browser at two counter widths on every run.
