# People is its own section, with a holiday calendar — and claims stop hiding rows

Three things in this release, and the third one is the reason to read it:
**two screens have been showing you part of your claims and saying nothing
about it.**

## Read this one first: your claims lists were short

**Reconciliation → NH263** reads your claims against what NH263 said about
each one. It was reading the most recent 400 and showing them as though they
were all of them.

On the test database there are **422 claims in range**. The screen showed
400. There was no message, no count and no second page — so "did they pay us
for everything" was being answered off part of the evidence, confidently.

Both that screen and **Reconciliation → Aging** now page properly, and NH263
says plainly when the cap has bitten:

> 422 claims are in range and this reads the most recent 400. The figures
> above describe those 400 — narrow the period or the funder to bring the
> whole set inside the limit.

**The figures above the table have not changed.** The ageing buckets, the
by-scheme matrix and the NH263 state tally are still worked out over every
claim in range, not over the page you are looking at. Only the long list
underneath them is paged.

**The Aging export still carries every claim.** It is built by walking all
the pages, not from what is on screen — a claims export goes to a funder,
and a short one loses money.

## People is its own section now

The staff file and the payroll were two items buried under **Administration**,
which is where you go occasionally to change a setting. Employing people is
daily work, so it has its own section in the sidebar: **Staff file, Needs
attention, Payroll, Leave, Holidays.**

### Holidays, and why it matters more than it sounds

**People → Holidays** is new, and it fixes a figure on another screen.

A leave request was counted as the span between two dates. Somebody taking
**22 to 28 December off was charged seven days** of a thirty-day entitlement
— when Unity Day, Christmas, Boxing Day and the weekend mean **three** were
owed. No error, no warning: just a leave balance that ran out in November,
every year, for everybody, by a different amount depending on when they took
their leave.

Press **Add the Zimbabwean holidays** and the year is filled in. Then:

- **Easter is worked out, not looked up**, so Good Friday and Easter Monday
  are right for any year.
- **The dates that move are marked.** Heroes' Day, Defence Forces Day and a
  fixed holiday falling on a Sunday are conventions a government notice
  overrides — the screen tells you which ones to check against this year's
  notice rather than presenting them as settled.
- **Correct one and it stays corrected.** Pressing the button again next
  January adds what is missing and never overwrites what you fixed.
- **A holiday you trade through still belongs on the calendar.** Mark it
  *Open* and it keeps costing a working day of leave — because nobody had
  the day off. It changes pay, not attendance.

When somebody asks for leave, the days are now counted off this calendar and
the screen names what it took off, so the number can be checked rather than
argued with. A figure you type in yourself still wins — a half day and a
shift swap are real and are not on any calendar.

## Pagination where lists were being cut off

**Staff file**, **Payroll** and **Leave** were each showing one page and
counting it as the whole list — 50 employees, 25 payroll runs, 50 leave
requests, with nothing on screen to say there was more. All three have
pagers now.

While fixing that: the Staff file's **employment type filter** was narrowing
the page rather than the list, so picking "Locum" on a large staff could tell
you there were none when there were four on page three.

## Every table in the product now has the same row height

Measured off **Dispensing history** — the busiest table here — and applied
everywhere: **45 pixels**. Nothing has got taller; the tables that were
drawing short rows have come up to match.

More usefully, **the loading rows are now exactly the same height as the real
ones.** They were not. Skeleton rows defaulted to 41px and thirty-five screens
overrode that to twenty different numbers between 38 and 84, so almost every
table in the product jumped the moment its data arrived, by a different
amount on each screen. That is the movement a loading state exists to
prevent.

A row still grows past 45px where a cell genuinely runs to a second line — a
long medicine name on the Stock screen, for instance. Holding those to one
line would cut the strength off a drug name, which is worse than an uneven
table.

## Smaller things

- **Leave decisions land immediately.** Approving eleven requests in a
  sitting no longer means waiting for the screen between each one. If the
  server refuses — someone else answered it in another window — the row comes
  back and says so.
- The same for marking a holiday open or closed.
- **Editing a staff record changes only what you changed** (from the last
  release) — if you have edited anybody since, check their **Needs attention**
  entries.
- The open-drawers table in the Cash office had no styling at all and drew
  short rows. It matches everything else now.
