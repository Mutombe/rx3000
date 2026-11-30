/** How the money actually arrived, in words a cashier would use.
 *
 *  WHY "SPLIT" IS NOT ONE OF THEM
 *
 *  A script dispensed to a scheme member is adjudicated as it is dispensed, so
 *  the sale reaches the till already divided: the funder's share, and what the
 *  patient owes. The patient then pays that balance — in cash, on a card, by
 *  EcoCash. The sale is stored with `payment_method = "split"` because two
 *  things paid for it, and every screen printed that word.
 *
 *  It is the wrong word in the till, for a precise reason: the scheme's share
 *  is not a MYSTERY to be flagged, it is a fact already stated on the same
 *  screen, with the scheme's name and the amount it approved. Saying "split"
 *  on top of that tells a cashier nothing they did not know and hides the one
 *  thing they do need — whether the balance came in as cash, which is the
 *  question asked when the drawer does not add up.
 *
 *  So: a sale is described by what the CUSTOMER handed over. The scheme is
 *  reported separately, by name, because that is what it is.
 *
 *  WHAT THIS READS
 *
 *  The tenders, which the server has always sent. Each is a real payment with
 *  a method, a currency and an instrument, so "cash and EcoCash" is two of
 *  them and is said as two of them. Where a sale has no tenders — an older
 *  one, or one settled before tenders were recorded — the stored method is
 *  used, and even then "split" is never printed: a sale that says split and
 *  cannot say more is "part paid", which is true and is not jargon.
 */
import type { Claim, Tender } from "./types";

/** What these functions actually read.
 *
 *  Not `Sale`. Several screens hold a narrowed row — a shift's sale list, a
 *  patient's history — that has the method and sometimes the claim and never
 *  the whole record, and demanding the whole record would have meant either
 *  widening those endpoints or leaving those screens saying "split". */
export interface Paid {
  payment_method: string;
  tenders?: Tender[];
  claim?: Claim | null;
  total?: number;
  /** What the counter was asked for, less what the arithmetic produced.
   *
   *  A few cents either way on a scheme sale whose shortfall came out between
   *  the notes people carry — see `Sale.rounding` on the server. Optional
   *  because the narrowed rows this module reads do not all carry it, and
   *  absent means none, which is true of nearly every sale. */
  rounding?: number;
}

/** The words for one method. */
const SAID: Record<string, string> = {
  cash: "Cash",
  card: "Card",
  mobile_money: "Mobile money",
  medical_aid: "Medical aid",
  account: "On account",
  loyalty: "Points",
  unpaid: "Not yet paid",
  none: "Not yet paid",
  "": "Not yet paid",
};

/** One method, in words. Unknown ones are tidied rather than guessed at. */
export function methodWords(method: string): string {
  const key = (method || "").toLowerCase();
  if (SAID[key]) return SAID[key];
  // A method this build has not heard of. Shown as it is, with its underscores
  // removed, which is honest and readable; inventing a label for it is not.
  const tidy = key.replace(/_/g, " ");
  return tidy.charAt(0).toUpperCase() + tidy.slice(1);
}

/** ONE TENDER, IN WORDS, AND THERE IS ONE PLACE THAT DECIDES IT.
 *
 *  `t.instrument?.trim() || methodWords(t.method)` was written out three
 *  times — here, on the printed receipt, and on the slip the roll printer
 *  cuts — and all three were wrong in the same way, because `instrument` is a
 *  code and not a label. Three copies of an expression is three places to fix
 *  a fault and two of them get missed; the receipt is the one that leaves the
 *  building.
 *
 *  The instrument's own name wins where the server resolved one, because
 *  "EcoCash" and "InnBucks" are different businesses settling into different
 *  accounts and "Mobile money" cannot be reconciled against either. Otherwise
 *  the method's word, which is always true. Never the code.
 */
export function tenderWords(t: Tender): string {
  return t.instrument_name?.trim() || methodWords(t.method);
}

