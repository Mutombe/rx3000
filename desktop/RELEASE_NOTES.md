# 1.8.221

**The stock take is a job you can finish.** Four counts had been opened at
this pharmacy and one line had ever been counted. Three things were wrong,
and all three are fixed.

- **A count opened over a department covered nothing.** The department
  picker offers the names in your department list; the count matched a
  different column, which only ever holds two values. So none of the twelve
  departments matched a single product. A DISPENSARY count now covers its
  2,817 lines.
- **Starting a count appeared to do nothing.** The page was handed whichever
  open count the database returned first — in one case a three-week-old one
  over a different shelf. It now takes this branch's newest.
- **There was no way to see how far through you were.** Every product in
  scope is now listed with what is counted, what is left, what disagreed and
  what it is worth, searchable, scannable and in shelf order.

**Counting in packs and loose.** A bay holding three full boxes of thirty
and seven loose tablets is neither "3" nor "97" to the person looking at it.
Two fields, in the order a shelf is read, with the total said underneath.
The same on the Inventory adjust dialog, which had a switch between the two.

**Counting box by box.** Record the batch number and expiry off each carton.
Short-dated stock is found while somebody is still holding it, a carton no
delivery recorded is kept as the finding it is, and committing the count
brings the batches into line — including booking in a found carton with the
date off its own label. Where the boxes do not add up to the count, the
screen says so and the commit falls back to a whole-product correction.

**Prices found while counting.** Correct a cost or a price with the box in
your hand. It is applied when the count is committed, beside the stock it
was found with, and the row says what the commit will do before it does it.
A shelf location is saved at once.

**Two sheets a count leaves behind**: the variance report a manager signs,
worst first and priced at cost, and the batch trail that answers "where did
that expiry come from" six weeks later.

## At the counter

- **A manual claim's shortfall could vanish.** If the funder's figure was
  typed in the fund's money against a claim held in the shop's, the
  patient's share was floored to nothing: no money on the till, blank labels
  on the result page. It is now refused at the counter, naming both figures.
- **155 patients were pointed at a fund in the wrong currency** — every one
  a ZiG scheme pointing at a US dollar fund — so their claims were
  denominated in the wrong money. They now follow their own scheme's fund.
- **A corrected claim could leave the till showing the old one.** A sale
  with more than one claim returned whichever row came back first, so a
  reversed claim could be read as the live one.

## Elsewhere

- **The awaiting-payment list has its pager back on the tab that holds it.**
- **Older account statements** now itemise what was taken, line by line, and
  export to Excel. Balances carried over from the previous system can be
  imported and read in date order with the rest.
- **The accounts list stopped hiding a quarter of itself** — 416 accounts
  against a cap of 300, with the search running over what was in hand.
- **The dispensary history** says whether a script was a repeat, opens its
  attachments from the row, and marks cash scripts as well as claims.
