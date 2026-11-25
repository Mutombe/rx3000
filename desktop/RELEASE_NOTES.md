# A search box is as wide as the bar it sits in

## Read this one first

**Focus a search and the highlight now covers the whole box.** Reported from
the counter: *"when i put my focus on the search field the search field focus
is not as wide as the search field itself ... i think its happening in many
many areas in the app, fix them all"*. It was happening everywhere, and it was
one cause in three shapes.

Inside those bordered filter bars a control gives up its own border, because
the bar is drawing one — so the box you see is the **bar**, end to end. The
field inside it was capped at 46rem. The ring is drawn on the field. On
Dispensing history that put a 736px highlight inside a 1,200px box and left
198px of bar lighting up as nothing.

- **Every search in a filter bar now runs to the next control in the bar.** No
  cap. A search standing on its own, with its own border, keeps the cap — there
  it is the box, and running the full width of a wide monitor is its own kind
  of wrong.
- **The products search was the worst of them**, and for three reasons at
  once. Its scan box is built differently from a plain search field, and every
  rule for these bars named the plain one — so it kept its own border *inside*
  the bar's border (three sides of it), it got **no focus ring at all** while
  the field nested inside it ringed at 180px, and it never grew: 211px of
  control at the left end of a 1,200px bar. It is now 691px, borderless like
  everything else in the bar, with one ring, on the box.
- Also fixed: a search in a bar holding **one other thing** — a count, a
  period picker — used to stop short of it. It reaches it now.

Nothing changed about what any search searches.

# The dispensing history has room for its buttons

**The Collected column has gone.** *"i dont think the [Collected] column is
neccesary, its actually better to make sure the 3 buttons at the right end are
visible and not sunk, like how the link button is sunk in its left."*

Both halves of that were one problem. The table was over-subscribed at ten
columns, and the column that lost its last pixels was the one holding the
controls. Worse, the width rules for a column of buttons **count the buttons**
— and they count side-by-side icons only, so the three-dots menu, which is
wrapped differently, was not counted. A cell holding three controls was given
the width of two: 112px for 114px of buttons. Because that cell packs its
contents to the right, the overflow left by the **left** edge — the dots
clipped against the table's border and the link glyph pushed flush against the
cell wall, which is the "sunk" that was reported. Nothing was scrollable and
nothing was cut off at the right, which is why it was invisible to every
earlier check.

**A row menu counts as a control now, everywhere in the product** — not just
on this screen. The dispensing history's action column went from 72px to
152px, and the three buttons sit as a group at the right end with air around
them.

**What went with the Collected column:** the collection date, who took it,
whether they signed, and the patient's star rating, as a column you could read
down. All five are still on the dispensing's own page, one click along the
row. The **Collected later** view and the **Not collected** tick still filter
on exactly this, and the CSV export still carries *Collected* and *Collected
by*. What is genuinely gone is seeing it without asking.

# The labels wait for the pharmacist now

## Read this one first

**Nothing prints at Finish any more.** The dispensing labels are made and
held, and the result carries **Print labels** at the far end of its row.
Press it and they go to the roll.

**Why.** A claim that succeeds and is then reversed by hand — a membership
number to correct, a patient who changes their mind, a line the funder paid
for that turns out to be out of stock — had already spent the stickers.
Nothing checked at Finish could see that coming: the system only held them
back when the claim had *already* failed, and most wasted rolls are not that
case. Every label is early until the box actually goes out, and the only
person who knows when that is, is the one holding it.

**Nothing goes out bare.** This is the one risk in holding them, so it is
said in four places:

- the result shows **Labels are waiting — print them**;
- the button on both results reads **Print labels** and is marked while they
  are waiting, then goes back to being the ordinary reprint afterwards;
- **clearing the result warns** — New script, or Clear on either result panel
  — and points at *Print menu → Re-print dispensing label*;
- **a till with no label printer set keeps the notice.** The labels did not
  come out, so they are still waiting, and the prompt stays up instead of
  disappearing as if they had printed.

Switch Labels off at Finish and nothing waits and nothing nags — the tile
says *Waits on the result for Print labels* when it is on, and the dialog's
summary line no longer promises labels print always, because they do not.

**A reversal clears it silently**, which is the whole point: the script comes
back on the console, the stickers were never spent, and there is nothing left
to print.

Everything else is unchanged — the labels themselves, which printer they go
to, the barcode along the bottom, the receipt, the claim copy, the price and
delivery labels. Those five still print the moment the dispensing comes back.

