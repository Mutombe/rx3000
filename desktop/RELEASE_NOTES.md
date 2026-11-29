# Repeats you never recorded, and short supplies that now write themselves down

Four screens in this product are fed automatically. Three of them were being
fed almost nothing, and the reasons were different in each case.

## Repeats: 128 patients the system could already see

**Patient Adherence and Repeats both run off a repeats number typed at the
counter — and it gets typed on four script lines in every thousand.** So the
repeat book was empty, truthfully, while a quarter of a million dispensings
sat in the same database saying exactly who collects what and how often.

The Repeats screen now has a second list: **Looks overdue, going on how they
collect.** It reads the history instead of asking for the intention — a
patient who has collected the same medicine at least three times at a steady
interval and is now past the next one. On the live data that is **165 overdue
collections across 128 patients**, where the recorded list had none.

**It is an observation, not a record.** Nothing on that list writes a repeat
against a script, and nothing on it is texted to anybody automatically. A
patient may have been told to stop, switched medicine, moved or died, and
none of that is visible from dispensing history. It is a list worth
telephoning, and a person decides.

Three collections is the minimum, gaps that disagree with each other are
treated as collecting-when-you-remember rather than a cycle, and a gap over
six months ends a habit instead of extending it.

## A short supply is now a promise instead of a refusal

**If the shelf could not cover one line of a four-line script, the whole
script was refused — with the patient at the counter.**

The server has always been able to do the right thing here: hand over what
there is, record the balance as a to-follow, and let the patient be told when
to come back. The dispensary console never told it what was actually on the
shelf, so that path had not run once since it was written. Four to-follows
exist at the live pharmacy against twenty thousand dispensed lines, and those
four were raised by hand from a button inside a line's drawer.

Now the script goes out, the balance is written down against the patient, and
**the dispenser is told in words what was owed** — because they are the one
who has to say it to the patient.

It can only ever hand over *less* than was written, never more.

## Will call was fine

Checked rather than assumed: **265,008 of 265,740 dispensings are marked
collected**, so the 730 bags on the shelf are three in a thousand and none
has been there over 90 days. Nothing needed fixing and nothing was changed.

## A row-height miss, found and fixed

Last release said every table was on one row height. One was not: the shared
table component still ghosted its loading rows at 44, 59 or 72 pixels
depending on density — the numbers that predate the single height — so the
Stock screen drew a 59px skeleton over a 51px table. Every screen built on
that component was affected.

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
