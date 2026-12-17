# 1.8.227

## Branch transfers count in packs and units

Asked from the counter: *"the quantity to be transferred is not a whole pack
but a few loose units — say 0.5 packs, 15 tablets out of a standard pack of
30. We are unable to capture fractionated decimals."*

**No decimal is needed, and one would be worse than the problem.** A transfer
quantity is dispensable units, so fifteen tablets out of a pack of thirty is
**15** — which is more exact than "0.5", because it does not depend on the
reader knowing the pack size. Of 2,806 transfer lines on products that come
in packs, 102 already carry part-packs and every one of them went through.

What was missing was the arithmetic. Two packs of twenty and two loose is
forty-two, and nobody should be working that out in their head — nor writing
it as "2.2", which on a pack of 30 would mean 66 rather than 62, and on a
pack of 100 would mean something else again.

**So both transfer screens now take packs and units in their own columns.**

- **Sending**: Packs, Units, Total. Type 2 and 2 against a pack of 20 and the
  Total reads 42, which is the figure that moves.
- **Receiving**: Pack size, Sent, Packs, Units, Counted. "Same as sent" fills
  the boxes the way the shelf reads them, so a hand count and the expected
  figure are compared like with like. A line that disagrees still tints.
- A product that comes as single units shows a dash under Packs, and its
  figure sits under Units like every other row.

Underneath, nothing changed: what travels is units, exactly as before, so
every note, receipt and shelf figure reads as it always did.
