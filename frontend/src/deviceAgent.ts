/** Client for the local device agent.
 *
 *  The agent runs on the till PC and owns the hardware a browser cannot reach:
 *  the ESC/POS receipt printer, the cash drawer and the card terminal. It is
 *  optional — when it is not running every call reports unavailable and the
 *  caller falls back to browser printing and manual card capture.
 */
import type { PharmacyIdentity } from "./hooks/usePharmacy";
import type { Line as EscposLine, Raster } from "./escpos";
import { billingMix, customerTenders, howItWasPaid, inAnotherCurrency, isDispensing, roundedBy, schemePaid, scriptCharge, shopAddress, tenderWords, tookCash, worthBreakingDown }
  from "./howPaid";
import { Label, Sale } from "./types";
import { Said, money } from "./api";
import { spoken, splitPrintable } from "./print";
import { handedOver, onTheLabel } from "./formulation";

const AGENT = "http://127.0.0.1:9110";

export interface AgentStatus {
  agent: string;
  version: string;
  /** The receipt roll. Kept for callers that only ever wanted the one. */
  printer: { mode: string; port: string | null; width: number; ready: boolean };
  /** Every printer this till has, by the role it serves. Absent on an agent
   *  older than roles, which is why every read of it is optional. */
  printers?: Record<string, {
    role: string; mode: string; port: string | null; width: number; ready: boolean;
  }>;
  drawer: { pin: number; ready: boolean; via: string | null };
  terminal: { driver: string; ready: boolean; terminal_id?: string; message?: string };
  mobile_money?: { driver: string; ready: boolean; timeout_seconds?: number; message?: string };
  /** The fingerprint reader, where this till has one. Absent on an agent
   *  older than the reader, so every read of it is optional. */
  biometric?: {
    driver: string; ready: boolean; device_id?: string | null;
    configured?: boolean; min_quality?: number; message?: string;
    /** Where the agent found SecuGen's service, which is not one fixed port. */
    url?: string;
  };
}

/** One impression, on its way from the reader to the funder.
 *
 *  IN TRANSIT ONLY, and the shape says so: there is no store for it here, no
 *  state that outlives the dialog that took it, and the server has no column
 *  for one either. A print is captured, sent with the claim it proves, and
 *  dropped. See `gateway.redact` and `schemas.BiometricCapture`.
 */
export interface Fingerprint {
  captured: boolean;
  template?: string;
  format?: string;
  quality?: number;
  finger?: string;
  device_id?: string;
  /** True where the image was readable but too poor to send: the finger is
   *  there, it needs doing again. A different thing from nobody presenting
   *  one, and the dialog says which. */
  retake?: boolean;
  /** The picture the sensor read, as a complete data URI, where the reader
   *  returned one. SHOWN AND DROPPED: it exists so the person at the counter
   *  can see that the glass read a print rather than a smudge, it is stripped
   *  before the print is handed on, and nothing sends it anywhere. */
  image?: string;
  message?: string;
}

export interface TerminalResult {
  approved: boolean;
  auth_code?: string;
  reference?: string;
  last4?: string;
  scheme?: string;
  terminal_id?: string;
  batch?: string;
  message?: string;
}

//: Agent replies that are an ANSWER rather than a failure.
//:
//: 402 is a card declined; the terminal spoke, the customer's bank said no,
//: and the body carries the reason. 422 is the same shape for a reader: no
//: finger was presented, or the image is too poor to send. Throwing on either
//: would turn the hardware's own answer into "Device agent returned 422",
//: which is what the person reads instead of what to do about it.
const ANSWERED = [402, 422];

async function call<T>(path: string, body?: unknown, timeoutMs = 5000): Promise<T> {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeoutMs);
  try {
    const res = await fetch(AGENT + path, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: abort.signal,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok && !ANSWERED.includes(res.status)) {
      throw new Said((data as any).error || `Device agent returned ${res.status}`);
    }
    return data as T;
  } finally {
    clearTimeout(timer);
  }
}

/** Null when the agent is not running — every caller treats that as "no hardware". */
export async function probe(): Promise<AgentStatus | null> {
  try {
    // FOUR SECONDS, NOT ONE. Nothing listening on loopback is refused in
    // microseconds, so this budget is only ever spent on an agent that IS
    // there and is busy: asking SecuGen's service about a reader that is not
    // plugged in takes it two and a quarter seconds to enumerate the USB bus,
    // and at 1.2s the whole agent read as absent - printers, drawer and all.
    return await call<AgentStatus>("/status", undefined, 4000);
  } catch {
    return null;
  }
}

/** A card terminal request blocks until the customer has tapped, so allow minutes. */
export function takePayment(amount: number, reference: string) {
  return call<TerminalResult>("/terminal/payment", { amount, reference }, 180000);
}

export function cancelPayment() {
  return call<{ cancelled: boolean; message?: string }>("/terminal/cancel", {});
}

export interface MobileInitiate {
  started: boolean;
  poll_ref?: string;
  reference?: string;
  message?: string;
}

export interface MobilePoll {
  state: "pending" | "paid" | "cancelled" | "failed";
  reference?: string;
  message?: string;
}

/** Push a mobile money request to the customer's handset. Returns immediately —
 *  the caller polls until it resolves. */
export function initiateMobile(amount: number, phone: string, method: string, reference: string) {
  return call<MobileInitiate>("/mobile/initiate", { amount, phone, method, reference }, 20000);
}

export function pollMobile(pollRef: string) {
  return call<MobilePoll>("/mobile/poll", { poll_ref: pollRef }, 15000);
}

/** Poll until the customer approves, cancels, or the request expires.
 *  `onTick` reports progress so the cashier sees something is happening. */
