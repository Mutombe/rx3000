# What is new

## Taking a dispensing back, from the list

Every claim row in the dispensary history carries a reversal control, in
front of the filing icon, and it asks for the reason exactly as the console
does. Not on a cash sale, and not on one already reversed.

## A shorter dispensary history

The Money column has gone. It held the invoice number, what was owed, what
the scheme pays and the claim's verdict in one cell, and the counter reads
this screen for what went out rather than for what it cost. The sale is a
click away on the row's own menu, where it always was.

The Unhappy filter has gone with it — it narrowed on a rating only a review
link can set. The date and script columns were sized for text they never
hold, and that width is now with the buttons at the end of the row, which
sit on one line again.

## Undated stock is stock

A branch loaded from a stock export has no expiry dates on its opening
shelf — Lobengula has 287,935 units like that. The dispensing table counted
those as **not there**, so every line drew as out of stock and the dispenser
was asked to override the shelf to hand over medicine sitting in front of
them. The check at Finish had always counted it, so the two screens
contradicted each other about the same shelf.

The quantity column now shows everything the branch may hand over, undated
included, with a note saying how much of that total still needs a date. The
date is asked for once, at Finish, off the pack.

## A typed label stays inside its border

A typed label was fitted to the sticker down the paper only, so a long line
ran out through the border. The widest line is now measured too.

## A manager may do anything a pharmacist may do

Twenty-three places that named a pharmacist — claims, payables, price rules,
the ledger, the approvals — now name a manager too.

## Underneath

A report export built the whole spreadsheet in memory at about three
kilobytes a row. On a long report that was more than the server had, and it
took the server down with it — three times in one morning, with every till
reading "No connection to the server". Exports now stream, and a report too
large to put in one file says how many rows it found and asks for narrower
dates instead of failing.
