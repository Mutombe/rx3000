# 1.8.230

## What a drawer should hold is for whoever checks it

The Cash Office screen opened with a row of tiles — **opening float, cash
takings, mobile money, card, medical aid, transactions** — and directly
underneath them sat the box the operator types their count into.

Float plus cash takings **is** what the drawer should hold. So the answer was
in the largest type on the page, six inches above the question.

Those tiles, and the two money tables below the count, are now shown only to
whoever holds **`cash.reconcile`** — admin, manager and accountant, the people
who *check* a drawer. Everyone else still holds `cash.count` and still does
the counting, which is the whole job: the drawer, the notes and coins, the
slip and the history are all unchanged.

**The figures are withheld by the server, not merely hidden by the screen.**
`/shifts/{id}/takings` is refused without the capability, and the money totals
on the open shift come back blank. Hiding tiles while the endpoint went on
answering would have been, in the words already written into the cash-up
screen, *"an honour system with extra steps"*.

A till is still told its drawer is **open** — that is how it decides whether
it may take money, and a refusal there would read as a closed till.
