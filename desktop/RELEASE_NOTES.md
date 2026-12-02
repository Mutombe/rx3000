# What is new

## The code boxes are back to full size

Last release made them smaller. It meant to make them bigger, compared them
against the wrong number, and took 16 pixels off the height of every PIN in
the product. They are 66×80 again, and the size is now settled in one place
for every dialog that asks for a code — the till lock, the authorisation
prompt in front of a price change, and the dialog that sets a new code — so
there is nowhere for a second opinion to be written.

**And the dialogs around them are shorter.** The room came off padding and
spacing, never off anything that is read. The authorisation prompt's closing
sentence is behind the info icon on its heading. The till lock no longer
carries the reassurance or the signed-in name; both are in its info icon,
and that any colleague's own code opens it is now the first thing that icon
says.

## Colour in two more dialogs

**Pay & dispense** wore the medicine colour on one list of medicines and not
on the next one in the same dialog. The pack-expiry list and the per-line
scheme billing now carry it, and so does the patient in the header.

**Alter a script** had no colour at all. The patient, the script number and
every medicine in it now carry theirs. Correcting a line is the one place in
this product where the wrong medicine can be put on a script that has already
been handed over, so of all the lists it is the one that has to say what kind
of thing each row is.

## Targets and Month End

**"Work out the split" and "Carry last month forward" sit at the far end of
their row**, where this page already puts the two buttons on the rail at its
foot. They were crowding the left with a third of the rail empty.

## Fixed

- **A spacer in a filter rail was drawing a divider**, so a hairline stood in
  the middle of the empty run with nothing on either side of it.
- **Shorter names on the claim-form actions**: Print Claim and Download Claim,
  two words like every other item on that menu, and the same two names in the
  dispensary console's print menu — it is the same sheet.
