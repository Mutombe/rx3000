/** One way of reading what somebody typed into a search box.
 *
 *  The companion of `backend/app/services/searching.py`, for the lists this
 *  product already holds in memory — the prescribers, mainly, which are
 *  fetched whole and filtered on the screen rather than at the server.
 *
 *  THE SAME TWO FAULTS, IN TYPESCRIPT. A phrase was compared against a joined
 *  string with `.includes`, so "machingura a" matched nothing while
 *  "a machingura" matched, and the order a person happens to type a name in
 *  decided whether their prescriber existed. And a near miss was silence: one
 *  letter out and the next thing offered is a button that creates a second
 *  record for somebody already on file, with no practice number on it, which
 *  is a refused claim three weeks later.
 */

/** How many words of a query are used. */
const MOST_WORDS = 5;

/** How alike two words have to be before one is offered as the other.
 *
 *  The same figure the server uses, and chosen the same way: a letter
 *  doubled, dropped or swapped scores 0.80 to 0.95, and two different names
 *  of a similar shape score about 0.67. See the note in `searching.py`.
 */
export const CLOSE_ENOUGH = 0.7;

/** Below this, a word is matched from the front or not at all. */
const TOO_SHORT_TO_GUESS = 4;

/** What was typed, as the words a search should narrow on. */
export function words(typed: string, most = MOST_WORDS): string[] {
  return (typed || "").split(/\s+/).filter(Boolean).slice(0, most);
}

/** Whether every word of `typed` appears somewhere in `haystack`.
 *
 *  AND across the words, which is what a person means by typing more of
 *  them: "Machingura A" asks for a row with both, in either order.
 */
export function matches(typed: string, haystack: string): boolean {
  const hay = (haystack || "").toLowerCase();
  const asked = words(typed);
  if (!asked.length) return true;
  return asked.every((word) => hay.includes(word.toLowerCase()));
}

/** How alike two words are, 0 to 1.
 *
 *  Dice's coefficient over pairs of letters: the share of two-letter runs the
 *  two words have in common. It is a few lines rather than a dependency, it
 *  is symmetric, and on the mistakes people actually make it lands in the
 *  same place as the server's measure — which matters, because a dispenser
 *  should not be offered a spelling on one screen and refused it on another.
 */
export function alike(a: string, b: string): number {
  const one = (a || "").toLowerCase();
  const two = (b || "").toLowerCase();
  if (!one || !two) return 0;
  if (one === two) return 1;
  if (one.length < TOO_SHORT_TO_GUESS) return two.startsWith(one) ? 1 : 0;
  if (one.length < 2 || two.length < 2) return 0;

  const pairs = (word: string) => {
    const out: string[] = [];
    for (let at = 0; at < word.length - 1; at++) out.push(word.slice(at, at + 2));
    return out;
  };
  const mine = pairs(one);
  const theirs = pairs(two);
  // Each pair is spent once, so a repeated run cannot be matched twice and
  // score a short word as a long one.
  const left = [...theirs];
  let shared = 0;
  for (const pair of mine) {
    const at = left.indexOf(pair);
    if (at >= 0) { left.splice(at, 1); shared++; }
  }
  return (2 * shared) / (mine.length + theirs.length);
}

/** The rows near enough to what was typed to be worth offering back.
 *
 *  Best first, and an empty list where nothing was close — which is a real
 *  answer and is said as one rather than drawn as an empty row.
 */
export function closeTo<T>(typed: string, rows: T[], said: (row: T) => string,
                           most = 3, floor = CLOSE_ENOUGH): T[] {
  const asked = words(typed).map((w) => w.toLowerCase());
  if (!asked.length) return [];

  const scored: { score: number; at: number; row: T }[] = [];
  rows.forEach((row, at) => {
    const hay = (said(row) || "").split(/\s+/).filter(Boolean);
    if (!hay.length) return;
    // Each typed word takes its best match among the row's own words, and the
    // row is scored on the worst of those: a row that answers one word well
    // and ignores the other is not what was asked for.
    const best = asked.map((word) =>
      hay.reduce((top, part) => Math.max(top, alike(word, part)), 0));
    const score = Math.min(...best);
    if (score >= floor) scored.push({ score, at, row });
  });

  scored.sort((x, y) => (y.score - x.score) || (x.at - y.at));
  return scored.slice(0, most).map((s) => s.row);
}
