# 1.8.250

A corrected script now re-prices its own bag and moves the stock both ways,
instead of leaving the old money at the till. The creditor screens gain a
horizontal nav and a statement you can actually send. And a dispensary can
at last write shorthand of its own.

## Altering a script no longer leaves the old price on the bag

Reported from the counter: after altering a script in the console **"the
prices are not changing, the altered version is inheriting the prices from
the previous script version"**, and **"sometimes it creating a new script
completly after altering"**.

Both were the same cause, and it was a good deal worse than a display
fault. Reproduced here on a script for 10 units at 18.00, altered to 40:

- **Sent again inside two minutes**, the system recognised it as the same
  press and handed back the bag that was already at the till — 10 units,
  **180.00**, against a script that now said 40. The till would have
  collected 180.00 for 720.00 of medicine, and nothing on any screen said
  so.
- **Sent again after two minutes**, it asked whether this was a further
  supply. Answering yes — which a correction has to — left **two unpaid
  bags against one script line**, 180.00 and 720.00, two dispensing records,
  and the shelf down **fifty units for a patient owed forty**.

Which of the two happened depended on a stopwatch. The duplicate check only
ever had two answers — the same press arriving twice, and a genuine second
supply — and a correction is neither. It is the same bag, with the money and
the medicine put right.

So there is now a third answer. Correcting a script **supersedes the bag it
is correcting**: what physically left goes back on the shelf as its own
recorded movement, the bill is written again from what is left, the
superseded dispensing records go, and a bag with nothing left on it is
voided. One bag, the corrected figures, the right shelf.

**And the money follows the medicine on a swap.** Changing a line from one
drug to another corrected the product and the description on the bill and
left the price alone — so a bag swapped from an 18.00 medicine to a 2.00 one
went on asking for 18.00 under the new name. On a bag nobody has paid for,
the line is re-priced and the total written again.

**The stock moves both ways, as it always should have.** Swap x for y and
what was taken for x goes back and y comes off instead; change a quantity
and the difference moves. That half was already right on the swap, and is
now right on the re-send as well.

**Three things are refused rather than guessed at**, and each names what to
do instead: a bag somebody has already **paid** for (credit it at the till),
a controlled medicine already written into the **register** (corrected by a
signed entry, never by deleting what it refers to), and a bag behind a
**claim the funder is still holding** (reverse that claim first).

## Shorthand of your own

My Codes could change what an installed code prints and put it back, and
that was the whole of it — so a dispensary with its own shorthand, which is
every dispensary, had no way to teach it.

- **New code**, at the head of the page. Type what you will type, what it
  should print, which group it belongs in and who it applies to.
- **A search that finds nothing now offers to make it.** That is the moment
  somebody knows they want a code, and the word they typed is carried into
  the dialog.
- **Your own codes appear in the book and in the picker** you summon while
  writing directions. They expanded correctly when typed before this — they
  simply appeared in no list anywhere.
- **A code of your own is deleted, not hidden.** There is nothing underneath
  it to come back to, and the control says which.
- A code with a space in it, or ending in punctuation, is **refused with the
  reason**: directions are read a word at a time, so neither could ever be
  found.

## The creditor's screens

- **The Statement button on the supplier list was cut off at every window
  width**, along with Retire behind it. A column of buttons is sized by
  counting them, and the count only recognised actual buttons — Statement is
  a link, which broke the chain, so a cell holding four controls was sized
  for two. Twelve cells across the product had the same undercount.
- **A horizontal nav on the supplier record**, where the invoices used to
  start: Invoices, Orders, Payments, Reconcile, What they supply, Contacts.
  The view is kept in the address, so a reconciliation can be sent to a
  colleague as a link.
- **Record an invoice and Add somebody are blue.** They had no fill and no
  border, so the one thing each panel invites you to do read as a caption.
- **The filed invoice opens and downloads, and never could before.** The
  Open link could not carry the session, so it was refused every time
  against a document that was on file — which looks exactly like no document
  being there. It is a proper dialog now: the page drawn, the filename, open
  and download, and a drop zone to replace it. Receipts on payments too.
- **Statement downloads a PDF instead of opening a print dialogue**, built
  on the server with the period and the balance brought forward on its face.
  On a till there was no save-as-PDF printer at all, so there had been no
  route to the file.

## Smaller things, asked for and done

- **The controlled register's cards open from anywhere on the card**, not
  only from the medicine's name.
- **Send stock to another branch reads as a route**, with the two ends on
  one line and the direction drawn between them, and the field names inside
  the fields rather than stacked above them.
- **The prescriber's mark sits plainly in its field**, with no grey chip
  behind it, the way the patient's does.
