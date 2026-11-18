/** What a status MEANS, decided in one place.
 *
 *  WHY THIS FILE EXISTS.
 *
 *  Thirteen screens each carried their own map from a status to a colour, and
 *  they disagreed. A rejected claim was red on Claiming and on the fiscal day,
 *  `bad` on the claim detail, and **amber** on Admin - the same refusal,
 *  painted three ways, so the colour taught the counter nothing and had to be
 *  read past to the word underneath. Asked for from the counter: failed in
 *  red, allowed and answered in green.
 *
 *  A colour is a claim about a fact. One fact, one claim, one place.
 *
 *  DECIDED BY WORD FAMILY, NOT BY A LIST. A status this file has never seen
 *  still has to come out somewhere sensible, because the backend adds them
 *  faster than any list is maintained - `unsendable`, `short_paid` and
 *  `unproven` all arrived after the maps above were written, and every one of
 *  them fell through to the default and drew grey. So the families are matched
 *  on the stem of the word: anything that *rejects*, *refuses*, *declines* or
 *  *fails* is a refusal, whatever noun the backend wraps it in.
 *
 *  THE THREE THAT LOOK GOOD AND ARE NOT, each of which was wrong somewhere:
 *
 *    `credited`  a credit note CANCELS a sale. It is not money taken, and a
 *                sale is void OR credited - two statuses that both mean
 *                cancelled. Green here would have counted a refund as a
 *                success.
 *    `reversed`  a deliberate undo. Nothing failed and nothing succeeded.
 *    `closed`    an ending, not an outcome. A closed case may have gone
 *                either way.
 *
 *  AND ONE THAT LOOKS BAD AND IS NOT: `deferred`. The fund has not refused,
 *  it has not answered yet - which is why the till deliberately does not
 *  treat it as a refusal when deciding whether stock is paid for.
 */

/** The five things a status can be. */
export type Tone = "ok" | "warn" | "bad" | "waiting" | "muted";

/** A refusal. Somebody said no, or it broke. */
const BAD = [
  "reject", "refus", "declin", "fail", "block", "unsendable", "denied",
  "error", "lost", "expired", "overdue", "breach", "unproven",
  "unmatched", "missing",
];

/** Answered, but not in full. Needs a person to look. */
const WARN = [
  "partial", "part_paid", "part-paid", "query", "queried", "dispute",
  "outstanding", "amended", "flagged", "low", "warn",
  // `short` ON ITS OWN, and amber rather than red. A short payment is not a
  // refusal - they paid, just not all of it - and stock that arrived short is
  // two counts disagreeing, which is nobody's fault until somebody looks.
  // Red would accuse. Without the stem `stock_received_short` read as a
  // SUCCESS, because `receiv` is an OK stem and nothing contradicted it.
  "short", "overpaid", "over_paid",
  // A TERMINATED MEMBERSHIP IS AMBER, NOT GREY. Nearly every membership the
  // funder recognises at Care Xpress comes back TERMINATED, and the standing
  // mark is amber constantly and is right to be: the card is real, the number
  // resolves, and it will not pay. Grey would read as "nothing to see".
  "terminated",
];

/** Asked, not yet answered. The absence of an outcome, not an outcome. */
const WAITING = [
  "submit", "pending", "queued", "sent", "request", "asked", "waiting",
  "defer", "despatch", "transit", "out", "processing", "held", "review",
  "rais",
  // IN PROGRESS, NOT AN OUTCOME. An open case has not been answered and an
  // open till has not been closed; neither is a success.
  "open",
];

/** Over, with no verdict either way. Never green. */
const MUTED = [
  "draft", "void", "cancel", "credit", "revers", "closed", "archiv",
  "superseded", "withdrawn", "inactive", "none", "unknown",
];

/** It worked. */
const OK = [
  "approv", "accept", "paid", "done", "receiv", "post", "settl", "match",
  "grant", "deliver", "complete", "live", "active", "convert", "success",
  "eligible", "allowed", "answered", "confirm", "clear", "ready",
  "verified", "enrolled", "passed", "ok",
];

