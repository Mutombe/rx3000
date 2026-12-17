# 1.8.225

**The count form now opens with the boxes already on it.**

A count exists to tell the system what is really on the shelf, and the form
was asking for things it already knew. It printed every batch, its expiry and
what it believed was left - as a read-only list - above a set of empty fields
in which you typed the same batch numbers again. And those fields only
appeared after pressing "Add a box", so what you actually saw was a heading,
a sentence, and nowhere to put an expiry date.

Picking a product now opens **one row for every box the system believes in**:

- its **batch number and expiry already filled in** off the shelf record;
- what the system thinks is there, said beside the row;
- **expired and short-dated boxes tinted**, so you see them before you type;
- one empty space on each for what you actually found.

A box the system does not know about is added underneath and says so, which
is how a found carton gets onto the record with the date off its own label.

- **Column headings** are drawn once above the rows. Three unlabelled fields
  in a line make somebody guess which is which, and the guess that goes wrong
  here puts an expiry date into a quantity.
- **"Loose" is now "units"**, which is what a shelf holds.
- The quantity box shows what the system expects, so a box that disagrees is
  visible before anything is typed.

## Signing in

- **Pharmacists were being shown a screen that then refused them.** The
  Command Centre is the whole business's takings, margin and profit, and it
  now answers only the people it is for - but anyone landing on the home
  address still had it drawn for them, and was told "A pharmacist may not do
  this" on a page they had not asked for. The home address now sends each
  person to the screen they work on: the dispensary for a pharmacist, the
  till for a cashier, reconciliation for the bookkeeper.
