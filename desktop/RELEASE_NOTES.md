# What changed

**This release repairs faults introduced in 1.8.218. If you are on 1.8.218,
install this one.**

## Labels are no longer doubled

A label came off the roll reading

> TAKE **TAKE TAKE** 10ML (TWO MEDICINE SPOONS) **(TWO MEDICINE SPOONS)** BY
> MOUTH THREE TIMES A DAY

on a bottle a patient took home.

The directions were being put through the abbreviation book again every time
a script was saved or corrected. Your own `10ml` expands to "take 10ml (two
medicine spoons)" — the expansion contains the thing that triggers it — so
each pass added another "TAKE" and another bracket. Twelve of your codes do
that, so it affected every liquid.

Directions are now expanded once, when somebody actually types them.

## And a label says the strength once

**PROCEDYL LINCTUS 100ML 100ML** is now **PROCEDYL LINCTUS 100ML**. The
strength is only added where the name does not already carry it — which, in
your catalogue, is 7,110 products that do.

## One medicine no longer becomes two

A script written at the counter was getting a second copy of every line, so
one medicine typed was claimed twice and a $1.00 script went out as $2.00.
Introduced in 1.8.218 and fixed at both ends.

## A held claim no longer says TEST

A claim held at the counter was never sent, so nothing ever corrected the
"this was a rehearsal" default and the result page printed **TEST** over a
live claim. It now says which estate it was raised on.

## A dependant says what their medical aid said

Asking about a dependant returned a bare **T** where the aid had said
**TERMINATED**, and a beneficiary nobody had asked about yet showed nothing
at all — which looked exactly like a failed lookup. Those now read
"terminated" and "not asked yet".

## Also

- **Download Claim Form** replaces "Print claim", and downloads.
- The **Not dispensed** dialog is laid out properly, counts the shelf by
  medicine, and offers the reasons as one tap.
- **Reverse** on a sale in the till register, with the code and a reason.
- Toasts and the dispensing chip are square on the edge they rise from.
