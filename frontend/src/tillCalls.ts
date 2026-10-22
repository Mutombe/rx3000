/** What the counter has been called about, and what it has put off.
 *
 *  WHY A MODULE AND NOT STATE IN A COMPONENT
 *
 *  Three places need the same three facts and none of them is the parent of
 *  the others: the prompt that appears on every screen, the till's own
 *  Awaiting-payment list, and the till's basket. "Deal with it later" has to
 *  mean something on a screen the prompt does not render.
 *
 *  So it is one small store, deliberately not a context: a context would have
 *  to wrap the application and re-render it on every poll, and what is being
 *  shared is four numbers.
 *
 *  WHY SESSION STORAGE AND NOT A COLUMN
 *
 *  Putting something off is a fact about one person at one counter for the
 *  next few minutes. It is not a fact about the sale: another cashier at
 *  another till has not put it off, and the same cashier tomorrow has not
 *  either. A column would make it the sale's business and a second thing to
 *  clear, and the one it would get wrong is the handover - the shift ends, the
 *  next person sits down, and the bag is still marked "later" by somebody who
 *  has gone home.
 *
 *  It survives a reload, because a till is reloaded mid-shift for all sorts of
 *  reasons and a prompt that comes back the moment the page does is a prompt
 *  people learn to dread.
 */

const KEY = "rx5000.till.later";

/** A bag somebody chose to come back to. */
export interface PutOff {
  id: number;
  /** What was owed when it was put off. */
  owed: number;
  /** When, so the list can say how long it has been waiting. */
  at: number;
}

type Listener = () => void;
const listeners = new Set<Listener>();

/** Whether the counter is mid-sale, so the prompt stays out of the way.
 *
 *  Not stored. It is true for as long as there are lines in the basket and
 *  false the moment there are not, which is a fact about this tab and this
 *  minute. Written by the till, read by the prompt.
 */
let busy = false;

function read(): PutOff[] {
  try {
    const raw = window.sessionStorage.getItem(KEY);
    if (!raw) return [];
    const rows = JSON.parse(raw);
    return Array.isArray(rows) ? rows.filter((r) => typeof r?.id === "number") : [];
  } catch {
    // A private window, blocked site data, or something else wrote nonsense
    // into the key. An empty list means every call is prompted for, which is
    // the safe direction: the worst case is one prompt too many, not a payment
    // nobody is told about.
    return [];
  }
}

function write(rows: PutOff[]): void {
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify(rows));
  } catch {
    // Same reasoning. The in-memory notify below still happens, so the current
    // page behaves correctly; only surviving a reload is lost.
  }
  listeners.forEach((fn) => fn());
}

/** Everything put off, oldest first. */
export function putOff(): PutOff[] {
  return read().sort((a, b) => a.at - b.at);
}

/** Is this bag one somebody said they would come back to? */
export function isPutOff(id: number): boolean {
  return read().some((r) => r.id === id);
}

/** Come back to this one later.
 *
 *  The amount is kept with it, because what is owed is the thing that changes:
 *  a claim answered after the bag reached the counter moves the figure, and a
 *  bag put off at four dollars and now wanting forty is a NEW call rather than
 *  one somebody has already decided about.
 */
export function putItOff(id: number, owed: number): void {
  const rows = read().filter((r) => r.id !== id);
  rows.push({ id, owed, at: Date.now() });
  write(rows);
}

/** Settled, cancelled, or no longer waiting. */
export function forget(id: number): void {
  const rows = read();
  if (!rows.some((r) => r.id === id)) return;
  write(rows.filter((r) => r.id !== id));
}

/** Drop anything that is no longer waiting to be paid for.
 *
 *  Called with the live list on every poll. Without this, a bag put off and
 *  then settled by the cashier beside you stays marked "later" for the rest of
 *  the shift and the Awaiting-payment list keeps a row at the top that is not
 *  there any more.
 */
export function keepOnly(ids: number[]): void {
  const live = new Set(ids);
  const rows = read();
  const kept = rows.filter((r) => live.has(r.id));
  if (kept.length !== rows.length) write(kept);
}

/** What this bag was owed when it was put off, or null if it was not. */
export function owedWhenPutOff(id: number): number | null {
  const row = read().find((r) => r.id === id);
  return row ? row.owed : null;
}

/** The till says whether somebody is mid-sale at the counter. */
export function setBusyAtCounter(value: boolean): void {
  if (busy === value) return;
  busy = value;
  listeners.forEach((fn) => fn());
}

/** Is somebody mid-sale at the counter right now? */
export function busyAtCounter(): boolean {
  return busy;
}

/** Tell me when any of this changes. Returns the unsubscribe. */
export function subscribe(fn: Listener): () => void {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}