export async function awaitMobilePayment(
  pollRef: string,
  { timeoutMs = 180000, intervalMs = 2000, onTick }: {
    timeoutMs?: number; intervalMs?: number; onTick?: (seconds: number) => void;
  } = {},
): Promise<MobilePoll> {
  const started = Date.now();
  for (;;) {
    const elapsed = Date.now() - started;
    if (elapsed > timeoutMs) {
      return { state: "failed", message: "The customer did not approve in time" };
    }
    onTick?.(Math.round(elapsed / 1000));
    let result: MobilePoll;
    try {
      result = await pollMobile(pollRef);
    } catch {
      // A dropped poll is not a failed payment — keep trying until the timeout.
      result = { state: "pending" };
    }
    if (result.state !== "pending") return result;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

/** Ask the reader for one impression. Blocks while somebody finds a finger.
 *
 *  The agent gates the image on its own quality floor and strips the template
 *  when it is too poor, so what comes back is either good enough to send or
 *  says why it is not. Nothing here retries: a reader that has just timed out
 *  wants a person to do something, not another request.
 */
export function captureFingerprint(finger = "right_index", timeoutMs = 30000) {
  return call<Fingerprint>("/biometric/capture",
                           { finger, timeout: Math.round(timeoutMs / 1000) },
                           timeoutMs + 5000);
}

/** Open the cash drawer through the agent, with nothing printed.
 *
 *  The agent's own `/drawer/kick`, which has existed since the agent did and
 *  had no caller in the whole front end until the moments that move money
 *  were wired to it: a float going in, a payout, the count at the end of the
 *  day. See `labelRun.openTheDrawer`, which picks between this and the shell.
 */
export function kickDrawer() {
  return call<{ opened: boolean }>("/drawer/kick", {});
}

// THE SAME LINE THE ENCODER TAKES, not a second description of it. This was a
// copy, and the moment the encoder learned to carry a picture the copy could
// not describe one — two definitions of the same thing drift the first time
// either changes, which is the fault this whole file's header warns about.
type Line = EscposLine;

/** Lay a sale out as ESC/POS lines. Mirrors the browser receipt so a till with
 *  hardware and one without produce the same document. */
export function receiptLines(sale: Sale, shop: PharmacyIdentity, width = 42,
                             logo: Raster | null = null): Line[] {
  const lines: Line[] = [];
  const dispensed = isDispensing(sale);
  /** A LINE IS NEVER WIDER THAN THE PAPER.
   *
   *  This took `Math.max(1, ...)` and handed the printer whatever came out,
   *  so a label and a figure that together exceeded the roll were printed as
   *  one line and wrapped by the head - "Served by System Administrat" and
   *  then "or" on a line of its own. The printer does not warn and does not
   *  break at a space; it fills the row and carries on.
   *
   *  WHICHEVER OF THE TWO SURVIVES BEING CUT.
   *
   *  A figure may never be cut: "$13.5" is a different number from "$13.50"
   *  and a slip is a tax record. So where the right-hand side is money, the
   *  label gives way - "Subtotal (excl. VAT)" shortened still reads as the
   *  subtotal.
   *
   *  Where the right-hand side is a name, the opposite is true. Cutting the
   *  label gave "Served\u2026 System Administrator", which names the thing that
   *  cannot be deduced and loses the one word that said what it was. The
   *  label is short, fixed and the only clue to what the line is, so the
   *  name gives way instead.
   */
  const isFigure = (text: string) => /^[^A-Za-z]*[\d.,]+[^A-Za-z]*$/.test(text);
  const cut = (text: string, room: number) =>
    room <= 1 ? "" : text.slice(0, room - 1) + "\u2026";
  const fit = (left: string, right: string): [string, string] => {
    if (left.length + right.length + 1 <= width) return [left, right];
    if (isFigure(right)) return [cut(left, width - right.length - 1), right];
    return [left, cut(right, width - left.length - 1)];
  };
  const pair = (left: string, right: string): Line => {
    const [l, r] = fit(left, right);
    return { text: l + " ".repeat(Math.max(1, width - l.length - r.length)) + r };
  };
  /** Centred text that is too long for the roll, wrapped at a space.
   *
   *  The letterhead is the one place where cutting is wrong: an address with
   *  its last word missing is not an address. So it folds, and it folds
   *  between words - the printer's own fold lands mid-word, which is how
   *  "Harare" came off the roll as "Ha" and "rare".
   */
  const fold = (text: string): string[] => {
    const out: string[] = [];
    let row = "";
    for (const word of String(text).split(/\s+/).filter(Boolean)) {
      if (!row) { row = word.slice(0, width); continue; }
      if (row.length + 1 + word.length <= width) { row += " " + word; continue; }
      out.push(row);
      row = word.slice(0, width);
    }
    if (row) out.push(row);
    return out.length ? out : [""];
  };
  const centred = (text: string, extra: Partial<Line> = {}): void => {
    for (const row of fold(text)) lines.push({ text: row, align: "centre", ...extra });
  };
  const rule = (): Line => ({ text: "-".repeat(width) });
  /** Pushed only when there is something to say. A label with nothing after it
   *  is not information, and this roll is 42 characters wide. */
  const say = (left: string, right: unknown) => {
    if (right === null || right === undefined || right === "" || right === 0) return;
    lines.push(pair(left, String(right)));
  };

  // THE LETTERHEAD. It was a name and a registration number, because that is
  // all the function was given. A tax invoice has to name the shop, say where
  // it is, say how to telephone it, and carry the numbers it is registered
  // under — so it takes the whole letterhead now.
  // THE WORDMARK, where there is one and the printer took it. A raster is the
  // only thing on this slip that is not characters, and it is deliberately the
  // first thing: a receipt is read from the top and the shop is who it is from.
  if (logo) lines.push({ text: "", image: logo, align: "centre" });
  // DOUBLE WIDTH ONLY WHERE IT FITS. A double-width character is two
  // characters across, so a 58mm roll holds sixteen of them — and "RX5000
  // Pharmacy Central" is twenty-three. Printed double anyway it runs off the
  // edge, and a thermal printer does not warn, it wraps the remainder onto the
  // next line or drops it. The shop's own name is the one line on the slip
  // that must not be half there, so it steps down to single width rather than
  // be cut.
  // Double width where it fits, and TALL where it does not. The shop's name
  // is the first thing read and was dropping to ordinary type on any name
  // longer than half the roll - which is most of them. Double height costs no
  // width at all, so the name is always bigger than the body of the slip.
  const roomy = shop.name.length <= Math.floor(width / 2);
  centred(shop.name, { bold: true, double: roomy, tall: !roomy });
  if (shop.registeredName && shop.registeredName !== shop.name) {
    centred(shop.registeredName);
  }
  // WHICH SHOP, where the business has more than one. Every slip in a group
  // carried the group's name and head office's street, so a customer holding
  // two receipts from two branches could not tell which counter served them -
  // and neither could the pharmacy, when one came back over the counter.
  //
  // Pharmacies name a branch with the group in front of it - "Care Xpress
  // Chinamano" - so printed whole it repeats the line above it on a roll 42
  // characters wide. What is wanted is the part that differs.
  const which = (() => {
    const branch = (shop.branch || "").trim();
    if (!branch) return "";
    const over = (shop.name || "").trim();
    if (!over || branch.toLowerCase() === over.toLowerCase()) return "";
    return branch.toLowerCase().startsWith(over.toLowerCase())
      ? branch.slice(over.length).replace(/^[\s,-]+/, "").trim() || branch
      : branch;
  })();
  if (which) centred(which, { bold: true });
  const where = shopAddress(shop);
  if (where) centred(where);
  if (shop.phone) centred(`Tel ${shop.phone}`);
  // NO MCAZ REGISTRATION NUMBER ON A TILL SLIP. It belongs on the documents a
  // regulator or a funder reads - the dispensing label, the claim, the printed
  // invoice - and the head of a receipt is paid for in millimetres of paper.
  if (shop.vatNo) centred(`VAT No. ${shop.vatNo}`);
  if (shop.tin) centred(`TIN ${shop.tin}`);

  // The document's own name, with how it was settled — the way every till slip
  // in this market heads itself.
  // The document's own name, tall. It is what somebody looks for when they
  // pick the slip up off a desk a month later.
  centred(`TAX INVOICE (${howItWasPaid(sale).toUpperCase()})`,
          { bold: true, tall: true, feed: 1 });

  say("Invoice", sale.sale_number);
  say("Date", new Date(sale.created_at).toLocaleString("en-ZA"));
  say("Served by", sale.settled_by_name || sale.cashier_name || "");
  say("Till", sale.terminal_id || "");
  say("Rx", sale.rx_number || "");
  // This line was built and thrown away: `pair(...)` with no `push`, so the
  // customer has never once printed on a slip from this path.
  // Named on an ordinary sale and never on a dispensing: see `isDispensing`.
  // The Rx number above is how a dispensing is traced, and it traces through
  // the pharmacy's own records rather than on the paper in somebody's pocket.
  if (sale.patient && !dispensed) {
    say("Customer", `${sale.patient.first_name} ${sale.patient.last_name}`);
  }
  const customer = sale.patient as { tin?: string; vat_number?: string } | null;
  say("Customer TIN", customer?.tin || "");
  say("Customer VAT No", customer?.vat_number || "");
  lines.push({ ...pair("Item", "Amount"), underline: true });

  const itemCount = sale.items.reduce((n, i) => n + (i.quantity || 0), 0);
  // ONE LINE FOR THE SCRIPT, AND NO MEDICINE NAMED.
  //
  // What was in the bag is in the pharmacy's records under this number. A
  // receipt that lists it is a diagnosis in a stranger's hand the moment the
  // paper is dropped.
  //
  // AND THE SHOP GOODS ARE NOT THE SCRIPT. A bill that came over two counters
  // printed as the script line alone, at the medicines plus the toothbrush, so
  // the one thing on it the customer may freely see was withheld and the
  // figure beside the script number was not the script's. The halves are now
  // printed as halves, by exactly the rule the browser slip uses - see the
  // long note in `print.ts`, and `billingMix` for why nothing is concluded
  // from a sale whose lines are not identified.
  const mix = billingMix(sale);
  const byHalves = dispensed && mix.aggregated;
  if (dispensed) {
    // THE NUMBER IS THE WHOLE POINT, so it does not share a line with the
    // money. Paired, `fit` cut the label against the figure and the slip read
    // "4 x Script charge: R..." - a receipt whose one traceable fact had been
    // shortened away. It takes the full width, and the money goes under it
    // with the count.
    for (const row of fold(scriptCharge(sale))) {
      lines.push({ text: row });
    }
    const units = byHalves ? mix.rxUnits : itemCount;
    const amount = byHalves
      ? mix.rxTotal : sale.items.reduce((n, i) => n + (i.line_total || 0), 0);
    lines.push(pair(`  ${units} item${units === 1 ? "" : "s"}`, money(amount)));
  }
  if (!dispensed || byHalves) sale.items
    .filter((i) => !byHalves || i.prescription_item_id == null)
    .forEach((i) => {
    // `fit` does the cutting now, against the figure's real width rather than
    // a guessed twelve characters - so a long name loses exactly as much as
    // it has to and a short one loses nothing.
    lines.push(pair(`${i.quantity} x ${i.description}`, money(i.line_total)));
    // The unit price on its own line when the quantity is more than one,
    // because "3 x Amoxicillin 4.50" is the only line somebody queries and
    // the unit price is the thing they are querying.
    if ((i.quantity || 0) > 1) {
      lines.push({ text: `     @ ${money(i.unit_price)} each` });
    }
  });

  // WHICH DOLLAR. A slip in this market may be in United States dollars or
  // in Zimbabwe gold, both written with the same sign, and this one said only
  // "$9.00" - which is two different amounts of money depending on a fact the
  // customer had to remember. The symbol is not the currency and never was.
  //
  // Underlined rather than ruled above: a row of hyphens costs a line of
  // paper and this printer draws the rule itself.
  lines.push(rule());
  const currency = String(sale.currency_code ?? "").trim().toUpperCase();
  if (currency) {
    lines.push({ text: `Amounts in ${currency}`, align: "centre",
                 underline: true });
  }
  say("Subtotal (excl. VAT)", money(sale.subtotal));
  say("VAT", money(sale.vat_amount));
  // THE ONE FIGURE EVERYBODY LOOKS FOR, and it was the same size as the
  // loyalty points. Tall rather than double: the whole width is still there,
  // so the amount stays right against the margin where the eye expects it.
  lines.push({ ...pair("TOTAL", money(sale.total)), bold: true, tall: true });
  say("Items", itemCount);

  // WHO PAID WHAT. Not "shortfall", which is the pharmacy's word for the gap
  // in its own claim and reads on a customer's slip as a penalty; and not
  // "split", which describes an ordinary payment as a problem. The scheme is
  // named with what it approved, then what was taken here and how.
  const scheme = schemePaid(sale);
  // The rounding, for the same reason it is on the printed slip: the customer
  // holds a statement from their fund saying 7.37 and a receipt saying 7.40,
  // and this is the line that joins them.
  const rounded = roundedBy(sale);
  if (rounded) {
    say(rounded > 0 ? "Rounded up" : "Rounded down", money(Math.abs(rounded)));
  }
  if (scheme) {
    say(scheme.who.slice(0, width - 12), money(scheme.amount));
    say(`Paid at till (${howItWasPaid(sale)})`,
        money(Math.max(0, Number(sale.claim?.patient_liable ?? 0) + rounded)));
  } else {
    say(`Paid (${howItWasPaid(sale)})`,
        money(Math.max(0, Number(sale.total) + rounded)));
  }
  /* The same rule as the printed slip, from the same place. This read
     `length < 2` and printed `money(amount_in_base)` with no currency named
     at all, so a bill settled entirely on a ZiG card came off the roll
     showing only base-currency figures. See `worthBreakingDown`. */
  if (worthBreakingDown(sale)) {
    for (const t of customerTenders(sale)) {
      if (!inAnotherCurrency(t)) {
        say("  " + tenderWords(t), money(t.amount_in_base || t.amount));
        continue;
      }
      say("  " + tenderWords(t), money(t.amount, `${t.currency_code} `));
      say(`    converted at ${t.rate_used}`, money(t.amount_in_base));
    }
  }
  say("Tendered", sale.amount_tendered ? money(sale.amount_tendered) : "");
  say("Change", sale.change_due ? money(sale.change_due) : "");

  if (sale.card_auth_code) {
    lines.push(rule());
    say("Auth code", sale.card_auth_code);
    say("Card", sale.card_last4 ? `**** ${sale.card_last4}` : "");
    say("Terminal", sale.terminal_id);
  }
  if (sale.claim) {
    lines.push(rule());
    say("Claim", sale.claim.claim_number);
    say("Claim status", sale.claim.status.toUpperCase());
  }
  say("Points earned", sale.loyalty_points_earned
      ? `${sale.loyalty_points_earned} pts` : "");

  lines.push({ text: "", feed: 1 });
  lines.push({ text: "Thank you for your business.", align: "centre" });
  lines.push({ text: "CUSTOMER COPY", align: "centre" });
  return lines;
}

export function printReceiptOnAgent(sale: Sale, shop: PharmacyIdentity, width = 42) {
  return call<{ printed: boolean }>("/print", {
    lines: receiptLines(sale, shop, width),
    cut: true,
    // Any cash tender, which includes the patient's half of a scheme sale and
    // either half of a split. `payment_method` is one word for a sale that may
    // have been paid with three things, and it reads "split" for exactly the
    // sales where notes most often change hands.
    open_drawer: tookCash(sale),
  }, 15000);
}


/** Whether this till can print labels without a dialog.
 *
 *  True when a label roll is configured, and also when only one printer exists
 *  — the agent falls back to it rather than refusing, because a pharmacy with
 *  one printer wants its labels on that printer.
 */
/** Any line list, on the receipt roll, through the bench agent.
 *
 *  `printReceiptOnAgent` takes a Sale, because for a long time a receipt was
 *  the only thing this route ever carried. The cash-up slip is the second
 *  document that belongs on the same roll and it is not a sale, so the route
 *  takes lines - which is all the agent ever wanted.
 *
 *  No drawer kick. A cash-up slip is printed while the drawer is already open
 *  and counted, and a pulse at that moment is a drawer closing on somebody's
 *  hand or a second one opening across the counter.
 */
export function printLinesOnAgent(lines: Line[]) {
  return call<{ printed: boolean }>("/print", {
    lines, cut: true, open_drawer: false,
  }, 15000);
}


export function canPrintLabels(status: AgentStatus | null): boolean {
  if (!status) return false;
  const bench = status.printers;
  if (!bench) return false;                 // an agent that predates roles
  return Object.values(bench).some((p) => p.ready);
}

/** Lay a dispensing label out as ESC/POS lines.
 *
 *  Mirrors the printed sticker so a till with a label roll and one without
 *  produce the same document — the same rule the receipt follows, and for the
 *  same reason: two documents that disagree is worse than one that is plain.
 *
 *  A 58mm roll is about 32 characters. The directions are what the patient
 *  reads, so they get double height; everything else is the audit trail and is
 *  set small, in the order the sticker prints it.
 */
/** Wrap text to a width, breaking on spaces. Shared by every label builder. */
function wrapTo(text: string, w: number): string[] {
  const words = String(text || "").split(/\s+/).filter(Boolean);
  const out: string[] = [];
  let row = "";
  for (const word of words) {
    if (!row) row = word;
    else if ((row + " " + word).length <= w) row += " " + word;
    else { out.push(row); row = word; }
  }
  if (row) out.push(row);
  return out;
}

/** An address as a person would write it, out of one a database joined up.
 *
 *  WHAT CAME OFF A LIVE ROLL: `16113 MBIZO KWEKWE, , , , 0000`.
 *
 *  Four empty fields printed as four commas, and a postal code of 0000 which
 *  is the incumbent system's way of saying it has none. 17,660 of this
 *  pharmacy's 108,637 patient addresses carry that shape, because the export
 *  joined its address columns with commas whether or not they held anything.
 *
 *  A driver reads this at a gate, one-handed, in bad light. Punctuation
 *  standing in for information is worse than nothing there: it takes a line
 *  of a label that has few, and it reads as a fault in the printing.
 *
 *  Cleaned for the LABEL and not in the database. The record is the
 *  pharmacy's and 0000 is what their old system actually holds; rewriting a
 *  hundred thousand of somebody's patient records to tidy a sticker is not a
 *  trade worth making, and the next import would put it back.
 */
export function tidyAddress(raw: string): string {
  return String(raw || "")
    .split(/[,\n]+/)
    .map((part) => part.trim())
    // A FIELD THAT SAYS NOTHING. Empty, or a placeholder the incumbent
    // writes where it has no answer: a run of zeroes for a postal code, and
    // the literal words some exports use. `0` on its own is not a house
    // number anybody has, and `00000` is not a postal code.
    .filter((part) => part !== "" && !/^0+$/.test(part)
            && !/^(n\/?a|none|null|nil|unknown)$/i.test(part))
    .join(", ");
}

/** How many priced lines fit on one label before it runs onto another.
 *
 *  Six, because that is what the pharmacy's previous system printed and what
 *  the die-cut roll they buy actually holds. A number chosen from the paper
 *  rather than from the data is the only kind that does not run off the
 *  bottom of it. */
const QUOTE_LINES_PER_LABEL = 6;

/** The whole script priced on one label, to go in the bag with the script.
 *
 *  WHY THIS IS NOT `priceLabelLines`
 *
 *  That one prices ONE medicine, for somebody standing at the shelf deciding
 *  about one box. This prices the SCRIPT: every line, numbered, with the
 *  scheme's position at the top and the pharmacy's name at the bottom, which
 *  is what a patient carries out of the building and brings back a week later
 *  asking why it cost what it cost.
 *
 *  THE LAYOUT IS THEIR OLD SYSTEM'S, ON PURPOSE. The counter staff have read
 *  thousands of these: the three figures on one line, the scheme beneath
 *  them, then `NN name qty price`, then the shop block. Rearranging it into
 *  something we think is nicer costs them the ability to read it at a glance,
 *  which is the only thing a label is for.
 *
 *  IT RUNS ONTO A SECOND LABEL RATHER THAN TRUNCATING. A ten-line script is
 *  ordinary here, and a quote that silently drops lines seven to ten is a
 *  quote that gets argued about at the counter. Each label carries its own
 *  number, its own header and its own shop block, because they get separated.
 */
export function quoteLabelLines(o: {
  lines: { name: string; quantity: number; price: number }[];
  /** What the three figures across the top say. `levy` is what the patient
   *  is left with, which is the figure the whole label exists to state. */
  admin: number; gross: number; levy: number;
  scheme?: string;
  /** Who it is for, and which script it belongs to. Their old system printed
   *  neither, and a label with no name on it is one that gets handed to the
   *  wrong person at a counter with four people at it. */
  patient?: string;
  rx_number?: string;
  /** Who priced it, so a query at the counter has somebody to ask. */
  quoted_by?: string;
  /** How long the prices hold. A quote that outlives its prices is worse
   *  than no quote: the patient comes back in a month with January's figures
   *  and an argument attached. Their old system had no date on it at all. */
  holds_days?: number;
  pharmacy_name?: string;
  pharmacy_address?: string;
  pharmacy_phone?: string;
  quoted_at?: string;
  /** False where the quote has been kept against the patient's record, which
   *  is the one fact a patient waving a label at the counter needs settled.
   *  Their old system printed "Not Stored." for the same reason. */
  stored?: boolean;
}, width = 40): Line[] {
  const out: Line[] = [];
  const when = new Date(o.quoted_at ?? Date.now());
  const stamp = when.toLocaleDateString("en-GB",
    { day: "2-digit", month: "short", year: "numeric" })
    + " " + when.toLocaleTimeString("en-GB",
      { hour: "2-digit", minute: "2-digit" });

  const pages = Math.max(1, Math.ceil(o.lines.length / QUOTE_LINES_PER_LABEL));
  for (let page = 0; page < pages; page++) {
    // The number and the date on every label, because they come apart in a
    // bag and a half-quote with no date on it is not evidence of anything.
    const head = `QUOTE  ${stamp}`;
    const num = `${page + 1}/${pages}`;
    out.push({
      text: (head + " ".repeat(Math.max(1, width - head.length - num.length))
             + num).slice(0, width),
      bold: true,
    });
    out.push({ text: "-".repeat(width) });

    // The three figures the counter reads first. Shortened labels rather
    // than wrapped ones: a figure that wrapped onto its own line would be
    // read as belonging to the line beneath it.
    // TRUNCATED LIKE EVERY OTHER LINE. This one was not, so a four-figure
    // gross ran off the right-hand edge of the sticker carrying the levy -
    // the one number on the label the patient is actually being asked for -
    // with it.
    out.push({
      text: (`Admin:${o.admin.toFixed(2)}  Gross:${o.gross.toFixed(2)}  `
             + `Levy:${o.levy.toFixed(2)}`).slice(0, width),
    });
    // Said either way. A blank where the scheme goes reads as a scheme the
    // label failed to print, not as a patient who has none.
    out.push({ text: `Medical Aid: ${o.scheme || "none — cash"}`.slice(0, width) });
    // WHO IT IS FOR. Said before the medicines, because that is the order
    // somebody checks it in when they pick the right bag off the shelf.
    if (o.patient) {
      out.push({ text: `For: ${o.patient}`.slice(0, width), bold: true });
    }
    if (o.rx_number) out.push({ text: `Script: ${o.rx_number}`.slice(0, width) });

    // A CHARACTER TOO WIDE, ON EVERY ROW, SINCE THIS WAS WRITTEN.
    //
    // The row below is `nn` + ` ` + name + ` ` + qty + price, which is
    // 2 + 1 + nameW + 1 + qtyW + priceW. With nameW = width - 3 - qtyW -
    // priceW that sums to width + 1 - so every item row overhung the paper
    // by one character and the thermal head clipped it without saying so.
    // Not sometimes and not on long names: always, on every line of every
    // quote. The two spaces are 2, not 3.
    // AND THE MONEY COLUMNS GIVE FIRST ON A NARROW ROLL.
    //
    // `nameW` had a floor of 8 under it, which quietly broke the arithmetic
    // above rather than honouring it: on a 38mm roll - 23 ESC/POS columns -
    // 23 - 4 - 7 - 9 is 3, the floor lifted it to 8, and the row came out at
    // 28 characters on a 23 character label. The floor is right in itself; a
    // name cut to three characters names no medicine. What was wrong is
    // which column paid for it. A price needs six characters and a quantity
    // four, so those shrink to their own floors before the name loses
    // anything.
    let qtyW = 7, priceW = 9;
    while (width - 4 - qtyW - priceW < 8 && (qtyW > 4 || priceW > 6)) {
      if (priceW > 6) priceW -= 1; else qtyW -= 1;
    }
    const nameW = Math.max(4, width - 4 - qtyW - priceW);
    const slice = o.lines.slice(page * QUOTE_LINES_PER_LABEL,
                                (page + 1) * QUOTE_LINES_PER_LABEL);
    slice.forEach((l, i) => {
      const n = String(page * QUOTE_LINES_PER_LABEL + i + 1).padStart(2, "0");
      const name = l.name.toUpperCase().slice(0, nameW).padEnd(nameW);
      const qty = l.quantity.toFixed(2).padStart(qtyW);
      const price = l.price.toFixed(2).padStart(priceW);
      // CUT TO THE PAPER AS THE LAST ACT, whatever the arithmetic above
      // worked out. On a roll narrow enough that even the floors do not
      // fit, something has to give, and a row clipped by this is visibly
      // short where a row clipped by the thermal head is silently wrong.
      out.push({ text: `${n} ${name} ${qty}${price}`.slice(0, width) });
    });

    out.push({ text: o.stored ? "Stored." : "Not stored." });
    // The date the figures stop being true, and the person who worked them
    // out. Both are asked for at the counter a week later, and neither can be
    // reconstructed from a label that does not carry them.
    if (o.holds_days) {
      const until = new Date(when.getTime() + o.holds_days * 86_400_000);
      out.push({
        text: `Prices hold to ${until.toLocaleDateString("en-GB",
          { day: "2-digit", month: "short", year: "numeric" })}`.slice(0, width),
      });
    }
    if (o.quoted_by) out.push({ text: `Quoted by ${o.quoted_by}`.slice(0, width) });
    out.push({ text: "" });

    if (o.pharmacy_name) {
      out.push({ text: o.pharmacy_name.toUpperCase().slice(0, width), bold: true });
    }
    for (const row of wrapTo(o.pharmacy_address || "", width)) {
      out.push({ text: row });
    }
    if (o.pharmacy_phone) {
      out.push({ text: `TEL: ${o.pharmacy_phone}`.slice(0, width) });
    }
    // Fed at the end of each label so the next one starts on its own.
    out.push({ text: "", feed: 3 });
  }
  return out;
}

/** For the driver: which bag, and which door.
 *
 *  Read at a gate, one-handed, often in bad light. So the name and the address
 *  are the whole label and everything else is small - a driver does not need
 *  the strength of the medicine and must not be shown it, because a delivery
 *  label is read by whoever takes the bag at the other end.
 *
 *  ONE STICKER. THAT IS THE WHOLE OF THIS REWRITE.
 *
 *  This used to write seventeen rows and hand them to the drawing, which split
 *  them across as many stickers as that needed and said nothing. On the roll
 *  the pharmacy actually runs, a sticker holds nine: the patient and the
 *  address came out on one and the script number on the next, and a driver
 *  sticks ONE of those on a bag. A photograph of exactly that is what started
 *  this.
 *
 *  So the caller passes `rows` - what `shellPrinter.stickerRows()` says this
 *  till's roll holds - and the label is built to fit it. Four things are
 *  never dropped, because without any one of them the label has failed at
 *  the gate:
 *
 *      who it is for, where it goes, their telephone number,
 *      and which bag this is.
 *
 *  Everything else is offered in order and left off when there is no room.
 *  A label with no room for the return address is a worse label; a label
 *  whose address is on a sticker still in the printer is not a label.
 *
 *  `rows` left out means "no limit", which is the honest answer for a
 *  continuous receipt roll with no die-cut on it at all.
 */
export function deliveryLabelLines(o: {
  patient_name: string; address?: string; phone?: string;
  rx_number: string; items?: number; pharmacy_name?: string;
  pharmacy_phone?: string;
  /** The pharmacy's street, so a bag that goes astray can be returned. */
  pharmacy_address?: string;
  /** Who to ask about it. A driver at a gate with a question needs a name,
   *  and the dispenser's is the one that answers it. */
  dispensed_by?: string;
  /** When it was made up, so an undelivered bag can be aged. */
  when?: string;
}, width = 32, rows = 0): Line[] {
  const rowsIn = (ls: Line[]) =>
    ls.reduce((n, l) => n + (l.double || l.tall ? 2 : 1) + (l.feed ?? 0), 0);

  // WHICH BAG, ON THE SAME LINE AS THE WORD DELIVERY.
  //
  // These were two rows for one short fact. On a sticker that holds nine,
  // a row spent on the word DELIVERY alone is a row the address does not get.
  const banner = `DELIVERY ${o.rx_number}`.trim();
  const head: Line[] = banner.length <= width
    ? [{ text: banner, bold: true }]
    : [{ text: "DELIVERY", bold: true },
       { text: o.rx_number.slice(0, width), bold: true }];

  // THE NAME, AS BIG AS IT FITS AND NO BIGGER.
  //
  // Double-width halves the columns, so a long Zimbabwean surname wrapped to
  // two double rows - four rows of a nine-row sticker for one name. Where it
  // does not fit in one, it is set at ordinary size and bold instead, which
  // is still the biggest thing on the label and leaves the address its room.
  const big = wrapTo(o.patient_name.toUpperCase(), Math.floor(width / 2));
  const name: Line[] = big.length <= 1
    ? big.map((row) => ({ text: row, bold: true, double: true }))
    : wrapTo(o.patient_name.toUpperCase(), width)
        .map((row) => ({ text: row, bold: true }));

  // WHERE IT GOES. Tidied first: see `tidyAddress` for what a live one looks
  // like before it is.
  const clean = tidyAddress(o.address || "");
  const where: Line[] = clean
    ? wrapTo(clean, width).map((row) => ({ text: row }))
    // Said rather than left blank. A driver holding a bag with no address
    // needs to know it is missing, not to wonder whether the printer cut it
    // off.
    : [{ text: "NO ADDRESS ON FILE", bold: true }];

  const tel: Line[] = o.phone
    ? [{ text: `Tel. ${o.phone}`.slice(0, width), bold: true }]
    : [];

  // THE SMALL PRINT, AS TWO LINES THAT CAN BE DROPPED SEPARATELY.
  //
  // How many bags, when it was made up, and who by: three facts a gate asks
  // about once in fifty deliveries, which used to have a row each. As one
  // joined string they wrapped mid-phrase - `1 item 22/12/2026, 14:28 by` /
  // `Ethel Bare` - so they are two short lines instead, and the second goes
  // first when the sticker is small.
  //
  // Seconds are dropped from the time, and the comma a locale puts between
  // the date and it. `14:28:28` is a precision nobody has ever needed about a
  // bag, on a line that is short of characters.
  const stamp = (o.when || "")
    .replace(/(\d{1,2}:\d{2}):\d{2}/, "$1")
    .replace(/,\s+/g, " ")
    .trim();
  const bag = [
    o.items ? `${o.items} ${o.items === 1 ? "item" : "items"}` : "",
    stamp,
  ].filter(Boolean).join("   ");

  // WHERE IT CAME FROM, which is what gets a lost bag back.
  //
  // THE NAME AND THE TELEPHONE NUMBER ON ONE LINE WHERE THEY FIT, because
  // between them they are the whole of "ring these people" and two rows is
  // what a small sticker does not have. The street follows separately and is
  // the first thing dropped: somebody holding a bag rings before they walk.
  const sender = o.pharmacy_name ? `From ${o.pharmacy_name}` : "";
  const together = sender && o.pharmacy_phone
    ? `${sender}  ${o.pharmacy_phone}` : "";
  const fromLine: Line[] = together && together.length <= width
    ? [{ text: together, bold: true }]
    : sender ? [{ text: sender.slice(0, width), bold: true }] : [];
  // Only on its own row when it could not ride with the name above.
  const fromPhone: Line[] =
    o.pharmacy_phone && !(together && together.length <= width)
      ? [{ text: o.pharmacy_phone.slice(0, width) }] : [];
  const fromWhere: Line[] = o.pharmacy_address
    ? wrapTo(tidyAddress(o.pharmacy_address), width)
        .map((row) => ({ text: row }))
    : [];

  // No medicine names, at any size of sticker. What is in the bag is between
  // the pharmacy and the patient, and this label is read by whoever opens the
  // gate.
  const must: Line[] = [...head, ...name, ...where, ...tel];

  // OFFERED IN THIS ORDER, AND LEFT OFF FROM THE BOTTOM WHEN THE ROOM RUNS
  // OUT. Each entry stands on its own, so a sticker with room for two of
  // them takes the two that matter rather than the first thing that fits.
  //
  // The order is what somebody holding the bag needs next, after the four
  // facts above that are never dropped:
  //
  //   the rule           it separates the address from everything under it,
  //                      and an address that runs into small print is the
  //                      thing being read wrong at a gate.
  //   how many, and when the recipient counts the bags against it, and an
  //                      undelivered one can be aged.
  //   who it is from     what gets a bag found in a taxi back. Name and
  //                      telephone number together where they fit.
  //   the sender's phone only when it could not ride with the name above,
  //                      and ABOVE the dispenser rather than below: somebody
  //                      holding a bag they cannot deliver needs a number to
  //                      ring, and that number reaches the pharmacy whether
  //                      or not the person who made it up is in today.
  //   who made it up     a name for the gate to ask for once it is ringing.
  //   the sender's street a bag is rung about before it is walked back.
  const offers: Line[][] = [
    [{ text: "-".repeat(width) }],
    bag ? wrapTo(bag, width).map((row) => ({ text: row })) : [],
    fromLine,
    fromPhone,
    o.dispensed_by
      ? wrapTo(`Made up by ${o.dispensed_by}`, width)
          .map((row) => ({ text: row }))
      : [],
    fromWhere,
  ];

  const lines = [...must];
  const budget = rows > 0 ? rows : Number.MAX_SAFE_INTEGER;
  for (const offer of offers) {
    if (!offer.length) continue;
    if (rowsIn(lines) + rowsIn(offer) > budget) continue;
    lines.push(...offer);
  }

  // FED SO THE NEXT STICKER STARTS ON ITS OWN, and counted against the budget
  // like anything else: a feed that pushes the label onto a second sticker is
  // the fault this function exists to stop.
  const spare = budget - rowsIn(lines);
  if (spare > 0) lines.push({ text: "", feed: Math.min(3, spare) - 1 });
  return lines;
}

export function labelLines(l: Label, width = 32): Line[] {
  const lines: Line[] = [];
  const wrap = (text: string, w: number): string[] => {
    const words = String(text || "").split(/\s+/).filter(Boolean);
    const out: string[] = [];
    let row = "";
    for (const word of words) {
      if (!row) row = word;
      else if ((row + " " + word).length <= w) row += " " + word;
      else { out.push(row); row = word; }
    }
    if (row) out.push(row);
    return out;
  };

  // The medicine's name, in full, however many rows it takes.
  //
  // It was cut to the roll's width, so "SODIUM CHLORIDE 0.9% 1000ML" printed as
  // "SODIUM CHLORIDE 0.9% 1000M" — the strength silently losing its last
  // letter. A truncated name on a dispensing label is not cosmetic: it is the
  // line a patient reads to know what is in the box, and 1000M is not a unit.
  // Long names wrap; a word longer than the roll is broken rather than clipped,
  // because there is no shorter true answer.
  // Same rule as the other two label paths: the strength is appended only
  // where the name does not already carry it. See `formulation.fullName`.
  const wholeName = spoken(l, "name", onTheLabel(l));
  const nameRows = wrap(wholeName, width).flatMap((row) =>
    row.length <= width
      ? [row]
      : (row.match(new RegExp(`.{1,${width}}`, "g")) ?? [row]));
  for (const row of (nameRows.length ? nameRows : [wholeName])) {
    lines.push({ text: row, bold: true });
  }
  // No money on a dispensing label. "1 Capsule x0.19" is a price on a sticker
  // that goes on a box and then into somebody's bag, where it tells the patient
  // nothing they need and tells anybody who sees it what they paid. The receipt
  // is where money belongs; this label says what to take.
  // `dosage_form` is a classification, never a counting noun - see
  // formulation.handedOver, which is why this is not built here.
  const qty = spoken(l, "qty", l.quantity ? handedOver(l) : "");
  if (qty) lines.push({ text: qty });

  // Half width, because double-height glyphs are also double-wide.
  const dose = spoken(l, "dose", l.dosage_instructions || "As directed");
  for (const row of wrap(dose.toUpperCase(), Math.floor(width / 2))) {
    lines.push({ text: row, bold: true, double: true });
  }

  const warn = spoken(l, "warn", l.warnings || "");
  if (warn) {
    lines.push({ text: "-".repeat(width) });
    for (const row of wrap(warn.toUpperCase(), width)) {
      lines.push({ text: row, bold: true });
    }
  }

  lines.push({ text: "-".repeat(width) });
  const batch = spoken(l, "batch", [
    // See print.ts: the words where the number would be, never a blank line.
    l.batch_number ? `Batch. ${l.batch_number}`
                   : (l.batch_note ? l.batch_note : ""),
    l.expiry_date ? `Exp. ${new Date(l.expiry_date).toLocaleDateString("en-GB")}`
                  : (l.expiry_note ? l.expiry_note : ""),
  ].filter(Boolean).join("  "));
  if (batch) lines.push({ text: batch.slice(0, width) });

  /* NOT EVERY STICKER HAS A PATIENT. A prepack made out of a drum goes on a
     shelf and is sold over the counter, so there is nobody to name - and an
     unconditional push put a blank bold line where the name would be, which
     on a 42mm sticker reads as a name that failed to print. The sheet printer
     in `print.ts` has always guarded this; the roll did not. */
  const who = spoken(l, "patient", l.patient_name || "");
  if (who) lines.push({ text: who.slice(0, width), bold: true });
  const when = spoken(l, "when",
    new Date(l.dispensed_at).toLocaleString("en-GB", { hour12: false }));
  if (when) lines.push({ text: when });
  const by = spoken(l, "by", l.dispensed_by ? `Disp by. ${l.dispensed_by}` : "");
  if (by) lines.push({ text: by.slice(0, width) });
  const doc = spoken(l, "doc", l.doctor_name ? `Doc. ${l.doctor_name}` : "");
  if (doc) lines.push({ text: doc.slice(0, width) });

  const ref = spoken(l, "ref", [
    l.rx_number ? `Rx. ${l.rx_number}` : "",
    l.item_count > 1 ? `${l.item_number}/${l.item_count}` : "",
    l.branch_code ? `[${l.branch_code}]` : "",
  ].filter(Boolean).join(" "));
  if (ref) lines.push({ text: ref.slice(0, width) });

  // Whose pharmacy dispensed it, then how to reach them.
  //
  // The name and the street were taken off to save lines on a small sticker, on
  // the reasoning that the bag already says it. A bag is not what a patient
  // still has at ten at night, and a box that cannot say where it came from is a
  // box nobody can query or return. Shop, street, then the number in bold,
  // because that is the order the questions come in.
  lines.push({ text: "-".repeat(width) });
  const shop = spoken(l, "shop", l.branch_name || l.pharmacy_name || "");
  const where = spoken(l, "where", l.branch_address || l.pharmacy_address || "");
  if (shop) lines.push({ text: shop.slice(0, width), bold: true });
  // The street wraps rather than losing its town to a slice: "114 Samora Machel
  // Avenue, Harare" cut at 32 characters loses the one word that places it.
  if (where) for (const row of wrap(where, width)) lines.push({ text: row });
  const phone = l.branch_phone || l.pharmacy_phone;
  const tel = spoken(l, "tel", phone ? `Tel: ${phone}` : "");
  if (tel) lines.push({ text: tel.slice(0, width), bold: true });

  return lines;
}

/** Print labels on the label roll. One document per label, so each is cut. */
export async function printLabelsOnAgent(labels: Label[], copies = 1, width = 32) {
  // The same refusal as the print dialog: a label without its batch and expiry
  // does not reach the roll either, whichever route the till takes.
  const { printable } = splitPrintable(labels);
  const sheet = Array.from({ length: Math.max(1, copies) }, () => printable).flat();
  for (const label of sheet) {
    await call<{ printed: boolean }>("/print", {
      lines: labelLines(label, width),
      cut: true,
      open_drawer: false,
      role: "label",
    }, 15000);
  }
  return { printed: sheet.length };
}
