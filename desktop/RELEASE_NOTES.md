# 1.8.240

## The till said a medicine did not exist

A pharmacist typed the full name of a flu syrup with fourteen bottles on
the shelf beside her and the till answered **"Nothing on file matches."**

The search was deleting part of its own answer. A till may not sell a
prescription medicine, so the search left every scheduled line out of the
result — and at one branch that was 193 of the 382 products in stock. The
intention was sound: do not offer a counter something the sale will refuse.
The effect was a worse account of the rule than the refusal would have been,
because a line that exists, in stock, two feet from the person asking was
reported as not existing at all.

Staff did what anyone would do. They searched again, found a similarly named
line that *was* listed, put it in the basket, and were told the sale was
declined for no stock — while the stock was in front of them. The listed line
was a duplicate catalogue row with nothing behind it.

Every line comes back now, with what the branch holds and what to do with it:

> **PP.** Dispense it against a prescription — it cannot be sold at the till.

Pressing it does nothing rather than basketing something that will be
refused. The control has not moved: the sale is still refused by the server
whatever any till sends, and an unclassified line is still not counter stock.

## A row of buttons that read as two words

A delivery offers its receival note and its goods received voucher. Both drew
as plain text beside the one solid button in the row, so nobody could tell
that two of the three things in front of them were pressable — and a stray
dot sat in front of the group.

One cause for both. A row of buttons inside a table cell was being flattened
into a line of prose, which took away its layout and then put a separator in
front of it, the way a cell holding two sentences gets one.

Fixing that exposed the next thing. The column sizes itself by counting
buttons that follow buttons, which a wrapper hides, so three controls were
squeezed into room for one and "Carry on" wrapped onto its own line, leaving
every draft row taller than the row above it. The controls are the cell's own
children now, the column sizes itself for them, and the two downloads are
drawn as what they are.

## Nothing stands in for a missing value

A dash in a money column reads as nil, which is a different fact from *nobody
recorded one*, and they have different consequences for whoever queries a
delivery three weeks later. The delivery documents said it in words instead —
a missing order number, stock code, pack size or retail price now says so.
