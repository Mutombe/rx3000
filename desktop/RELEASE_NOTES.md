# What is new

## A medicine is filed under what it is and what it is called

One box on the product form had to carry everything — the brand, the
molecule, the strength and often the pack as well. "AMARIL 1MG TABS
30S(GLIMEPIRIDE)". Somebody looking for glimepiride had to know a colleague
had typed it in brackets, and nothing in the record could tell a brand from
a molecule.

The form now asks for the two separately: **Generic name** and **Brand
name**. The name everything else prints is built from them — *AMARIL
(GLIMEPIRIDE)* — and the form shows you what it will be filed as before you
save it. The dispensary search reads both, so either one finds the medicine.

**A medicine added before this keeps the name it has.** Nothing is rewritten,
and editing one to change its shelf or its price cannot blank it.

## The pack is a number now, and the unit price follows from it

This is the one that was reported, and it had been wrong for every product
ever added on this screen.

The form asked for a pack size in words — "30s", "500ml" — which is what is
printed on the box and is no use for arithmetic. The *number* behind it was
never asked for, so it stayed at one, and with one the pack **is** the unit
everywhere: a box of thirty priced at $14 charged **$14 for one tablet**, and
receiving a pack put **one** on the shelf instead of thirty.

So the form asks **Units per pack** as a figure, beside the words rather than
instead of them, and under the two prices it now says what one unit comes to:

> Each unit: **$0.47** to sell · $0.30 cost — 30 to a pack.

The prices are also labelled **per pack** now, on both forms that set them.
The one at the counter said "Selling price, each" while storing the pack
price, so a dispenser typing 47 cents for a tablet priced the whole box at 47
cents.

## Posting a sale no longer puts the stock back

Found while checking the first two, and not reported by anybody.

Writing a sale into the ledger re-reads it from the database, which is right
for the invoice and wrong for anything not yet saved. The re-read reached the
**products** on the sale — so stock taken off a shelf and then posted in the
same breath was put back, silently, with the movement still recorded. The
stock report and the movement history would have told different stories and
neither would have said which was wrong.

No till does them in that order today, so nothing has been lost. It was a trap
waiting for the next person to do the obvious thing, and it is closed.

## Behind the scenes

**The catalogue has been taught its pack sizes.** 7,192 medicines now carry a
strength that the record simply did not hold, which is why the dispensary
search was not showing a dose. Shelf counts and prices were brought into line
with the stock sheet of 10 December.

Three other places that multiply a price by a quantity were checked and are
correct — a claim line, a supplier's quote, and a quotation, each of which
counts in its own unit. Each now says so in writing where the next reader
will look.
