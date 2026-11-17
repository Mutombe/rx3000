# Where the waiting went

The till and the dispensary were slow, so this was measured rather than
guessed at — and the answer was not where it was being looked for.

## It was never the SQL

The medicine search reads the whole catalogue on every keystroke, which looks
like the obvious culprit. Against the real 14,000-line catalogue, that query
runs in **3.7 milliseconds**. The database is not the problem and neither is
an index.

What costs is the **journey**. The hosted API answers a request that returns
one dictionary and touches nothing in **220ms**; the same request answers
locally in 12. A rejected request — no work at all, just a refusal — costs
326ms. That floor is paid per request, whatever the request does.

So the only thing worth cutting is **the number of times a screen asks**. Four
places were asking far more than they needed to.

## A scan asked twice, and the second one ran a report

Scanning a pack at a dispensing bench made two requests. The first named the
medicine. The second fetched `/api/products/{id}` — which is the product
*record page's* endpoint: every batch in stock, forty stock movements, and two
running totals over every dispensing and every sale of that line, ever.

To put one row in a basket.

The scan already had the product in its hand. It now answers in the same shape
the medicine search does, which is the shape the basket already accepted, so
the second request is gone. **Over half a second off every pack scanned**, and
the slower half of it was running a report nobody read.

## The sidebar asked the register once per scheme

The badge counting schemes that cannot claim looped over every scheme with no
fund of its own and asked the register about each one separately. Ten
statements on the development register; the live estate carries 38 schemes over
61 funds, and this count refreshes **on every navigation** and again on a
ninety-second timer.

The whole active register is 61 rows. It is now read once and the loop asks a
dictionary. **The sidebar went from 15 statements to 6.**

The rule that picks which fund answers for a scheme now exists in exactly one
function, called by both the one-at-a-time path and the batched one. That is
not tidying. First Mutual Health publishes thirteen funds, and "Northern Usd
Biometric" belongs to a different society from Northern Alliance — getting the
administrator right and the fund wrong is a claim adjudicated against another
society's benefit and settled to their account, found on a remittance a month
later. A new guard walks all 79 schemes on the live register and demands both
paths name the same fund, scheme by scheme. Planted with the obvious shortcut —
take the administrator's first fund — it puts 61 schemes on funds they are not
on, and the guard catches it.

## The permission tables were asked the same question three times

Nine statements went out for one medicine search. **Six of them were two
tables being asked the identical question over again** — once per capability
the request checked.

They are now read once per request and kept on that request's own database
session, which is created and thrown away with it. Not in a shared cache: that
is the kind that hands one pharmacy another's answer. **The search went from 9
statements to 5**, and every screen that checks more than one permission gets
the same cut.

One existing guard had to be repaired to keep its meaning. It proved the bulk
permission resolver reads the tables once instead of per capability — and with
the cache in place both paths found the answer already sitting there, so it
compared nought against nought and passed while proving nothing. It now
measures from a cold session, the way a real request starts: 2 statements
against 70.

## The till asked for the same list twice on open

Two effects both ran on opening the till, and both fetched the waiting bags —
the same query, back to back. An effect with a dependency still fires on the
first render; it is not an "on change" hook. One of them is gone, and nothing
is delayed by removing it.

## What this does not fix, and what is not yet known

The 220ms floor per request is the hosting platform, not this code, and no
change in here can move it.

**And one number here is a count, not a stopwatch.** Cutting the sidebar from
15 statements to 6 and the search from 9 to 5 is measured. What one statement
costs between the hosted server and the hosted database is **not** measured:
there is no way in to the hosted API from a developer's machine to time it,
and the one endpoint whose production timing was in hand turned out to issue
no statements at all. So nine fewer journeys per screen is a fact, and what
those nine were costing is not.

The database is in **us-east-2** while the tills are in Zimbabwe. If the
server is not also in us-east-2, every statement is a journey across the
continent and those nine mattered a great deal; if it is, they mattered much
less. That is worth finding out before any further database work, because it
decides whether the next win is in the code at all.
