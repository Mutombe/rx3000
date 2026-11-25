# The dispensary totals were overstating every scheme script

## Read this one first

**The strip under the dispensary table was adding a professional fee to the
price of the medicine, and no sale has ever charged one.** Measured on two
lines on a scheme: the sale charges **$28.00**, the strip said **Gross
$42.00**, **Fee $14.00**, **Margin $25.10** against a real **$11.10**.

A dispensing fee is the **funder's** figure — it comes back in their
adjudication. The estimate the system makes so a claim can be anticipated had
leaked out of the claim and into the price of the medicine.

**No money was affected.** Every sale, invoice and claim charged the line
price, as always. What was wrong was the figure on the dispenser's screen.

- **Gross is now what the sale will charge**, and **Margin** is that less cost;
- **scheme share + patient share = the script**, exactly;
- **the Fee cell is gone**;
- **the below-cost message sits beside Gross**, so the strip stays one row
  high whether or not anything is wrong.

A guard now prices a real basket through the real endpoint and checks each of
those. The one that stood here before checked only that the code had the
expected shape, and it passed throughout.

## Part on the aid, part at the till — and a much faster counter

## A script no longer has to be all-or-nothing

A scheme does not cover one of four medicines. Or the patient would rather pay
cash for one than spend their benefit on it. Until now that meant writing the
script twice.

**Every line on the claim list now carries a tick, to the left of its code.**
In Pay & dispense, under *What <scheme> will be billed*, each medicine has a
checkbox beside the code the scheme is billed on. **They all start ticked** —
the ordinary script is entirely on the aid and nobody should have to tick
anything. Untick the ones that are not going to the scheme; an unticked line
dims and says *at the till*. Then dispense once.

The bill's **On the aid** figure still summarises it, and still opens the
same list, for a script where the scheme has not been chosen yet.

What follows is automatic:

- the **claim carries only the ticked medicines**, and is raised *for* their
  amount rather than the whole script's;
- the **unticked ones go to the till in full**, together with whatever the
  scheme leaves on the ones that stayed on it. One payment, one sale;
- the **patient's figure in Pay & dispense says what it is made of** —
  "$28.00 not on the aid + $2.10 shortfall" — because that is the next question
  anybody asks at a counter;
- the **rounding dialog says it too**. On a mixed script it no longer says "the
  claim leaves": it says what the till is owed and shows the two parts, so
  nobody reads the wrong word out loud to a patient;
- the **result bar names which medicines went where**, with each group's total,
  so the question "which of these is the aid paying for?" is answered by
  looking.

Untick everything and it is simply a cash script: **no claim is raised at
all.** A claim with no lines on it is not a smaller claim, it is a request to a
medical aid to pay for nothing.

## The counter is a great deal quicker

Nothing about what is dispensed, charged, claimed or posted has changed. What
changed is how much waiting was built into it.

| | before | now |
|---|---|---|
| A dispensing on a medical aid | 131 journeys to the database | 74 |
| A dispensing for cash | 58 | 41 |
| A till sale | 44 | 24 |
| A till settling a script | ~42 | 23 |

On the hosted database each of those journeys is about a tenth of a second, so
a medical-aid dispensing is roughly **five seconds shorter** and a till sale
**nearly two**.

Most of it was the same work being asked for twice: the same setting read once
per question instead of once per script, the same medicine looked up again
after it had just been written, a reply assembled one journey per column. The
largest single piece was **the bookkeeping**. Posting a sale to the ledger is
about twenty journeys — the chart of accounts, the trading period, the
reference, the entry, its lines, a balance check — and every one of them
happened while somebody stood at a counter waiting for it, after the money was
already in the drawer.

**It now happens the moment after the receipt, not the moment before.** The
books are kept by the same code and balance exactly as before; if the posting
ever fails, the sale appears on the unposted list and is posted from there, as
it always did.

## A payment logo sits on the thing it names

In the till's **Collect payment** dialog the EcoCash, Omari and InnBucks marks
were all drawn together on the **Mobile money** key — the category — so the
InnBucks logo sat at the top of the dialog, as far from the InnBucks button as
the dialog is tall, and the InnBucks button itself was a bare word.

A logo is there to answer one question: *is this the thing in the customer's
hand?* It can only answer it where that thing is being chosen.

