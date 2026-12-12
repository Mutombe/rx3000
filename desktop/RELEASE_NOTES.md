# What is new

## The funder you chose is written down, and stays chosen

The dispensary kept asking which fund a member was on, screen after
screen, for members whose fund had already been answered. The same
complaint came back after each fix, and this is why.

When a claim asks the funder who this member is, the answer arrives
carrying the fund code. That answer was being written to a **working copy
of the patient** rather than to the patient. The write succeeded, the save
saved a record holding no changes, and the function reported which fund
had been established. Nothing was kept. The next claim asked again.

Measured on the live register: 706 members had their fund on file, 3,019
had been asked, and **2,308 carded members had never been asked at all**.
Those now answer themselves at the counter, one claim at a time, with no
list to run and nothing to type.

**It also billed the wrong society.** With no fund on the record, routing
fell back to the medical aid row the counter had tapped. One membership
answering on both a ZWG scheme and a USD one was being claimed in ZWG
while the funder held that member's fingerprint under the USD fund — so
every finger offered was refused, with no reason given. The fund the
funder names now decides, every time.

## The currency beside a medical aid is no longer clipped

The ZiG or USD chip in the dispensary's medical aid field was sitting in
the box that shortens a long scheme name with an ellipsis, and that box
trims anything taller than one line — including the bottom edge of the
chip. The name still shortens; the chip now sits beside it, whole.

## Importing a list of patients reads the dates again

Bringing a patient list in from another system had stopped working
outright — not one row of it, the whole file.

Two different date readers in the same module had been given the same
name. The second silently replaced the first, and the import asked the
one that was left for something it does not answer.

Now there is one reader, and the preview says what it refused and why
before anything is written:

- **03/04/1990 is refused**, because it is April in one country and March
  in another, and a date of birth six months out is worse than a blank
  one: a blank gets asked about and a wrong one gets trusted.
- **25/12/1985 is read**, because twenty-five cannot be a month.
- **A two-figure year is refused.** '65 is 1965 to a person and 2065 to a
  computer.

Each refusal names the row and quotes what was written in it, so the
file can be corrected before the import rather than the dates
discovered missing afterwards.

> **What this takes away.** A date arriving from a funder in an either-way
> order used to be read as day-then-month without saying so. It is now
> left blank with the reason given. Their own answers are ISO dates, so
> this changes nothing in practice — but where it ever does fire, a blank
> that gets asked about beats a birthday six months out.
