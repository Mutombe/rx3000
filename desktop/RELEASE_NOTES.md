# A ZiG payment says ZiG, on the screen and on the receipt

## The receipt now names the money that came in

A customer who paid the whole bill on a ZiG bank card got a receipt that
mentioned only US dollars. The payment itself was always recorded correctly —
the amount in ZiG, the rate it was taken at, and what the shop counts it as
were all on the record — but none of it reached the paper.

The reason is worth saying plainly, because it was the wrong way round: the
receipt broke a payment down currency by currency **only when there were two
or more payments**. Somebody settling the whole bill on one ZiG card has
exactly one, so the one case where naming the currency matters most was the
one case it was left out.

A receipt now reads:

```
Card                     ZWG 1,505.00
   converted at 35            $43.00
```

Both the figure the customer handed over and the figure the shop counts it as,
with the rate that joins them. A bill paid in the shop's own currency still
prints one figure, because repeating it under itself is noise.

The same fault was in both printers — the A4 slip and the thermal roll — and
both are fixed from one rule, so they cannot drift apart again.

## Switching a payment to ZiG now converts the amount

At the till, a new payment row opens with the balance already filled in and
the shop's own currency on it. Changing the currency to ZiG used to leave the
figure alone, so `42.54` stopped meaning forty-two dollars and started meaning
forty-two ZiG — about a dollar and a quarter. The amount looked settled, and
the counter had to work out 42.54 × 35 by hand to find a figure the system
already held.

Change the currency now and the figure comes with it. The system knows what is
owed and it knows today's rate, so it works it out.

**A figure somebody typed is left alone.** This only converts a row that was
covering exactly what is left to pay. An operator who keys 1505 meaning ZiG
and then corrects the currency picker will not have it multiplied by
thirty-five.

## The front shop says what it will charge on the card

Pick a card and ZiG in the front shop's payment panel and it now says, under
the controls:

> Charge **ZWG 1,489.00** on the card, which is $42.54 at 35 to the USD.

The conversion was always correct going out, which is why these sales are
recorded in ZiG properly. It just ran silently when the payment was taken, so
the operator chose ZiG and the panel went on showing dollars - leaving them to
work out a figure the system already held before keying it into a terminal.

## A ZiG sale is no longer labelled like a dollar one

In the sales history, a patient's history and a shift's register, a bill
settled on a ZiG card read "Swipe (card)" beside a total in US dollars, and
looked identical to a dollar sale. It now reads **"Swipe (card) in ZWG"**.

On the sale's own page, Tendered leads with what the customer handed over -
**ZWG 1,505.00** - and gives the rate and the base figure underneath.

**The cash-up was never affected by any of this.** A drawer reconciles per
instrument and per currency, so a ZiG swipe has always sat in its own ZWG row,
separate from the dollar one. What was missing was any way for a person
reading a screen to see it.

## Looking at one branch no longer hides head office

Choosing a single branch to look at was removing Head office, Branch
performance and Pharmacies from the sidebar, and saying nothing about why.
Worse, the branch picker itself turned into a plain label at the same moment,
so there was no way back to the whole group without signing out.

Both came from asking the wrong question — what this screen is currently
filtered to, rather than what this person is allowed to see. They are asked of
the person now, so filtering a screen no longer changes what is on the menu.

## Also in this release

- A forgotten till code is cleared from Head office and set again from
  Profile, and the prompt in between accepts a password, so a forgotten code
  never locks anybody out of the screen that clears it.
- Supporting documents are reaching medical aids again. A hundred
  prescriptions that had been refused for a fortnight are now with their
  funders.
