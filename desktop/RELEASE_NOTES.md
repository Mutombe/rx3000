# 1.8.253

Every filter rail in the product now reads the same way, screens can be
pinned to the top of the sidebar, and the assistant can be dragged out of
the way.

## One filter rail, and this time everywhere

The last release fixed five rails by hand. There are **fifty-six**, and
fifty of them still huddled their controls into the left third of a box as
wide as the card. Reported, fairly: "i'm seeing it everywhere from the
controlled register's top bar, dispensary perfomance top fillter, cashbook
filter, i'm crying out loud, please fix it everywhere".

It is one rule now rather than fifty edits, which is also what stops the
fifty-first being written wrong:

- **What is being chosen sits left, what is done with it sits right.** The
  trailing run of actions moves to the far end — Refresh and Export travel
  together rather than Export leaving Refresh behind. A rail that already
  ended in a search box or a record count is untouched; those were already
  using their width.
- **Every segment is the same height.** They were not: measured across five
  rails, a dropdown stood 40 pixels, a tick box 19 and the word naming a
  date range 17, so the hairlines between them started and stopped at
  different places and the rail did not read as one instrument. Asked for
  as "the dispensay perfomance filters are not design well, they dont have
  the same height".

## Pin a screen to the top of the sidebar

There was already a **Most used** group that lifts what you keep opening,
without being asked. That is a habit. A pin is a decision, and the two come
apart exactly where it matters: the locum covering Saturday opens Dispensary
forty times and Stock Take once, and Stock Take is what they are there to
finish.

Hover any screen in the rail and press the pin. **Pinned** sits above
**Most used**, in the order you pinned things, and it belongs to you alone —
not to the branch, not to the pharmacy, and not to whoever shares the till.

## The assistant moves

Drag the RX-Assistant dock by its header and put it wherever the thing you
are reading is not. Double-click the header to send it back to the corner.
It stays where you left it, it cannot be dragged off the edge, and it keeps
its corner when the window is resized — a panel remembered at a desktop's
coordinates would be off-screen on a laptop.

## The console's head sits on one line

The script number and its date were a two-line stack beside a row of
full-height buttons, so nothing in the head shared a centre with anything
else. The number is bigger, the date is a soft chip beside it rather than a
second line of grey under it, and the number, the chip, the copy mark and
the buttons at the far end all sit on one centre line.
