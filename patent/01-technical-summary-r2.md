# RX5000: Technical Summary of Candidate Inventions

**Revision 2.** Supersedes the summary dated 1 September 2026, which is kept
unchanged at `patent/01-technical-summary.md` and should be read as the dated
record of what was true then. Nothing in revision 1 is deleted here. Section 3
lists what it got wrong or has outgrown, because a draft that quietly corrects
its own figures is a draft counsel cannot cite.

**Applicant working title:** RX5000 Pharmacy Management System

**Field:** Computer-implemented systems for regulated retail pharmacy
operations, clinical dispensing safety, third-party benefit adjudication,
compounded preparation at the point of dispensing, custody of value and goods
off premises, and statutory compliance evidencing.

**Date of this summary:** 8 October 2026

**Status:** Draft for patent counsel. Not a legal opinion.

---

## 0. How to read this document

Revision 1 identified nine candidate inventions plus one described for
completeness. This revision carries all of them forward, states what five weeks
of development added to each, and identifies **eight further candidates** that
did not exist on 1 September.

Three things counsel should read before anything else.

**Section 22** is the applicant's own candid ranking, as before. It has been
re-cut rather than extended: two candidates from revision 1 have strengthened
materially, one has weakened, and the strongest item in the whole file is now a
new one that revision 1 described only as a property of Invention A.

**Section 21** is new and is probably the most useful section here. The new
material does not arrive as eight unrelated mechanisms. It clusters into four
recurring structural decisions, each implemented in six to ten independent
subsystems. A claim drafted at the level of a thread is broader and better
evidenced than eight claims drafted at the level of a feature, because the
repetition across unrelated subsystems is itself the argument that a general
mechanism was invented rather than a feature built.

**Section 23** carries a caution revision 1 could not have carried: **public
disclosure of this system began on 26 August 2026**, before revision 1 was
written, and has continued since. Dates are given. In absolute-novelty
jurisdictions that matters to the filing calendar, and it is the one item in
this file that is time-critical.

---

## 1. The system in one paragraph

RX5000 is a multi-tenant pharmacy management system comprising a Python and
FastAPI application server (125 relational entities, 148 domain services, 657
HTTP endpoints across 55 routers), a TypeScript and React single-page client
(118 screens, 145 shared components), a signed auto-updating Windows desktop
shell, an Android handset application receiving its JavaScript over the air,
five public web portals for patients, prescribers, wholesalers, quotation
recipients and delivery drivers, and an executable verification harness of 264
automated checks, 77 of which carry a mode that reproduces the original defect
in order to prove the check still detects it. It manages the complete retail
pharmacy transaction: prescription capture and barcode recall of a printed
script, clinical screening, compounding at the counter, dispensing,
third-party benefit adjudication and the full claim lifecycle through
remittance and recovery, point-of-sale settlement, delivery-agent custody with
signature at the door, stock placement, batch rotation, quarantine and expiry
control, procurement from automatic request for quotation through award
approval, statutory fiscalisation, regulatory document evidencing, and
multi-branch consolidation.

It is deployed against a jurisdiction (Zimbabwe) with three characteristics
that shape the inventions: a multi-currency counter (US dollar and ZiG
simultaneously, with the explicit rule that the two are never summed), a
mandatory receipt-fiscalisation regime, and third-party medical-aid schemes
that routinely cover less than the full price, producing a shortfall the
patient settles separately and a remittance the pharmacy must afterwards
reconcile, chase and account for.

It is being deployed to displace a named incumbent, Propharm and RxWin
(ComputASSIST Group, version 1.9.55), and the displacement is tracked
feature-by-feature in a register held in the source: 30 functions a pharmacist
performs by muscle memory, of which 23 are recorded as done, 7 as partial and
0 as missing. That register matters evidentially for a reason given in section
24: several inventions here exist **because** a faithful reimplementation was
attempted, found to be unsafe, and replaced.

---

## 2. What changed since revision 1, in figures

Five weeks: 649 commits, 1,020 files touched, 205,329 lines inserted against
12,404 deleted. The system has approximately doubled.

| Measure | 1 Sep 2026 | 8 Oct 2026 |
|---|---|---|
| Relational entities | 92 | 125 |
| Domain services | 76 | 148 |
| HTTP endpoints | 461 | 657 |
| Client screens | 90 | 118 |
| Shared components | 92 | 145 |
| Executable checks | 101 | 264 |
| Checks with a fault-reproducing mode | not recorded | 77 |
| Commits | 253 | 902 |
| Native shorthand codes | 75 | 123 |
| Incumbent shorthand codes imported | 0 | 322, with 5 refused |
| Candidate inventions | 9, plus 1 described | 17, plus 2 described |
| Public portals | 4 | 5 |
| Platforms | web | web, Windows desktop, Android handset |

The growth is not evenly spread, and where it concentrated is informative. The
largest single cluster is the claim lifecycle: ten new services covering
pre-submission refusal prediction, remittance import, unmatched-payment
candidate matching, short-payment pattern detection, receivables by funder,
recovery prioritisation and an event log per claim. Revision 1's Invention B
covered one moment in that lifecycle. It now covers the whole of it, and has
gained a third invocation of its single rule.

---

## 3. Corrections to revision 1

**The figures in section 1 of revision 1 are superseded**, as above. Counsel
should not quote "92 entities, 461 endpoints, 101 checks" from the September
draft. They were accurate on the day and are now understated by between a
quarter and a half.

**Invention D understated its dictionary, and misplaced its novelty.**
Revision 1 said "a per-tenant dictionary of 75 codes". It is now 123 native
codes, plus 322 read off the incumbent's own picker, of which **5 were
deliberately refused** because they mean something different from a code RX5000
already ships. Revision 1 ranked D as moderate and recommended dependent claims
only. That ranking was right about expansion and wrong about the refusal: see
sections 7 and 22.

**Invention I was ranked weak, as a user-interface pattern, and should have
been ranked as one instance of a general mechanism.** The general mechanism is
now implemented in a second, entirely unrelated subsystem, where four facts
about how a medicine reached a patient are derived from primitives the system
already holds rather than typed by anybody, for the stated reason that a second
record of a fact already held is a second record to disagree with the first.
Two independent instances of one rule is a different filing argument from one
screen behaviour. It is now part of thread 4 in section 21.

**Invention F's "101 executable checks, each verified in both directions" was
loosely stated.** 264 checks exist; 77 carry the fault-reproducing mode. The
bidirectional discipline is real and is applied to every check written against
a defect that actually shipped, but it is not true of all 264, and a claim
drafted on "every check" would be contradicted by the repository. Section 9
restates it accurately.

**One illustration in revision 1 has been joined by a larger and better
documented one.** Revision 1's Invention A cited a stock-movement report
showing a 1.9 million currency-unit loss for a profitable estate. A second
instance has since been found and fixed: a unit-of-measure confusion valuing
the same client's catalogue at 13,380,343.88 against the 377,357.90 their own
export totals, 35.5 times over, consistently across fifteen separate call
sites. It is worth counsel's attention because of **how** it was established as
wrong, which is described in section 9 and is a candidate mechanism in its own
right.

---

## 4. Invention A: Trust-gated metric publication

*Refusing to publish a derived figure when its inputs cannot support it.*

**Problem.** A management report computes a figure from two or more
independently maintained data sets. Those sets can disagree through an import
defect, an unlinked record or a partial migration, and the arithmetic still
succeeds. The report publishes a number that is internally consistent and
factually false.

**Conventional approach.** Validate on ingest, or annotate the output with a
data-quality score. Both fail at the moment of use: ingest validation cannot
anticipate every downstream combination, and a quality score beside a number is
read as a caveat on a number rather than as a reason to disbelieve it.

**What this system does.** Each derived-metric service evaluates a *semantic
invariant* between its input sets before computing. Where the invariant fails,
the service returns a structured refusal carrying `untrustworthy: true`, the
diagnostic counts that establish the failure, and a natural-language
explanation of what is wrong with the data, in place of the metric. The
presentation layer renders the explanation where the figure would have been.

**Since revision 1** the pattern has spread from three instances to eight, and
three of the new ones extend it in directions worth claiming separately.

| Metric | Invariant | On failure |
|---|---|---|
| Repeat basket value | Matched visit totals must be the repeat lines they are supposed to contain | Refuses; reports matched and unmatched counts |
| Stock movement profitability | Money may derive only from lines carrying a recorded sale price | Counts units, refuses to price them, states how many rows are affected |
| Branch compliance standing | An expected document is expired, or was never recorded: two different verdicts | "Cannot trade" against "cannot be proved" |
| Stock valuation | A per-pack figure may not be multiplied by a per-unit quantity | One named rule, called from every site; the two accessors that divide by pack size are the only route to money |
| Import price sanity | A line's price is measured against the median of the file it arrived in, and separately against its own cost | Imports the row faithfully and reports it; never corrects it |
| Claim recovery by currency | Figures in two currencies are never summed, at any level, including a headline | Reported per currency; the totals do not cross |
| Backup protection state | A verified backup written to an ephemeral container filesystem is not a backup | The screen reports what the storage actually is, rather than that the pharmacy is protected |
| Scheme code provenance | A code the funder published and a code the pharmacy guessed are different facts | The fallback is labelled as a fallback wherever it is shown |

