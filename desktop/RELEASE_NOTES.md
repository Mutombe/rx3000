# The shortfall is rounded after the funder answers

## What was wrong

The rounding dialog opened **before the claim had been anywhere.**

The figure it showed was the dispensary's own estimate of the patient's share,
worked out from the scheme's levy and co-payment rules. NH263 had not
adjudicated anything. So a pharmacist chose a round number for a shortfall that
did not exist yet, said it to the patient — and was told afterwards that the
funder had left a figure too far from it for the rounding to stand.

The exact figure then stood, and the number the patient had already been given
was wrong.

## Now

The claim goes first. The dialog is raised **from the claim result**, against
the server's own figure — what the funder actually left.

Which also means it stops appearing when there is nothing to ask:

- **Paid in full** — no shortfall, so no dialog at all.
- **Already round** — $7.40 wants nothing done to it.
- **Rounded** — straight to the till, as before.
- **A shortfall that is not round** — the dialog, on the real number, and the
  pharmacist rounds it if they want to.

Nothing is undone by closing it: the medicine has gone, the sale is waiting at
the till, and the exact figure stands unless somebody moves it.

One further difference. The old prompt was answered before the claim, so a
figure the pharmacy did not allow could only be reported afterwards. This one
is answered with the real number on screen, so a figure that is too far away is
**refused there and then** and another can be chosen.

## Guarded

`qa/a-shortfall-is-rounded-after-the-funder-answers.py` fails if the estimate
is ever rounded again, if the answer goes back to travelling with the dispense,
or if the dialog appears where there is no shortfall, no limit, or nothing to
round.
