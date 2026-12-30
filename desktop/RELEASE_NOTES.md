# 1.8.244

A large release. Four of these are money being read wrongly, and one of them
had been making a funder look as though it had paid nothing at all.

## EcoCash and Omari in ZiG were charging the wrong amount

The screen said **Charging ZWG 140.00** and the till answered *"Tendered 0.11
of 4.00, short by 3.89"*, then asked for a part payment on money the customer
had already sent.

The dollar figure was going to the wallet with a ZiG label tied to it, so the
server divided it by the exchange rate. The same fault was found and fixed on
card payments some time ago; mobile money was missed in three places and has
now been corrected in all of them — including the amount pushed to the
customer's handset, which was asking for 4 when the screen had promised 140.

Every way of taking money has been checked in both currencies.

## A remittance advice was reading the funder's columns out of line

CIMAS print a **Shortfall** column that other schemes do not. Every figure
after the second was being read one place to the left, which meant **Pay To
You** landed in *paid to member* and the amount paid read **0.00 on every
line**. On an advice paying 3,827.25 the system believed nothing had arrived:
no claim settled, everything stayed outstanding, and the shortfall you chase
was recorded as money already received.

Advices are now read in whatever columns the funder prints, and the total the
advice states for itself is checked against the lines before anything is
imported.

## The advice can be the file they sent you

Importing an advice asked you to paste figures in a comma-separated shape
nobody receives. **Choose the PDF or the spreadsheet the scheme emailed** and
the figures are read off it; pasting is still there when there is nothing to
upload.

The funder is a list of your schemes rather than a box wanting a code, and a
scheme you have never billed can be added from the same screen — which is
what the nearest-wrong-one was being picked instead of.

## No product of any kind could be added

Reported as a problem with over-the-counter lines; it was every kind.
Medicine, front shop, consumable and airtime all answered *"Name cannot be
empty"*.

Fixed, and the form now asks what the kind actually needs: a **medicine** has
a generic name and a brand name, while a bottle of water, a box of gloves or
an airtime voucher has one **product name** — no strength, no schedule, no
molecule.

## Dispensary labels named the wrong person

**Dispensed by** showed whoever was signed in rather than whoever entered
their code. On a shared till that is whoever opened the shop. Labels printed
before a script is posted — which is most of them — now name the person who
authorised it. The claim copy that goes to the funder and the repack sticker
were doing the same thing and are fixed with it.

## One branch was reading another's dispensing history

Central Avenue could see what Chinamano dispensed. The history is now the
branch's own, **and the branch is the first filter on the screen**, starting
on the shop you are standing in. Scripts from before branches existed are
still shown to everybody — they belong to no shop.

## What the counter spends, written down

Money leaves a drawer for transport, tea and small purchases whether or not
anybody can record it — and until now a till operator could not. The drawer
was then short at cash-up and somebody was asked to explain a bus fare.

**Front Shop → Till Expenses** records it, and shows what should still be in
the drawer before anybody is asked to count: cash taken today, what was spent,
and what is left. Underneath is the day book in the shape you already keep it
— date, branch, cash, swipe and eco, the day's expense, cash on hand.

Swipe and Eco are deliberately **not** in cash on hand. They never reached the
drawer.

## A cash book

**Accounts → Cash Book**: every movement of cash in order with the balance
after each one. Cash-ups coming in; the tin, cash-paid expenses and suppliers
paid in cash going out. Notes only, for the same reason — a balance you cannot
count against what is in front of you is not a cash balance.

## Asking another branch for stock

A branch can ask another for stock, and the shop holding it can now **send
what it actually has** rather than all of it or nothing. Tick the quantities,
send, and the note tells the other shop what is not coming. An IBT that began
as a request says so.

## Suppliers

Several contacts per wholesaler — the one who takes orders, the one who
answers invoice queries, the one who reschedules deliveries. The one marked
**Main** is where orders and remittances go.

Every invoice and payment now carries its paper: **the supplier's own invoice,
and the receipt that settled it**, filed against the row and opened from it.

## Dates take what you type

Every date field in the product now reads `12/12/2027`, `12 12 2027`,
`12 12 27`, `12122027` and `12 Dec 2027`. Seventeen fields across staff,
payroll, leave, holidays, tax tables and stock take were the operating
system's own date box, which accepts none of those; they are the product's
control now.

Something that cannot be a date — `12/12` with no year, or 31 February — is
still refused rather than guessed at.

## Accountants can see the numbers

An accountant was shut out of 37 screens, including the whole dispensary and
most of stock, because those screens were gated on being able to *do* the work
rather than read it. They now reach every module except the Control Panel and
Staff. They still cannot dispense: reading what was dispensed and dispensing
are two different claims, and the controlled register has to be able to say
which.
