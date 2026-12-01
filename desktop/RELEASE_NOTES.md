# Two performance screens, rebuilt

## The trackers are one card, repeated

The ten cards on **Performance** were ten different heights. Measured against
the real content, they stood between 210 and 296 pixels, and no row of them
lined up — 258 against 296, 258 against 275, 210 against 218.

Three separate things each showed as a step in a row:

1. The description under each title ran one line on four cards and two on
   six, which is nineteen pixels.
2. Two of the ten carry a live caveat under their figures, which is
   twenty-seven more.
3. The number of figures per card ran from nought to four.

All ten now stand at exactly the same height and the same width, at every
window size. Open and Export sit on one line straight across the page.

### The long descriptions moved behind the info icon

Each card now carries one short line saying what it measures — *"Taken,
dispensed and earned this month"*, *"Every counted drawer, over and short"* —
and the paragraph that used to sit there went behind the ⓘ beside the title,
where the caveats and the reasons live. It is worth reading once and
furniture by the tenth visit, which is what that icon is for.

**What this removes:** the explanation is no longer on the card at a glance.
It is one tap or hover away, on every card, and nothing was deleted.

### Four cards now say whether the figure is good

A quiet chip under the figures, in words as well as colour:

- **What each branch is aiming at** — how many shops have their measures set.
- **What the drawers are out by** — against the only target that is not a
  judgement call: every counted drawer should balance.
- **Requests that did not become a supply** — against every request becoming
  one.
- **Spent, against taken** — green where the window covered its costs.

The other six draw no colour, deliberately. They have no target and no way to
ask for the window before, and a green on a figure nobody has measured is a
claim, not a reading. Giving them their colour needs each service to return
its prior window, which is the next piece of work.

### A card with three figures no longer has a hole in it

Three figures in a two-column grid left the third in the left half, a gap in
the right, and a separating hairline that stopped dead in the middle of the
card. It read as a card that had failed to load its fourth figure. A lone
last figure now takes the whole row — which is also the truer shape, because
on these cards the third figure is the wide one.

---

## The Command Centre answers four more questions

### How much are we making — which is not what we took

Turnover says how busy a fortnight was. It does not say what was left. The
first screen of the day now carries what was sold without VAT, what those
goods cost, the gross profit and the margin, with the profit compared against
the window before it.

**It also says what the margin rests on, where the margin is.** Not one sale
line on this estate recorded what the goods cost at the time it sold — three
of seventy thousand three hundred and eight — because the sales were imported
and the importer did not write that column. So the cost falls back to the
product's price today, and the screen says so in a sentence under the figure.
An estimate labelled as one is worth having. An estimate dressed as a
measurement is not.

### Every shop, every day, in one picture

Four shops across a fortnight is fifty-six numbers, and as a grouped bar
chart it is fifty-six columns — a picket fence. It is now a grid: one row per
shop, one square per day, the darker the square the more that shop took.

Shade is the volume and colour is the verdict, on purpose: a shop can be busy
and behind at the same time, and one scale carrying both loses whichever one
you came for. **A day with no trading is hatched, not pale** — a shop that was
shut and a shop that took nothing are different facts.

### What the stock is doing

Lines that moved, lines stocked, and the lines earning most of it, with
profit per shop drawn as columns.

**What is deliberately not here is dead stock.** The service that measures it
reads the whole pharmacy's quantity on hand for every branch, so it reports
the same figure for all of them — all three Care Xpress shops came back
identical to the cent. The group total is no better: it came to twelve and a
half million, of which five and a half million is one line, *METOCLOPRAMIDE
10MG TABS 500S*, carrying 292,648 packs on hand. That is a known pack-size
disagreement, not a dispensary that has lost twelve million dollars. A figure
that wrong on the screen you open first is worse than no figure.

### Who is doing the work

Takings and customers off whose sale it was; scripts off who dispensed them.
**Never added together** — credit a dispensary sale to both the till operator
who rang it up and the pharmacist who dispensed a line on it, and one sale is
counted twice and the figures stop summing to the day.

Somebody who serves all day and dispenses nothing is a till operator, not an
idle pharmacist, and the shape of the pair is the thing to read. The days
each person was actually on the floor sit beside the totals, because a locum
covering two days and a dispenser on the ward round both show a small number
for reasons that are not performance. It is not a league table.

---

## The one chart in RX5000 with depth

The report pack has a chart class called `Columns3D` that draws a flat
column. Its own note says why the extrusion came out: the lit cap was painted
*above* the value it marked, so every column overstated itself and the
tallest overstated itself most. `Pie3D` is an alias to the flat one. The
comment describing faces and shadows had outlived them by some margin; it now
describes what the code does.

The Command Centre's profit-by-shop chart brings depth back, for one chart,
under one rule: **the front face's top edge is the value.** The cap rises
backward from it, the gridlines are drawn in that same plane, and the figure
is printed on the front edge. A new check reads each face's top edge back
against the axis and compares it with the figure the chart printed on itself;
all five agree to the dollar. The check also reports how far above the value
the cap tops out, so the honest cost of the effect is a number rather than an
opinion — and that is why nothing else in the product has any.

---

## Fixed

- A tracker card with three figures drew a hairline that stopped halfway
  across it.
- `Columns3D`'s description in the report pack had described an extrusion
  that was removed some time ago.
- A figure on the Command Centre compared against the period before now says
  which period that was, instead of trailing off after the word "against".
- The sentence under **Who is doing the work** said "none of them rang up a
  sale" about somebody with three sales to their name, because it had been
  choosing its words from the takings alone.
