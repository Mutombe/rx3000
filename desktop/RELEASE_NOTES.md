# 1.8.260

**Nothing square sits in a rounded corner, and the day's work is one rail.**

## The sharp corner inside the curved one

Reported three times, and the first two answers were half of it:

> "the inner border does not curve, it looks like its sharp corner and goes
> straight without curving and yet its in a border that curves, AND ITS
> HAPPENING IN A LOT OF COMPONENTS IN THE UI"

A filter rail is one bordered box with hairlines between its parts, rounded
at the corners. The earlier fix took the **borders** off the controls inside
it and left a comment in the stylesheet saying "nothing inside draws a corner
now, so there is nothing to disagree". That was true of borders and never
true of **grounds**, which is the half anybody actually sees — so the fault
came back wearing a different class name.

Swept across twenty screens: **nine places on five of them**, all one shape.
The word in front of a range — the one the arrow was on. The dim sentence at
the tail of a rail. The Export's button, which is deliberately filled blue
and was therefore a square blue block inside a rounded white frame. And every
quiet segment at either end, the moment a pointer lands on it and hover hands
it a ground.

The segments at either end now take the rail's own corner, less the hairline
and the padding they sit inside. A segment in the middle keeps its square
corners, which is right — those meet their neighbours' hairlines, not the
frame.

**Not by clipping the rail**, which is the one-line version and would be a
bug: these rails hold selects and date pickers whose panels open beyond the
rail, and a clipping ancestor would cut them off.

## The day's work, in one rail

Three things, all asked for:

1. **The seven figures are one horizontal row** on a desktop. They were four
   and three, and before that they were wrapped — which fills a short last
   row by *growing* what is on it, so the two rows did not even share
   columns. Measured now: seven tiles, 179px each, the same 191px pitch all
   the way across, and every one of them 85px tall.
2. **Both filter groups are on one row.** Which hours and which days are two
   halves of one narrowing and they now read as one line, 46px tall.
3. **The heading and the date line are gone.** "The day's work" and
   "Saturday, January 2" took a 62px row across the top of the card to repeat
   what the page head above already says, and they were what pushed the two
   filter groups apart. Which window is chosen is said by the chip that is
   pressed; which window was *applied* is said at the tail of the hours rail,
   and that one is the more honest of the two because it comes back from the
   server rather than from the control.

The column count is not written down as a number, because the tile count is
not fixed — the shortfalls tile and the dispensary/front-shop split come and
go with the day. Below the desktop it steps back to four, then two, then one,
and there the count *is* fixed so that the second row's columns line up under
the first row's.

## Guards

`qa/nothing-square-sits-in-a-rounded-corner.mjs` walks every rounded, painted
box on twenty screens, finds the children sitting hard against its inside
corners and asks whether they are as round there as their parent is. It looks
for a shape rather than a class, so a tenth place wearing a name nobody has
thought of yet is caught by the same walk.

It also counts something it cannot fix. CSS can select the first and last
**child** of a rail; it cannot select the child that happens to start or end a
**wrapped line**, so a rail on two rows has corner positions no rule can
reach. One rail does this. Rather than excuse it by name — it wrapped on one
measurement and not the next, which made the guard flap — the wrap is
detected on the page, those corners are set aside, and the number of wrapped
rails is asserted in its own right, because that is the fault underneath.
