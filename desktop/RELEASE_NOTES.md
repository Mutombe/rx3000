# The cash office closes, and a name says what it is

## The cash office's dialogs would not close

Both of them. The X in the corner of the X read, the Z read and the
*Count this drawer* dialog did nothing at all — you could still leave by
pressing the dimmed area behind, but the button people actually aim for was
dead.

The cause is worth writing down because nothing was broken. Both dialogs were
wired to a function called `close`, which neither of them has, so it fell
through to the browser's own `window.close` — a thing a page is not permitted
to do. It is a real function with the right shape, so nothing complained:
it type-checked, it bundled, the button drew, and pressing it ran a function
that is allowed to do nothing and did.

Both now close. There is a check that reads every dialog in the product and
asks whether the thing its X calls actually exists in that file, so this
cannot come back under another short English word — `print`, `stop`, `open`
and `focus` would all have done exactly the same thing.

**What this does not include:** Escape still does not close a dialog. The X
and the backdrop do. The component had a comment claiming Escape worked, and
it did not — about a dozen dialogs had written their own and the rest had
none. The comment has been corrected rather than the claim quietly left
standing, and making it true across the product is its own piece of work.

## The Sheet button did nothing, and so did five others

Press **Sheet** on a counted shift and nothing happened. Not an error — the
cash-up PDF really was built on the server and really did arrive. It was then
handed to a browser instruction for opening a new tab, and the till app has no
tabs, so it went nowhere and said nothing.

Six buttons did this. The cash-up sheet in two places, a compliance
certificate in two places, the dosage code sheet, and — the one that mattered
most — the claim form and the claim copy on a till with no printer routed for
claims, which could therefore neither print the form nor let anybody look at
it.

All six now ask the machine to open the document, which also means every kind
of file opens in whatever opens that kind of file, and the machine's own
viewer is also its print dialogue. On the rare browser that blocks it, the
file is downloaded and that is said out loud, because a blocked window and a
broken button look identical from the outside.

## A name in a table says what kind of thing it is

A patient is navy, a prescriber bottle green, a script violet, a medicine
raspberry, money bronze. The idea is that the colour is learnt once and every
screen afterwards reads faster.

**It reached about half the tables.** A link can be written two ways — by
naming the record, or by writing the address — and only the first carried a
colour. Sixty-five links across the stock, ordering, ledger, claims and CRM
screens were written the second way and drew plain grey. So the same medicine
was raspberry in the repeats table and grey on the goods receipt, for a reason
nobody could see and nothing explained, which teaches less than having no
colours at all.

A link now takes its colour from where it goes. Sixty-one of the sixty-five
gained one; the other four point at list screens rather than at records, and
a list is not a record. Nine kinds of record that had pages but had never been
given a colour — a goods received note, a supplier return, a request for
quotation, a stock take, a bin, a remittance, a claim receivable, a ledger
account and a will-call bag — were given one.

Fifteen more places that print a patient, a prescriber or a medicine as plain
text rather than as a link now carry the colour too, and **the dispensary
worklist** on the right of the dispensing screen colours its names and
medicines the way the dispensing register does.

## Also in this release

- **The dispensary worklist's search box** stood twelve pixels shorter than
  the Patient, Prescriber and Medicine fields it is read beside. It is now the
  same height as every other box in the product that you type into.
- **The drawers-still-open notice** drew as a red box with a second, square
  grey box starting a pixel inside it — reported as the panel below the red
  one having no top corners. It was written to be one block all along; the red
  banner was simply never told, so it kept its rounded bottom. One block now.
- **The X read and the Z read** no longer draw a box inside a box inside a
  box, and the figures are a till slip rather than a register table wearing a
  register table's sticky headings with no headings in it. Printing one now
  prints the read: it used to print the dimmed background and the whole cash
  office behind it, with the read itself cut off at the height of its own
  scroll box.
- The X read no longer announces that it "has gone to the printer" when the
  print dialogue was cancelled. It cannot tell, so it no longer says.
