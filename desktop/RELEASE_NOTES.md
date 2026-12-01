# Escape closes the dialog you are looking at

## Escape now closes a dialog, on all of them

Last release said this was outstanding: the X and the dimmed area behind
worked, Escape did not, and the component carried a comment claiming it did.
It now works on every dialog in the product — a hundred and four of them —
because mounting the X is now mounting the key. The two cannot disagree
again.

It closes **the dialog you are looking at, and nothing else**. A dialog opened
over another closes first and leaves the one underneath where it was. Press
Escape again and that one closes.

A dialog you must not leave by a stray keypress can withhold the key and keep
its X, and the screen that does so has to say so deliberately rather than by
leaving something out.

### Why this took a release of its own

A menu, a search list, a date panel or a pinned tooltip inside a dialog also
closes on Escape. Written the obvious way, the dialog's own handler runs
*first* — before the menu's — so pressing Escape to shut a dropdown shut the
whole dialog behind it, and whatever had been typed into it went with it. That
is worse than the key not working, and it does not look like a fault: the
dialog simply closes.

So the key is now read before anything else gets it, and the decision about
what to close is taken *after* everything else has run. Thirty-five places in
the product use Escape; sixteen of them took it without saying so, and all
sixteen now say so. There is a check that reads every one of them and fails on
a new handler that stays quiet.

### The one that would have cost a script

The dispensary binds Escape to **"close, or clear the script"** and the till to
**"clear the sale"**. Both of them kept a hand-written list of the dialogs they
must not fire behind — and a dialog that was not on that list cleared the
basket instead of closing. That list could never be kept correct: it needed a
new entry every time anyone added a dialog, and nothing said so.

A dialog in front now owns Escape outright, and both screens stand down while
one is open. The lists stay where they are: they still cover the inline panels
on those screens, which are not dialogs.

### What is in the box

Three checks, two of which drive a real browser rather than read the source,
because every part of this is about *ordering* and ordering is not visible in
the text. Each was proved by breaking it on purpose and watching the check
catch it. One of them found a real fault during the work: with a dialog's X
written after a dialog nested inside it, Escape closed the **outer** one and
left the inner one sitting on top of nothing. That is now decided by looking
at the page instead of by the order things happened to start in, so where the
X is written no longer matters.

**What this removes:** nothing was taken away, but Escape on a dialog holding a
part-filled form now discards it, the same way pressing the dimmed area behind
it always has. If there is a particular dialog where that is too easy to do by
accident — a drawer being counted is the obvious candidate — say so and it will
be given a confirmation rather than the key.

## Still outstanding

**Three drawers are still open** on the cash office screen, the oldest since
20 November. They are listed at the top of that screen with how long each has
been open, and the takings below span all of them.
