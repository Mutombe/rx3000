# 1.8.247

Three screens that could only be read can now be worked: the till's book, the
cash book, and a creditor's page.

## The till's book can be corrected

A petty cash movement was written once and stood for ever. A slip entered as
20.00 when it was 2.00 stayed 20.00, and the only way out was a second entry
to cancel it that nobody could tell apart from a real payout.

- **Correct an entry** while the drawer it belongs to is still open. The
  figure, the reason and the slip number can all be put right, and the trail
  records who changed it and from what.
- **Reverse an entry** once the drawer has been counted. The reversal is
  written as its own movement, pointing at the one it undoes, and both are
  marked on the list — the original as **reversed**, the reversal as what it
  reverses. Neither can be edited again.
- **A reversal no longer counts as money spent.** The day's cash-on-hand read
  a reversed 30.00 payout as 32.00 spent instead of 2.00, because the reversal
  looked exactly like another payout. It is now recorded as a reversal in its
  own right, so the drawer balances.
- The slip number you type is kept. The correction trail used to be written
  into that same field and cut short at 60 characters, overwriting the
  supplier's own reference; it now lives in the audit record where it belongs.

Both actions need the usual cash authority, and a counted drawer can no
longer be edited at all — only reversed.

## The cash book

- **Download it.** Any date range, as a spreadsheet, the same way every other
  report is taken off the system.
- **A Source column**, so each line says where it came from — a till payout,
  an expense, a creditor payment, a shift. Before, two lines of the same
  amount on the same day were indistinguishable.
- **Links to where cash is entered**, because the cash book itself records
  rather than captures. The four places are named at the top of the page.
- A missing reason now reads **None given** rather than a dash.

## A creditor's page

- **Record an invoice** on the creditor's own page: number, total, VAT, the
  date it was raised, when it falls due, the paper itself and a note. It can
  be kept as a **draft** for the accountant to finish.
- **A statement for a period.** Pick two dates and take the statement for
  those, or the whole account. Previously only the whole account could be
  downloaded, and only from inside the page.
- **Statement from the creditors list**, beside Retire. The list offered a
  way to retire a supplier and no way to get a statement off them.
- Till Expenses carries a **download** too, and an expense column of 0.00
  rather than a dash.

Nothing on these screens was taken away. The one thing that changed shape is
a reversed petty cash entry: it no longer has a pencil or an undo button,
because it is settled.
