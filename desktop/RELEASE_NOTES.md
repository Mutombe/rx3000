# What is new

## The controlled register opens its own code dialog

Reported from the counter, word for word: *"This register could not be
opened: 'Open the controlled-substances register' needs a password before
it can be done. Re-enter your password to confirm."* — with no dialog, and
no way to answer it.

Two faults in that one line.

**The dialog never opened.** The register is behind a code, and this
product has one mechanism for that: it catches the server saying "this
needs more authority", raises the code dialog, and retries once it is
answered. The drug list did not use it — so the demand came back as a
sentence on the page instead of a dialog with somewhere to type. The
export button on the *same screen* had been doing it correctly all along.

**And it asked for a password.** The dialog leads with your **code**, and
keeps the password only as a way in for anyone who has not set one — a
password typed at a counter is a password read over a shoulder. The
message said password anyway, which read as a demand to retype a login in
the middle of a dispensing. It now says code.

So: open the Dangerous Drugs register and the code dialog appears by
itself. Closing it is treated as an answer, not an error.

> Codes are single-use and short-lived by design, so the code is asked for
> once when the register is opened — not again on each drug whose page you
> turn to.
