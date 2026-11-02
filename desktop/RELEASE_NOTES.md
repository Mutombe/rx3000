# The member mark settles while somebody is still standing there

The mark beside a patient's name asks their funder whether the membership is in
force. On NH263's rehearsal estate it has been timing out, and this release is
about how long a counter is made to wait for it.

**What was measured.** Eight lookups were put to their platform on 2 November,
for one membership, on one fund. Five of them never answered inside sixty
seconds. One never reached them at all. Two answered — in 8.7 seconds and in
0.9 seconds — which is the part that matters: their platform can answer
instantly, so this is stalling rather than slowness.

Nothing on this side was at fault. The network to their two hosts resolves in
under a quarter of a second and completes a TLS handshake in about one; one
lookup is one request; and the sign-in that precedes it is held and reused
rather than paid per patient.

**Three changes, all about the clock.**

A member lookup now waits **twenty-five seconds**, not sixty. The sixty was
bought for claims, where abandoning one early leaves money in doubt. A lookup
files nothing, so a longer wait buys only a later answer.

**The whole enquiry is bounded, not just one call of it.** Where the dependant
code on file draws a blank, the funder is asked again under the other codes —
which is right, and is how a patient whose record carries the wrong suffix gets
recognised at all. But three calls that each came back inside their own ceiling
still added up to minutes. Once forty seconds have gone, the walk stops and
reports what is known, and it says so in those words: which codes were asked,
which were not, and that asking again carries on from there. It no longer
names a code nobody put to them.

**An answer the funder gave is held for two minutes.** Picking a patient up,
putting them down and picking them up again no longer pays for the enquiry
twice, and a second till asking about the same person is answered at once. Only
an answer is held — in force, suspended, terminated, no such beneficiary. A
failure is never held, because the whole point of the mark is that pressing it
asks again, and pressing it always does.
