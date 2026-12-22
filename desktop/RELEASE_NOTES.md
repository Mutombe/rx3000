# 1.8.238

## A delivery label is one sticker

A delivery label came off the roll in two pieces. The patient's name, their
address and their telephone number printed on one sticker; the script number,
the time and the dispenser printed on the next. A driver sticks **one** of
those on a bag.

Nothing was broken, which is why nobody caught it. The label was built as
seventeen lines of text, the roll that pharmacy runs holds nine, and the
drawing split them across two stickers — correctly, quietly, and uselessly.
Neither half was wrong on its own. There was simply no number passed between
them, so the part that decides what a label says had no idea how much room it
had.

It is told now, and it builds to fit. Four things are never left off, because
without any one of them the label has failed at the gate:

> who it is for · where it goes · their telephone number · which bag this is

Everything else is offered in order and left off when the sticker is small:
the rule under the address, how many items and when it was made up, who it is
from, the sender's telephone number, who made it up, the sender's street. A
label with no room for the return address is a worse label. A label whose
address is still in the printer is not a label.

Checked on five roll sizes from 38×25mm to 80×50mm, with a short name and a
long one. One sticker on every one of them.

## The first letter of every line was being cut off

Visible on the same photograph: `Script` printed as `cript`, `DELIVERY` as
`ELIVERY`, and the patient's own name missing its first letter.

The white margin round a label was one millimetre, described in the code as
"the smallest margin that survives without eating a character column". It did
not survive. A die-cut roll is a millimetre or two out on its own, so a
one-millimetre margin absorbs none of it. It is two and a half now, which
costs nothing a reader notices — the type is sized from the drawable width,
so a wider margin makes the characters very slightly smaller rather than
pushing any of them off the edge.

This applies to **every** sticker drawn as a picture, not only the delivery
label.

## Addresses stop printing punctuation where the facts are missing

A live label read:

```
16113 MBIZO KWEKWE, , , ,
0000
```

Four empty fields printed as four commas, and a postal code of `0000`, which
is how the previous system recorded having none. **17,660 of this pharmacy's
108,637 patient addresses** carry that shape, because the export joined its
address columns together whether or not they held anything.

Empty fields and placeholder codes are dropped from the label. A real postal
code is kept — only a run of zeroes is treated as nothing. The patient's
record is not touched: `0000` is what their old system actually holds, and
the next import would put it back.

## Every delivery label now says where it came from

The label has accepted a return address since it was written and neither
screen ever passed one, so the block was unreachable and every delivery label
this product has printed went out with no sender on it. A bag found in a taxi
had nothing on it to return it to.

The pharmacy's name and telephone number now print on the label, on one line
where they fit, with the street under them when there is room. The reprint
button carries the same thing, so a replacement sticker says no less than the
one it replaces.

## Small print that reads like small print

`1 item(s)` now reads `1 item` or `3 items`. The time has lost its seconds
and the comma a locale puts before it: `22/12/2026, 14:28:28` is a precision
nobody has ever needed about a bag, on a line that is short of characters.
