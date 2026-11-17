# Permissions that make sense at a counter

## A till operator can ask another branch for stock

They could see that Borrowdale had six and do nothing about it. Sending stock
is still the holding shop's act — it draws boxes off their shelf and claims
what left — so the new capability is a third thing: **ask**.

`stock.request_transfer` raises a note that **moves nothing**. The shop holding
the stock agrees to it, and their approval re-checks what they actually have,
which matters when days pass. The branch check runs the other way round from
despatching: you may ask any shop to send stock, but only **to your own**.

## Counting a van in no longer depends on which screen you opened

`stock.count_in` exists so that receiving can be granted apart from sending —
a cashier holds it. The multi-line note screen asked for it; the single-product
screen still asked for `stock.transfer`, which a cashier does not hold. Same
act, two answers. Fixed.

## What we paid is a fact; what we charge is a decision

Both prices sat behind `stock.price`, so recording that a supplier put a line
up 8% needed a manager. The person who knows that figure is whoever is holding
the invoice when the delivery lands — and a rule they cannot satisfy does not
produce a manager, it produces a cost price that stays wrong until somebody
notices the margin. Every valuation, reorder and margin report in between reads
the stale number.

**`stock.cost` is now its own capability, and nearly everyone holds it.** The
selling price stays a manager's: it faces the public, and no document settles
it.

## The EcoCash confirmation code is optional

The sale was refused without it. That was not the standard the till holds
anywhere else — the wallet number is optional, and a card slip's last four and
authorisation code are both optional, for the same reason: they are read off a
handset or a slip after the money has moved, with a queue waiting.

**Which wallet** is what makes a payment reconcilable at cash-up, and that is
still required and still laid out on the screen. The code narrows one line of a
statement to one sale, so enter it when you have it. Refusing the sale over it
cost the sale — or got it rung up as cash, which is the hole nobody can close
later.
