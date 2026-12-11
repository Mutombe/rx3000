# What is new

## Adding a patient from their card keeps their medical aid

Choosing somebody from the medical aid's answer and pressing **Add it**
created the record correctly and then saved a blank medical aid over it,
so the patient came out as a **private patient**.

The form was being opened on the console's selected scheme, which is
empty exactly when somebody searches a membership number for a patient
who is not on file yet — the whole purpose of that search. It now opens
on the medical aid that was actually asked.

## When two of your medical aid rows carry the same fund, you choose

A membership is placed by the medical aid on a fund, and this pharmacy's
register sometimes carries that fund on more than one row — *FMH USD
MANUAL* and *FMH GOLD USD BIOMETRIC* both hold the same fund, for
instance.

Where exactly one row carries it, the patient is filed there without
being asked. Where several do, the lookup now lists them and the counter
picks. Filing a card under one of two silently is how a patient ends up
somewhere nobody expects.

## Which fund answered, on every screen that asks

*1.8.180 added this and it only worked in the New Patient form.* The two
screens actually used to look a card up — typing a number and picking the
medical aid, and the dependant box beside the dispensary console — now
say it too:

**"Answered on FMH GOLD USD, not FIRST MUTUAL HEALTH ZWG. The claim goes
to FMH GOLD USD."**

## The member list is the whole list

Searching a membership number showed only the principal. The search was
stopping as soon as any dependant code answered, on the mistaken belief
that one reply names the whole policy. It does not — it names the person
asked about. Every code is asked again, so a card with three people on it
shows three.

## How the fund and its currency are decided

Written down because it was being asked for:

- **The fund** is whatever the medical aid's own platform names for that
  membership. Never guessed from the row somebody picked, never from a
  currency.
- **The currency** is the currency of that fund, checked against the fund
  list NH263 publish. All 68 funds on this register were compared against
  their 61 published codes: none disagree.
- **The medical aid row is filing only.** It decides nothing.

Every patient with a card is being asked this question once, so that the
fund is their medical aid's answer rather than our inference.
