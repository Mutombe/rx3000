# 1.8.258

**A remittance advice now settles the claims it pays for.** Tested end to
end on a real CIMAS statement. The border greys are back where they were.

## The borders are back

They were lifted last release to clear the contrast a boundary needs, and
the measurement behind that stands: at these values a line draws at 1.23,
1.41 and 1.78 against the surface where WCAG asks 3.0 of an edge somebody
has to find. The heavier screens were looked at and rejected, which is the
answer that counts — a measurement says what a number is, not whether a
product looks right.

The ghost button keeps the edge it was given. That was a separate report
about a control with a transparent ground **and** a transparent border, on
the branch-differences head, which is not a faint control but an invisible
one.

## Importing a remittance: what was tested, and what was broken

Run against a real CIMAS advice, two pages, four payment lines, 3,827.25
paid. The reading was never the problem — all four lines, both totals to
the cent, the payment reference, the date the money landed and the reason
code on the short-paid line all came out exactly. Two things downstream
of that did not work.

**Only one line in four reached a claim.** Three of them quote the
pharmacy's own invoice number, which is what CIMAS put in that column —
their legend at the foot of the statement says so: *"Invoice Number: Your
invoice number"*. The matcher tried our claim number, the switch's
reference, then the member and the amount, and never the thing actually
printed. So 3,817.25 of 3,827.25 landed `unmatched`, and **the one real
shortfall on the statement — 75.80 against reason 6, "amount claimed
exceeds tariff" — was invisible to the shortfall chase**, because that
list can only see a line that reached a claim.

It is matched on now, beside the claim number rather than below the
guesses: a sale number is ours and unique, so it is evidence, not
inference. The claim is reached through the sale, so a sale with no claim
declines and falls through to the rungs below.

**And no claim was settled, on any advice, ever.** A CIMAS statement
prints no currency anywhere on either page — no symbol, no code, not even
on the payment line. Settlement across a currency nobody has stated is
refused, and rightly: a funder echoes our own figure back in their money,
so the amounts agree and only the currencies can tell you that USD 45 came
back as ZiG 45. But there was nowhere to say what the advice was in, so
every matched line became `wrong_money` and the money was never credited.

The importer now has a **Paid in** field. Left empty it still refuses, as
before. It is there for the person holding the document and the bank
deposit, who can see what the parser cannot.

### The same statement, before and after

| | before | after |
|---|---|---|
| lines matched | 1 of 4 | **4 of 4** |
| shortfall found | 0.00 | **75.80**, with its reason |
| claims settled | none | the money credited, dated |
| second import | refused | refused |
