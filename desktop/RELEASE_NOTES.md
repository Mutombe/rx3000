# The marks on the money, and a faster Complete Sale

## The till shows the logos of what it takes

"How is the patient paying?" offered four line drawings — a banknote, a card,
a phone, a first-aid kit. A cashier does not look for *the card one*. They look
for the mark printed on the thing in the customer's hand.

So the card button now carries **Visa, Mastercard and ZimSwitch**, and the
mobile button carries **EcoCash, Omari and InnBucks**. Choosing a wallet shows
each wallet's own mark rather than its name in text.

**Cash keeps its drawing**, deliberately — cash has no brand, and a made-up
mark for it would be the only invented thing on the screen. Medical aid keeps
its drawing too: the scheme is named in words on the line below, and there are
thirty-eight of them.

The marks sit on a white plate in both the light and the dark theme, because
that is where every one of these logos is designed to sit, and half of them are
dark ink that would disappear on a dark screen.

## Taking the money got about three seconds faster

Every statement the till sends to the database costs about a quarter of a
second, because the server and the database are not in the same place. A
one-line cash sale was sending **47 of them**. It now sends 36.

Four things were being asked twice, or asked at all when they need not have
been:

- The branch-freeze check read the user and then the branch, **on every single
  write the product makes**. It is now one question, and the answer is held for
  ten seconds — so a freeze put on or lifted at head office takes up to ten
  seconds to take effect.
- The receipt was assembled one lookup at a time **after the sale was already
  paid for**. It is now fetched in one.
- The trading period was read twice to answer one question.
- The chart of accounts was read, and offered a correction, **on every sale**.
  It is now done once when the server starts.

None of this changes a figure, a rule or a record. It is the same sale, with
the waiting taken out.
