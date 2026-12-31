# 1.8.246

Two things: altering a script now works properly, and this build fixes the
reason tills stopped receiving updates.

## Tills can check for updates again

Every till had the update address built into it, and that address belonged
to the hosting account the system moved off in December. When that account
closed, every till reported **"This till cannot check for updates"** and no
release could reach it.

The address is now **rx5000.com**, which is ours. A change of hosting will
never cut the tills off again.

**This one build has to be installed by hand**, because a till that cannot
check for updates cannot fetch the fix for not being able to check for
updates. Download it from rx5000.com and run it once. After that, updates
arrive on their own as they always did.

## Altering a script

Correcting a script that had already been dispensed — the usual reason to
correct one — did not work, and the ways it failed all came from the same
place: a correction could only ever be **one line at a time**, and a script
that had handed medicine over was refused outright.

### A whole script is corrected in one go

Change the quantity on one line, the directions on another, swap a third and
take a fourth off — then press **Correct it** once and enter one code. It all
goes on together, or none of it does.

Before, each line needed its own code, and an edit saved on one line was
silently thrown away the moment another line was clicked.

### You can see what you have changed before you send it

Each line shows what it will become — the new quantity, the new price, the
medicine coming in with the old one struck through beside it — and is marked
**changed** until the correction is made. A line marked to come off is struck
through and marked **coming off**.

Nothing is written until **Correct it**. The bin marks a line and un-marks
it, so a line taken off by mistake is put back by pressing it again.

### A line that has been dispensed can still be corrected

All of it: the medicine, the quantity upwards, the directions, the days, the
diagnosis. The shelf is put right both ways when the medicine changes, the
receipt is corrected to name what actually left, and where a medical aid is
holding a claim that is no longer true, the screen offers to amend it.

**A dispensed line can now be taken off**, and taking it off undoes what it
did: what went out goes back on the shelf as its own stock movement, an
unpaid bill is worked out again from the lines left on it, and a promise of
stock to the patient is cancelled with the reason.

Two things are still refused, and each says what to do instead: a quantity
below what has already gone out, and a line on a bill somebody has already
**paid** — credit that line at the till first.

### Correcting from the dispensary console

A script opened through **Alter → Open in the console** keeps its own number.
It used to be copied onto a brand new script, and when the medicines were
ones already dispensed it refused altogether with *"...have already been
dispensed, so nothing was dispensed now."*

Pressing Finish on a correction no longer hands the medicine over a second
time. Where there is nothing left to give, the button reads **Write the
correction** and says so afterwards instead of reporting a dispensing that
did not happen.

### Smaller things on the same screen

- **Correct it** is never greyed out. If the reason is missing it takes you
  to the field instead of leaving you to work out what is wrong.
- The reason sits at the foot of the panel and stays in view; the lines
  scroll behind it. On a script with four lines it used to be off the bottom
  of the dialog entirely.
- Lines that have been dispensed are marked **N dispensed**. They always
  should have been; the figure was never sent to the screen.
- The bar across the bottom of the console fits on one line again.
