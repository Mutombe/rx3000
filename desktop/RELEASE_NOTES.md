# What is new

## A medical aid with no fund attached is no longer assumed to pay in dollars

Which currency a claim is raised in is decided by the **fund** it reaches, not
by the price list — the same scheme is registered twice, once per currency,
and the fund code alone settles which vault pays.

The system works that out from the best evidence it has: the fund the scheme's
own system named for that membership, then the funds attached to the scheme
here, then the published register where a medical aid settles in only one
currency. Where all three had nothing to say it fell back to US dollars.

Falling back to US dollars is a fact about the price list, not about the
patient. A scheme row marked **ZWG** with nothing attached to it and a row
marked nothing at all were being answered the same way — so thirty-seven
members at Care Xpress, thirty-four of them on *FMH ZWL Manual*, were being
priced in dollars against a row that says ZiG.

The scheme's own currency is now read where nothing better is available. It
stays the **last** thing asked, below all three of the answers above: two PSMAS
rows are marked USD while the published register holds one PSMAS fund, in ZiG,
and the register still wins there.

## A fund now carries the currency the register publishes for it

Reloading the published register refreshes each fund's name and all three of
its codes. It did not refresh the currency — a fund kept whatever currency it
was first created with, and new ones are created in US dollars.

That column is what prices every claim on the scheme. A fund created before it
was pointed at a ZiG vault would have gone on asking for dollars for ever, and
the reload that exists to correct the register was the one thing not
correcting it. It does now.

Nothing at Care Xpress was wrong: all sixty-eight funds already agreed with the
register. This is what keeps them agreeing.

## And a scheme labelled in one currency against a fund in another is reported

The fund decides the money, so the claim still goes — nothing is held and
nothing is refused. What was missing is that nobody was told. The currency
written on a scheme row is what a dispenser reads on screen, and it is also
what narrows the search when the scheme's system is asked which fund a member
is on, so a stale one sends that search into the wrong half of a register.

Reloading the register now names any scheme whose own currency its attached
fund does not settle in.

## ZiG and ZWL are the same currency on every screen

Zimbabwe renamed the dollar to the gold in April 2024 and not every system
caught up. The published register writes ZWG, an imported scheme list writes
ZWL, a remittance writes ZiG.

Three parts of this software knew they were the same thing and each kept its
own list; the claims routing screen kept none — so it was the only place that
would flag a correctly attached fund as a currency mismatch, and send somebody
to fix something that was already right. There is now one list, and everything
reads it.
