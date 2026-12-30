# 1.8.245

One change, on the creditors side. Everything in 1.8.244 is still in this
release and is listed there.

## Working out which payment settled which invoices

Paying one invoice you have in front of you was already handled: the payment
is recorded against it and both are settled.

What had nowhere to go was the ordinary case — a round figure paid on
account, the supplier's statement arriving a fortnight later, and somebody
sitting down to work out what it covered. There was no way to say so, so
those payments stayed **on account** for ever and the invoices they had
actually settled stayed outstanding.

A supplier's record now has a **Reconcile** section. Choose a payment, put
amounts against the invoices it covered, and save. **All of it** fills a line
to whichever is smaller — what is left on that invoice, or what is left of
the payment.

Three things it will not let you do, each with the figures in the sentence:
put more against an invoice than the invoice is for, place more than was
paid, or touch another supplier's invoice.

**It can be corrected.** Reconciling is something people get wrong once
before getting it right, so changing a payment replaces what was there
rather than adding to it — what is on the screen is what is stored. An
invoice a payment already covers stays on the list even once it is settled,
because that is where you would go to take money back off it.

## Drafting an invoice

An invoice can be saved as a **draft** while the delivery is still being
checked against it. A draft is not a debt: it stays out of the creditors
ageing, is not matched against the order, and cannot be paid until it is
confirmed. Confirming it makes it all three.
