# A reading that asks instead of explaining

The last build taught the counter to fill itself from a photographed script.
This build is about what it said when it could not — and about two faults
found while rebuilding that, one of which had been taking the whole console
down.

## It asks one question per thing, with its best guess already in it

A reading that could not place something used to write you three sentences:

> No medicine on it could be matched to the catalogue
> FUNGISAI CHIROCHANGU is not on file.
> SAMUEL I FON MENTAL is not on your prescriber list.

All true, all useless. The catalogue had the right shelf in it the whole time,
the prescriber was on file under a differently spelled name, and nothing on
that strip could be pressed.

Each of those is now one line, with the closest single match on this
pharmacy's own records written out in full and a button:

> **Patient** · Did you mean **Memory Andela, born 03 May 2007**? · the paper
> says FUNGISAI CHIROCHANGU · **Use**
>
> **Medicine** · Did you mean **Carbamazepine 200mg tablet**? · the paper says
> CARBAMAZEPINE 200MG TABS · **Use**

One tap puts it where it belongs — the patient in the patient field, the
medicine on the table with the quantity and the directions the paper gave.
Where there is nothing close, the row says so in four quiet words and the
button reads **Add**: the medicine is added to the catalogue from the paper's
own words and lands on the script in the same motion.

**Nothing is ever selected for you.** The strength is the reason: two
strengths of the same tablet sit on the same shelf, and a suggestion that
places itself is this software choosing one. The suggestion quotes the
strength and the form so the question can be answered at a glance.

Everything the reading *did* settle is simply in its field already, and is not
mentioned at all. The strip now carries one line of fact — `3 of 4 medicines
placed · read in 8.5s` — and the standing explanation of what a photographed
script is has moved behind the information icon, where it is there the first
time and out of the way the tenth.

## The paper sits where paper sits

The photograph and the buttons that act on it are now a column at the far end
of the strip, the picture whole and the buttons beneath it, rather than a row
of controls mixed in with the ones that act on the script.

## The console went blank, and now does not

Taking a suggested medicine fetched the catalogue row through an endpoint that
does not return one: `GET /api/products/{id}` answers with the product record
page's whole envelope, the product itself one level down. Read as a product,
its id is simply `undefined` — and a line with no id made a comparison deep in
the table true that should never be true, which then read a field off nothing
and took the entire dispensary console to a blank white page.

Two things were wrong and both are fixed:

- the fetch goes through the one function that knows this endpoint's shape,
  and a guard now fails any future call site that goes round it;
- a line with no id is never the line being edited, whatever anything else
  says.

## Photographed lines were priced at nothing

The same endpoint, the same mistake, quieter: after a photograph filled the
table, the step that replaces each line's sketch with its real catalogue row
matched on an id that was always `undefined`. It matched nothing, threw
nothing and said nothing, so **every line read off a photograph kept the thin
row it was drawn with** — no price, no schedule, no stock figure. That has
been true since the feature shipped. It is now correct, and covered.

## Smaller things in this build

- A capture that lands on an empty console no longer offers to put itself onto
  the script it has just filled, under a sentence claiming another script was
  open. It was derived from whether the console had anything on it, and the
  reading is what put it there.
- While a reading is still only being offered — over work already on the
  counter — its suggestions are not pressable at all. Accepting one would have
  written onto the open script behind the offer, which is the one thing the
  offer exists to prevent.
- The questions are a list with a hairline between them rather than four boxes
  inside a box.
