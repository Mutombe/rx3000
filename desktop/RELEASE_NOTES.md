# A name is the same colour on every screen

## Every table now colours what it names

A patient is navy, a prescriber bottle green, a prescription violet, a
medicine raspberry and money bronze. That was true on the dispensary history
and the worklist and patchy everywhere else: the will-call list, the scripts
table, the patients screen, the controlled register, the stock table, the
stock take, the staff lists, the remittances and the settlements all drew the
same names in plain grey.

Swept. Every table in the product, inventory included.

### Three reasons it was grey, and only one of them was a missing colour

**The bold half of a name lost it.** `td b, td strong` sets bold text in a
data cell to near-black, and it matches the bold tag *directly* while the
family colour only reaches it by inheritance — and a rule that matches always
beats one that is inherited, whatever its specificity. So thirteen links
across thirteen screens drew the family colour on the thin half of the name
and near-black on the bold half, which is the half somebody reads. The
controlled register's medicine measured near-black against the raspberry it
was asked for.

**A person was only coloured if they happened to be a link.** The colour was
carried by the link, so a name that was clickable was navy and the same name
in a plain cell was grey — forty-eight places, most of them not links. A
person now carries their own colour, so a name is right because it is a name
and not because of how it was reached. A prescriber says so and gets the
green.

**The script number was told to be near-black** by the very class that exists
to draw script numbers, which beat the family colour the same way the bold
rule did.

### Not only the tables

Three lists on the staff side are built as rows of `div`s rather than as
tables and hold the same facts: the dispensary's finish panel, where the
medicine and the dose-check warnings are read before a script is handed over,
and the till's scan feed and its "adding to" row, which carries a script
number and a patient. Those are coloured too.

### Two smaller things that follow from it

A record with nothing to link to — a will-call bag with no patient on file, a
dispensing with no prescriber — kept its colour. Before, it fell back to plain
grey text, so the commonest state on the screens that matter read as a
different *kind* of thing rather than as the same thing without a link.

Names print black. The five colours are for reading a screen; on a claim form
or a script they come out mid-grey on a mono printer, and those are documents
somebody signs.

### What stays grey, on purpose

A **code** is not a name. Every stock code in the product is drawn quiet and
monospaced beside the medicine's name, which carries the colour — so the two
are told apart at a glance. The same goes for a username beside a person and
a policy number beside a member.

**What this removes:** three screens said "none" or "None" where a person or a
medicine was not recorded; they now say what is missing in words — "Not
recorded", "Nobody named", "No medicine named" — which is the house rule
everywhere else. Nothing else changed about what any table shows.

### How it is held

The check that was supposed to prevent this read only the simplest possible
cell — one expression, nothing around it — which is why all four reported
screens passed it. It now reads both shapes a table is written in, including
the column definitions a third of these tables are built from, and it was
proved by putting the stock take's grey medicine back and watching it fail.

The colours themselves were measured in a browser against the built
stylesheet, not reasoned about, because reasoning about a cascade is how this
got shipped grey in the first place.

## And the release stamp stopped overclaiming

Every build prints the commit its installers were made from, which is how a
download five days behind the code gets caught. It said "this is what these
installers actually contain" about the commit the branch was on when the build
*started* — and the front end is not built then. It is built by tauri a few
minutes in, once cargo has resolved, so a commit landing in between is in the
bundle and the sentence was false.

It now says which two commits the bundle is between and that it cannot tell
which, unless nothing in `frontend/` or `desktop/` changed between them — in
which case it says so and the stamp is right either way.

## Still outstanding

**Three drawers are still open** on the cash office screen, the oldest since
20 November. They are listed at the top of that screen with how long each has
been open, and the takings below span all of them.
