# 1.8.224

**Clicking an open stock take now takes you somewhere you can count.**

Reported from the counter: "I click an open stock take, I get taken to its
detail page, and then how do I actually start counting?"

Nothing was broken behind it. The counting screen has been there the whole
time, with the shelf search, each batch and its expiry, the box for what is
on the shelf, the box for what is out of date, a note, and the box-by-box
capture. The problem was that two screens disagreed about what an open count
is.

- **Stock Take** is where counting is done, for the one count your branch has
  open.
- **A count's own page** is the record kept for months afterwards - the one a
  pharmacy is asked to produce when a variance turns into an insurance claim
  or a write-off. It is read-only, which is right for a count that is
  finished.

The list at the bottom of the Stock Take screen shows **every** count, open
ones included, and it was headed "Counts already done". So an open count sat
in a list announcing finished work, and clicking it opened the read-only
record of a count you were standing in the middle of, with a back button and
nothing to press.

- **An open count in the list now opens the counting screen**, and is marked
  as open rather than greyed out like a finished one.
- **Its own page offers "Count on this"** and says in words where the
  counting happens, so arriving there from anywhere is no longer a dead end.
- **The list is headed "Every count"**, which is what it holds.

If you have counts that were opened by accident - and this pharmacy has
several, all raised over the wrong branch by the fault fixed in the previous
release - an untouched one can now be thrown away rather than left in the
list. A count with even one line on it is still abandoned instead, because
somebody walked those shelves and that is worth keeping.
