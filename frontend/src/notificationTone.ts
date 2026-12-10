/** How serious a notification is, settled in one place.
 *
 *  THE BUG THIS FIXES
 *
 *  Three producers write `urgency` and they do not agree on the vocabulary:
 *
 *    services/transfer_notes.py   "needs_attention"  (x4)
 *    services/stock_watch.py      "needs_attention" | "ordinary"
 *    services/hr_diary.py         "urgent"          | "ordinary"
 *
 *  Both readers - the bell and the page - tested `urgency === "needs_attention"`
 *  and nothing else. So every HR warning the diary raises at `urgent` has
 *  always drawn exactly like an ordinary one: a practising certificate that
 *  has LAPSED, a payroll that was never run, a leave request nobody answered,
 *  a contract ending in three days. The sweep got the seriousness right and
 *  the screen threw it away.
 *
 *  `qa/a-reminder-that-arrives-nightly-is-not-a-reminder.py` even guards the
 *  producer side of it - its plant is "a lapsed certificate reported at
 *  ordinary urgency" - so the data was proven correct the whole time it was
 *  being rendered flat.
 *
 *  Hence one function, read by both surfaces. A fourth spelling lands on
 *  `ordinary` deliberately rather than by accident, and there is one place to
 *  add it.
 *
 *  THE COLOURS ARE THE PRODUCT'S STATE COLOURS, NOT NEW ONES
 *
 *  `entityTone.ts` states the rule: green, amber and red mean *states* here -
 *  fine, warning, stop - and a state colour always wins. Seriousness is a
 *  state, so it takes them rather than borrowing a hue from the entity axis:
 *
 *    urgent     --danger   it has already gone wrong, or the date has passed
 *    attention  --warn     somebody must look at this
 *    ordinary   --info     worth knowing; `--info` is this product's
 *                          "asked and not yet answered"
 *
 *  Where a given notice sits is the producer's call, not this file's: moving
 *  expired stock from amber to red is one word at its `tell()`, which is where
 *  the pharmacy's judgement about it belongs.
 */
export type Seriousness = "urgent" | "attention" | "ordinary";

/** Every word any producer actually writes, mapped onto the three. */
const SAID: Record<string, Seriousness> = {
  urgent: "urgent",
  critical: "urgent",
  needs_attention: "attention",
  attention: "attention",
  warning: "attention",
  ordinary: "ordinary",
  info: "ordinary",
};

export function serious(urgency: string | null | undefined): Seriousness {
  return SAID[(urgency || "").trim().toLowerCase()] ?? "ordinary";
}

/** The class that paints the row's left edge. One name, both surfaces. */
export function seriousClass(urgency: string | null | undefined): string {
  return `is-${serious(urgency)}`;
}
