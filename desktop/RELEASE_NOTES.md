# A code works at the counter it belongs to

## Each till is vouched for once, and then a code means something

Last release made a four-digit code name whoever is standing at the keyboard.
This one answers the obvious question about that: four digits is not a
password, so what stops the same four digits being used somewhere else?

**An administrator sets each machine up once.** Under *This Till* there is now
*Machines that accept codes*: name the machine, say which shop it is in, and a
six-character code appears. Type that on the machine being set up, at its own
*Set this machine up* screen, and it is done. The code changes every thirty
seconds while it is on screen, so a photograph of a counter is worth nothing by
the time anybody walks away with it.

**After that, the same code typed anywhere else is refused.** A laptop, a
phone, a home computer, a browser. The sentence says what to do: sign in with a
username and password, or ask an administrator to set the machine up.

**Nothing changes until a pharmacy sets up its first machine.** There is no
setting to find and nothing to switch on. A shop that has vouched for nothing
behaves exactly as it did last week; the first machine it vouches for is what
turns the rule on — and from then on every *other* machine asks for a password
until it is set up too. The panel leads with how many are done.

**A machine that is set up does not forget.** It survives being closed,
restarted and updated, because the record is kept in a file beside the
application. It is not a password and opens nothing on its own — somebody's own
code and their own permissions still decide everything — so an administrator
can read it, copy it to a replacement till, or delete it to stop codes working
on that machine.

**A machine can be withdrawn at any time**, from the same panel, and codes stop
working on it immediately. Signing in with a username and password is never
affected.

## Guessing through the staff list now stops

A code is checked against one named person, so five wrong tries have always
locked that one person out for ten minutes. What that could not see was
somebody working down the list: four tries on one colleague, four on the next,
four on the next is twelve guesses with nobody locked out.

**A machine now counts refused codes across every name it was tried on**, and
after ten it stops accepting codes for twenty minutes. The message is about the
machine, not about whoever happens to be standing at it — they are usually not
the person who caused it. A correct code clears the count, because this is for
catching a search through the staff list and not for keeping score of a busy
counter's typing.

## A drawer no longer asks which till it is on

**Opening a shift on a machine that has been set up takes the till from the
machine.** The field was typed at the start of every run, and a field people
type arrives as "2", "Till 2", "till2" and "TILL 2" — four tills in the reports
where there is one on the counter.

**Run numbering continues rather than restarting.** A machine set up as the
till people were already typing carries straight on from that till's last run,
so "till 2, run 404" still means what it has always meant. The spellings
already in use are offered as suggestions on the setup screen for exactly this
reason, and **no past run has been renumbered or respelled** — a cash-up
receipt in a shoebox still matches the record it was printed from.

Typing a till still overrides the machine, for a drawer being counted somewhere
other than where it usually lives.

## Smaller things in this release

**A pharmacy running its own server on its own network can now be reached.**
The application could only ever connect to a handful of fixed addresses, which
meant an installation talking to a machine in the back office — on an address
like 192.168.1.14 — could not connect at all without the software being rebuilt
for that shop. It can now be pointed at the server in the building, which is
the whole proposition for a pharmacy whose internet is not dependable.
