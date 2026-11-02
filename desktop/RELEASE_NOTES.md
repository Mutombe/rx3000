# Every table's columns are now the width of what is in them

Until this release, almost every table in RX5000 divided itself into equal
columns. Not because nobody had said otherwise — the work of deciding how wide
each column should be had been done twice over, in two different places — but
because of the way both of them wrote the answer down, which the browser quietly
threw away. Nothing failed, nothing was logged, and a table of equal columns
looks exactly like a table nobody has thought about.

So an invoice number thirteen characters long was given a quarter of the till
register, and the total it is read against was crushed against the right-hand
frame. A patient's full name and their loyalty points got the same room. A
medicine's name was cut off while the quantity beside it sat in space.

**A column is now as wide as what it holds.** Names, medicines and addresses
take the room; codes, dates and figures take what they need and no more. Where
a table has room to spare it goes to the columns that read better for having
it, rather than being shared out evenly, which is the whole difference between
a table you can scan and one you have to wade through.

**A heading is never cut off.** A column narrower than its own title used to
draw "CLAIM" for Claims and a single letter for Qty — and unlike a shortened
value, which is still whole on the hover, a heading you cannot read cannot be
recovered. No column is drawn narrower than the word at the top of it.

**Buttons in a row have the room they need.** Row actions were pinned to a
fixed width that overrode the sizing built for them, so a cell holding two of
them lost the second, and "Write off" clipped. The cells now take their width
from what is actually in them: one word, two buttons, or a count.

**Rows are shorter, so more of them fit.** Twelve rows of a register where nine
used to fit, on the same screen, without anything becoming smaller to read. The
row of ticks down the left is narrower too — it was sixty-four pixels of a
crowded table spent on a sixteen-pixel box.

**How a sale was paid now reads as what it is.** Cash, Card, EcoCash, On
account are a short list of named things, and a column of them is read by shape
long before it is read by letter. It is now a pill on the till register, the
patient's history and the shift's own page, which all three printed as plain
text indistinguishable from the customer's name two columns over.

Also in this release: the dropdowns at the top of a table no longer stretch
across a line of their own, and their arrow is drawn rather than typed — at the
size it was set, the character read as a hyphen, which in this product means
something quite different.
