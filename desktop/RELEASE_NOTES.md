# What is new

## A medicine's strength is said once — everywhere this time

The last update stopped the dispensary repeating a strength that the
medicine's name already contained. It fixed **two** screens.

The same line was being built by hand in **twelve** places, so the
controlled register still showed

- `MORPHINE 10MG SR CAPS 60S **10MG**`
- `GOLDGESIC 320/8/150/32MG TABS 1000'S **32MG**`
- `RITALIN 10MG TABS 30S **10MG**`

All twelve now ask the one function: the strength is added only where the
name does not already carry it, matched ignoring spaces and punctuation,
and a strength the name is genuinely missing is still shown.

> The check that was supposed to prevent this had been written around the
> two screens that were fixed, so it passed while ten others were wrong.
> It now reads **every** file in the product — 454 of them — for the shape
> of the mistake rather than for the places somebody remembered.

## About the repeated drugs on the register

Several medicines appear more than once on the Dangerous Drugs list —
`RITALIN 10MG TABS 30S` twice, four `PETHIDINE INJ` cards, three
`CO-CODAMOL TABS`.

**These are not duplicates in the sense the system can settle.** Each one
is a separate stock code in the pharmacy's own catalogue, and they appear
the same way in the branch's own stock export. No drug on the register
shares a stock code with another — that kind was merged earlier, 147
products down to 49.

Merging two codes merges two sets of sales history onto one line, so they
are listed rather than quietly joined. They are a decision for the
pharmacy, not for the software.
