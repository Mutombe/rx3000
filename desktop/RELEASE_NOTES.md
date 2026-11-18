# The till is worked from the keyboard

## Type anywhere, and the search takes it

The basket rows are not fields, so clicking one — to read a line, to see what
the customer is pointing at — left the keyboard pointing at nothing. The next
pack passed over the scanner typed its barcode into the void, and the only
sign was that nothing happened.

Now a bare keystroke anywhere on the till goes to the search box, keeping the
character that started it. It stands aside for anything being typed into, for
buttons and links where Space and Enter mean press, for any dialog that is
open, and for every combination with Ctrl, Alt or Meta.

## The whole sale on the keyboard, search to money

The same chain the dispensary has:

**search → arrow down → Enter → quantity → Enter → price → Enter → tendered →
Enter.**

Two links were missing. A hand-set price did not hand the keyboard back, so
the chain stopped at the one line somebody had to stop and think about. And
the **tendered amount took no Enter at all** — the last field of the last
step, where a flow that had been entirely keyboard ended with a reach for the
mouse. Enter there now completes the sale, with exactly the same refusals as
the button and F12: a figure short of the bill is still said out loud rather
than taken.

## "Part" comes off the row, and the payment dialog does it

Taking some of it now opened a **second dialog** that asked the same questions
as the payment dialog in a different layout — because the payment dialog was
refusing anything short of the full figure and telling the cashier to go and
find a button on the row behind it.

A customer with forty of the sixty is not a different kind of payment. It is
this payment, for less, and the person at the counter finds that out while the
amount is being typed. So the payment dialog takes it: type what was actually
handed over and the button reads **"Take $40.00, leave $20.00 owing"**, with
the balance left on the account exactly as before.

**What this removes:** the Part dialog's free-text note, which the payment
dialog has no field for. It goes through the same permission
(`sale.part_payment`) and the same server call as before, so who took it and
what they took is recorded identically. The button is offered only where there
is somebody to owe the balance — the server has always refused one on a
walk-in. Chasing a balance from the Money owed screen is untouched and still
has the full dialog.