Three notes on the new rows.

**The import price sanity check carries a measurement counsel can use.** The
client's own stock export carries a selling price of 3,145,500,000.00 for a
phenobarbitone line against a cost of 14.60. Their own incumbent system totals
that line at 629,100,000 and carries it into their stock value: one row in
16,038, and 99.96 per cent of the retail total of the entire pharmacy. RX5000
imports the row unchanged, on the stated ground that an importer which silently
corrects a pharmacy's own system is an importer nobody can reconcile against,
and then reports it. The yardstick is **the median of the file itself**, which
assumes nothing about the currency, the country or the decade; the stated
reason is that no fixed ceiling exists in a jurisdiction whose currency has been
redenominated three times in twenty years and whose products are also sold into
a second country. Two signals are required to fire together: a large multiple of
the file's own median price **and** a large multiple of that line's own cost, so
that a genuinely expensive medicine priced a little above a large cost is never
flagged however dear it is. Measured on the real file, 1,000 times the median
isolates exactly one row and nothing else.

**The backup row is the clearest technical framing available for this
invention**, because it is not about arithmetic at all. A nightly backup ran,
verified, and reported success, onto a hosted container's ephemeral filesystem
that the next deployment discarded. Every component worked. The published state
was false. The invariant holds between the durability of the storage target and
the meaning of the word reported, and no schema constraint or threshold alarm
can express it.

**Why technical.** The invariant is not a schema constraint (both data sets are
individually valid) and not a threshold alarm (the figure is not out of range,
it is meaningless). It is a cross-source semantic precondition evaluated at read
time, and the substitution of a diagnostic payload for a numeric payload is a
change in the response contract, not a change in presentation.

---

## 5. Invention B: Single-rule, now triple-invocation, benefit adjudication

*Quoting a patient's share before dispensing, charging it at the till, and
reconciling it against what the funder actually paid, all from one rule.*

**Problem.** A patient on a medical aid scheme owes a shortfall. The dispensary
must state that figure while handing over the medicine; the till must collect
it minutes later; and weeks later a remittance arrives that either agrees or
does not. If these are computed by different code they differ, and the patient
is told one number, charged another, and the pharmacy cannot say which of the
three was right.

**Conventional approach.** Compute the estimate from a pricing engine, the
charge from an adjudication engine, and the reconciliation from an accounts
receivable ledger. These are ordinarily three subsystems because they answer
three questions.

**What this system does.** The cover rule, meaning which line categories the
scheme carries and at what proportion, is extracted to a single function
invoked in three directions:

1. **Prospectively**, over a basket that does not yet exist as a sale, priced
   on the same basis the sale will be priced on, to quote the shortfall at the
   dispensary.
2. **Retrospectively**, over the sale's own lines, to adjudicate the claim.
3. **Against the remittance**, line by line, to establish what the funder
   actually allowed and where it differs from what the same rule said it would.

Invocations 1 and 2 are verified to agree by an executable check that
constructs a basket, quotes it, materialises it as a sale, adjudicates it, and
fails if the figures differ by more than half a cent. Invocation 3 is what
revision 1 did not have.

**The specific trap this avoids** is documented in the code and is the
non-obvious part: the system already contained a pricing service computing a
"patient portion" from the scheme's regulated price, being the fee model, the
professional fee, the levy and a maximum-medical-aid-price cap. That figure is
arithmetically correct and is the wrong number, because the sale a claim is
raised against is billed at shelf price. Two coherent calculations of two
different things. Using the available one would have been wrong by a plausible
margin on every scheme line.

**Since revision 1** the third invocation has produced four mechanisms that are
candidates in their own right, and are offered here as dependents of B rather
than as separate filings.

**Pre-submission refusal prediction with declared provenance.** Nearly every
rejection in this pharmacy's history is one of a small number of knowable
things: no member number, no diagnosis code, no authorisation where one was
needed, past the scheme's cut-off, nothing claimable on the script. The checker
reports two severities whose difference is their *provenance*, not their
strength. **STOP** is arithmetic: a claim with no member number cannot be
matched to a member by anybody. **WARN** is the engine reading the pharmacy's
own remittance history rather than a rule book, and is overrulable by design,
because a pharmacist knows things the history does not. The checker never
refuses to send, on the stated ground that a checker which blocks is a checker
people route around, and the route around it is worse than the rejection.

**Aggregation of individually trivial underpayments into one actionable
finding.** Seven hundred lines short by a few cents each is not seven hundred
problems; it is one tariff disagreement worth one telephone call. A pattern is
reported only where three conditions hold together: it repeats beyond chance,
it costs enough money to be worth a call rather than a rounding note, and it
has a next step that can be named in words. Findings are ordered by money lost,
not by the number of lines touched. The service decides nothing: a tariff
disagreement may be the funder underpaying or the pharmacy pricing above an
agreement it signed, and it says which it looks like and what it is worth.

**Candidate matching of money that has already arrived.** An unmatched
remittance line is money already in the pharmacy's bank that cannot be
attributed, so the claim still reads unpaid and somebody telephones a funder
that has already paid. Three automatic strategies run on import: the pharmacy's
own claim number, then the switch's reference, then member and amount. What
survives all three needs a human judgement about whether two records describe
the same event, and the mechanism's contribution is to make that judgement
cheap: find the handful of claims it could be, and **state the evidence** rather
than a confidence score. See Invention J, of which this is the sharpest
instance.

**An event log beside the status column.** See Invention P. The motivating case
is concrete and monetary: a claim submitted on the 24th, rejected on the 26th,
corrected and resubmitted on the 27th has three events and one `submitted_at`,
which by then reads the 27th, which is the date that loses the argument about
whether the deadline was met.

---

## 6. Invention C: Custody-state settlement for off-premises collection

*Treating value held by a delivery agent as a distinct accounting state
between dispensary and till.*

**Problem.** Medicine leaves the building before it is paid for. Between the
counter and the patient's door the money belongs to nobody: the till has not
received it, the patient has not handed it over, and the agent carrying it is
neither a customer nor a cashier. Systems that model only unpaid and paid have
nowhere to put it.

**Conventional approach.** Mark the sale paid on dispatch, so the shop's books
show money it does not have; or leave it unpaid until manually reconciled, so
the patient appears to owe money they have already handed over and
reconciliation is by hand.

**What this system does.** A delivery agent holds an account with two figures
that are deliberately never summed:

- **holding**: value collected at a door and not yet handed in. This is a debt
  the agent owes the pharmacy.
- **to collect**: value still on the road. This is owed by nobody, because the
  medicine has not changed hands.

Adding them produces a figure that is neither, and that is the figure that
would otherwise be entered into a cash reconciliation.

The state machine runs: dispensed; dispatched to an agent (sale unsettled,
agent "to collect"); collected at the door (sale unsettled, agent "holding");
handed in against a shift (sale settled, agent clear).

Three properties make this more than bookkeeping:

1. Settlement writes through the identical tender primitive the counter uses,
   so there is one definition of "has this been paid" rather than two that
   drift.
2. The point of sale suppresses its collection controls for any sale under
   agent custody, because a cashier collecting there takes money the agent is
   simultaneously collecting: the patient pays twice, or the agent returns with
   cash for a sale the books already show as settled.
3. Dispatch is gated on the agent's running liability against a per-agent
   limit, evaluated at the point the consignment is assembled rather than after
   the agent has left.

**Since revision 1 the invention has been completed at the far end.** Revision
1 described custody of value with nothing at the doorstep. There is now a
driver's own portal, reached by a shift-length link and a four-digit code, and
three additions.

**The recipient's own act, distinguished from the driver's claim about it.** A
typed recipient name is a claim by the driver that somebody received the
medicine. A signature drawn at the door by the recipient is that person's own
act. Both are kept, on the waybill, in separate columns, and the code states in
terms why they are not the same evidence. Where the waybill demands it, the
sight of an identity document is recorded as a third, separate fact. This is
the point of the whole state machine: the reason to model custody at all is that
somebody may later be required to produce what happened, and a claim is argued
from the recipient's act.

**Honest distance for the round.** See Invention O.

**Four derived facts that follow the dispensing everywhere it appears.** How
the medicine reached the patient (counter, will-call shelf, delivery), how it
was paid for, the signature where one was taken, and the patient's own review
where one was left. None of the first three is typed by anybody: the till
already knows whether somebody walked out with the bag, the shelf already knows
whether it waited, raising a waybill already says it was driven, and the sale's
own tenders already record the money. These are stored as queryable columns
rather than as a document blob, specifically so that the reports and the
spreadsheet exports, which is where a claim is actually argued from, can filter
and group on them.