/** The payments the CUSTOMER made: not change, not the scheme's share. */
export function customerTenders(sale: Paid): Tender[] {
  return (sale.tenders ?? []).filter(
    (t) => !t.is_change && t.method !== "medical_aid" && Math.abs(t.amount) > 0.0001);
}

/** Did this payment arrive in a currency other than the one the sale is
 *  counted in?
 *
 *  ASKED OF THE RATE, NOT OF THE CODE. Both receipts tested
 *  `t.currency_code !== "USD"`, which hard-codes a base currency the
 *  jurisdiction config owns, and is wrong in any deployment whose base is not
 *  the dollar. A tender records the rate it was converted at, and a rate of
 *  exactly 1 is what "this is the base currency" means — so the data answers
 *  it and nothing has to be configured in two places.
 *
 *  A tender with no rate stamped at all is treated as base, because that is
 *  what an older row is: they predate the column. */
export function inAnotherCurrency(t: Tender): boolean {
  const rate = Number(t.rate_used || 0);
  return rate > 0 && Math.abs(rate - 1) > 1e-9;
}

/** Should the receipt name each payment, rather than one total?
 *
 *  WHY THIS IS NOT `length > 1`, WHICH IS WHAT BOTH RECEIPTS ASKED.
 *
 *  Reported from the counter, about a real sale: "IF SOMEONE IS PAYING WITH
 *  ZIG BANK CARD, WHY IS IT PRINTING A RECIENT THAT SAYS [USD]". Sale #59462
 *  was taken correctly — one card tender, ZWG 1,505.00 at 35, 43.00 in base,
 *  all of it on the record. It was the paper that lied, and for this reason:
 *  the per-tender breakdown was printed only when there were two or more
 *  tenders, so a customer who paid the whole bill in ZiG fell through to the
 *  three base-currency lines and the receipt never said ZiG at all. The one
 *  case where the breakdown is most needed was the one case it was skipped.
 *
 *  So: more than one payment, OR any payment in another currency. A single
 *  base-currency payment still prints as one figure, because repeating it is
 *  noise. */
export function worthBreakingDown(sale: Paid): boolean {
  const paid = customerTenders(sale);
  return paid.length > 1 || paid.some(inAnotherCurrency);
}

/** Did cash physically move for this sale.
 *
 *  WHY THIS IS NOT `payment_method === "cash"`, which is what the drawer
 *  kick asked for until now. A scheme member pays the eighteen dollars their
 *  fund did not cover out of their pocket; the sale is stored as "split"
 *  because two things paid for it, so the drawer stayed shut and the cashier
 *  pulled it open by hand. Likewise a patient who puts forty on a card and
 *  twelve in notes. The physical drawer has to open whenever notes or coins
 *  are going into it or coming out of it, and that is a question about the
 *  tenders, not about the one word stored beside them.
 *
 *  Change counts. A sale paid with a fifty against a thirty-eight total
 *  needs the drawer open twice as much as one paid to the cent, so
 *  `is_change` is deliberately not filtered out here the way
 *  `customerTenders` filters it.
 *
 *  A sale with no tenders at all falls back to the stored word, which is the
 *  best fact available for an older record and is what this did before.
 */
export function tookCash(sale: Paid): boolean {
  const tenders = (sale.tenders ?? []).filter((t) => Math.abs(t.amount) > 0.0001);
  if (tenders.length) {
    return tenders.some((t) => (t.method || "").toLowerCase() === "cash");
  }
  return (sale.payment_method || "").toLowerCase() === "cash";
}

/**
 * How this sale was paid, for a column, a chip or a receipt line.
 *
 * Never "split". One method is its own name; two are both named, because
 * "cash and EcoCash" is the answer to the question somebody is actually
 * asking, and it is no longer than the word it replaces.
 */
