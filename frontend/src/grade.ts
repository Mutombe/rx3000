/** Is this figure good or bad? Said in words, and coloured to match.
 *
 *  WHY THIS EXISTS
 *
 *      "we can put color coding, to show perfomance too"
 *      "color coding, to show what we want and what we do not like"
 *
 *  Every tracker in this product shows figures and none of them says whether
 *  a figure is good. $41,200 taken is a fact; whether it is a good month
 *  depends on what was aimed at, what last month did, and what the shop next
 *  door managed. The reader was left to supply all three from memory.
 *
 *  THREE BASES, IN ONE ORDER, AND A FIGURE USES THE BEST IT HAS
 *
 *  All three were asked for, and they are not interchangeable:
 *
 *    against a TARGET      the strongest: somebody committed to a number
 *    against the PERIOD    works with no target, which is most shops
 *    against the OTHERS    works with neither - but it is relative, and
 *                          every shop can be failing while one looks green
 *
 *  So `best()` prefers a target, falls back to the period before, and only
 *  then to the rank. The basis is named in the words, every time, because
 *  "ahead" means three different things here and a reader deciding whether to
 *  act needs to know which one they are being told.
 *
 *  AN UNGRADEABLE FIGURE SAYS SO
 *
 *  No target set, no history to compare, one shop in the group: those are
 *  facts about what is known, not performance. They return `unknown` and a
 *  sentence. They never return `good`, because a false green on a figure
 *  nobody has measured is worse than no colour at all - it is a claim.
 *
 *  DIRECTION IS NEVER GUESSED
 *
 *  More taken is better; more short in the drawer, more dead stock, more
 *  requests that went unsupplied are worse. Nothing here can infer that from
 *  a number, so every call states it. `higherIsBetter: false` is not a
 *  detail: on the drawers card, getting it wrong paints a worsening shrink
 *  figure green.
 */

export type Grade = "good" | "watch" | "poor" | "unknown";

export interface Graded {
  grade: Grade;
  /** What the colour means, in words. Shown beside the figure, never
   *  instead of it. */
  said: string;
}

/** Which way is up for this measure. */
interface Sense {
  /** True where a bigger number is a better one. */
  higherIsBetter?: boolean;
  /** What the figure is, for the sentence: "takings", "shrink". Lower case,
   *  no article. */
  what?: string;
}

const UNKNOWN = (said: string): Graded => ({ grade: "unknown", said });

/** Rounded to whole per cent, and never "0% ahead": under half a per cent is
 *  level, and saying "0% ahead" of a figure that is in fact behind is the
 *  kind of nonsense that costs a screen its credibility. */
function pct(ratio: number): number {
  return Math.round(ratio * 100);
}

/** Against what somebody committed to.
 *
 *  `target` of 0 is not a target: a shop with its figure left at nought has
 *  not been given one, and dividing by it reads as infinitely ahead.
 */
export function againstTarget(
  got: number | null | undefined,
  target: number | null | undefined,
  sense: Sense = {},
): Graded {
  const what = sense.what || "this";
  if (got === null || got === undefined) {
    return UNKNOWN(`${what} has not been measured in this window`);
  }
  if (!target || target <= 0) {
    return UNKNOWN(`no target has been set, so ${what} is a figure rather `
                 + `than a result`);
  }
  const share = got / target;
  const off = pct(share - 1);
  const ahead = sense.higherIsBetter === false ? -off : off;

  // 100% of target is the thing that was agreed. 90% is close enough to be
  // worth watching rather than worth an alarm; below that it is a miss.
  const grade: Grade = ahead >= 0 ? "good"
    : ahead >= -10 ? "watch" : "poor";
  const word = ahead > 0 ? "ahead of" : ahead < 0 ? "behind" : "level with";
  const size = Math.abs(off);
  return {
    grade,
    said: size < 1 ? `level with target`
                   : `${size}% ${word} target`,
  };
}

/** Against the same length of time before it.
 *
 *  `before` of 0 is not a comparison. A first week in business, or a shop
 *  that opened on Tuesday, produces "+100%" or a division by nought, and
 *  either is a number somebody could act on wrongly.
 */
export function againstBefore(
  now: number | null | undefined,
  before: number | null | undefined,
  sense: Sense = {},
): Graded {
  const what = sense.what || "this";
  if (now === null || now === undefined) {
    return UNKNOWN(`${what} has not been measured in this window`);
  }
  if (!before || Math.abs(before) < 0.005) {
    return UNKNOWN(`there is nothing before this window to compare ${what} `
                 + `against`);
  }
  const move = (now - before) / Math.abs(before);
  const off = pct(move);
  const better = sense.higherIsBetter === false ? -off : off;

  // Five per cent either way is trade, not a trend. A pharmacy whose takings
  // move 3% between two fortnights has not changed; colouring that red
  // teaches the reader to ignore the colour.
  const grade: Grade = better >= 5 ? "good"
    : better > -5 ? "watch" : "poor";
  const size = Math.abs(off);
  return {
    grade,
    said: size < 1 ? "level with the window before"
      : `${size}% ${off > 0 ? "up on" : "down on"} the window before`,
  };
}

/** Against the rest of the group.
 *
 *  Needs three to rank: with two, "best of two" is "not the other one", and
 *  with one there is no group. Relative by nature, which the sentence says
 *  out loud - a shop can lead a group that is losing money.
 */
export function againstPeers(
  value: number | null | undefined,
  all: (number | null | undefined)[],
  sense: Sense = {},
): Graded {
  const what = sense.what || "this";
  const known = all.filter((v): v is number => v !== null && v !== undefined);
  if (value === null || value === undefined) {
    return UNKNOWN(`${what} has not been measured in this window`);
  }
  if (known.length < 3) {
    return UNKNOWN(`there are too few shops to rank ${what} against`);
  }
  const sorted = [...known].sort((a, b) =>
    sense.higherIsBetter === false ? a - b : b - a);
  const place = sorted.findIndex((v) => v === value);
  const rank = (place < 0 ? known.length : place) + 1;
  const third = known.length / 3;

  const grade: Grade = rank <= third ? "good"
    : rank <= third * 2 ? "watch" : "poor";
  return { grade, said: `${rank} of ${known.length} in the group` };
}

/** The best basis this figure actually has.
 *
 *  Target first, then the window before, then the rank. Each is tried and
 *  skipped where it returns `unknown`, so a shop with no target is graded on
 *  its own history rather than left grey. Where none of them can speak, the
 *  FIRST reason is the one reported - "no target has been set" is the useful
 *  thing to tell somebody, not "there are too few shops".
 */
export function best(...tried: Graded[]): Graded {
  const spoke = tried.find((g) => g.grade !== "unknown");
  if (spoke) return spoke;
  return tried[0] || UNKNOWN("there is nothing to compare this against");
}

/** The class that paints it. Empty for `unknown`, which is deliberate: a
 *  figure nobody has measured gets the page's own ink, not a colour. */
export function gradeClass(grade: Grade): string {
  return grade === "unknown" ? "" : `is-${grade}`;
}