---

## 7. Invention D: Point-of-entry shorthand expansion with a never-print guarantee, and refusal of colliding codes on migration

*An abbreviation dictionary whose codes are structurally incapable of reaching
the patient, into which a competitor's vocabulary can be absorbed without
silently changing what a label says.*

**Problem.** A dispenser types the same directions dozens of times a day. The
shortcut the dispenser needs and the words the patient needs are the same
field, so "one tablet three times a day after food" becomes `1t tds pc` on the
label. Abbreviations cause dispensing errors precisely because they are read by
somebody other than the person who wrote them: a patient at home, a nurse on a
ward, a locum the next morning.

**What this system does.** A per-tenant dictionary, now 123 native codes, is
expanded to full natural language at the moment of entry. The code never
becomes label text. The safety argument is structural, not procedural: the only
person who ever reads a code is the dispenser who typed it, seconds after
typing it.

Four features beyond simple substitution, carried forward from revision 1:

1. **Numeral and noun agreement.** `ii tab tds` expands to "TWO tablets", not
   "TWO tablet". A post-expansion pass pluralises a countable noun immediately
   following a number word, on a closed list of dose-form nouns: 11 plural
   forms and 9 quantity words.
2. **Deliberate exclusion of ambiguous codes.** `od` means once a day in
   Southern African dispensing practice and right eye in the ophthalmic
   literature. Both are in daily use in one building. The system takes `od` as
   once a day and offers no Latin laterality code at all; eyes and ears are
   entered as `r-eye`, `l-eye`, `b-eye`, which cannot be read two ways and
   expand to words written in full.
3. **Coverage disclosure as a first-class output.** The expander and the
   companion dose checker (39 limits, 30 daily maxima) report what they did not
   cover. A clear result states "none of the limits held here was exceeded",
   never "safe", and names the medicines for which no limit is held.
4. **Client-mirrored expansion with server authority.** The rule is implemented
   twice: once on the server, which is authoritative because the label is
   rendered there, and once in the client, which yields a zero-latency live
   preview of the sentence that will print while the shorthand is still being
   typed. The field itself is never rewritten under the cursor.

A printable code book is generated from the live dictionary, so the copy an
inspector holds cannot disagree with the software.

**Since revision 1, the strongest element of D is new, and it is not
expansion.** It is what happens when a second vocabulary has to be absorbed.

322 codes were read off 57 photographs of the incumbent's "Possible
Descriptions" picker. The stated reason is that a dispenser who has typed `12A`
for "take 1 to 2 tablets" every working day for fifteen years does not learn
`1t`; they type `12A`, get nothing, and conclude the new software is slower,
which for them it is, because their hands know a vocabulary the software does
not. So the old vocabulary is imported wholesale, and both codes reach the same
sentence.

**Five of those codes were refused.** They mean something different from a code
RX5000 already ships, and importing them would silently change what an
installed pharmacy's labels say. The example recorded in the source is `1c`,
which is tablet in one system and capsule in the other: that is a dispensing
error, not a preference. A further 28 were recorded as truncated in the
photographs and are held unseeded rather than guessed at, and 1 was excluded on
separate grounds. The refusals, the reason for each, and the conflicting
meanings are recorded in the source beside the dictionary they are absent from,
which is the only place a future maintainer will look.

**Why the refusal is the claimable part.** Importing a competitor's shorthand
to ease migration is an obvious commercial step. Detecting the subset of an
incoming vocabulary that **collides semantically** with the resident
vocabulary, where both codes are individually valid and the collision is
invisible in the resulting label, and withholding exactly that subset while
importing the rest, is a specific mechanism with a specific safety consequence.
It is also the mechanism the second pharmacy migration will need again.

**A related addition: suggestion with provenance and a visible count.** When a
product is chosen, the directions box is filled from four sources in a fixed
order of authority: what the prescriber wrote, which is never overridden; what
this pharmacy has pinned for that product; what this pharmacy actually types,
read off its own history with the count shown; then a standard direction
shipped with the software. The measured reason it remains a suggestion in a
normal editable box is recorded in the source: on this pharmacy's own data,
metformin and gliclazide, both tablets, have "inject as instructed, keep
refrigerated" as their commonest typed direction. Putting that on a label is a
dispensing error with a pharmacist's name on it. The count is shown so that
"134 of 184 times" and "2 of 3 times" do not look alike. See Invention J.

---

## 8. Invention E: Negative-space regulatory register

*A compliance register that reports the documents you do not have.*

**Problem.** A pharmacy's licence to trade rests on a set of certificates from
different authorities with different renewal cycles. Every pharmacy manages
this in a lever-arch file and somebody's diary. The certificate that closes the
shop is the one nobody entered.

**Conventional approach.** A document repository. It can list what has been
uploaded; it cannot list what has not, because it has no model of what should
exist.

**What this system does.** The register is defined by an **expected set** for
the jurisdiction: 13 document kinds, each with its issuing authority, renewal
period, and a flag for whether trading is lawful without it. Every branch is
evaluated against the expected set, and an absent document is a first-class row
with its own state.

The consequence is a two-verdict distinction a repository cannot produce:

- **"Cannot trade"**: a critical document is present and expired.
- **"Cannot be proved"**: a critical document has never been recorded.

These are different facts requiring different action, and conflating them
either alarms a compliant pharmacy or reassures a non-compliant one.

Documents are superseded, never deleted, forming a chain walkable in both
directions. A register answers "are we licensed today"; the chain answers the
question an inspection actually asks, which is "were we licensed in March".

**Since revision 1** the expected set is unchanged, and the *mechanism* has
turned out to generalise well beyond documents. The general form is that
**absence is a first-class value, distinct from a recorded zero and from an
unasked question**, and it now appears in five further places:

- A branch that has never been asked what it wants of a line holds null and
  inherits the group's level. A branch that has decided never to stock the line
  holds zero, and that is an instruction. Collapsing the two makes "do not hold
  this here" impossible to say, which is exactly what a group wants to say
  about the shop without a fridge.
- A stock batch with no expiry date is held apart from the rotation rather than
  given a default, because a batch with no date can neither be placed in expiry
  order nor ruled out of it. See Invention M.
- Stock with quantity on hand and no shelf location is an enumerable list,
  because stock that exists, is paid for, is in date and cannot be found is
  ordered again.
- A remittance line that matched no claim is a queue, not a discrepancy.
- A medicine for which the funder has published no code is served the
  pharmacy's own general code **labelled as a fallback**, because a dispenser
  will otherwise trust it exactly as far as they trust a published one.

Counsel should consider whether E is better drafted as "evaluation against a
declared expected set, producing a distinct verdict for absence", with
documents as one embodiment, rather than as a documents claim. That wording
appears in revision 1's section on eligibility and was already the right one.

---

## 9. Invention F: Reachability, presentation and reconciliation verification harness

*Executable checks for defects that compile, build, render, and are still
wrong.*

**Problem.** A class of defect passes every conventional gate. The code
type-checks, the build succeeds, the page renders, no test fails, and the
capability is unreachable or the information is unreadable.

Instances observed in this system, from revision 1:

- A CSS class named by markup and defined nowhere: three separate facts
  rendered as one run-together string, on the screen a manager uses to decide
  who to telephone. Thirty-four such classes were found by one check.
- A hyperlink pointing at an authenticated API path: a browser navigation
  carries no authorization header, so every attempt to open a licence
  certificate was refused, on the one screen whose purpose is producing that
  certificate.
- A component setting typography but not colour, inheriting a colour intended
  for a different surface: a patient's own name rendered near-black on a
  near-black card, invisible.
- A per-branch analysis filtering on a column that does not exist, raising an
  exception whose response carried no cross-origin headers, so the browser
  reported a cross-origin failure, naming the wrong cause in a different
  subsystem.

**What this system does.** 264 executable checks. Those written against a
defect that actually shipped, 77 of them, carry a mode that **re-creates the
original fault in the running system** and asserts that the check fires against
it, so a check cannot silently stop detecting what it was written for. The
harness reads across the client and server boundary, comparing the shape a
client asserts of a response against the shape the handler returns; comparing
class names used in markup against selectors present in stylesheets; comparing
route registration order against path specificity.

The discipline that makes it work is documented in the checks themselves: a
check that reports a false positive is corrected in the check, not tolerated,
because an audit that cries wolf is one people learn to skip. Several checks
record the false positives they produced and were narrowed.

**Since revision 1, four further classes of defect have been added**, and one
of them is a candidate mechanism rather than a check.

