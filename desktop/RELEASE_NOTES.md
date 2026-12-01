# A child's claim no longer carries a fingerprint

## Why children's claims were being refused

Two claims for children were rejected on 30 November, and the funder's reply
said both of these things at once:

> Claim has been allowed without biometrics because the beneficiary is under
> 6 years old
>
> No match found for biometric

Which is the whole fault in two lines. The claim needed no fingerprint. It
carried one anyway, the fingerprint could not match, and the claim died on the
thing it did not need. USD 45.00 between them, after the medicine had gone out.

**It was ours, not the funder's.** The system already knew: the dispensing
dialog said *"A child under 6 is not enrolled, and the fund allow the claim as
it is"*, and no bypass was attached. But the claim itself never asked the
question. A print taken at the counter for any reason went onto it, and a print
on a claim is the funder's first mode — it overrides everything else.

A child under six cannot be enrolled with the medical aid at all, so there is
nothing in their records to match a print against. A print on a child's claim
is therefore not an unlucky refusal; it is a certain one.

The age rule is now asked in one place and read by all three — the sentence on
the screen, the bypass, and the claim that goes to the funder — so they cannot
disagree again.

## The "Who is collecting" dialog has been taken out

It asked for the dependant code of whoever came instead of the patient, checked
the name with the fund, and took that person's fingerprint.

It could not work, and it was the button that took the print on both of the
children's claims. The medical aid matches a fingerprint against **the person
the claim is for**, not against whoever gave it — so a brother verified
perfectly under his own code still signs his sister's claim as his sister, and
is refused. The funder's own platform has no such feature either.

**What a counter does now is simpler and is what the platform does.** Whoever is
at the counter puts a finger on the reader, it is matched against the patient
the claim is for, and **Going without a print** sits beside it on the funds that
accept a claim without one. Both of those were already on the screen.

What goes with it: the dependant code of the collector is no longer recorded on
the claim's trail. Nothing else changes — the card, the claim, the fund and the
money were never the collector's and never moved.

## A claim form can be taken away as a file

Every route to a medical aid claim form ended at a printer. Which is fine until
the printer is the problem — and the dot-matrix pad is the oldest machine in the
building. A shortfall found on a Saturday with the pad dead, a funder who asks
for the form by email, a till with no printer routed for claims at all: the
sheet was already built on the server, filled in, and there was no way to get
hold of it.

There is now a **download** beside every Claim form button, and a *Download the
claim form* entry in the dispensary's print menu and in the dispensing
register's row menu. It saves a PDF to the machine's Downloads folder and says
where it put it.

**It is always the whole drawn form** — boxes, captions and values, on A4 — and
deliberately so, whatever paper the pharmacy has set itself up for. The other
two things this form can be are not files anybody can use:

- the **overlay** is the figures alone on an empty page the size of the bought
  stationery. Away from that stationery it is a scatter of numbers with no
  captions, which reads as a corrupted form rather than as an overlay;
- the **dot-matrix version** is not a document at all. It is characters on one
  particular printer's grid, and a `.prn` file can be read, mailed or printed on
  exactly one machine — the machine whose being broken is why somebody pressed
  Download.

So what comes down opens on any computer, attaches to any mail, and prints on
any printer.

## Also in this release

- A ZiG payment says ZiG — on the till, on the receipt, in the sales history
  and on the sale's own page. The cash-up was never affected: a drawer has
  always reconciled per instrument and per currency.
- Looking at one branch no longer hides Head office from the sidebar, and the
  branch picker stays a picker.
- A forgotten till code is cleared from Head office and set again from Profile.
