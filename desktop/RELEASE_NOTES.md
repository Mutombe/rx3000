# 1.8.248

A quotation can now be written in single units as readily as in packs, and
the price follows what you chose.

## Quote in packs, or quote in units

Until now every line on a quotation was a pack line. Picking a medicine
copied the **pack** price out of the catalogue and wrote the pack size —
`20s` — into the Unit column. That column is free text and nothing read it,
so typing **tablets** over it changed the paper and not the money. A customer
asking for forty tablets was quoted `40 · tablets · 50.00 · 2,000.00` — the
price of forty boxes, on a document that reads perfectly correctly.

- **Counted in** sits beside Quantity on the add panel: **Packs** or
  **Units**. What you pick stays picked for the next line, so a whole
  quotation in units is chosen once.
- **The price comes from the basis.** Two packs of twenty at 50.00 is 100.00;
  forty single tablets at 2.50 is 100.00. The same medicine, the same money,
  either way round.
- **Switch a line after the fact.** Under each line's quantity is the word
  **packs** or **units** — press it and the line changes over: price, Unit
  column and line total together. Press it again to go back.
- **The Unit column says which.** A pack line reads `20s`; a unit line reads
  the dosage form — *tablet*, *capsule*, *ml*. A wording you typed yourself,
  like `200ML`, is left exactly as you typed it.
- **A price you negotiated is still yours.** Typing a figure over the
  catalogue price survives a change of basis in the same breath.
- **A medicine that comes one to a pack quotes in units** without being
  asked, because there is no pack to speak of.
- **The search list says the pack size** — *for 20* beside a medicine held in
  twenties — so the choice is made with the fact in view.

## The printed figure multiplies out

A unit price of 0.4667 printed as **0.47** beside a line total of **28.00**,
and the two did not agree: 0.47 × 60 is 28.20. The quotation now prints two
decimal places where two are exact and up to four where they are not, so
every line on the paper multiplies out to its own total. Quotations priced in
packs print exactly as they did before.

## Converting to an invoice

A quotation turned into an invoice bills what the quotation says. A unit line
is invoiced as units at the unit price; a pack line as packs at the pack
price. Nothing is re-read from the catalogue in between.

Nothing was taken away. Existing quotations are untouched: a line saved
before this release carries no basis, and a line with no basis is a pack
line, exactly as it always was.