**Containing-block capture.** A dialog carried `backdrop-filter: blur(30px)`,
which painted nothing because the surface beneath it is opaque, and which made
that dialog the containing block for every `position: fixed` descendant. A
panel asking to be fixed to the screen was therefore fixed to, and clipped by,
the dialog: 120 pixels of a 256-pixel code book were not scrolled away, they
were absent, and a card opened from it had its heading above the top edge of
the dialog behind it. One line removed fixed every one of the 78 files that
render a dialog. The check now parses the stylesheet for the seven properties that
create a containing block and refuses them on any box that holds floating
children.

**Screen-size-specific clipping.** The same book behaved correctly on a
development monitor and was cut off at the 1366 by 768 a counter actually uses.
Checks now drive the real interface at several real viewport sizes and measure
the clipped-visible rectangle, the number of readable items, and the
coordinates of controls relative to each other. A second instance was caught
this way: a layout that fitted exactly at 1366 by 768 and overflowed by 34
pixels at 1280 by 720.

**Selector semantics that read as correct.** A rule written `:first-of-type` to
embolden the first line of a typed label counts by tag name, not by class, and
the wrapper above it is also a `div`. The rule was replaced by an explicit class
set by the component. This belongs to the same family as the unit-of-measure
confusion below: the code reads as though it says what was meant.

**Reconciliation against the displaced system's own totals, as a correctness
oracle.** This is the new mechanism, and counsel should look at it closely.

A stock valuation multiplied a per-pack cost by a per-unit quantity, in fifteen
separate places. Nothing about the output looks wrong: it is a plausible
figure, it is consistent between screens because they all make the same
mistake, and it is the figure an owner would use to insure the shop. The model
had carried the correct accessors, which divide by pack size, all along; they
were not reached for, because `cost_price * quantity_on_hand` reads like it is
correct.

The error was not established by reasoning about the code. It was established
**against the incumbent system's own exported totals**, column by column. For
one metoclopramide line the client holds 292,648 units at 19.00 a tub of 500
and their own export totals it at 11,120.62; unit cost times units gives
11,120.62 exactly, and pack cost times units gives 5,560,312.00. Across the
catalogue the wrong rule gave 13,380,343.88 against their 377,357.90.

The claimable mechanism is this: during migration from a system being
displaced, the displaced system's own computed aggregates are retained and used
as an independent oracle for the new system's arithmetic, so that a
unit-of-measure or basis error which is self-consistent across every screen of
the new system is nevertheless detected. This oracle exists only during a
displacement, which is the one window in which an independent one is available,
and using it this way is the opposite of the usual migration discipline, which
is to validate the incoming data against the new system.

---

## 10. Invention G: Hash-chained fiscal register with localised and honest verification

**What this system does.** Each fiscal receipt carries the hash of its
predecessor, forming a chain whose integrity is the evidentiary value of
fiscalising at all. Three refinements:

1. Chain verification is localised per fiscal day as well as across the whole
   register, so a break is attributable to a day rather than only to the
   estate.
2. A sampled verification reports itself as partial. An earlier implementation
   read the oldest 5,000 receipts while the interface claimed "all N receipts
   verify". A deliberate sample now takes the most recent and returns
   `partial: true`.
3. The Z-report is computed from the receipts at read time, not stored. A
   denormalised split invites disagreement with what it summarises, and the
   first time anybody notices is during an audit. Receipts carrying no tax are
   reported as "no VAT charged" rather than as zero-rated or exempt: those
   differ in a return, nothing on the receipt distinguishes them, and choosing
   one would put a guess into a statutory filing.

**Since revision 1**, unchanged. The ranking in revision 1 stands: describe,
do not claim independently. Refinement 2 is now understood as one instance of
Invention J and is better claimed there.

---

## 11. Invention H: Non-blocking clinical gating with named acknowledgement

**What this system does.** Clinical findings (interactions, dose maxima,
condition and ingredient contraindications, early-refill timing) do not
hard-block dispensing. Each requires a named acknowledgement that is captured
and stored, and the commit control is disabled until acknowledgement is given.

The reasoning is stated in the code and is the non-obvious part: refusing
outright on a small reference set teaches exactly the over-trust the checker
exists to prevent. A pharmacist told twice that the system checks doses will
trust it the third time, and the drug it does not hold is the one that goes out
at four times the maximum. So the system's coverage limits are displayed
alongside every result, and a line about which nothing is known is named rather
than passing silently.

**Since revision 1** the same shape has been applied to money, and one true
block has been added with its own discipline, which sharpens the distinction
counsel will need.

**The same shape on money.** The claim scrubber in section 5 reports and never
refuses, for the identical stated reason.

**A block that is a row, not a status, with a different authority to clear
it.** A prescription put down on purpose, waiting on a prescriber's telephone
call or a medical-aid authorisation, previously looked exactly like one waiting
to be dispensed. A hold is now a row with a reason from a closed list, a
placing user and time, and a clearing user and time. While a hold is open the
server refuses to dispense: that is a genuine block, and it is permitted
because a person placed it deliberately with a stated reason, which is the
opposite of a reference set refusing on incomplete knowledge. Anyone who may
dispense may place one, because the person who finds the problem is at the
counter; clearing one takes a pharmacist or a manager, because releasing a
script somebody stopped for a reason is a decision about that reason. A script
may be held and released more than once, and "how long did it wait" is only
answerable if each hold keeps its own two timestamps.

**Fail-open on a misconfigured control.** Whether a counselling record is
required is a per-pharmacy setting with three values: never, for controlled
medicines, or always. Anything unrecognised is treated as never, on the stated
ground that a misspelt setting must not stop a pharmacy dispensing. Counsel
should note the asymmetry: the control that fails open is one whose absence is
a record-keeping gap, and no safety control in the system fails open.

---

## 12. Invention I: Derived progress state that cannot contradict its control

**What this system does.** A multi-step capture screen displays step completion
derived on every render from the same predicates that gate the commit control,
rather than from a stored cursor. A stored cursor goes stale the moment
somebody edits a completed step, and a progress display that can disagree with
the button tells the operator they are finished while the control they want
stays disabled.

The display gates nothing, disables nothing, and moves focus only on an
explicit click. Two alternatives were considered and rejected for stated
reasons: auto-advancing focus moves the cursor while somebody is typing, which
on a controlled-drug entry puts a quantity in the wrong field, in a register an
inspector reads; and per-step modal dialogs hide the allergy, funder-standing
and basket information the screen exists to keep in view.

**Since revision 1** this has been recognised as one instance of a general
rule, and the general rule now has a second, unrelated implementation in the
four derived supply facts of section 6. The rule is: **a fact the system can
determine is determined, never asked for, because a second record of a fact
already held is a second record to disagree with the first.** Revision 1 ranked
I as weak, being a user-interface pattern. As a user-interface pattern it is
weak. As thread 4 of section 21 it is not, and counsel should read it there.

---

## 13. Invention J: Provenance-bearing output in place of a composite score

*Never emitting a figure that invites more trust than its inputs earn.*

This is the strongest new candidate in this revision, and revision 1 contained
it without naming it: it described Invention A's refusal, Invention D's coverage
disclosure, Invention G's partial-verification flag and Invention H's coverage
limits as four separate properties of four separate inventions. They are one
mechanism applied at four points, and there are now ten.

**Problem.** A system that computes something from imperfect inputs has to say
how much to believe it. The conventional answer is a composite: a confidence
percentage, a star rating, a data-quality score, a risk band. A composite is
catastrophic for a specific reason that has nothing to do with its accuracy: it
is **actionable at a threshold**. Given "84 per cent confident", somebody
accepts everything above 80 without reading it, which is the exact behaviour
the figure was computed to prevent. Given "3.4 stars", nobody can act at all,
and the first person who disagrees with it stops trusting every other figure on
the screen.

**Conventional approach.** Compute the composite, calibrate it, and document
the methodology. This treats the problem as one of accuracy. It is not: a
perfectly calibrated score produces the same thresholding behaviour.

**What this system does.** Wherever a figure's reliability varies, the output
carries **the evidence or the provenance in place of, and never beside, a
composite**. Eleven instances, in independent subsystems:

| Where | What it would have emitted | What it emits |
|---|---|---|
| Unmatched remittance matching | "84% confident" | The member number agrees, the amount agrees to the cent, the date is two days apart |
| Supplier recommendation | 3.4 stars | What they last charged, whether they send what was ordered, how long they take, when they last supplied, and which of those the recommendation rests on |
| Direction suggestion | The commonest direction | The direction, and "134 of 184 times" |
| Claim refusal prediction | A risk score | STOP, meaning arithmetic, against WARN, meaning your own history |
| Dose checking | "Safe" | "None of the limits held here was exceeded", naming the medicines for which none is held |
| Shorthand expansion | The expansion | The expansion, plus what was not covered |
| Fiscal chain verification | "All N receipts verify" | `partial: true` with the sample described |
| Fiscal tax status | Zero-rated, or exempt | "No VAT charged", because nothing on the receipt distinguishes the two and a return does |
| Scheme medicine code | The code | The code, labelled published or fallback |
| Compounding arithmetic | The quantity | The quantity, plus whether it was computed or overridden, which look identical on a shelf and only one of which is a decision somebody made |
| Derived metric with failed invariant | The number | The refusal and the diagnostic counts (Invention A) |

