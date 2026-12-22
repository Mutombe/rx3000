# 1.8.237

## A goods received voucher on every inter-branch transfer

An IBT already produced two documents and both are written for the two
**branches**: the note says what left and who had custody, the receipt says
what was counted and where the two disagree. Neither is the one accounts
need, which is the stock that went onto a shelf — by batch, with its expiry,
valued — so that it can be posted.

So there is a third download, **GRV**, beside the other two on the transfer
feed and on the count screen. It carries the stock code, the description, the
**batch number**, the **expiry**, the quantity, the cost each and the value,
with a total for the lot and a line for accounts to sign.

It is a third page rather than three more columns on the receipt. The
receipt's whole job is keeping *agreed*, *differed* and *never counted*
apart, and a money column buried among them is a figure nobody finds.

### It vouchers what went on the shelf, not what was counted

Those are the same number on almost every line and they are **not the same
fact**. Where eleven are counted against ten sent, ten go on the shelf —
only what was sent can be received here — and a voucher claiming eleven is a
stock figure nobody can reconcile. The voucher prints ten, and says on the
page that eleven were counted and why the difference is on the receipt
instead. Quietly printing the smaller number would leave two documents
disagreeing with nothing on either to explain it.

A transfer that arrived in two parts is vouchered only as far as it has
actually arrived, by the same arithmetic the system uses to book the stock
in. Valuing the whole manifest would post a pallet that is still on a lorry.

### What it does when the facts are not there

Most of this pharmacy's transfer history was imported from the old system and
carries no batch record at all. Those lines say **"no batch recorded"** and
**"no expiry recorded"** in words rather than leaving the cells empty, and
the page says how many of them there are. An empty cell reads as a field
somebody forgot to fill in.

Where no cost was recorded when the stock left, the voucher falls back to the
product's cost price today and **says, on the page, that that part of the
total is an estimate**.

### A note nobody has counted has no voucher

And neither has one that was counted with nothing arriving — a page totalling
nought would be filed as a receipt of nought rather than read as "nothing
came". Both refusals say which, in words. The receipt is still the right
document for a count of nothing.

## The money on the transfer note was overstated, and is corrected

Found while building the voucher, and it was live.

A product's cost and retail prices are held **per pack**. A transfer's
quantity is counted **in units**. The note printed the pack cost in a column
headed "Cost ea" and multiplied it by a unit quantity to reach "Nett" — so
every line of a product not sold singly was overstated by its pack size. On a
1,000-tablet line, the note read **1,216 times what the stock was worth**.

Measured two independent ways against this estate's own records, which agree
with each other to three decimal places. Both columns are now genuinely per
unit, and the nett follows them, so the note and the voucher cannot disagree
about what the same stock is worth.

## The page number stops printing through the footer

On every PDF this product makes. The footer sentence and the page number were
drawn on the same line — the sentence pushed out to the margins, the number
centred — so any footer long enough to reach the middle had the number
printed straight through it. A transfer receipt read "another branch1 of the
same pharmacy", which looks like a typo in the document rather than like a
page number. The number has its own line now, below the sentence.
