# Labels that fit the paper they are printed on

## Read this one first

**The price quote fits its sticker now.** It was coming off the roll clipped
down both edges — `CARE XPRESS` printing as `ARE XPRESS`, the levy cut off
the right-hand side — with the shop's name and address on one label, the
quote on the next, and a whole blank sticker wasted between them.

Three separate things were wrong with it, and every quote this product has
ever printed had the first one:

- **Every item row was one character too wide.** The row is the number, the
  medicine, the quantity and the price, and the arithmetic that worked out
  how much room the medicine could have allowed for three spaces where there
  are two. Not just on long names and not just sometimes — every row of every
  quote, since the day it was written.
- **The figures line was never trimmed at all**, while every other line on
  the label was. A four-figure gross pushed the levy off the edge with it.
  The levy is the one number on that label the patient is actually being
  asked to hand over.
- **It was being measured against the wrong piece of paper.** The quote was
  laid out to the *receipt* printer's width. A die-cut label is a different
  size and has no reason to share it, and a label built out of counted
  characters has no idea where the sticker ends — which is why the shop block
  kept landing on the next one.

**It is drawn now rather than typed**, using the same machinery the
dispensing label has always used: real type, a border, hairlines, and a
height checked against the paper before anything is sent to the printer.
Every column is *measured* in the face it will print in rather than padded
out with spaces, so it lines up whatever roll is loaded.

There is **deliberate slack on all four sides**, asked for in so many words:
*"make sure our data fits perfectly no matter how misaligned the label might
be."* A gap sensor has a tolerance and a roll walks on the spindle, so the
quote keeps a margin beyond the border rather than ending exactly at the
die-cut, where the first character goes missing the moment the roll shifts a
millimetre.

**And it knows what to give up on a small roll.** On a 38 × 25mm sticker the
heading and the shop block fill the whole label before a single medicine is
placed. So it shrinks the type as far as it sensibly can first, and only then
drops things, in a decided order: the street address, then the script number
and who quoted it, then the date the prices hold to. **The medicines, their
prices, what they come to, the scheme, and the shop's name and telephone
number are on every version.** A second sticker costs a penny; a dropped line
is somebody overcharged.

**And a quote is the fewest stickers it fits on.** A ten-line script was
coming off the roll as five labels with two medicines on each, every one of
them beautifully set — which is the same thing as handing somebody a fistful
of stickers, just arrived at from the other direction. It now works out the
smallest number of labels the quote can go on, and then sets it in the
largest type that still fits that. On the 58 x 42mm roll these pharmacies
load, a ten-line script is now **a single sticker** carrying the patient,
the scheme, what they pay, all ten medicines with their prices, and the
shop's name and telephone number.

## The dispensing label is biggest where it is read

**The shop's telephone number used to be the second largest thing on a
dispensing label** — larger than the directions telling a patient how to take
their medicine. That has been the case for a long time and it is the wrong
way round.

A label has two audiences. A patient reads the medicine, the directions and
the warnings, standing in their own kitchen, often without their glasses. A
pharmacist or an inspector reads the batch number, the manufacturer, the
prescriber and the reference, with the pack in their hand and a reason to
look. Those are not the same job, and everything on the label was set within
a third of a point of everything else.

So the reading grew and the filing shrank:

| | was | now |
|---|---|---|
| Medicine name | 6.6 | **7.4** |
| Directions | 5.9 | **6.8** |
| Warnings | 5.6 | **6.0** |
| Quantity and schedule | 6.5 | **7.0** |
| Patient | 5.9 | **6.4** |
| Batch, manufacturer, prescriber, reference | 5.6 | 5.0 |
| Address | 5.4 | 5.0 |

A busy script still shrinks to fit, as it always has, so what matters is the
size it really prints at. On a quiet label the directions go from 5.4pt to
6.1pt; on a busy one, from 4.7pt to 5.3pt.

**The room came from the telephone number**, which now sits on the right-hand
end of the shop's name instead of on a line of its own. That reads as a
letterhead rather than a list and gives about two and a half millimetres back
to the top of the label.

### Why the barcode did not move

The ask offered to shift the barcode over to the right-hand side to make
room. **It cannot go, and this was measured rather than guessed.** A script
number comes to 176 barcode modules, and spread across the full width of a
58mm label that is 0.30mm per module — already only just above what a
handheld scanner reads reliably. Pushed over to the right at 60% of the
width, it would be 0.18mm. That is a barcode that looks perfectly convincing
and never scans, and nobody finds out until an inspector is holding the pack.

So it keeps the bottom of the label at full width, and there is now a check
that fails the build if anything narrows it.

## Also in this release

- **Expenses** has proper filters and search, including **Today** and **All
  of it**, with the count and the total of whatever you have narrowed to
  shown at the top. The window you pick now drives the list *and* the
  figures — before, the heading, the figures and the table could each be
  describing a different period with nothing on screen to say so. An expense
  recorded in error can be **reversed** with a reason, which reverses the
  journal entry behind it and leaves both on the books. Nothing is deleted.
- **Creditors is open to pharmacists and till operators.** A pharmacist
  signing for a delivery and a cashier on the telephone to a wholesaler are
  both asked what is outstanding, and the only answer either could give was
  to go and find a manager. Seeing what is owed and paying it are now
  separate permissions: the page reads for everyone, and the Pay, Approve and
  Record-the-bill buttons appear only for those who may use them. Branch
  transfers and credit accounts were already open to both.
- **Central Avenue's catalogue and stock are loaded** — 16,101 products, with
  the shelf counted on 1,296 lines. Their dispensing history is not, because
  the file they sent carries 41,066 prescription headers with no medicines
  and no patient names on them. We have asked for the same report that was
  run for Lobengula and Chinamano.