**Why technical, and this framing matters for eligibility.** The claim is not
"display evidence to the user", which is presentational. It is that the
**response contract** of a computation over heterogeneous-reliability inputs
carries the discriminating features that produced the result, structured and
enumerable, and that no scalar aggregate of those features is computed or
emitted at any layer. A consumer of the response therefore cannot threshold,
because there is nothing to threshold on, and the determination is necessarily
made against the features themselves. The absence of the aggregate is the
mechanism, and it is structural rather than advisory.

Two of the instances make it concrete and claimable in narrow form. The
supplier recommendation does emit a recommendation, "cheapest among those that
actually deliver", where delivery is a fill-rate floor rather than a weight in a
sum; and it emits the sample size on every row, so a hundred per cent fill rate
from a single delivery can be read for what it is. The compounding instance
retains the machine's original computation permanently after a human override,
which is a storage requirement, not a display one.

---

## 14. Invention K: Unattended preparation bounded at the irreversible act, with justification capture conditioned on divergence

*A machine that does all of the work and none of the committing, and that asks
for a reason only when the human disagrees with it.*

**Problem.** Two failures bracket every attempt to automate an operational
decision. Leave it manual and the optional step is skipped exactly when it
matters: a quotation screen built so that three wholesalers could be asked
instead of one is used almost never, and never on the busy days, which are the
days lines run out. Automate it fully and one bad night's data emails eleven
suppliers asking them to quote for a line that was miscounted, or sends the same
request three mornings running because a receipt was not keyed. The second cost
appears in no ledger: it is a wholesaler's willingness to answer the next one.

**Conventional approach.** An approval workflow in front of the automation, or a
confidence threshold above which the machine acts alone. The first is a step
people learn to click through, and an approval that is always given is not a
control. The second is Invention J's thresholding failure in a different
costume.

**What this system does.** Three parts.

**The work happens unattended; the commitment never does.** Every morning,
anything that has actually run out and is not already on order or already out
for quotation is assembled onto one draft request for quotation, with the
wholesalers who have actually supplied those lines invited. It is not sent, to
one supplier or to any. The judgement that the request is worth sending stays
with a person, and what the automation removes is the typing. The stated
consequence is what makes the whole thing safe to leave running: **the worst a
bad night can produce is a draft nobody sent**, visible in full on a screen
before anybody commits to it.

**The approval sits on the irreversible act, not on the reversible one.**
Asking three wholesalers for a price commits the pharmacy to nothing. Deciding
which of them gets the business commits it to money, and that is the decision
somebody asks about afterwards. So nothing has to be signed off for a request
to go out, and the award has to be signed off before orders are raised.

**Justification is captured only on divergence from the machine's own
recommendation.** When the buyer awards to the cheapest quote there is nothing
to explain and nothing to type. When the cheapest loses, a reason is required,
at the one moment somebody actually knows it. The reasons are perfectly good on
the day and completely unrecoverable six weeks later: they could not deliver
until the 20th, they short-delivered the last three orders, the price was for a
pack size that cannot be split. A buyer who knows all that picks the dearer
supplier, and by the time anybody opens the file the only recorded fact is that
the pharmacy paid more than it had to. A money threshold applies, for the same
reason the purchase-order threshold does: making a manager sign off a forty
dollar award adds a step, not a control.

**The same bound appears in six other subsystems**, which is the evidence that
a general mechanism was built:

- Unpriced products are offered the price they last actually sold for, with the
  date, and nothing is written until somebody accepts it, because a price is
  money.
- An absurd imported price is reported, never corrected.
- The claim scrubber reports and never withholds a submission.
- Clinical findings require acknowledgement and never refuse.
- A recall reports how much is still on the shelf and leaves the financial
  consequence deliberately not automatic.
- The in-application assistant explains and navigates and **has no tool that
  writes anything**, stated as a decision rather than an omission: the worst
  outcome of a wrong explanation is somebody checking it, and the worst outcome
  of a wrong action is a patient's record.

**Why technical.** The claimed mechanism is a scheduled computation that
materialises a complete, addressed, externally-directed transaction in a
non-committed state, with the dispatch primitive unreachable from the scheduler,
plus a justification field whose requirement is **computed from the divergence
between the operator's selection and the system's own optimum on a declared
objective**, and gated on a configured materiality threshold. The conditional
requirement is the specific part: it is not an audit field, which is always
required and therefore always filled with nothing, and not an approval, which is
always sought and therefore always granted.

---

## 15. Invention L: Counter-manufactured preparation as a traceable product with derived regulatory class

*A medicine mixed at the counter that is a real thing in the system from the
moment it exists.*

**Problem.** A dispenser mixes calamine with menthol, or lets down a cream into
an ointment base, and hands it over on the same script. In the incumbent system
this is a free-type label: type a name, print a sticker, and nothing else in the
software ever hears of it. No stock comes off the ingredients, the preparation
has no batch, it has no schedule of its own, and **a recall on the menthol
cannot reach the patient who was given it**. That is fast and it is untraceable,
and it is current practice.

**Conventional approach.** A compounding module that records a formula and
prints a label, separate from the dispensing path. The preparation is documented
and is still not a dispensable, claimable, recallable item, so the recall
question remains unanswerable.

**What this system does.** Four mechanisms, of which the third and fourth are
the ones worth claiming.

**The preparation becomes a product.** Its ingredients leave stock through the
ordinary batch-rotation path, batch by batch, and a controlled ingredient writes
its register entry like any other. The preparation itself is created as a
product with its own batch number and an expiry taken from its shelf life, filed
in its own department so the dispensary searches it and the shop reports on it
separately from bought-in stock. It then goes onto the script as a line like any
other, which means it is dispensed, labelled, priced, claimed and recalled by
everything already built, with no second path to maintain. The recall question
becomes answerable because the ingredient movements and the dispensing are the
same records as for everything else.

**Percentage arithmetic that cannot be done on the wrong basis.** A percentage
means nothing until the basis is known: the same "1 per cent" is grams per 100
grams of finished preparation, grams per 100 millilitres, or millilitres per 100
millilitres, and a system that assumes grams everywhere will quietly misdose
every liquid it touches. The basis is therefore **required and never defaulted**:
an unknown basis is a blocking fault, not a warning. "Quantity sufficient" is
modelled as the remainder rather than as an ingredient with a strength, and more
than one such line is refused outright, because the remainder would have to be
split and nothing in the system knows how to split it.

**Form and route as two independent dimensions, each deciding a different
thing.** The first implementation held "eye drops", "nasal drops" and "oral
drops" as three forms, which is how a catalogue reads and not how a preparation
works. They are one form, drops, going three places. So a preparation is a
**form**, which is what it physically is and which settles the measurement
basis, because a semisolid is weighed and a liquid is made up to a volume; and a
**route**, which is where it goes and which settles whether it must be sterile,
because sterility follows from the destination and never from the form. The same
solution is an ordinary bench job for the mouth and a licensed-unit job for the
eye. Modelling the two dimensions rather than enumerating their products means a
combination nobody thought to list still works, and it means the form and the
route can **disagree**: a cream measured by volume is not an unusual
preparation, it is a mistake, and the two-dimensional model is what makes it
detectable.

**Regulatory class derived upward from the constituents, never downward.** The
preparation takes the schedule of its strongest ingredient and never a lower
one. A cream with tramadol in it is a schedule 5 preparation, and the dispenser
is told so **before they make it up** rather than after they have handed it
over, because the consequence of the classification is whether a controlled
register entry is required and whether that counter may make the preparation at
all. The classification is computed from the constituents at the moment of
formulation, propagates to the created product, and governs its register
obligations thereafter.

**A related mechanism: inferring the preparation's class from what it is
called, and from its vehicle where the name says nothing.** A name that says
what it is settles the category, and the words that were read are displayed
beside the verdict so the dispenser can see it is right without going looking.
Where the name says nothing, **the ingredient marked "quantity sufficient"
answers instead**, because a vehicle is named for the form it makes: aqueous
cream, syrup, white soft paraffin. Eye drops are read as eye drops and not as
drops, because that distinction decides whether a counter may lawfully make the
preparation, and it is the one the inference is most careful about. The
inference is correctable in one action and decides nothing silently.

**Why technical.** A regulatory classification and a set of statutory
record-keeping obligations are computed from the composition of an item
manufactured at the point of dispensing, and that classification both gates the
manufacture and propagates into an inventory item whose movements are thereafter
indexed for recall. Nothing here is a business method with a computer attached:
the claim is a derivation over a constituent graph with a monotonic ceiling, and
its effect is that a recall query over an ingredient lot returns patients who
received a product that never existed as a catalogue line.