# An account has its own page, with everything it has ever done on it

## Read this one first

**Every credit account now opens as a page of its own**, at *Credit accounts →
Open*, instead of a statement dialog over the list. The dialog could show what
was owed and nothing else.

On it:

- **what is owed now**, what is **past their terms**, and anything **paid in
  advance** the pharmacy is holding;
- **how old the debt is**, in the five ageing bands;
- **what is still outstanding**, bill by bill;
- and the new one — **the credit history**: every bill ever charged to the
  account and every payment ever taken against it, newest first.

**The history is the part a statement cannot give you.** A statement is what
is *outstanding*, so every bill drops off it the moment it is settled — which
is right for a document you post to a hospital, and useless for deciding
whether to let them run another month. A payer who has settled everything for
two years had a statement of nothing at all. The history shows those bills,
marked **settled**, beside the ones still owed.

**There is no running balance down the column, deliberately.** A bill charged
to an account can be settled at the till rather than against the account, so a
figure carried down the history would disagree with the balance at the top of
the page — and nobody would know which one to believe. Each line says only
what is true of it: a charge says what it was and how much of it is still
owed; a payment says what it cleared and whether any of it is being held.

Print statement, Download PDF and Take a payment are all on the page.

## Till operators can see the accounts

**The accounts screen was open to administrators, managers and accountants
only.** The person who is actually handed a cheque against a hospital's
account — at a till — could not see the accounts at all.

It now opens for **anyone who may put a sale on an account**, which is every
till operator. They can read the list, open an account, see its history and
**take a payment** against it, because taking the money is what they are
standing there to do.

**Opening, editing and closing an account is unchanged.** That commits the
pharmacy to credit it may never get back, and it stays with administrators and
managers. Those buttons are simply not drawn for anybody else now — before,
the server refused and the screen offered them anyway, which reads as a broken
system rather than as a no.

## The accounts list can be searched and filtered

Ninety-nine accounts were one table with a single tick box over it.

- **Search** by name, account number, holder, contact, phone, email or address;
- **Standing**: over the limit · past their terms · owing within terms ·
  nothing owed;
- **Closed ones too**, as a toggle beside them, and **Clear** clears all of it.

The count beside the filters says *12 of 99* so it is never a mystery why a
hospital is missing, and an empty table under a filter says **None match
this** rather than "No accounts yet", which was a lie about the pharmacy.

**And the owed column has air in it.** The amount and its age were welded
together — `$35.50` with `120 days old` directly beneath, the coloured dot
pressed into the digits. They now read on one line: **$35.50 · 120 days old**.

## The dispensary performance screen takes days and a dispenser

**Who dispensed it** could only ever answer for the whole calendar month. It
now takes **its own dates** and **one dispenser**:

- any stretch of days, which opens on the month and follows it until you move
  it;
- a **Dispenser** picker listing everybody who worked those days — a name
  missing from it is itself the answer to "did she dispense anything last
  week";
- **Back to <month>** puts both back.

**Share stays the share of everybody.** Asking about one dispenser says what
portion of the dispensary's work over those days was theirs — not 100%, which
is what the obvious way of building this would have said, and it would have
looked perfectly reasonable.

The rest of the screen is still the month, on purpose: its charts set this
month against the three before it and divide each by its own calendar days,
and eleven days have no month to be compared with. The **By dispenser** export
is still the whole month and everybody, and its tooltip now says so.

## The label button moved to the far end of the result

**Asked for because of wasted stationery.** On the dispensing result, *Labels*
was the **first** button in the row — so the one act that spends a roll sat in
front of *Not dispensed*, which is the act that makes it waste. It is now the
**last** button, with the withdrawal passed on the way to it.

**The claim result now offers it too**, in the same place, at the far end past
*Reverse claim*. It had no label button at all — only a bare printer icon up
in the result's sentence, nowhere near where a dispenser's hand has been for
the whole script.

**And it is now the button the roll waits for** — see the top of these notes.
When this shipped it was only a move: the labels had already printed at
Finish and the button was a reprint. They are held now, so the button at the
far end of the row is the one that spends the stickers, and the withdrawal is
passed on the way to it.

## Fixed

**An account with a balance brought over from the old system would have
broken its own history page.** The bills carry a timestamp and the carried
balance carries the date the old system aged it from, and the two cannot be
sorted against each other — which on this estate is most accounts. Found by
the guard before it shipped; the history is ordered on the dates themselves
now, with the carried balance as the oldest thing on the page.
