# 1.8.254

**The till can void a sale again.** Plus every filter rail in the product,
pinning in the sidebar, and an assistant you can drag.

## Why the void failed, and it was not the manager

A till could not reverse a sale. The cashier pressed Reverse, the manager
came over and typed her password, and nothing happened. Reported as
"CHARMAINE, THE MANAGER tried authorising, it failed".

Nothing was wrong with her, her password or her role. Read off the live
records: INV270100113 was sent for reversal four times — 13:36, 13:37,
13:55 and 13:59 — and every one came back "this needs a second person".
**Not one authorisation ever reached the server.**

The RX-Assistant dock is pinned to the bottom-right of every screen and
stood one layer **above every dialog in the product**. A dialog is centred,
which puts its buttons exactly where that panel sits — so the manager's
press on *Authorise* landed in the assistant's conversation instead.

It sits below dialogs now, where a floating helper belongs. The same fault
was eating the supplier record's buttons earlier the same day; that fix
padded the foot of the page, which cannot help a dialog, because a dialog
does not sit in the page's flow. A guard now checks the layer order and
names anything new that climbs above a confirmation.

**If a till is still on an older version, closing the RX-Assistant before
authorising will let the press through.**

## One filter rail, everywhere

There are **fifty-six** filter rails in this product. An earlier release
fixed five by hand; fifty still huddled their controls into the left third
of a box as wide as the card.

- **What is being chosen sits left, what is done with it sits right.** The
  trailing run of actions moves to the far end, so Refresh and Export
  travel together. Rails already ending in a search box or a record count
  are untouched — those were using their width.
- **Every segment is the same height.** A dropdown stood 40 pixels, a tick
  box 19 and the word naming a date range 17, so the hairlines between them
  began and ended at different places.

## Pin a screen to the top of the sidebar

Hover any screen in the rail and press the pin. **Pinned** sits above
**Most used**, in the order you pinned things. Most used is a habit the
product works out for itself; a pin is a decision. It belongs to you alone —
not the branch, not the pharmacy, not whoever shares the till.

## The assistant moves

Drag the dock by its header; double-click the header to send it back. It
stays where you left it, cannot be dragged off the edge, and keeps its
corner when the window is resized.

## Dispensary performance

- **No orphan tile.** Seven figures in a six-column grid left the seventh
  alone on a second row with five columns of nothing beside it. The row now
  fills whatever the count.
- **The figures are colour coded** in the families the product already
  teaches — money, person, script — so a tile says what kind of number it
  is before it is read.

## The console's head

The script number and its date were a two-line stack beside a row of
full-height buttons. The number is bigger, the date is a soft chip beside it
rather than grey text under it, and the number, the chip, the copy mark and
the buttons at the far end all sit on one line.