---

## 16. Invention M: Cold-start capture of a physical attribute at the point of custody

*How first-expiry-first-out starts working on day one, when nothing on the
shelf has a date in the system.*

**Problem.** Batch rotation by expiry is the mechanism that keeps an
out-of-date medicine from leaving the shelf, and it cannot run on undated
stock: a batch with no date can neither be placed in expiry order nor ruled out
of it. But consider how a pharmacy's first day on new software actually works.
An opening count says how many of each medicine are on the shelf. It does not
say what is printed on each box, **because nobody is going to read four
thousand expiry dates into a spreadsheet before they can open the doors.** So
every opening batch arrives undated, and without an answer to this the shop
cannot sell a single thing.

**Conventional approach.** Require the dates up front, which is the data-entry
project that stops the migration; or default them, which produces a rotation
order built on fiction and an expiry check that passes on an expired pack; or
exempt undated stock from the rotation, which is the same thing with extra
steps.

**What this system does.** It asks the one person who is holding the box, at
the only moment they are holding it, and only when the answer is needed.

When a line can only go out from undated stock, the counter is asked for the
date printed on the pack. The batch is dated with it. The next person to reach
for that medicine is not asked again. **The shelf dates itself one sale at a
time**, in the order the pharmacy's own trade determines, which is to say
fastest-moving lines first, which is where the rotation matters most.

Two properties make it more than a prompt.

The request is **conditional on the dispensing being otherwise impossible**: if
dated stock can satisfy the line, nothing is asked, so the question appears only
where it is the difference between selling and not selling. And both doors ask
it through one module: the dispensary, where the quantity is in dispensable
units, and the till, where it is in packs. They diverged once already, with
dispensing learning to ask and the till not, which left a pharmacy whose every
unit was undated able to dispense a script and unable to sell a tube of cream.

**Why technical.** The claim is a lazy, demand-driven acquisition of a
per-batch attribute that a rotation algorithm requires, triggered by the
algorithm's own inability to satisfy a request from attributed stock, resolved
at a point of physical custody of the item, and amortised across normal trade so
that no bulk acquisition phase exists. It converts an unbounded up-front
data-entry requirement into a bounded per-transaction one, and the ordering in
which the data arrives is determined by demand rather than by the catalogue.

---

## 17. Invention N: Asymmetric scan delegation to an untrusted sensor

*Lending a phone's camera to a workstation without lending it the workstation's
access.*

**Problem.** A pharmacy that has not bought a barcode scanner for every station
still has a camera in every pocket. The obvious implementation is to sign the
handset into the system and let it work, and that puts a full session on a
device that gets left on counters, lent, and taken home.

**Conventional approach.** Authenticate the handset as a user, or pair it as a
trusted peripheral over Bluetooth to one machine. The first grants a session to
the wrong device; the second needs drivers, pairing and line of sight, and binds
one phone to one machine permanently.

**What this system does.** The handset is a sensor and nothing else.

The desktop requests a pairing code and draws it as a barcode, using the Code
128 encoder the product already has, for the stated reason that a QR code would
have meant a second encoder for no gain since the phone is about to use the same
camera for everything else. The phone reads that barcode, claims the pairing and
receives a token scoped to that pairing and to the length of a shift. From then
on the phone scans a pack, posts the **string**, and is told "sent". It is told
nothing else.

**The phone never learns what it scanned.** Resolution happens on the desktop,
which is signed in, which knows whether it is dispensing or receiving, and which
has a pharmacist in front of it. A phone left on a counter can put a code onto a
screen somebody is looking at. It cannot read a record.

Two further properties were decided for stated reasons. The delivery queue is a
database row rather than an in-memory channel, because nothing guarantees that
the phone's post and the desktop's stream are served by the same worker process,
and a scan delivered into the wrong process is one that silently never arrives; a
row is visible to every worker and survives a restart mid-shift, at the cost of
a poll of a small indexed table and under half a second, against a person moving
a phone to the next box. And a scan that resolves to nothing is reported as not
found, with the reason, rather than as an error, because a dead end makes the
operator start again somewhere else.

**A related addition, in the same subsystem.** The product had printed a Code
128 of the script number along the bottom of every dispensing label for a long
time and could not read one: every path through the scanner resolved to a
*product*, and a script number is not a product, so scanning a label the
pharmacy itself had produced answered "nothing is stocked under that code". The
barcode was compliance decoration. It now resolves to the prescription, and the
screen that opens answers the questions that actually prevent a wrong
hand-over: is this the patient in front of me, has this already been dispensed,
how many repeats are left, is it still in date. The identifier is the existing
script number rather than a new token, because the labels already in circulation
carry it and a new identifier would mean either a second barcode on the sticker
or a drawer full of scripts that no longer scan.

**Why technical.** An opaque capture device contributes an unresolved symbol
over a pairing-scoped credential that confers no read authority on any record,
and resolution of that symbol to a domain entity occurs exclusively in an
authenticated session whose operational context, dispensing against receiving,
selects the resolution namespace. The asymmetry is the mechanism: the sensor's
credential is sufficient to write a symbol into one bounded queue and
insufficient to read anything at all.

---

## 18. Invention O: Honest distance from noisy position fixes

*A delivery round's real mileage, when the handset reports movement that did
not happen.*

**Problem.** Adding up the distance between consecutive position fixes gives
the wrong answer and gives it confidently. A handset lying on a passenger seat
with the engine off does not report the same coordinate twice: it wanders, by
five to thirty metres a fix, indefinitely. Ping every thirty seconds across an
eight hour shift and that is 960 fixes; at a modest fifteen metres of wander
each, **a van that never moved has travelled fourteen kilometres**. Nothing
about the figure looks broken: it is plausible, the map is covered in a scribble
that reads as a busy day, and the first time anybody notices is when a driver is
asked about fuel for a round they spent parked.

**Conventional approach.** Sum the hops, or apply a general-purpose smoothing
filter tuned for navigation. Navigation smoothing optimises for a plausible
continuous track, which is the opposite requirement: a plausible track from
stationary noise is exactly the artefact to be removed.

**What this system does.** Distance is not the sum of the hops. It is the sum of
the hops that survive three tests, each discarding a different kind of lie:

- **Too small to be real.** A hop shorter than the fixes' own stated
  uncertainty is not movement, it is the uncertainty, and is dropped.
- **Too fast to be real.** A hop implying a speed no delivery vehicle reaches
  is a bad fix, usually the first after a tunnel or a long dark patch, and is
  dropped rather than believed.
- **Too vague to be worth it.** A fix whose own reported accuracy is wide
  enough that it could be anywhere within several city blocks contributes no
  information and is excluded.

**Why technical.** This is signal processing with a stated error model, not a
presentation choice, and the discriminating element against prior art is the
first test: the rejection threshold is **the fix's own reported accuracy**
rather than a fixed minimum distance, so the filter adapts to the handset, the
sky and the moment rather than to a tuned constant. The combination of an
accuracy-derived lower bound, a domain-derived upper bound on implied speed, and
an outright accuracy exclusion, applied to a per-hop sum rather than to a
smoothed track, is specific and reducible to claim language.

---

## 19. Invention P: The event beside the status, where neither is derivable from the other

*Keeping the first occurrence of something that happens more than once.*

**Problem.** A lifecycle is normally modelled as a status column plus a
timestamp for each kind of transition: `submitted_at`, `queried_at`,
`settled_at`. For the ordinary life of a record that is the right shape and
costs nothing. It fails, silently and expensively, on the second occurrence of
the same kind of event, because the timestamp is overwritten.

The case in the source is monetary and adversarial. A claim is submitted on the
24th, the funder rejects it on the 26th, the pharmacy corrects a member number
and resubmits on the 27th. That is three events and one `submitted_at`, which by
then reads the 27th. If the scheme's window closed on the 25th, **the pharmacy
met the deadline and has destroyed its own proof of it**, and the surviving
record is the one that loses the argument.

**Conventional approach.** A generic audit trail over field changes. It holds
the information and buries it: the four events that matter sit under four
hundred that do not, and nobody argues a claim from a diff log.

**What this system does.** The status column and the event rows coexist, and
the rule is stated explicitly: **the column is the current answer, the rows are
the history, and neither is derivable from the other.** The event log records
only things that happened *to* the record from outside, being sent, something
answering, money arriving, somebody chasing it, and deliberately excludes field
edits, which the audit trail already holds.

Five independent subsystems now carry this shape, which is the evidence that it
is a mechanism rather than a schema preference:

| Record | The column answers | The rows answer |
|---|---|---|
| Claim | Where it stands now | Every submission, rejection, correction and payment, in order, with who says so |
| Staff placement | Which shop she works in | Who was working at Avondale on the fourteenth, which is what the controlled register is signed against and what an inspector asks |
| Product price | What it costs now | Every movement, by whom, from which of exactly four doors, and why |
| Prescription hold | Whether it is held | How long it waited, each time it waited |
| Compliance document | Whether we are licensed today | Whether we were licensed in March (Invention E) |