- **Each wallet now carries its own mark on its own key.** The marks are the
  wallets' wordmarks, so they stand in for the name rather than sitting beside
  it — the keys read EcoCash, O'mari, InnBucks.
- **The Mobile money key keeps its phone glyph.** The wallet is the next
  question, and that is where the wallets are.
- **A card network carries its mark where it is named**, in the card slip
  details, and keeps it on the field once chosen.
- Nothing grew: a wallet key is still one control height.

**Card keeps Visa, Mastercard and ZimSwitch on its own key**, deliberately.
There is no step where a card network is chosen in the ordinary course of
taking a card payment, so *which cards do you take* has nowhere else to be
answered.

## Buying and paying off a debt are one visit at the till

**A customer on an account can now pay some of what they owe without leaving
the till.** Link the account, and where there is a balance the panel offers
**Take a payment**: amount, how it came, a reference. It clears the oldest
bills first, and anything over the balance stays on the account as credit.

It is **its own receipt**, not a tender on the basket. Money against an old
debt is not what today's goods sold for — rung through the sale it would
overstate that sale, and somebody would have to pull the two apart again. So
one visit is one sale and one receipt, which is what actually happened.

It still balances: the receipt lands in the drawer that took it and is
counted in that cashier's cash-up, beside everything else they took.

**And charging a sale to an account no longer says "Complete sale."** It
says **Put on account**, because nothing is collected — the goods go out and
the balance goes up. In the register the sale reads *On account*, and in the
cash office it sits under *Owed (schemes, accounts)* rather than in the
drawer, where it belongs. The button follows the tender, not the customer:
linking an account says who they are, charging it is what they chose.

## When the funder tells you on the telephone

A claim goes to the funder and the funder does not answer. Nobody has
promised anything, so **the patient is liable for the whole bill and the
counter is asked for all of it** — which is right, because a patient who
walks out having paid nothing against a claim that is later refused is a
debt nobody can collect.

Then you ring them, and are told: we are paying 44 of the 54, the shortfall
is 10. **There was nowhere to put that.** The only lever on the counter's
figure was the rounding, which is capped at this pharmacy's rounding limit
and refuses a 44 move — correctly, because a 44 rounding is not a rounding.

**The rounding dialog now also takes the funder's word.** Open it on a sale
whose claim is still unanswered and it says so, names the funder, and shows
**both sides**: what the funder pays and what the patient owes. Type either
one and the other fills in — they always add up to the bill — and a sentence
underneath names who pays what before it is sent. Put the shortfall at 10
and the counter asks for 10.

**It can be put right.** Record it again and the new figures replace the old
ones outright; the panel stays available for as long as the claim is still
with the funder, and the two figures always add up to the **whole bill**
rather than to whatever is left on it.

**The bottom button now says why it is off.** Typing a figure further from
what is owed than this pharmacy rounds used to simply grey the button out
with no explanation — and on an unanswered claim it now points you at the
boxes above, which is where a funder's answer belongs.

**A blank box no longer kills the button.** Clearing *Ask the counter for*
read as asking for nothing — 44.00 below what was owed, outside any rounding
limit — so the button went dead with no explanation. An empty box now means
the exact figure, which is what the dialog opened on anyway.

**And the button under the funder's two figures records them.** It used to
read "Send $44.00 to the till" while 44 and 10 sat unsent above it, and
pressing it discarded both and asked the patient for the whole bill. It is
the button a person presses to mean *yes, that* — so now it means that.

**Somebody else can collect, and sign for it with their own fingerprint.**
Beside **Enrol this member** in Pay & Dispense there is now **Someone else is
collecting**. Put in their dependant code, and the funder is asked who that
code is before any finger touches the reader — their **name** comes back,
with whether the funder holds a print for them. Then their print is matched
under *their* suffix.

The card, the claim, the fund and the patient record do not move. The claim
is still the patient's, on the patient's dependant code, and who actually
collected is written to the claim's trail — which is what a "we never
received it" is answered from.

Their specification does not describe this. Its three claim modes are a
signed claim, a bypass it says must not be a default, and a linking rule no
fund here has. It also nowhere says the suffix on a verification must be the
suffix on the claim. So the funder is asked, and whatever they answer is
shown in their own words rather than guessed at.

