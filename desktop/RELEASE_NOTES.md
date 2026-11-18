# The till asks for what the pharmacist said

## A rounded shortfall reached the till unrounded

A claim settles to the cent. Three tablets of something come out at 7.37, and
there are no coins: the smallest thing anybody is carrying is a note. So the
dispensary asks the pharmacist what the counter should collect — 7.40, or 7.00
— and the till asks for that.

**It did not. The answer was posted to a route that does not exist.** The
dialog opened at the right moment, on the funder's own figure, offered the
right choices and bounded them by this pharmacy's limit; then it sent the
answer to `/api/sales/{id}/rounding`, and the route is
`/api/pos/sales/{id}/rounding`, under the till's prefix. Every rounding
settled at the dispensary was lost in the post. The sale kept a rounding of
zero, the till asked for the exact cents, and the cashier could not make them
— so they took what they could and the shop carried the difference, one script
at a time. The toast said the figure "could not be used", which was true and
named nothing anybody could act on.

Nothing caught it, and nothing could: a URL is a string, so the compiler never
looks at it, and the audit that asks which routes no screen calls cannot see a
screen calling a route that is not there.

**So that audit now runs in both directions.** Every literal `api.get`,
`api.post`, `api.put` and `api.del` in the product — 900 of them — is matched
against the server's own route table by shape and by method. It found six more
of exactly this fault, all of them saves:

| | |
|---|---|
| An account's details, edited from its header | never saved |
| A contact's job title | never saved |
| A deal's owner, changed from the header | nobody was assigned anything |
| A lead's status | never moved |
| Converting a lead | did nothing |
| Sending a campaign | the campaign stayed unsent |

All seven posted to a path with a prefix missing. Each one failed silently and
showed the new value on the screen anyway, so the record came back unchanged
at the next load and the person who typed it would have sworn they had.

## Correcting a card where the funder has just doubted it

The dispensary's medical-aid panel shows two records: what the funder answered
about this membership, and what this pharmacy holds. The whole value of it is
that the two can disagree.

When a funder refuses a membership that is perfectly in force, the three
commonest reasons are all on our side — a digit out in the member number, a
dependant code belonging to somebody else on the policy, or a sibling scheme.
The panel showed all three and could change none of them: the dispenser had to
leave for the full patient form, which closes the panel and the comparison with
it.

**Now the medical aid, the member number and the dependant code are
double-clicked and typed over where they are read**, the same gesture as the
patient card — because it is the same gesture: both screens take their cells
from one place, so neither can grow a field the other has not got and neither
can forget that saving a patient replaces the whole record.

And the funder is asked again by itself. The lookup keys on the scheme and the
member number, so a corrected digit re-asks and the panel above answers for the
record underneath it without anybody pressing anything.

The funder's own fields are deliberately not editable. Typing over their answer
would make the screen agree with itself and prove nothing.

One rule was removed rather than added: the in-place editor used to be nailed
to the right, for the patient card, and every other place it appeared had to
undo that one at a time. It takes its row's alignment now, so ours lines up
against the funder's to the pixel — measured, not eyeballed.