Three refinements are worth claiming narrowly.

**Enumerating the write paths in the mechanism itself.** The price trail
documents, in the module that implements it, that there are exactly four places
a price can be written: the product form, an import, a price authorised at the
counter, and a margin-derived figure. The stated reason is that a trail covering
three of four doors is worse than no trail, because it reads as complete and is
not. The enumeration lives beside the code so that the fifth door is added
deliberately rather than discovered missing.

**A movement threshold, so the trail stays readable.** Saving the product form
rewrites every field whether or not it changed, so recording unconditionally
would write a row every time somebody corrected a spelling, and the real
decisions would be buried in the noise. Only a figure that actually moved is
written, against an epsilon, and rounding is deliberately to four decimal places
rather than two because these are per-pack figures divided by pack size at the
counter, where a half cent lost is a margin that does not reconcile.

**The distinction between a move and a parallel assignment.** A relief
pharmacist covering one branch on Mondays and another on Thursdays has not
moved. Modelling that as a transfer means moving her twice a week and losing the
meaning of the word; modelling it as access to all branches hands her the whole
group. It is a separate parallel-assignment row carrying an end date where the
cover has one, because a locum's reach should end with the locum rather than
when somebody remembers to tidy up.

**Why technical.** The claim is that a mutable current-state field and an
append-only event series over the same entity are maintained as independent
authoritative records, with the event series restricted to externally-originated
transitions and explicitly not reconstructible from the field, and that the
first occurrence of a repeated transition kind is therefore preserved where a
per-kind timestamp would have been overwritten. The evidentiary consequence,
which is the technical effect, is that a deadline met before a later
resubmission remains provable.

---

## 20. Invention Q: Interface atlas wayfinding that explains and navigates but never acts

**What this system does.** A pharmacy buys a system of this size and then spends
six months finding out what is in it: the manual nobody reads, the trainer who
came for two days, the one person in the shop who knows where the claim
resubmission screen lives. The assistant is meant to replace all three, and what
makes it possible is a **generated atlas**: a map, built from the application
itself, of every screen, what it is called, what it needs, and which controls on
it can be pointed at.

Three decisions in it are worth recording, in descending order of how claimable
they look.

**The model composes, the server draws.** A route like "Dispensary, then the
Medicine field, then F12" could be written as prose and parsed back out. It is
not. The model calls a structured function with the steps, the server emits a
frame, and the interface draws controls that **navigate to the real screen and
illuminate the real control**. The stated reason is that parsing prose for
structure is how a feature works in testing and fails on the sentence nobody
tried.

**It explains and navigates. It does not act.** There is no tool in it that
writes anything, stated as a decision rather than an oversight: the worst
outcome of a wrong explanation is somebody checking it, and the worst outcome of
a wrong action is a patient's record. When it is allowed to act, that will be a
separate thing, behind an authorisation, and it will say so. See Invention K.

**Escalation is self-declared and visible.** Wayfinding is easy work and wants
to be fast, so it is answered by a small fast model. Where a question turns out
to want real reasoning, the model says so by calling a function that restarts
the turn on a larger model with everything learned so far, and the interface
shows that happening rather than hiding it.

**Assessment.** Conversational assistants over software, including ones that
navigate, are a crowded and fast-moving field, and counsel should assume
substantial prior art and more arriving monthly. The two elements that look
narrowly claimable are the generated atlas as the grounding source, meaning the
assistant's knowledge of the interface is derived from the interface rather than
authored, so it cannot describe a screen that no longer exists; and the
structured navigation frame that activates a named live control rather than
describing it. The never-acts property is a design constraint, is valuable, and
is probably not patentable on its own.

---

## 21. Four threads that cut across the inventions

This section is the one counsel asked for implicitly by ranking nine separate
candidates in revision 1. The new material does not arrive as independent
features. Four structural decisions each recur across six to ten unrelated
subsystems, written at different times by the same hand for separately stated
reasons. That repetition is the non-obviousness argument: a feature is built
once, and a mechanism is reached for again.

**Thread 1: no output invites more trust than its inputs earn.** Invention J,
with eleven instances. Supporting members: A (refuse the figure), D (coverage
disclosure), G (partial verification; "no VAT charged" rather than a guess), H
(coverage limits beside every clinical result). **Suggested posture:** draft J
as the independent claim and demote the four properties to dependents of it
rather than of their original inventions.

**Thread 2: absence is a value, distinct from zero and from unasked.**
Invention E, with six instances: the never-recorded document, the branch that
has decided zero against the branch never asked, the undated batch, the unbinned
stock, the unmatched remittance, the unpublished scheme code. **Suggested
posture:** redraft E at the level of the expected set and the absence verdict,
with documents as the worked embodiment.

**Thread 3: automation stops at the last reversible step, and justification is
captured on divergence.** Invention K, with seven instances: the unsent request
for quotation, the offered-not-written price, the reported-not-corrected import
outlier, the reporting claim scrubber, the acknowledging clinical gate, the
recall that leaves the money alone, the assistant with no write tool.
**Suggested posture:** K as an independent claim, with the
divergence-conditioned justification field as its distinguishing limitation,
since that is the element an examiner will not find in approval-workflow prior
art.

**Thread 4: a fact the system can determine is never asked for, and a fact that
happens twice is never stored once.** Inventions I and P together. Members: the
derived progress display, the four derived supply facts, the claim event log,
the staff transfer row, the price movement row, the hold row, the document
supersession chain. **Suggested posture:** P as an independent claim on the
column-and-series duality with the repeated-transition limitation; I as a
dependent of it rather than as its own candidate.

Each thread also answers the eligibility question in the same way, which is
convenient for drafting: in every case the claimed effect is a change in **what
the system stores or returns**, not in what it shows. J changes the response
contract. Thread 2 changes what rows exist. K changes what state a scheduled
job may leave behind and what fields are required as a function of a computed
divergence. Thread 4 changes the schema.

---

## 22. Candid novelty assessment: read before drafting

Counsel should treat this as the applicant's own view of where the strength
lies. Filing broad claims over the weak items risks the whole application.
Movement against revision 1 is marked.

| # | Candidate | Assessment | Recommended posture |
|---|---|---|---|
| **J** | Provenance-bearing output instead of a composite score | **Strongest.** New. Eleven instances in independent subsystems. The claimable element is the deliberate *absence* of a scalar aggregate in the response contract, which makes thresholding structurally impossible rather than discouraged. Concrete and reducible to claim language. | Independent claim; absorb A, D, G and H properties as dependents |
| **A** | Trust-gated metric publication | **Strong**, as in revision 1, and better evidenced: eight instances, including one (the backup) that is not arithmetic at all. | Independent claim |
| **L** | Counter-manufactured preparation with derived regulatory class | **Strong.** New. Compounding software exists; a preparation that becomes an inventory item carrying a schedule computed as the maximum of its constituents, gating its own manufacture and indexing its ingredient lots for recall, is specific. The form-and-route two-dimensional model deciding basis and sterility independently is a second defensible element. | Independent claim |
| **C** | Custody-state settlement | **Strong**, as in revision 1, now complete at the doorstep. The two-figure account that is never summed, till-side control suppression keyed on custody state, settlement through the identical tender primitive, dispatch gating on running liability, and the recipient's own signature held distinctly from the driver's claim about it. | Independent claim |
| **E** | Negative-space regulatory register | **Strong**, as in revision 1, and now generalised. | Independent claim, drafted on the expected set rather than on documents |
| **K** | Automation bounded at the irreversible act, with divergence-conditioned justification | **Strong.** New. Approval workflows are deep prior art; the specific combination of an unattended job that may materialise but not dispatch, plus a justification field whose requirement is computed from divergence between the operator's choice and the system's own optimum, is narrow and defensible. | Independent claim, drafted around the conditional justification |
| **M** | Cold-start capture at the point of custody | **Moderate to strong.** New. Just-in-time data capture is a known idea; triggering it from a rotation algorithm's own inability to satisfy a request from attributed stock, and thereby amortising an unbounded migration data-entry task across normal trade in demand order, is specific and has a clear technical effect. | Independent claim, drafted narrowly |
| **P** | Event series beside the status column | **Moderate to strong.** New as a claim; event sourcing and audit logs are extensive prior art. The defensible element is narrow and sharp: preservation of the *first* occurrence of a repeated transition kind, where a per-kind timestamp is overwritten, with the stated evidentiary consequence. | Independent claim, drafted on the repeated-transition limitation only |
| **N** | Asymmetric scan delegation | **Moderate.** New. Phone-as-scanner exists commercially. The claimable element is the asymmetry: a pairing-scoped credential sufficient to write one symbol into one queue and insufficient to read any record, with resolution occurring only in the authenticated session and the operational context selecting the namespace. | Independent claim, drafted narrowly on the credential asymmetry |
| **O** | Honest distance from noisy fixes | **Moderate.** New. GPS filtering is mature prior art and the upper speed bound is standard. The element to search hardest against is the lower bound being the fix's own reported accuracy rather than a constant, combined with per-hop summation instead of track smoothing. | Independent claim if the search is clean; otherwise dependent |
| **F** | Verification harness, now including reconciliation against the displaced system | **Moderate**, as in revision 1, with one new and better element. Static analysis and linting are extensive prior art. The cross-boundary reachability checks and the bidirectional self-test requirement may be claimable as a method; **the migration oracle is the stronger new element** and may deserve its own claim. | Independent claim drafted narrowly; consider a separate claim for the migration oracle |
| **B** | Single-rule, triple-invocation adjudication | **Moderate**, as in revision 1. One rule serving quote, charge and reconciliation is natural once stated. The executable parity verification remains the defensible element, and the third invocation strengthens the cluster commercially more than legally. | Independent claim, narrowed to the verification |
| **D** | Shorthand expansion, never printed, with collision refusal on migration | **Upgraded from revision 1's moderate.** Expansion is likely prior art and should not be claimed alone. **The collision refusal is the new and defensible element**: detecting the subset of an incoming vocabulary that collides semantically with the resident vocabulary, where the collision is invisible in the output, and withholding exactly that subset. | Dependent claims on expansion; **independent claim on the collision refusal** |
| **H** | Non-blocking clinical gating with acknowledgement | **Moderate to weak**, as in revision 1. Clinical decision support with override capture is well established. Now partly absorbed by J (coverage disclosure) and K (the bound). | Dependent claim |
| **Q** | Interface atlas wayfinding | **Weak and getting weaker.** New, in a crowded and fast-moving field. The generated atlas as grounding source and the structured frame that activates a live control are the only narrowly claimable elements. | Describe; claim only the atlas grounding, if at all |
| **G** | Fiscal chain | **Weak**, as in revision 1. Hash-chained receipt registers are prior art and much of the design is mandated by the revenue authority's specification. | Describe; do not claim independently |
| **I** | Derived progress state | **Weak alone**, as in revision 1, but no longer alone. | Dependent claim under P |
| | Automatic tenant scoping by ORM session interception | Likely prior art. Row-level security and session events are standard. | Describe only |
| | Over-the-air JavaScript bundle gated on exact runtime version | New since revision 1 and almost certainly prior art: it is an implementation of a published update protocol. The exact-match runtime gate is a safety property, not an invention. | Describe only |

