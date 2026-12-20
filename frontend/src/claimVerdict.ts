import { sentence } from "./api";

/** What a claim came to, as a word, a badge and a mark down the row.
 *
 *  WHY THIS IS ITS OWN FILE
 *
 *  It lived inside `DispensingHistory`, which is the page the counter asked
 *  to have "perfect" and the only page that had it. The worklist's own
 *  history and the patient's history list the same dispensings and showed
 *  nothing: the same row, on three screens, with the refused one marked on
 *  one of them. Asked for directly - "the default history in the shortlist
 *  there and the patient history as well we should be able to see the items
 *  color coded to the left ... like in the dispensary history page".
 *
 *  Three screens reading one function is the point. A second copy is how two
 *  of them come to disagree about what a shortfall is, and the one that
 *  disagrees is the one somebody is reading at the time.
 *
 *  THREE WAYS AT ONCE AND NOT ONE, which is the rule the original carried and
 *  this keeps. The word is the answer; the badge's colour makes it findable
 *  while scrolling; the mark down the left of the row is what carries at
 *  arm's length. Colour is never alone - every verdict here has a word, and a
 *  screen that draws only the mark is a screen that has dropped half of it.
 */
export interface Verdict { word: string; badge: string; row: string }

export function verdict(status: string, liable: number,
                        byHand = false): Verdict | null {
  /* KEYED BY HAND IS ITS OWN ANSWER, and it outranks the good news.
   *
   * Two claims reading "Accepted" got there by different routes: one the
   * funder answered on the switch, one somebody typed off a printed advice.
   * That is the difference between "they said so" and "we said so", and it
   * is the first thing an auditor separates - so a hand-keyed claim that
   * went well is BLUE rather than green. Asked for: "manual claims, which
   * should be blue of course".
   *
   * It does NOT outrank bad news. A rejected claim is rejected whoever
   * recorded it, and a reversal is a reversal; those are the rows somebody
   * has to act on, and dressing them in the quieter colour would hide the
   * work behind a provenance note. So this sits after the refusals and
   * before the approvals, which is exactly where it belongs: it changes how
   * a settled claim reads, and never how an unsettled one does.
   */
  const manual = (): Verdict => ({ word: "By hand", badge: "info",
                                   row: "is-manual" });
  /* NO CLAIM IS AN ANSWER, NOT AN ABSENCE.
   *
   * This returned null and the row was drawn exactly as it always was, on
   * the reasoning that no mark IS the answer to "was there a claim". At a
   * glance down a list that is not true: an unmarked row reads as a row
   * nobody has got to yet, and cash scripts are most of the list. Asked for
   * directly - "for the cash, they can have a gray coloring to their left
   * just as much as the medical aids have green".
   *
   * Grey rather than a colour, because it is not a verdict: nobody
   * adjudicated it and nothing can go wrong with it later. It says the
   * money is settled and there is no funder in the story. */
  if (!status) {
    return { word: "Cash", badge: "muted", row: "is-cash" };
  }
  /* REVERSED OUTRANKS EVERYTHING. A claim taken back is not a shortfall and
     not a payment, whatever it was before it was reversed. */
  if (status === "reversed") {
    return { word: "Reversed", badge: "bad", row: "is-reversed" };
  }
  if (status === "rejected") {
    return { word: "Rejected", badge: "bad", row: "is-rejected" };
  }
  if (status === "deferred") {
    return { word: "Not sent", badge: "warn", row: "is-shortfall" };
  }
  if (status === "submitted") {
    return { word: "With the funder", badge: "waiting", row: "" };
  }
  // Past the refusals: from here the claim settled, and HOW it settled is
  // the useful thing to say.
  if (byHand) return manual();
  /* APPROVED WITH A LEVY ON IT IS A SHORTFALL to the person at the counter,
     whatever the funder called it - the same reading the Shortfalls tab
     takes, so the row and the tab cannot disagree. */
  if (liable > 0.005) {
    return { word: "Shortfall", badge: "warn", row: "is-shortfall" };
  }
  if (status === "approved" || status === "settled" || status === "partial") {
    return { word: "Accepted", badge: "ok", row: "is-accepted" };
  }
  return { word: sentence(status), badge: "muted", row: "" };
}

/** The row's classes, for a table that wants the mark and nothing else.
 *
 *  A CASH SALE GETS NO MARK AT ALL, which is itself the answer to "was there
 *  a claim on this one" - so a row with no claim behind it returns just the
 *  base class and is drawn exactly as it always was.
 */
export function rowTone(status: string, liable: number,
                        byHand = false): string {
  const said = verdict(status || "", liable || 0, byHand);
  return `dh-row${said?.row ? ` ${said.row}` : ""}`;
}
