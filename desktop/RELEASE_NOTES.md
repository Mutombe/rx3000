# A till belongs to the shop, not to whoever signed in that morning

## A counter does not ask for a password any more

Setting a till up has always ended with somebody typing a username and a long
password into it — and then doing it again the next morning, and the morning
after that, on a machine twelve people share.

**Now the machine is signed in as the shop.** An administrator enrols it once,
from *Settings — This till*, and from then on that counter is ready to use. No
login page, no password on the shop floor, and nothing to re-type at eight
o'clock.

It holds nothing. The shop's session can look things up — a price, a product, a
patient, a script — and it can do nothing else at all: **every change still
asks for a four-digit code, and the authority for it comes from whoever enters
that code.** The sensitive screens refuse it outright. That is what makes it
safe to leave a counter signed in all day and all night.

**Head office can take a machine back.** Withdraw a terminal and its session
stops on the next thing it tries, from anywhere, without touching anybody
else's. A till that is stolen or sold on is one click from being a machine that
reads nothing.

## Signing out is yours to choose, and it is honoured everywhere

Somebody going home can sign out or can simply close the lid, and both are
fine — the counter keeps working for the next person either way.

What is no longer optional is the system believing you have gone.

**Signing out now ends every confirmation in your name, on every machine.** If
you were named at two counters in the same hour, signing out at one ends both.
Until this release a confirmation could not be withdrawn at all: it lasted its
twenty minutes wherever it had been entered, which meant the record could go on
naming somebody who had already left the building.

Your password and your code are untouched by it. This says *not standing here
now* — not *no longer works here*.

On a till the menu reads **Hand the till back**, because that is what happens:
you leave, the machine stays ready.

## A session now lasts as long as what it can reach

One length for everybody was the wrong answer at both ends.

- **A till** is signed in as the shop, holds nothing, and stays signed in.
- **An ordinary account** keeps the same shift-length session it has always had.
- **Anybody who can reach past their own counter** — change who may do what,
  stop a branch trading, or sign in as somebody else — now gets a **four-hour**
  session.

The last one is a deliberate trade. An administrator's session left open on an
unattended screen is worth whatever an administrator can reach, which is
everything, so it is the one that should ask again soonest. It is read from what
somebody actually holds rather than from their job title, so delegating one of
those authorities to a branch manager shortens that manager's session too.

On a till, a session running out no longer sends anybody to a login page. The
counter drops back to the shop's own session and carries on reading.

## Five head-office screens were readable by anybody signed in

Found while building the above, and worth stating plainly.

Five head-office endpoints checked only that a session existed, not what it was
allowed to see. Anybody with any login — on any shared counter — could read
them:

- **the estate overview**: every branch, and what each had taken;
- **a branch's staff**, and what each of them may do;
- **the whole staff directory**, with each account's role and whether it has a
  code;
- **the list of staff with no code**, which flags the ones who sign for
  controlled medicines;
- **the preview** of whether a given person may do a given thing, which is a
  map of where this pharmacy's authority sits.

The two code lists are the ones that mattered most: they are the report a
pharmacy closes its gaps from, and they were also the shortest route to finding
a gap worth using.

**All five now require the authority they always should have.** The estate and
a branch's people need *See margin, cost and profit figures*; the directory,
the code report and the preview need *Add staff, change roles, stop a login*.
The **Head office** menu item is gated to match, and so is the **Who signs in**
tab inside it, so nobody is shown something whose only outcome is a refusal.

Nothing else changed about who may do what. If your administrators and managers
could use these screens yesterday, they can today.