/** Does the word carry any stem in this family?
 *
 *  The families are tried in a fixed order by `verdict`, and THAT is what
 *  settles the overlaps - not anything here. `short_paid` contains `paid`,
 *  `unmatched` contains `match` and `inactive` contains `active`, and each
 *  comes out right only because its own family is asked first.
 */
function hit(word: string, family: string[]): boolean {
  return family.some((stem) => word.includes(stem));
}

/** The tone of a status, decided once.
 *
 *  Order matters and is the whole of the logic. MUTED and BAD are tested
 *  before OK because several of them contain an OK stem - `credited` contains
 *  no OK stem but `short_paid` contains `paid`, and `unsendable` would
 *  otherwise never be reached. WAITING is tested before OK for the same
 *  reason: `sent` contains no OK stem, but `requested` must not read as
 *  `received` and `out` must not be mistaken for an outcome.
 */
export function verdict(status: string | null | undefined): Tone {
  const word = String(status ?? "").trim().toLowerCase().replace(/\s+/g, "_");
  if (!word) return "muted";
  if (hit(word, MUTED)) return "muted";
  if (hit(word, BAD)) return "bad";
  if (hit(word, WARN)) return "warn";
  if (hit(word, WAITING)) return "waiting";
  if (hit(word, OK)) return "ok";
  return "muted";
}

/** The badge class for a status, so a caller writes `badge ${badgeOf(s)}`.
 *
 *  WAITING HAS ITS OWN BADGE, and it is blue. It used to be grey, and grey
 *  says "nothing to see" about a claim the fund has simply not answered yet -
 *  which is the one state a dispensary chases. Blue is the same blue the
 *  charts draw a waiting slice in, so a bar and the badge beside it agree.
 *
 *  `muted` stays grey and is the only tone with no claim in it: a cancelled
 *  sale or a credit note left the question rather than answering it.
 */
export function badgeOf(status: string | null | undefined): string {
  const tone = verdict(status);
  return tone === "bad" ? "danger" : tone;
}

/** The text class, for a figure or a word that carries its own tone. */
export function toneClass(status: string | null | undefined): string {
  const tone = verdict(status);
  return tone === "bad" ? "tone-danger"
    : tone === "ok" ? "tone-ok"
    : tone === "warn" ? "tone-warn"
    : tone === "waiting" ? "tone-waiting"
    : "tone-muted";
}

/** Is a COLUMN about outcomes?
 *
 *  Decided by the column's name and never by its values. A column whose
 *  values happen to resolve to tones is not the same thing as a column about
 *  outcomes: a product list with a row called "active" would otherwise turn
 *  half a stock report green. The name is the author's statement of what the
 *  column holds, and it is the only honest signal available here.
 *
 *  Shared by the report table and the report chart on purpose, so a cell and
 *  the bar drawn from that cell never disagree about whether it is an
 *  outcome at all.
 */
const ABOUT_OUTCOMES = /\b(status|state|outcome|verdict|result|standing)\b/i;

export function isOutcomeColumn(key: string, header = ""): boolean {
  // THE NAME IS SPLIT INTO WORDS FIRST, and that is not tidiness. A word
  // boundary counts `_` as a letter, so `claim_status` - which is what a
  // column is actually called - did not match `status` at all, and the whole
  // feature silently did nothing on every real report. `claimStatus` failed
  // the same way. So: break camelCase, turn everything that is not a letter
  // into a space, and then ask.
  const words = `${key} ${header}`
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replace(/[^A-Za-z]+/g, " ")
    .toLowerCase();
  return ABOUT_OUTCOMES.test(words);
}

/** Is this status a refusal? The till asks this, not what colour it is. */
export function refused(status: string | null | undefined): boolean {
  return verdict(status) === "bad";
}

/** Has the fund answered at all, in full or in part? */
export function answered(status: string | null | undefined): boolean {
  const tone = verdict(status);
  return tone === "ok" || tone === "warn";
}
