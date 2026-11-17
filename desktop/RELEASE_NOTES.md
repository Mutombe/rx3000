# Four faults from the counter

Every one of these was found from the reference the product prints. "Quote
38045408 to whoever looks after this system" — that mark is written to the
audit trail beside the request that caused it, and it named all four.

## The Download button on Dispensary performance

`Something went wrong at our end` on the PDF, with nothing on the screen having
gone wrong.

The export asked for a month, got none, and tried to read `""` as a year. The
default now sits beside the parsing rather than in one caller, so **nothing
given means this month** for every screen and every file that asks.

A month that is not a month — `2026-13` — is now refused in words instead of
being answered with December. A figure under a period that does not exist is
worse than an error.

## A NAPPI code saved twice

The code field saved when you pressed **Enter**, and the success closed the
field — which blurred it, which saved again. One keystroke, two requests. Where
they overlapped, both tried to create the row, one lost the unique constraint,
and you got a **success message and a fault about the same keystroke**.

Two fixes, because either alone leaves it half-right:

- The field no longer sends what it has already sent.
- And the server no longer breaks on it. Two tills can now teach the same
  medicine the same code in the same second and both succeed — the last one
  typed wins, which is what somebody reading off a box expects.

## Pay & dispense is about a fifth larger

72rem wide instead of 60, which is the half that helps: the sections sit side
by side rather than stacking, which was what pushed Dispense below the fold.

Height goes up too, to 94% of the window. Being straight about it: on a
1366×768 counter screen the window is what binds, so the gain there is the
viewport and not the rest.

## The card now follows a patient you have just changed

Add a **new** patient and the scheme, member number and dependant code appeared
in Pay & dispense. Put a medical aid onto a patient who **already existed** and
they did not — the screen was watching for a different patient, not a changed
one. Which is the one moment the dispenser has just read the card out loud.

It now follows the record in both cases, and the same for switching a scheme
and coming back.

**It still never overwrites you.** The record is a starting point; what you
type in that dialog is a card in a hand, and it wins. The moment you edit any
of the three, the fill stops reaching in — and choosing to hold a claim is no
longer undone by somebody correcting a member number.
