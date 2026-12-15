# What is new

## The till now takes a release by itself

Until this version, updating a till took five acts by whoever was standing at
it: notice the chip in the top bar, open it, press **Download**, wait for six
megabytes, then press **Install and restart**. Mid-shift, with somebody at the
counter, for something that does nothing for the customer in front of them.

Nobody did it, and that was the right decision every single time it was put to
them. The result was that one branch's tills ran several releases behind
another's — same product, same installer, different month.

The rule behind that design is kept, because it is correct: **nothing installs
itself in the middle of a day.** A till restarting during a sale is worse than
a till running last month's version. What was wrong was applying that rule to
the one moment when there cannot be a sale — **launch**, where nothing is on
screen and nobody has even signed in yet.

So now:

- The update is **fetched without being asked**. Bytes onto a disk interrupt
  nobody, and the install — whenever it happens — is then instant instead of a
  wait somebody stands through.
- If the window opened in the last few minutes, it **installs and restarts
  itself**, before the day has started.
- After that it waits in the top bar to be asked, exactly as it always did.
  Mid-morning, nothing restarts on its own.

**One thing has to be done by hand, once.** A till that is already behind
cannot fix itself with this, because the code that does it is in the release it
has not taken. Each of those tills needs updating once from the top bar or the
installer. After that, they keep themselves current and this is the last time
anybody thinks about it.

## And it now says which version it is running

Nothing in this product had ever reported that — not a report, not a log, not
a column anywhere. A till whose update check had been failing silently for
five releases looked exactly like one that updated this morning, because the
check is deliberately quiet when there is nothing to say.

That is why "which of our tills are behind?" had no answer. It does now: each
sign-in records the version, **against the shop and the branch**, because that
question is always asked about one branch rather than the whole estate.

A till on an older version that cannot report it still signs in exactly as
before.

## Recording a manual claim no longer asks for a fingerprint

Choose **Manual** in Pay and dispense — a claim the medical aid has already
answered somewhere else, on their portal, over the telephone or on paper — and
the counter was still being stopped by this:

> This scheme verifies members by fingerprint. Take the print, or say it is
> going without one.

A fingerprint is how a funder verifies the member on a claim we are **sending
them**: it rides on the message, and a funder that verifies by print refuses a
claim that arrives without one. A manual claim is not sent. There is no
message for a print to ride on and nothing for it to prove — the screen is
writing down a decision that was made days ago.

So the counter was being held up by a sensor, and offered two answers to a
question that should never have been put. It is no longer asked. The button on
that path already read **Record** rather than **Dispense**, and still does:
nothing is being decided here, it is being written down.

## An update that failed to download no longer reports the wrong thing

If the download failed, the install ran anyway, threw on a file that was not
there, and the till said **"the update could not be installed"** — about a
download that was what actually failed. It now says which one went wrong.
