# What is new

## The register export works again

Downloading from the controlled register failed outright with *"Something
went wrong at our end"*. The fault was ours and it was a day old: the
export asked the database for the product table **twice** — once to filter
by schedule and once to put the file in order — and the database refused
the whole query. Pressing Export on the Dangerous Drugs page could not
succeed.

Every shape of it now runs: the whole book, one schedule, a single drug,
and several ticked drugs at once.

## The filters sit with the filters

The form filters — injection, tablet, capsule, syrup — are now **to the
right of the date range, in the filter row**, built as the same chips the
dispensary history uses for *shortfall* and *rejected*, each carrying its
own count.

They were under the cards, which is not where anybody looks for a filter.

## Ticking drugs behaves like everywhere else

Selecting drugs now raises **the same floating bar this product uses for
every other multi-select**, at the bottom of the screen, with its actions
on it and a count of what is held. One of those actions ticks everything
currently shown, so narrowing to *injection* and taking all of them is two
clicks.

## The cards

Each card is one grid now: the tick, the name and the download on one row,
then **On hand** and **Entries** beneath, label and value, sharing a left
edge. A column of cards reads as a column of figures rather than a number
wherever each name happened to end.

Long names shorten with the full name on hover, and the loading placeholder
is the shape of a card rather than a list — so nothing jumps when the
register arrives.
