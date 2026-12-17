# 1.8.223

**A stock take is opened over the shelves you are standing at.** Pressing
"Open a stock take" at Chinamano opened a count over CENTRAL AVENUE's shelves
and then could not show it to you, because the page reads back the counts for
the shop you are in and the count was not in one of them. From the counter
that is a button that does nothing, so it gets pressed again.

Seven counts were open at this pharmacy. All seven were on Central Avenue,
and every one of them had been opened by somebody working at Chinamano - two
of them twenty-nine seconds apart. The rule that is supposed to allow only
one open count per branch could not stop it either: it was looking for the
earlier one through the same shop-scoped view that was hiding it.

- **The count now opens where you are**, says which shop it is over, and is
  found again by the screen that opened it.
- **Only one per branch**, which is the point: two counts over the same
  shelves each record their own "expected" figure, and whichever is closed
  second posts differences against stock the first one already corrected.
- **Naming a shop you cannot see is refused**, because that count would be
  invisible to you from the moment it existed.
- **A count nobody has worked on can be thrown away.** Abandoning keeps the
  record, which is right when somebody spent an afternoon on it and wrong for
  one opened by mistake. A count with a single line on it still goes to
  Abandon; an untouched one is simply removed, so a list of counts nobody
  meant to open stops building up in front of the real one.

## Packs and units, where you are holding the box

The two fields for packs and loose have been in the adjustment dialog for a
while. They only appear once the system knows how many units are in a pack,
and **8,693 of this pharmacy's lines have never been told** - which is why
seven stocked lines in ten offered a single box.

- **The dialog now asks.** "Say how many are in a pack", answered at the
  shelf by whoever is holding it, and from that moment the line counts in
  boxes and loose like everything else.
- **It says what that does to the price first.** The price on file is what a
  whole pack sells for, so a pack of 30 on a line priced at 14.25 makes one
  tablet 0.475. That is the right arithmetic and it is still a price change,
  so it is shown before the button and limited to whoever may change prices.
- **152 lines could have been filled in automatically and deliberately were
  not.** Checked against what they really sold for, the answer goes both
  ways: one is priced per pack and sold per unit, where the correction helps;
  another is priced and sold per pack, where the same correction would
  quarter a real sale. 136 of them have never been sold at all. That is a
  judgement for a person with the box in their hand, not a sweep.

## Screens

- **Exports and printed reports carried the wrong branch** - fixed in the
  previous release and worth repeating, because the same fault was behind the
  stock take above: the shop you are looking at was not being sent with the
  request, and the system fell back to the business's own address, which at
  this group is the same street as one of the shops.
- **The sidebar lit up twice.** Opening Branch Transfers marked Branch
  Transfers *and* Branches as where you were. True of five screens, not one.
- **The branches table did not fit its card** - seven columns in the space
  for five - so it scrolled sideways and the buttons at the end of each row
  went off the edge. The code and the registration number now sit quietly
  under the branch name, where you read them once, rather than taking a
  column each.
- **Stock between branches** draws its heading, tabs and buttons at once and
  ghosts only the list, instead of one line of grey text where a page of
  notes is about to appear.

## Underneath

- **Making a branch the default cleared every other pharmacy's default.** No
  error was shown anywhere; the next thing to ask simply picked a shop nobody
  had chosen, and that choice decides where a stock take is opened and whose
  address heads a document. Your own branches were unaffected.