---

## 23. Cautions

**Public disclosure has begun, and the dates matter.** This is the one
time-critical item in this file, and revision 1 did not contain it.

| What became public | When |
|---|---|
| Public landing site describing the system | 11 August 2026 |
| Publicly downloadable Windows installer of the working software | 26 August 2026 |
| Demonstration tenant with working data, opened to real prospects | 7 September 2026 |

The installer has been continuously downloadable since 26 August 2026 and has
been updated repeatedly since, most recently on 8 October 2026. Several of the
inventions above are exercised by anybody who installs it. The demonstration
tenant is shared with real commercial prospects and its behaviour is
observable. The source repository is private, and that is not the relevant
question: the question is whether the *mechanism* is discoverable from the
product as distributed, and for Inventions A, C, D, E, H, I, J, L, M, N and P it
substantially is.

Counsel should establish the earliest disclosure date that matters in each
target jurisdiction and advise on grace periods where any exist, before the
drafting work in section 22 is scheduled. This is noted as a fact about the
deployment, not as legal analysis, and the applicant has not formed a view on
its consequences.

**Jurisdictional coupling.** Several inventions are described against
Zimbabwean regulation (MCAZ licensing, ZIMRA fiscalisation, medical-aid
shortfall practice, local dispensing shorthand). Claims should be drafted at the
level of the mechanism, saying "an expected document set for a jurisdiction" or
"a statutory receipt register", so that protection is not confined to one
country's rules. This caution is unchanged from revision 1 and now covers more
ground: Invention L's schedule derivation is expressed against a national
scheduling system, Invention M against a national expiry-labelling practice, and
Invention D's dictionary against Southern African dispensing usage specifically.

**Software-patent eligibility.** In several jurisdictions a claim must recite a
technical effect beyond automating a business method. The strongest technical
framings available are:

- **J**: the response contract of a computation omits any scalar aggregate of
  the features that produced the result, so a consumer cannot threshold.
- **A**: a change in the response contract of a computation, not merely its
  presentation.
- **C**: a state machine over value custody with control-surface suppression
  derived from that state.
- **E**: evaluation against a declared expected set producing a distinct verdict
  for absence.
- **L**: derivation of a regulatory classification over a constituent graph,
  gating manufacture and propagating into an inventory item's recall index.
- **M**: demand-driven acquisition of an attribute required by an algorithm,
  triggered by that algorithm's own failure to satisfy a request.
- **N**: a credential asymmetry in which a sensor may write one symbol and read
  nothing.
- **P**: two independent authoritative records over one entity, where neither is
  reconstructible from the other.
- **F**: analysis across a client and server boundary detecting unreachable
  capability; and the migration oracle, which detects a self-consistent
  arithmetic error.

Counsel should foreground those framings.

**A new caution on scope.** This revision contains 17 candidates. Revision 1
contained 9 and already warned that filing broadly over the weak ones risks the
application. That risk is now larger, not smaller. If the budget supports four
independent claims rather than eleven, the applicant's own preference is **J, L,
C and K**, in that order: J because it is the mechanism the whole system is
built on, L because it is the most concretely technical and the least likely to
be anticipated, C because it was already strong and is now complete, and K
because its distinguishing limitation is unusual enough to survive examination.

---

## 24. Enablement material available

- **Complete source**: approximately 108,000 lines of application server code
  and 106,000 lines of client code; 125 entities; 657 endpoints; 118 client
  screens; a 2,238 line idempotent migration module of 32 steps.
- **264 executable verification checks**, 77 of which carry a mode that
  reproduces the original defect in the running system in order to demonstrate
  that the check still detects it. These are the clearest enablement material in
  the file: each is a working demonstration of the problem the corresponding
  mechanism solves.
- **902 commits**, each with a written rationale recording the alternative
  considered and rejected. This is useful evidence of non-obviousness precisely
  where an obvious approach was tried and found wrong, and there are several such
  records: the pricing service whose arithmetically correct patient portion was
  the wrong number; the flex layout that wrapped back to the position it was
  meant to fix; the three single forms that turned out to be one form and three
  routes; the colour-blind adjacency between a pack cost and a unit quantity that
  read as correct in fifteen places.
- **A displacement register** naming the incumbent system, version, and 30
  functions with a candid state for each. Where RX5000 deliberately diverges
  from the incumbent, the register says so and says why, which is direct evidence
  that the divergence was a decision rather than an omission. The five refused
  shorthand codes of Invention D are the sharpest instance: the incumbent's
  behaviour was examined across 322 codes, 288 of which were reproduced, 5
  refused as semantic collisions, 28 withheld as illegible in the source
  photographs rather than guessed at, and 1 excluded on separate grounds, with
  the reason recorded against each.
- **The client's own data, and the client's own system's own totals**, retained
  and used as the oracle described in section 9. This is available only while the
  displacement is in progress.

---

## 25. What is deliberately not claimed

Recorded so that counsel does not spend examination defending it, and so the
applicant's own view of the boundary is on the file.

- Multi-tenancy by ORM session interception. Standard.
- Hash-chained receipt registers as such. Prior art and largely mandated.
- Over-the-air JavaScript bundle delivery. An implementation of a published
  protocol.
- Duplicate patient detection by ranked normalised rules. Record linkage is
  mature and this is a competent application of it, not an advance.
- A four-digit code carried out of band from a signed link, which is the portal
  authentication mechanism. The reasoning is good, being that a signed link
  answers forgery and not forwarding, and forwarding is what actually happens
  when a quotation request lands in a shared sales inbox or a patient's message
  is read out by a relative. The mechanism is nonetheless ordinary
  second-factor practice.
- Barcode pairing of a handset to a workstation, considered apart from the
  credential asymmetry of Invention N. The pairing is ordinary; the asymmetry is
  not.
- The document layouts, including the redesigned claim form. These are design
  work, and are mentioned only because the reasoning behind them is recorded and
  may be useful colour in the specification.
- The desktop shell's signed update channel. The signing key is held outside the
  repository, deliberately and permanently, because whoever holds it can hand
  every till in the country a program of their choosing. That is an operational
  control worth describing in the specification as evidence of the care taken
  over the distribution path; it is not an invention.

---

*Prepared 8 October 2026. All figures in this document were measured against
the repository on that date and are reproducible from it. Figures attributed to
the client's own system are taken from their own exported files and their own
computed totals, and are quoted to the precision those files carry.*
