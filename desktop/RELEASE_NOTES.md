**A prescription now reaches the funder, and a claim is not sent to a refusal it was always going to get**

Two things in this release, both of them learned from what Health263's own
platform said back.

**The supporting document goes up.** A claim to a funder who wants the
prescription behind it has an hour to produce one, and after that the claim is
reversed. The dispensary has been rendering that document and queueing it
correctly all along, and it was being filed against the wrong reference: the
number this software gives the call rather than the number the switch answers
with. The two are written the same way, which is why nothing looked wrong
anywhere — not in the queue, not in the log, not on the screen. The document is
now filed against the funder's own number, under the document type their
platform asks for rather than the one their specification lists, and the
dispensary can see for each queued file whether it is with them, still inside
the hour, or out of time and why.

**A claim with no diagnosis on it is stopped at the counter.** Some funders
will not read a claim unless it carries a diagnosis, and they refuse the whole
claim for it — every medicine on the script, after the patient has walked out
with them. Which funders those are is not something anybody can be expected to
keep up to date, so the dispensary learns it: the first time a funder says so,
it is written down, and from then on a dispensing with no ICD-10 code anywhere
on it is held before it goes with a sentence saying what to add. One code on
any line is enough, because the rest take it from there. A funder that has
never asked for one is not assumed to want it, so an over-the-counter sale with
no script behind it still claims exactly as it did.

Both of these were found by claiming, reversing, enrolling fingerprints and
filing documents against a real medical aid rather than a test harness, and
the corrections they turned up in Health263's published specification have gone
back to Health263.
