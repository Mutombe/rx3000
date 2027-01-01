# 1.8.257

**The screens were dull because the lines were, not the text.** Plus status
chips that finally carry their colour, buttons you can see, and shorter
names on the worst offenders.

## It was not the grey in the text

Reported as *"OUR SCREENS ARE TOO DULL IN ALL UI, I DONT KNOW IF ITS
BECAUSE OF THE GREY YOU USED IN TEXT, BORDERS ETC, MAYBE ITS TOO LIGHT"*.
The text was measured first, and the text was innocent — every ink tone
clears AA body contrast, the weakest at 5.38:1.

The lines were drawing at **1.23, 1.41 and 1.78**. A boundary somebody has
to see needs **3.0**. Every border in the product was at roughly half, so
the words were crisp and nothing held them. That is what reads as dull.

Three tiers now, each measured against its own surface in both themes:

| | was | now | job |
|---|---|---|---|
| `--line-soft` | 1.23 | **1.54** | a hairline inside one component |
| `--line` | 1.41 | **1.98** | one row from the next, one card from the page |
| `--line-strong` | 1.78 | **3.06** | the edge of a control |

Every input, select, textarea and secondary button already reached for the
strong tier, so one value put a real edge on every control in the product.

## A button you could not see

The branch-differences head carried a button with `background:
transparent` **and** `border-color: transparent` — reported as *"the button
has the same color as the background as if you just wrote on a white
paper"*. That is the `ghost` style, and it is used 176 times. A ghost keeps
its quiet ground, which is the point of it, and now takes a real edge.

## 41 status chips that drew grey while saying what they meant

Harvested from the running product across twenty screens: 78 distinct
chips, **41 of them grey**. Not from neglect — the call sites said what
they meant and the stylesheet only listened to one spelling:

```
Draft      <span class="chip warn">        grey
Completed  <span class="chip ok">          grey
accepted   <span class="pill tone-ok">     grey
declined   <span class="pill tone-warn">   grey
```

The tones existed for `.badge` and nowhere else. They are shared now, so a
status word carries its colour whether it is written as a badge, a chip or
a pill. Three grey chips remain and all three are deliberate.

Four classes that styled nothing — `.warn-text`, `.cell-strong`,
`.cell-sub`, `.qd-billed` — have been given the rules their names ask for.

## Shorter names on 21 buttons

*"in branch transfer page we have buttons like 'Ask a branch for stock' and
'send stock to a branch', ITS REDICULOUS!"* — it is. The icon beside each
one already said the direction; the words were repeating it.

**Send stock to a branch → Send · Ask a branch for stock → Request ·
Say what happened → Explain · Start this delivery → Start · Capture a
script → Capture · Save for later → Hold · Make it a quote → To quote ·
Open an account → New account · Record an expense → Add expense · Write
the first one → New rule · Make it mine → Adopt · Work out the split →
Split it · Carry last month forward → Carry forward · Request an
authorisation → Request · Count it in → Receive · Send everything held →
Send all · Tell 200 it is ready → Tell 200 · Give the rest → Give rest**

Across twenty-eight screens: one-word buttons **35 → 43**, three-word
**30 → 19**, four-or-more **25 → 19**. What is left at four words is not
an action — suggestion chips, branch selects, and filter tabs that carry a
count.

## Guarded

`qa/a-border-can-be-seen.py` reads each line tier, composites it over its
own theme's surface and checks it against the floor its job needs. These
are the kind of numbers that get nudged down half a point at a time by
somebody making one screen calmer, and three of those nudges is how they
got where they were.
