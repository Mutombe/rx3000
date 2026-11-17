# A claim is no longer held at the counter over a fund code

## What was happening

A patient on "First Mutual Health" was dispensed four chronic medicines and the
dispensary printed this, with the bag packed and the patient waiting:

> Nothing has been sent yet. First Mutual Health has no NH263 fund code, so
> this was worked out here. First Mutual Health ZWG does reach First Mutual
> Health, as First Mutual Health. Move this patient onto it and claims go.

Every clause of that was true and the whole thing was wrong.

The fund code was never missing. NH263's register holds **61 funds** and this
software holds all of them, including **all thirteen** of First Mutual's. What
happened is that exactly one of those thirteen is named plainly "First Mutual
Health", and it is **ZWG** — every plainly-named society fund in that register
is. A pharmacy carrying its patients on a US dollar row therefore matched
nothing, and a currency check refused the only fund that fits.

That check was guarding against something that does not exist. **An NH263 claim
carries no currency field.** The fund decides the currency and the claim
converts into it before it goes — the code that builds the request has said so
all along. There was never a wrong currency to be paid in.

## What changed

**One fund is not a choice, so it is not a question.** Where a scheme has
exactly one fund, the claim goes to it and the figures convert. Where it has
several and none is in the sale's currency, that is genuinely ambiguous — two
vaults hold different money — and it still says so, in one line.

**A scheme with no fund of its own now reaches its administrator.** The
administrator is what a scheme's name identifies, and the software was already
finding the sibling row that reaches them — then asking a dispenser to go and
act on what it already knew, at a counter, over a code that has nothing to do
with the patient in front of them. It routes instead, and says nothing: a claim
that goes has nothing to explain.

A fund that reaches nobody — switched off, on the simulator, or belonging to
another administrator — is still refused, out loud. Filing a claim with
somebody who will never answer it is worse than holding it, because it stops
looking held.

`qa/a-claim-is-not-held-over-a-fund-code.py` holds all of it.

## Also in this build

The sticker fix from 1.8.20 stands, and the print message names the printer.
