# 1.8.233

## Every claim figure says which money it is

The dispensary reported that the numbers in claims looked too big, and
suspected ZiG figures were being shown as USD. They were right about four
screens. The mechanism is worth stating because it is the same everywhere:

> `money(n)` takes an **optional** currency and falls back to the **base
> symbol** when it is not given one.

So `money(zwg)` does not fail, does not warn, and does not look wrong — it
prints a ZiG figure with a dollar sign. The two currencies here run about
**35:1**, so a held ZiG claim of 6,370.00 appeared as **$6,370.00** on a list
beside USD claims of forty dollars.

Fixed, and each one is now shown in the money it is actually in:

- **Claims held** — the rows carried no currency at all from the server, so
  the screen had nothing to label them with. It does now, and the held total
  is split per currency instead of adding the two together.
- **Remittances** — an advice's claimed, paid and short figures, and every
  shortfall line, are in the advice's own currency. The "shortfalls not yet
  settled" headline names each currency rather than summing them.
- **Aging** — the headline bands totalled *every scheme's row* into one
  figure, and a row carries its own currency. They are per-currency now. The
  detail rows read `$6,370.00 ZWG` — a dollar sign and a ZWG label on one
  number — and now read `ZWG 6,370.00`.
- **Recovery** was already right, and is the model the others were held to.

## What was checked and found correct

- **The rate is right.** The system rate is **35 ZWG to US$1** from
  19 November, and 116 of 138 ZiG claims used exactly that. The earlier ones
  used 26.58, which was the rate on their date. Every claim that looked like
  an odd rate divides exactly by 35 — those are part-claims, where only some
  lines go to the aid.
- **The conversion is right.** USD claims are 0.98× their sale; ZiG claims
  are 33.74×. The claim converts and the sale stays in base, by design.
- **The patient's share reconciles** on 445 of 447 answered claims.
