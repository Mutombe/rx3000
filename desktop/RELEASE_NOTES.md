# What is new

## A payment is only a payment if it is in the right money

A medical aid pays a claim in the money of the **fund** the claim went to, not
in the money we asked in. Most of them run two or more funds — one in US
dollars, one in ZiG — and their statement quotes **our own figure back in
their currency**. So a claim raised as USD 45.00 and settled by the scheme as
ZWG 45.00 arrives on their advice as claimed 45.00, paid 45.00.

Nothing in those numbers is wrong. Nothing in them is right either. There is
no shortfall to notice, no odd ratio, no gap — the figures match perfectly and
the pharmacy has been paid about a dollar twenty-nine for a forty-five dollar
script.

Until this version the system read that as **paid in full** and marked the
claim settled. The money owing disappeared off the outstanding list, so nobody
chased it.

Now a payment in a currency the claim was not raised in is its own thing:

- It is **not treated as paid**. The claim stays open and keeps showing as
  money still to come in.
- It is **not treated as a shortfall** either, because the scheme did pay. It
  stays out of the chase-up list.
- It **cannot be billed to the patient or written off**. Both are refused
  outright, with the reason. Billing it charges somebody for medicine their
  scheme already paid for; writing it off gives away money already received.
- The scheme's own figure is kept exactly as they sent it, so when the rate is
  agreed with them there is no argument about what the statement said.

The advice screen says all of this in words at the top, and every figure on
that page is now shown in **the currency the scheme actually paid in** — it
used to put a dollar sign in front of a ZiG payment, in the largest type on
the page.

## A statement that does not say what money it is in is no longer assumed

These advices arrive as a PDF or a spreadsheet, and plenty of them never state
a currency anywhere. The system used to fill that silence in with US dollars —
and because it then "agreed" with a dollar claim, it settled it.

An advice that does not say now simply says so: **Currency: Not stated**, and
nothing is settled from it until somebody tells it which money it is. Where
the document does state one, it is read from the document.

## Two warnings that were being written and never shown

A claim a scheme is **holding** pending a query is not a claim they have
refused — it pays as soon as the query is answered. The system has known the
difference for a while and has been composing the sentence that explains it.
That sentence was never put on the screen, so a held claim sat in a list that
gets written off.

Both that warning and the new currency one now appear on the advice itself.

## Which fund a member is really on

Work continues on the underlying problem: most schemes run several funds, and
which one a patient is on decides both who pays and in what money. Two
administrators — First Mutual Health and Generation Health — answer the same
way for every one of their funds, so their own system cannot be asked. For
those, the statement they send is the only thing that can settle it, which is
what the change above is for.
