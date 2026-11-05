# Things that stand beside each other now line up

## The X in the corner of every dialog

It was never level with the title beside it. Measured across the product, the
close button's centre sat **eleven pixels above** the centre of the title's
first line, its glyph stood twenty-seven pixels from the edge while the title
stood twenty-four from the other one, and the header's own bleed to the top of
the dialog had been quietly swallowed — leaving a nineteen-pixel strip of blank
above the rule under every heading.

Each of those came from a rule that read perfectly sensibly on its own. The
dialog's title and the corner that shuts it were positioned by two different
sets of hand-tuned numbers, written hundreds of lines apart, and nothing
anywhere said they were meant to agree.

They now share one set of numbers. The corner's position is worked out from the
title's own leading rather than chosen by eye, so the two centres are the same
point by construction — in all 113 dialogs, in the confirm box, and on a phone,
where the band is narrower and the corner follows it.

## The markers beside a medicine

On a claim result, three small marks sit on the line beside each medicine: its
code, what the funder decided, and **Why**. They were 13, 19 and **38** pixels
tall, with square, rounded and fully round corners between them, sitting on
three different heights.

The 38 was the worst of it. *Why* is a button, and a button in this product is
at least 38 pixels so it can be pressed — right for a control in a row of
controls, wrong for a marker on a line of text, where it was setting the height
of every row in the table.

One height, matched to the medicine's own name. One set of corners. One line.

## The row that sets up a till

Three boxes and a button, every one of them the same height, and the button sat
sixteen pixels below the boxes beside it. A field carries a margin underneath
for when fields are stacked; in a row, that margin was still there, and a row
lines its contents up by the outside of that margin rather than by the control
you can see. The margin belongs to the row now, not to the field.

## The paper behind a claim

The dialog opened on three stacked lines in the top left and a close button with
nothing to be level with. It now has a proper header: **what the dialog is and
which claim, on the left; the patient, their medical aid and the date, far
right**, on one line with a rule under it.

What it is reading is drawn as the shape of what is coming — the page, its name,
what it is and where the funder has got to with it — instead of the word
"Reading" in grey. The same for each scan as it loads: the thumbnail is the
thumbnail's shape, not a label in the middle of an empty box.

## And it is a rule now, not a tidy-up

None of the three faults above was visible in any single rule, which is why all
of them lasted. There is now a check that opens each shape, measures it in
pixels at two widths, and fails if a corner is not centred on its title, if
markers sharing a line disagree about their height or their corners, or if the
controls in a row do not share one top edge.
