# Which of NH263's two services is answering

Every claim carries NH263's test indicator, and one screen said whether this
pharmacy's claims carry it. Nothing said who was being sent them, and the two
settings are not symmetrical.

The rehearsal service with live claims turned on refuses every one of them in
NH263's own words, so it announces itself. Their live service with the flag
off does not: a real funder accepts the claim, answers it with a transaction
number, files it as a test and pays none of them, and every screen in the
pharmacy reads exactly as it does on a claim that will be paid.

So the service's own name is now on the claims routing screen beside the
verdict, and both of those combinations are named for what they are.

# What the funder said, and what this pharmacy said

## A void no longer speaks for a funder

Cancelling a sale here wrote `reversed` onto the claim behind it. Nothing had
been sent to anybody — no time, no reason, no record — and from that moment
every screen in the pharmacy said the funder had taken the claim back while
they were still holding it and still expecting to pay it.

CLM261100025 is the one that showed it. Alliance accepted it in part at
10:18:31 on 10 November. The reversal message was refused at 10:41:22, so they
were never told. The sale was then voided, the claim read "Reversed" beside
claims that genuinely had been, and nothing anywhere said which was which.

Worse: the screens refused to act on a claim already marked reversed, so the
void had quietly removed the only way to tell the funder at all.

A sale taken back here is now recorded as exactly that. The funder's own word
for the claim is left alone, the claim stays reversible, and the captures list
says in words that the sale is gone and the funder has not been told.

## A reversal names the person the claim named

A reversal rebuilt the whole claim from scratch, including looking the member
up again. Where this pharmacy's own record is short of a field the funder
needs — and not one of 3,917 insured patients here has a date of birth — the
claim had borrowed it from the funder's member lookup and never written it
down. Twenty-three minutes later the reversal asked again, got nothing, and
was refused for a missing date of birth.

A reversal now names the beneficiary the claim named, taken from what was
actually filed.

## "We did not reverse it" is an answer, not a fault

NH263 define two reversal codes in section 5.21: `Z` for a successful reversal
and `Y` for *"Claim Failed to reverse from the funder systems"*. A `Y` arrives
as a perfectly ordinary HTTP 200, so it was not read as a refusal at all — the
stock went back on the shelf and the counter was told the claim had been
reversed, while the funder went on holding it.

A funder who says they did not take the claim back is now believed, in their
words, and nothing here is undone.

## A reversal the funder agreed to says so

The other way round, and found the same evening. Alliance answered
*"Successful reversal"* on CLM261100028 at 17:29:24 and gave the claim back.
The claim went on reading `approved` and "Accepted in full" on every screen,
and its own trail carried *"The funder has not been told, and is still holding
this claim"* four tenths of a second above Alliance's confirmation.

## Whether a rejected claim can be reversed is the funder's answer

This software refused to send a reversal for a claim a funder had rejected,
in a sentence that was not even true — a funder who answers `R` is holding the
claim; what they are not holding is money.

Alliance then reversed three of them, including one with nothing approved on
it, each time answering *"Successful reversal"*. Their specification states no
rule either way: section 6.5 is two sentences, and section 5.21 ties `Z` and
`Y` to no claim state at all. So the question goes to the funder, who is the
only one who can answer it. A claim nobody was ever sent is still refused,
because there is no funder in it.

## What they said about a document reaches the claim

A document upload answered *"Document already attached to claim
CLM261100022"* on 5 November. What reached the claim's record was this
software's own sentence, filed under the switch's name. The claim trail is
what a conformance pack is read out of and what a dispute with a funder is
argued from, so a sentence attributed to them now has to be theirs.

Their section 9.13 publishes four informational messages for a successful
upload, including *"The document has been successfully uploaded, stored, and
linked"*. Not one of the four has ever arrived. So an attachment is proved by
their fields instead — `success`, their storage key, their digest — and the
claim says that, naming which part of it is theirs.

# The dispensary's month, on one screen

A workbook kept by hand — four sheets rebuilt every month from a pile of daily
exports — is now computed. The latest day graded against this pharmacy's own
targets, the month as four charts, the dispensary's own revenue centre with
three monthly averages above the current month's individual days, the months
side by side, who dispensed what, and a short written reading of all of it.

It opens from **Reports** in the dispensing history header, from the icon
beside History in the dispensary console, and from the dispensary menu.

Targets are yours and editable. Leave one blank and that measure is not graded
at all, rather than being marked a pass against nothing.

## It will not draw a figure it did not measure

Four numbers were wrong on the first run against real data, and every one of
them looked entirely reasonable on screen:

- July and August reported a dispensary of **0.00 a day**. Their 7,381
  imported sale lines carry no link to a dispensing, so that split was never
  recorded. It is now reported as missing, in words. The turnover, cost and
  margin for those months are real and are still shown.
- A month's claims came to **393,909** — 388,857 in ZWG added to 2,420 in USD,
  against a month that took 4,384 over the counter. Claims are now kept per
  currency and never summed across them.
- Patient levies read **0.00** because that column has never been written, not
  because patients paid nothing. It now says so.
- The dispenser table read **9,094.58** for an October that dispensed
  1,743.47. One query counted dispensings and summed money at the same time,
  so a script supplied over two visits was paid for twice. It now reconciles
  to the penny.

A day that did not trade has no margin and is left blank rather than drawn at
nought, and the margin chart breaks its line across such a day instead of
plotting a collapse that did not happen.

# Also in this release

- **An authorised price reaches the line.** A price a manager approved was
  worked out, shown, and then not used.
- **A basket can be taken away** at the dispensary without voiding the script.
- The card slip names the bank again, wallets are keys rather than labels, and
  the till stops offering medical aid where no scheme is on the patient.
- A calendar that can be read, and several boxes drawn around single controls
  that were claiming more than they contained.
