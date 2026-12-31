# 1.8.249

A branch transfer is now picked from a list that shows the stock, a branch
can ask another branch for stock instead of only sending it, and a
controlled drug that changes branch finally appears in the register at both
ends.

## The transfer search shows the shelf, not a shortlist

Picking a medicine for a transfer note showed **eight results and said
nothing about the rest**. In a catalogue this size, *amo* matches 248
medicines, *met* 271 and *vit* 309 — so the eight on screen looked like the
whole answer, and a pharmacist reasonably concluded the note could only hold
a few items.

- **Fifty results**, with the count above them: *23 matches*, or *more than
  50 match — type a little more*. Nothing matching now says so in words
  rather than leaving an empty box.
- **Packs and units on every row**, counted at the branch the stock is
  leaving — not wherever you happen to be standing. 309 units of a medicine
  held sixty to a pack reads **5 packs and 9 units**.
- **A medicine with no recorded pack size says *single units*** instead of
  printing a number nobody entered. Most of the catalogue has no pack size,
  so this is the common case and it now says so plainly.
- **A tick on every row, and a + on every row.** Tick as many as you like
  and press **Add to the note**; the tally sits at the foot of the screen. A
  medicine already on the note says *on the note* in place of its +.
- **Ticking adds nothing on its own.** The note changes when you press Add,
  and not before.

## Ask another branch for stock

The system could already receive a stock request, notify the branch holding
the stock, and let that branch agree to all of it or only the lines it can
spare. **No screen could raise one.** The page chose between sending and
asking by testing whether you may transfer stock — which every role may,
cashiers included — so the asking half was unreachable in every account.

- **What this note is** sits at the top: *I am sending stock* or *I am asking
  for stock*. The two ends swap over when you change it, and asking fixes
  **your** branch as the one the stock is coming to, which is what a request
  has always required.
- **Agree to the whole request, or to part of it.** The branch being asked
  can cut a line down or drop it; the note records what was not sent — *Not
  sent: ENALAPRIL: 12 of 46; FUROSEMIDE: none of 60* — and the rest becomes
  an ordinary transfer.
- **A transfer remembers it was asked for.** The feed shows *Asked for by
  Chinamano, and agreed here* under a note that began as a request. The
  system has always recorded this; no screen showed it.
- **A request for stock a branch does not hold is refused in words**, naming
  what they actually have.

## A controlled drug that leaves the building is in the register

Every other movement of a schedule 5 or 6 medicine writes a line in the
dangerous drugs register — a dispensing, a delivery, an adjustment, a
write-off, a return. **A branch transfer wrote none.** Across the live data
that is **133 movements of controlled products between branches, 100,349
units, May 2025 to December 2026, with not one register line to show for
them.**

- **Both ends are written now.** The sending branch gets a line out when the
  stock is despatched, the receiving branch a line in when it is received —
  for what actually arrived, not what was sent, so a short delivery reads
  short.
- **Each line is booked to its own shop**, so a register read at Chinamano
  shows Chinamano's movements and nothing else.
- **The reference names the other branch**: *IBT-20261231-0006/1 to MAIN*.

This covers movements from this release onward. The 133 earlier transfers
are not written back.

## The register reads like a register

- **The back arrow is first and far left**, then the medicine and what is on
  hand, then the dates. It sat in the middle of the row.
- **A transfer line stands out** — tinted, with a coloured edge and a badge
  reading *to a branch* or *from a branch*. A delivery and a return are
  marked as coming in; a dispensing as going out.
- **The reference column is wide enough for the reference**, so an invoice
  number, or a transfer number with the branch on the end, is readable whole
  instead of trailing off.

**Taken away:** the Substance column, on the page for a single drug. That
table only ever opens on one medicine, so the column repeated that
medicine's own heading on every row while squeezing the reference beside it.
The exported register still carries it.

## Recording a till expense

The Till Expenses page had no visible way to record an expense. Everything
needed was already built — the act was buried inside the Petty cash card,
under the words **Record a movement**, on a page headed Till Expenses.

**Record an expense** is now the page's own button, top right, where every
other page keeps its primary act. Pressing it opens the form and the button
becomes Close. The duplicate inside the card is gone.