**No quote carries a dispensing fee any more, because nothing charges one.**
A fee was being added into the pricing service's gross — and everything a
patient is quoted is derived from that gross, so the quote, the estimate,
the coverage panel, the levy and the claimable figure were all asking for
more than the till would take. A dispensary line is billed at its override
or its shelf price, everywhere, and a claim asks for the sale's own line
total. The fee models themselves are untouched, for the day something
actually bills one.

**The rounding dialog is wider and its buttons fit.** The bottom one no
longer carries the funder's name — the panel above already reads it back —
and the row wraps rather than leaving the dialog.

**And the dialog says less.** The standing explanations have moved behind
the info icon, as everywhere else in the product. What stays on the screen
is what prevents a mistake: the figures, who pays what, and any refusal.

What it does **not** do matters as much:

- **the sale is still worth what it is worth** and the funder is still asked
  for what they were asked for — this is an answer about the claim, not a
  discount on the medicine;
- **the claim stays with the funder.** A telephone call is not a remittance.
  When the advice arrives it is matched against what they said, so a funder
  who says 44 and pays 30 shows up as a short payment rather than a surprise;
- **it is recorded as something a person was told**, with who recorded it and
  when, against the claim — not as the switch answering. That distinction is
  what a dispute turns on.

## The rounding offers a five

** is now one of the steps**, for the shelf price that has moved and left
2.30 at a counter where the customer is holding a five. Every figure already
on the dialog is unchanged — 7.37 still offers 7.40, 7.30, 7.50, 7.00 and
8.00.

**And there is now room to round up.** Up and down are bounded separately,
because they are not the same risk. Rounding **down** is the pharmacy giving
money away quietly — nobody objects and nothing on the screen looks wrong
afterwards — so that stays at **one unit**. Rounding **up** asks the patient
for more, in front of the patient, who can say no, and the counter needs
room for it when a shelf price has moved: that is now **ten units**.

So 25.00 can be taken to 31.00, and 2.30 to 5.00, while nothing can be let
go by more than a dollar. Both are settings. Where a limit is the only thing
in the way, the dialog **says so, names the figure, and names the
direction** instead of quietly offering nothing.

And nothing ever rounds **down to zero**. Asking a patient for nothing is
writing the bill off, which is a different decision on a different screen.

## Fixed

**The rounding dialog after a dispensing only appeared sometimes.** It asked
whether the figure was already a round **ten cents** and stayed shut if it
was — so a shortfall of 7.40, 2.10 or 15.50 never raised it, and only an odd
figure like 7.43 did. Those are most shortfalls, and the counter was left
asking for a figure no drawer can make.

Ten cents is the wrong unit here. There are no coins in circulation, which is
the whole reason this dialog exists: somebody has to decide between 7.40 and
7.00. It now asks about **whole units** — 7.40 offers 7.50, 7.00 and 8.00 —
and a figure that is already a whole dollar still does not interrupt anybody.

**A cash script read as selling below cost.** The strip under the dispensary
table showed a gross of nothing and warned "this script sells at … below cost"
on any medicine, and a printed price quote offered the patient their medicine
for 0.00. Introduced the same day and found the same day. Both figures are
right again, and a guard now holds the cash case and the medical-aid case
together so a fix to one cannot break the other.

**The totals strip under the dispensary table had broken into a list.** Gross,
Cost and Margin are side by side under the columns they belong to again. The
strip is a grid of the table's own columns, and the Fee cell — since removed
altogether, see the top of these notes — had been given no column of its own,
so it opened a second row and took the rest of the strip with it. The figures
down the page, with the Gross label apparently unpaired, read exactly like a
total that had lost its value. Nothing was wrong with the money.

**And "sells below cost" now names the medicine.** It used to report the
script: "this script sells at 471.37 below cost", which tells a dispenser
nothing they can act on with four lines in front of them. It now says
*"Amoxicillin 500mg is 93.60 below cost"*, and where more than one line is
short it names the worst and counts the rest. In practice the answer is almost
always in Products — a cost entered per pack against a price entered per unit,
or a cost that has moved since the price was set — and named, that is a
one-minute fix instead of a mystery.

**The shelf count on a dispensary line** no longer promises stock with no
expiry date recorded, which the dispensing itself refuses.
