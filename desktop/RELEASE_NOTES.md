# A claim is not held over which fund it belongs to

Backend only. Nothing for a till to download.

## What a dispensary was being told

> First Mutual Health has no NH263 fund code, so this was worked out here.
> Move this patient onto it and claims go.

The fund code was never missing. Their register publishes **61 funds** and this
software holds every one, First Mutual's thirteen included. What was missing
was the link from this pharmacy's own scheme rows to them — and that is not
something a dispenser should meet at a counter with a bag packed.

## Three things now stand between a patient and a held claim

**One fund is not a choice.** Where a scheme has exactly one fund, the claim
goes to it and the figures convert. An NH263 claim carries no currency field —
the fund decides and the claim converts into it — so a dollar sale on a scheme
whose only fund is ZWG was never a claim in the wrong currency. It was refused
for years anyway.

**A scheme with no fund of its own reaches its administrator** — but only where
the administrator publishes exactly one candidate fund.

**And where they publish several, we ask them.** Their platform says which fund
this member is actually on, in one call, and the claim goes to the fund they
name.

## The mistake that nearly shipped, and why it did not

The first version of the administrator fallback took the administrator's first
fund. Run against the live register it sent a **Northern Alliance** member to
**Alliance Health Options** — a different society under the same administrator —
and a **Nyaradzo** member to **BonVie Platinum** while the Nyaradzo fund sat
unused. The second version preferred the fund in the scheme's own currency, and
picked **FMH Gold** for a plain First Mutual member because Gold happens to be
the dollar one.

The administrator answers a lookup. **The fund decides the verdict.** Right
administrator and wrong fund is not most of the way there — it is a claim
adjudicated against the wrong benefit and settled to the wrong account, found
on a remittance a month later. Held at a counter is the better failure, because
somebody sees it.

So the fallback now takes one candidate or none, and everything else is asked
of the funder rather than inferred here.

`qa/a-claim-is-not-held-over-a-fund-code.py` holds all of it, including that
the lookup stays out of the sidebar badge's path — that badge refreshes on
every navigation, and a counter must never wait on sixteen funders to draw a
number nobody asked for.
