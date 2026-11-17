# Stock between branches, and the whole inventory module at the till

## The till holds the whole inventory module

It held the screen to **look** at and was refused on almost everything the
screen offers. Half a module is worse than none: it teaches people the screen
cannot be trusted to do what it shows, so they stop reaching for it.

All fourteen stock capabilities now sit with the till — including the selling
price, the buying price, writing stock off, taking a code out of use, moving
stock between shops, counting a van in, and settling a difference between two
branches.

Every one of those acts was already recorded with a name, a branch and a
reason, and the ones worth real money are still bounded by the adjustment
ceiling rather than by role. A pharmacy that wants its till kept out of stock
names a ceiling.

**And nobody senior to the till is below it.** Handing the counter the module
created a worse rule than the one it replaced — a cashier could price a line
and a *pharmacist* could not. Anything the till holds, the shelf and the floor
hold too.

One entry in that section stays shut: **Stock performance** is gated on a
*reports* capability rather than a stock one, because it is a margin report.

## Stock that arrives can be dispensed

A transfer that books stock in and cannot be dispensed is worse than one that
fails, because nothing looks wrong. The boxes are on the shelf, the note says
received, the valuation counts them — and the counter says there are none.

Measured, on a lot with no expiry recorded:

```
despatched  Avondale=6  Borrowdale=0
received    Avondale=6  Borrowdale=4   <- the branch figure says four
dispense    "4 asked for, 0 available at this branch"
```

Two functions written to agree, disagreeing in the same breath. The branch
figure counted undated stock as sellable on the stated grounds that the
dispensing walk takes it. **It does not** — it refuses it by name.

Fixed in two halves:

1. **A branch figure now means dispensable.** No screen promises what the
   counter will refuse. Every one of the 3,624 batches holding stock across
   the live estate carries a date, so nothing on any screen moves.
2. **The count sheet asks for the expiry** on a line whose lot travelled
   without one, at the one moment somebody is holding the pack with the date
   printed on it. The sheet will not submit until it has one, and says which
   line it is waiting on.

## Either shop can start a transfer, and the other confirms

A shop with an empty shelf could ask another branch for stock, and nothing
could then agree to it. Approval existed per **line**, so a request went in
and sat there, and the only way to move the stock was for the sending branch
to raise a second note beside it.

Now the shop being asked agrees or turns down **the document**:

- **Agreeing is the despatch.** It re-checks what is actually on the shelf
  rather than the figure that was true when the request was raised, because
  days pass and that shop has been dispensing the whole time.
- **All or nothing.** A fourteen-line note was fourteen rows and fourteen
  presses, and agreeing eleven of them loads a van with part of a document.
  Every line is checked before any line is drawn; if one is short, nothing
  moves and the note stays a request.
- **Turning it down is an answer**, with a reason, and the shop that asked is
  told. A request that goes quiet is one somebody rings up about.

The notice about a waiting request also said the wrong thing: a request is
raised by the shop that *wants* the stock, and the notice read as though the
sender wanted to send it — to everybody in the group rather than to the one
shop that can decide.

## Stock between branches: the list that was missing

Raising a note was a screen, counting one in was a screen, the differences
were a screen — and there was nowhere that listed the transfers. To find out
whether anything was in flight you opened Branches and read two tables
answering neighbouring questions, so a note somebody asked for and nobody
looked at was invisible until it aged into a stocktake.

**Branch transfers** is that list, from the shops you work in: coming to us
and going out, with the standing in words rather than a status code — "on its
way from Avondale, count it in when it arrives" — and the one action each row
needs beside it.

## The signed sheet

The branches fill in an IBT note by hand and sign it, and that sheet is what
gets produced in a disagreement three weeks later. The system holds the
counts, the names and the times; what it cannot hold is the driver's and the
guard's wet signatures.

So the receiving end can **attach a photograph** of it. Optional on purpose,
and no dialog — the file picker opens on the press. A required photograph
means a count that cannot be recorded because a phone is flat, and the count
is the thing worth having.

## Who received it

The receipt is in the name of whoever is signed in, and the sheet says so
before they commit rather than after. Not a dropdown of staff: the person
most likely to be counting a van in is a till operator, who may not read a
staff list — and letting whoever is at the keyboard record a colleague as
having taken delivery is a worse record than no choice at all.

## The till asks for the cash before it bills

A cashier who left **Amount tendered** blank was told so by the server —
which means she found out *after* the press, with the customer in front of
her, in a sentence about amounts that reads as the sale being refused rather
than a note about a field. The screen knew the whole time.

Now the answer is at the field before the press, and the sale is held back
rather than sent to be refused — the same way the pack expiry already works.

**A blank was not nothing.** Left empty, the till sent the exact amount due,
so the sale went through recording that precisely the right money was handed
over, which is the one thing nobody knows. The till reading then reconciled
against a figure the cashier never typed, and a drawer over or short by the
change had no explanation in it anywhere.

**Short cash says what to do.** Taking twenty of fifty-seven is a part
payment, which this product does — on the bag the sale leaves waiting, not on
the new sale. The message says that, instead of stating the arithmetic.

And it is asked **above the offline branch**, which is where it matters most:
a sale rung up with the line down went into the queue, replayed as nought
tendered, and was refused for being short minutes or hours after the customer
had walked out with the goods.
