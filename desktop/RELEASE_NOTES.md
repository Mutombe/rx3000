# The calendar you can read, and boxes that stopped being drawn

## The date picker was unreadable, and had been since it shipped

Every `<button>` in this product is painted with the accent fill unless its
own styling says otherwise. The calendar's did not say otherwise. So each of
its forty-two day cells, both month arrows and the "Today" key were solid
blocks with their own text colour printed on top of them. Measured on the
running screen:

- the day numbers, **2.3:1** — grey on near-black;
- the month arrows, **1.3:1** — invisible;
- "Today", **1:1** — the same colour as the thing it was drawn on. The word
  was there and could not be seen.

Every part of it now reads at **10.8:1 or better**, in both the light and the
dark theme. A check reads the stylesheet and refuses any button that sets its
own text colour without saying what it is being read against, so this class of
fault cannot return quietly. Eleven other buttons were found the same way and
corrected.

## A box drawn around one thing is not drawn any more

The bordered strip above a list divides controls into segments. It had been
drawing itself whatever was inside it, and what was usually inside it was one
thing. Measured across thirty-six screens: **fourteen of the twenty strips in
the product held one or two segments.**

- a 1,244-pixel border around a single **"Active only"** tick;
- a 1,244-pixel border around one **search box**, on patients and on
  authorisations;
- **"Back up now"** and the sentence explaining it, framed like a filter bar.

Those strips are rows now, with no border and no background — and what sits
in them has its own box back, which is the half that matters: a search box
inside a strip gives up its border because the strip is drawing one, so taking
the strip's border away without returning it would have left letters floating
on the page.

The price file import gets the same treatment, and its three parts — the drop
zone, "Update cost prices" and "Update selling prices" — now sit together
instead of being flung to opposite ends of the screen.

## The settings screen was nine hundred words long

Thirty settings, each with its paragraph on the screen at all times: **903
words**, the longest one 102. A page and a half of standing prose between
somebody and the four figures they came in to change.

Every one of those paragraphs is behind the info mark on its own label now,
one press away on the row itself. The rows are a single line each, and the
control and its Save button sit in one column down the screen rather than at
thirty different distances from the right edge.

## Taking money at the till is fewer actions

The payment panel asked for the method and the currency through two
dropdowns. Both are short lists, both are answered on every single payment,
and a dropdown costs two actions to answer: open, then pick.

They are laid out and tapped once now. The list decides for itself — more than
four options and it goes back to being a dropdown, so a pharmacy trading in
nine currencies does not get nine keys across a payment column.

**The card slip details have come off the critical path.** The bank, the last
four digits and the authorisation code are for a charge disputed weeks later;
none of them is needed to take the money, and three boxes standing open on
every card sale is three boxes a cashier tabs past with a queue behind them.
They fold away, and open on their own if a sale already carries them.

**EcoCash, Omari and InnBucks are laid out the same way**, directly under the
method they belong to, and the wallet number has gone into the same kind of
fold as the card slip. The wallet itself is deliberately not folded away: it
cannot be worked out afterwards from anything the till holds, and a payment
recorded as "mobile money 20.00" with no wallet on it cannot be reconciled at
cash-up. The number can — it is on the customer's phone and in the
operator's own statement — so it waits behind "Paying from" and opens on
its own when a payment already carries one.

Each payment is two straight lines now — the method across the top, then the
currency, the amount and the way to remove it — at the till and in the wider
dialogs alike.

**"Which card or bank?" had stopped appearing.** When the payment line was
rearranged into those two straight lines, the card slip's three fields were
placed into the arrangement built for a method, a currency and an amount, and
the first of the three landed outside it. The bank was not on the screen at
all, and the authorisation code beside it was cut off mid-word. The slip has
its own arrangement again, which it now states rather than inherits.

**Medical aid is no longer offered as a way to pay at the till.** A sale
sitting in Awaiting payment arrived from the dispensary with the scheme's
share already decided; the only question left at the counter is how the
patient settles what is theirs. It is still offered away from the counter,
where holding a claim rather than sending it is a real answer.

## A column name is one size

Six headings sit above the dispensing grid. Two of them were being drawn at
14px among four at 10.5, because the header strip shares its markup with the
rows beneath it so the columns stay in line — and in sharing the markup it
picked up the figures' type as well as their position. "AMOUNT" had grown to
within one pixel of the rule beside it, which is how it was noticed: it read
as a padding fault, and the padding was the same everywhere.

Every header row in the product now names its columns in one voice. A check
reads 119 column names across twenty screens and fails on any row that speaks
in two.