export function howItWasPaid(sale: Paid): string {
  const mine = customerTenders(sale);
  if (mine.length) {
    // The instrument's NAME where there is one: a cashier reconciling EcoCash
    // against InnBucks needs to know which wallet, and "Mobile money" does
    // not say.
    //
    // THE NAME, NEVER THE CODE. This read `t.instrument`, which holds a code
    // — `cash_usd`, `ecocash`, `medical_aid` — on the belief that it was
    // already a label. It is not: the label lives on the pharmacy's own
    // `PaymentInstrument` row and was never sent. So every sale settled with
    // a recorded tender printed `cash_usd` in a column headed How, on the
    // till's register, on the shift screens and on the takings sheet.
    //
    // The server now sends the name beside the code. An older server, or a
    // code naming a row this pharmacy does not have, sends nothing — and
    // nothing falls through to the method's own word, which is a true and
    // readable answer. It does NOT fall back to the code, because that is
    // the fault being fixed.
    /* AND WHICH MONEY, WHERE IT WAS NOT THE SHOP'S OWN.
     *
     * This answered "Swipe (card)" for a bill settled on a ZiG card, and that
     * word is what every list prints through `PaidBadge` — the sales history,
     * a patient's history, a shift's register. Beside a total column that is
     * always in base, a ZiG sale was indistinguishable from a dollar one:
     * "why is Kusangaya Tsitsi's sale still labelled as USD in history and in
     * the sale's detail page, i dont want the system to mess someone's
     * cash-up".
     *
     * The cash-up was never at risk — it reconciles per instrument AND
     * currency, so that swipe has always sat in its own ZWG row. But a person
     * reading a list had no way to see it, and "the system is fine, you just
     * cannot see it" is not an answer.
     *
     * The code, not the figure. This is a label on a badge; the amount
     * belongs where amounts are, and the detail page and both receipts now
     * carry it. Base-currency payments read exactly as before, because naming
     * the only currency a shop uses is noise on every row. */
    const said = (t: Tender) => tenderWords(t)
      + (inAnotherCurrency(t) ? ` in ${t.currency_code}` : "");
    const words = [...new Set(mine.map(said))];
    if (words.length === 1) return words[0];
    if (words.length === 2) return `${words[0]} and ${words[1]}`;
    return words.slice(0, -1).join(", ") + " and " + words[words.length - 1];
  }
  // No tenders recorded. The stored word, except the one that is not a way of
  // paying: a sale settled by more than one thing, with nothing kept about
  // what they were, is part paid.
  const stored = (sale.payment_method || "").toLowerCase();
  if (stored === "split") return "Part paid";
  return methodWords(stored);
}

/**
 * What the scheme paid, said separately, or nothing when no scheme was involved.
 *
 * Returned rather than printed so a till column, a receipt and a record page
 * all say it the same way. A rejected or reversed claim pays nothing, and
 * saying a scheme paid when it refused is the one error on a receipt that
 * costs a pharmacy real money.
 */
export function schemePaid(sale: Paid): { who: string; amount: number } | null {
  const claim = sale.claim;
  if (!claim) return null;
  if (claim.status === "rejected" || claim.status === "reversed") return null;
  const amount = Number(claim.amount_approved ?? 0);
  if (!(amount > 0.0001)) return null;
  return {
    // Named where the scheme is known. Where it is not, the claim number is
    // the only handle anybody has, and it is better than the word "scheme".
    who: claim.scheme_name?.trim() || `Claim ${claim.claim_number}`,
    amount,
  };
}


/** What the patient has to hand over on a sale a claim was raised on.
 *
 *  THE MIRROR OF THE SERVER'S OWN RULE. `pos_router._scheme_share` counts a
 *  funder's share as nothing unless the funder has actually accepted it: a
 *  refused claim, a reversed one and a HELD one are all worth zero, and the
 *  whole bill is the patient's. The till and the dispensary each worked this
 *  out for themselves, from `patient_liable`, and agreed with the server on
 *  two of the three.
 *
 *  The third cost money. A claim the switch could not send is deferred with
 *  `patient_liable` left at zero - nothing has been adjudicated, so there is
 *  no figure to put there - and both screens read that zero as "the patient
 *  owes nothing", offered the bag for $0.00 and showed the cashier a sale with
 *  nothing to collect, while the server was still expecting the full amount.
 *  A claim nobody has sent is not cover; the patient pays and is refunded when
 *  it pays, which is what the screens now say.
 *
 *  AND WHAT HAS ALREADY BEEN HANDED OVER COMES OFF.
 *
 *  This answered with the gross figure on a sale somebody had already paid
 *  part of, and the awaiting-payment list carries exactly those: a shortfall
 *  settled in two goes is an ordinary afternoon, and the list asks for
 *  `pending,part_paid` on purpose. So a patient who paid $200 of $375 on
 *  Tuesday was shown as owing $375 on Thursday, the Take dialog opened
 *  pre-filled with $375, and the server — which does subtract it — worked out
 *  that only $175 was due and handed back $200 in change. The till gave away
 *  the first payment and the screen never said anything was wrong.
 *
 *  Summed from the tenders because that is where the fact lives, and net of
 *  change, which is held as a payment with the sign reversed. `till.owed_on`
 *  on the server does the identical subtraction from the identical column.
 */
