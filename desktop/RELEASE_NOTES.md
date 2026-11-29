# Receiving stock works again, and the schedules are Zimbabwe's

**Booking in a delivery failed on every single line.** If you tried to receive
stock and got *"Something went wrong at our end"* with a reference number, that
was this. It is fixed.

## What was broken

Adding any line to a goods receipt asked the product record for a field that
does not exist on it. The schedule is stored as a number and the letter is
worked out from that number everywhere else in the product — but these two
places asked for the letter directly, got nothing, and the request died.

There was no way to book stock in at all. The reference numbers were being
recorded correctly the whole time; there was simply nothing on our side able
to look one up, which is now also fixed.

## The schedule list was South African

The dropdown offered **GSL, P, PP, S1, S2, S3 and S4**. Those are South
African schedules — **S1 to S4 and GSL do not exist in Zimbabwean law**. Worse,
the two systems share the letters P and PP and disagree about what PP means:
the screen called it "pharmacist prescribed" when the category is
**prescription preparation**.

It now offers the MCAZ categories this country actually files against, read
from the system's own jurisdiction settings rather than a list typed into one
screen:

| | |
|---|---|
| **HR** | household remedy |
| **P** | pharmacy medicine |
| **PIM** | pharmacist-initiated medicine |
| **PP** | prescription preparation |
| **PP10** | prescription preparation, Tenth Schedule |
| **DD** | dangerous drug |
| **SR** | specially restricted |

**DD was previously labelled N.** The category is named for the Dangerous
Drugs Act, and DD is what a pharmacist says and an inspector asks about.

**Still missing: PCM, pharmacy complementary medicine.** It cannot be added
without deciding where it ranks against the others, because that ranking is
what decides whether a medicine needs a prescription. Ask and it will be done.

## Two rules worth knowing, both now tested

- **A delivery note cannot change a schedule the catalogue already has.** Mark
  a dangerous drug "HR" on a delivery and it stays a dangerous drug. A keying
  slip at goods-in must never be able to unschedule a controlled medicine.
- **A category we do not use is declined in words.** It is not silently
  ignored, because an ignored choice reads as a medicine that has been filed.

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
