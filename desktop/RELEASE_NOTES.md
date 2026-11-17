# Rounding what goes to the till, and the claim form on ordinary paper

## The shortfall can be rounded before it reaches the counter

A scheme settles to the cent. A counter does not have the coins. A claim that
leaves the patient owing $7.37 used to arrive at the till asking for $7.37, and
what happened next was a cashier taking $7.40 with nothing anywhere saying so.

Now, when a script carries a shortfall that is not already a round figure, the
dispensing pharmacist is asked once — the same kind of prompt as the PIN, one
keystroke in the ordinary case — and the figure they confirm is the figure the
till asks for. Up or down, both are offered, and the nearest round figure is
already in the box.

What it deliberately does **not** touch: the script's total, the VAT, any line
price, and none of the three figures on the claim. The medical aid's share is
exactly what the medical aid said it was. Only what the patient hands over
moves, the difference is recorded against the person who approved it, and every
cent of it is totalled into a ledger account of its own — "Rounding at the
counter" — so a month's rounding is a figure somebody can look at rather than a
drift nobody can explain.

It is bounded. **Round the counter's figure by at most** is a new setting under
Counter, a dollar by default, and anything beyond it is refused with a sentence
saying so. Set it to zero and the whole thing switches off.

The till can do it too, for a counter sale that never passed a dispensary, and
the rounding shows in words on the awaiting-payment row — "rounded up $0.03" —
so a patient holding a statement that says $7.37 beside a till asking for $7.40
gets the answer from the cashier instead of a shrug.

## The claim form prints on plain paper by default

The overlay form — the one that prints into the boxes of a pre-printed pad —
can be spoiled invisibly. A printer scaled to 97%, or a tractor loaded one line
high, produces a page that looks right and has every figure in the wrong box.
Plain paper has nothing to line up with, so it cannot be out of line.

The full form on A4 is now the default. The overlay and our own design are both
still there under **Claim form paper**.

## And the form is one button away from the places you need it

A shortfall is the reason anybody prints a claim form, so that is where the
button is:

- **Scripts** has a Shortfall column, and a form button on every row that has
  one.
- **Dispensing history** has the same button on any dispensing where the
  patient was left owing.
- The prescription and dispensing detail pages have a **Claim form** button in
  their actions.

Each prints the form already filled in, straight to the printer where one is
attached, and nothing asks which paper — the setting decides.

## The till operator can commit their own cash-up

Counting a drawer and signing off somebody else's count are two different acts,
and until now they were one capability. The till operator could take money all
day and then not finish their own shift.

They are now split. **Count a drawer and commit the count** is held by the
cashier, the pharmacist, the supervisor, the manager and the administrator —
your own drawer, your own count. **Count somebody else's drawer, and sign off a
variance** stays with the administrator, the manager and the accountant.

What makes it safe is unchanged and was already there: the count is blind — the
expected figure is not shown while it is being entered — the counter's name is
on it, and a variance beyond the threshold still goes to somebody senior.