export function patientOwesOn(sale: { total: number; claim?: Claim | null;
                                      tenders?: Tender[];
                                      rounding?: number }): number {
  const claim = sale.claim;
  const gross = !claim
    || claim.status === "rejected" || claim.status === "reversed"
    || claim.status === "deferred"
    ? sale.total
    : Math.max(0, Number(claim.patient_liable ?? sale.total));
  // AND THE ROUNDING THE DISPENSER SETTLED ON, which is the fourth term and
  // the only one that can push the figure up. `till.owed_on` adds it in the
  // same place on the server; a screen that left it out would offer to collect
  // 7.37 against a counter the server expects 7.40 at, and the bag would stay
  // on the awaiting-payment list three cents short for ever.
  return Math.max(0, Math.round(
    (gross + roundedBy(sale) - collectedOn(sale)) * 100) / 100);
}

/** What was rounded onto or off this sale, and nothing else.
 *
 *  A function rather than `sale.rounding ?? 0` written out at each reader,
 *  because there are five of them — the till, the receipt, the thermal slip,
 *  the sale's own page and the figure above — and the one that forgets the
 *  fallback reads NaN into a total.
 */
export function roundedBy(sale: { rounding?: number }): number {
  const moved = Number(sale.rounding ?? 0);
  return Number.isFinite(moved) ? Math.round(moved * 100) / 100 : 0;
}

/** What has actually been taken against a sale, in base currency.
 *
 *  Net of change: a sale settled with a fifty against a bill of forty-two
 *  holds two tenders, +50 and -8, and the eight came back out of the drawer.
 */
export function collectedOn(sale: { tenders?: Tender[] }): number {
  return Math.round(
    (sale.tenders ?? []).reduce((n, t) => n + Number(t.amount_in_base || 0), 0)
    * 100) / 100;
}

/** Where the shop is, said once.
 *
 *  THE TOWN TWICE. `address` on this installation is "114 Samora Machel
 *  Avenue, Harare" and `city` is "Harare". Every slip that joined the two
 *  printed the town twice, on the thermal receipt and in the browser's - two
 *  copies of one line, written out separately, wrong in the same way.
 *
 *  It lives here rather than beside either of them because this is the module
 *  both already share for the words a slip uses. Three documents answer "where
 *  is this shop" and they have to answer it the same way.
 */
export function shopAddress(shop: { address?: string | null;
                                    city?: string | null }): string {
  const addr = String(shop.address ?? "").trim();
  const town = String(shop.city ?? "").trim();
  const already = town && addr.toLowerCase().endsWith(town.toLowerCase());
  return [addr, already ? "" : town].filter(Boolean).join(", ");
}


