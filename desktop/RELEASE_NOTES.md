# One control, one height, and a calendar this product drew

## Every box you type into is the same height

There were **eleven** of them: 23, 24, 26, 28, 30, 32, 34, 38, 44, 48, 54 and
56 pixels, scattered across searches, forms, dialogs and table cells. Each was
reasonable where it was written, and the set of them is why a screen could feel
like three different applications stacked on top of each other.

There are three now — a small one, the standard, and a large one — and the
standard is the field in the patient-adding dialog, which is where this was
pointed out. Everything else was moved onto it. Two controls stand taller on
purpose and say why in the code: the four-digit code at a locked till, and the
counted figure in a stock adjustment.

A check now reads the whole stylesheet and fails if a control drifts off the
three.

## The calendar is ours

`<input type="date">` is three different controls. Chrome draws a grey
dd/mm/yyyy with a tiny glyph; Firefox draws another; the installed app draws a
third in Windows' own colours, ignoring everything else on the screen. There
were **forty-six** of them — every expiry off a pack, every date of birth,
every invoice due date.

They are one control now: a field you can still type into, with a calendar
behind it that opens where there is room for it, flips above the field when
there is not, knows today, and will not offer a date outside the range the
screen allows. Dates are still typed the way people type them — `3/4/26`,
`03-04-2026`, or the ISO spelling back again.

## And so are the last fifteen dropdowns

Fifteen native `<select>` lists were still drawing the operating system's own
menu beside dropdowns that had been built precisely so they would not. They
now search when the list is long, show a second line under an option where one
helps, and look the same on every machine.

Neither a native dropdown nor a native calendar can come back: a check reads
every screen and refuses both.

## Rails stopped flinging things at the far wall

A rail — the bordered strip above a list — carries its last segment to the
right edge, which is right for a date range on the left and a tick on the
right. It was doing it to things that are not that:

- **A sentence that explains the button beside it**, carried to the other end
  of a 1,560-pixel bar, where it stopped being a note about the button and
  became a label for the empty space. Twice: on the automation rules and on the
  fingerprint reader.
- **A drop zone and its two options**, split into two groups so the second tick
  looked like it belonged to nothing.
- **One lone button**, sent to the far right of a bar with nothing at all to
  its left.

A sentence now stays beside what it explains, a file drop keeps its options,
and a rail with one thing in it has no two ends to place it at. A text box in a
rail also takes the room now, the way a search always did — which is what the
Backups note should have been doing all along.

## Small things that were photographed

- **The tab strip was cutting a word in half** at whichever end it had
  scrolled from, with nothing to say it had. Both ends now fade, and the fade
  works on every background because it fades the tabs themselves rather than
  painting over them.
- **Ticks and words in a rail were touching across the hairline between them.**
  Every segment now sits clear of the rules either side of it, which is what
  the rail always claimed.
- **A button written straight after a table** sat on the table's bottom rule
  and read as another row.
- **The info mark beside "Print a test label"** sat far enough away to read as
  a second control.

## Two screens said the same thing twice

Counter notices printed "No counter notices" in the middle of the table and
"No notices" in the pager below it. The pager now stands down on an empty
list — and five lists that had been leaning on it got a sentence of their own,
because a table with no rows and no words is worse than either.

Price items from sales history was printing the same count twice, four lines
apart, in two sentences that disagreed about which twenty-five were shown.

## The Control Panel explains itself behind the icon

The fingerprint reader opened with three paragraphs; the supplier price import
with an eighty-word one. Those are behind the heading's info mark now, with the
state — "Ready · secugen", where it is read from — still on the screen. New
rule, Message templates and New template had no explanation at all and now
have one, in the same place.

The licence warning stays where it is, marked in the markup as deliberate: a
key that runs out makes a working reader look broken on a day nobody changed
anything, and that is not something to go looking for.