/** Whether this sale came off a script, and must therefore say almost nothing.
 *
 *  A DISPENSING'S RECEIPT IS A HEALTH RECORD AND IS HANDED ACROSS A COUNTER.
 *
 *  It is read in a queue, it goes in a pocket, it is dropped in a car park. A
 *  slip naming a patient and the medicines they were given discloses a
 *  diagnosis to whoever picks it up - and the people most exposed by that are
 *  exactly the ones whose prescriptions are nobody's business.
 *
 *  So a receipt that came from the dispensary carries the script number and
 *  not the person, and one line per script rather than a list of medicines.
 *  Everything a tax invoice needs is still on it: the invoice number, the
 *  count, the money, the tax. The pharmacy can reconstruct every line from the
 *  script number, which is the point of printing it - it traces back through
 *  the pharmacy's own records, where that information belongs, rather than on
 *  a piece of paper in a stranger's hand.
 *
 *  BY ORIGIN, NOT BY CHOICE. There is a per-sale "discreet" flag and it stays,
 *  for a front-shop sale somebody would rather was not itemised. This is not
 *  that: it is not a preference a dispenser remembers to set, and a privacy
 *  rule that depends on being remembered is one that fails on the day it is
 *  needed.
 *
 *  An ordinary over-the-counter sale is unaffected and prints in full. Nobody
 *  is exposed by a receipt for toothpaste.
 */
export function isDispensing(sale: { rx_number?: string | null }): boolean {
  return Boolean(String(sale.rx_number ?? "").trim());
}

/** What a dispensed line is called on a receipt. */
export function scriptCharge(sale: { rx_number?: string | null }): string {
  return `Script charge: ${String(sale.rx_number ?? "").trim()}`.trim();
}

/** One line of a bill, as little of it as this needs to know. */
interface MixLine {
  prescription_item_id?: number | null;
  quantity?: number;
  line_total?: number;
}

/** HOW ONE BILL SPLITS BETWEEN THE DISPENSARY AND THE FRONT SHOP.
 *
 *  Asked for from the counter, about a script collected with shop goods on the
 *  same receipt: "in the history logs you could then find a way of showing the
 *  history that it was an agregated billing [rx + otc products], and if we
 *  want to see in the detail page we should be able to see everything there".
 *
 *  A sale is dispensary, front shop, or both. Until there was one bill for
 *  both, `isDispensing` answered the whole question - a sale either came off a
 *  script or it did not. It cannot answer this one: a script with a toothbrush
 *  on it is a dispensing by that test, and the toothbrush then vanishes into a
 *  single collapsed line on the slip, priced with the medicines.
 *
 *  THE LINE'S OWN `prescription_item_id` IS THE TEST, not the sale's rx
 *  number. It is written when a dispensing becomes a sale line and is the same
 *  column the turnover split is measured on, so this screen and that report
 *  cannot disagree about what "dispensary" means.
 *
 *  AND `identified` IS WHY THIS RETURNS A SHAPE RATHER THAN A BOOLEAN. Sales
 *  imported from Care Xpress's old system carry a script number and not one
 *  linked line. Testing "has a line with no prescription_item_id" on those
 *  would call every medicine on them front shop - and, on a receipt, itemise
 *  a patient's prescription in a shop queue. So nothing may be concluded
 *  unless at least one line is identified, and `identified` says whether it
 *  is. Everything downstream falls back to today's behaviour when it is
 *  false.
 */
export function billingMix(sale: {
  rx_number?: string | null;
  items?: MixLine[] | null;
}) {
  const lines = sale.items ?? [];
  const rx = lines.filter((l) => l.prescription_item_id != null);
  const shop = lines.filter((l) => l.prescription_item_id == null);
  const sum = (ls: MixLine[]) =>
    Math.round(ls.reduce((n, l) => n + Number(l.line_total || 0), 0) * 100) / 100;
  const units = (ls: MixLine[]) =>
    ls.reduce((n, l) => n + Number(l.quantity || 0), 0);
  return {
    /** Lines that came off a script, and what they came to. */
    rxLines: rx.length,
    rxUnits: units(rx),
    rxTotal: sum(rx),
    /** Lines rung up at the counter, and what they came to. */
    shopLines: shop.length,
    shopUnits: units(shop),
    shopTotal: sum(shop),
    /** Whether the dispensed half can be told apart at all. False on an
     *  imported sale, where nothing may be concluded from the absence. */
    identified: rx.length > 0,
    /** One bill, both halves - the thing the counter asked to be able to see.
     *  Never true on a sale whose lines are not identified. */
    aggregated: rx.length > 0 && shop.length > 0,
  };
}
