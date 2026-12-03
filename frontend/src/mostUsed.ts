/** What this person keeps opening, so the rail can put it within reach.
 *
 *  WHAT WAS ASKED FOR
 *
 *      "we need to be able to track how often someone uses a certain page and
 *      make sure that it shows up in there, at the top... The tools that
 *      someone is constantly using should be the tools that they can
 *      constantly access, and they are very near and close."
 *
 *  WHY FREQUENCY ALONE IS THE WRONG ANSWER, AND SO IS RECENCY ALONE
 *
 *  A plain count never forgets. Somebody who spent March in Stock Takes and
 *  has not opened one since would carry that at the top of their rail until
 *  they left the company — and the three slots at the top of a sidebar are
 *  the most valuable space in the product, so a stale one costs real time.
 *
 *  A plain "last three pages" is worse in the other direction: it changes
 *  under the cursor every time somebody looks something up, so the shortcut
 *  is never where it was a minute ago and nobody can build the muscle memory
 *  that makes a shortcut worth having.
 *
 *  So: **frequency, with a half-life**. Each visit is worth one, and what a
 *  page has already earned is worth half as much every fortnight. A page
 *  opened ten times last month loses to one opened three times this week,
 *  which is right — the rail should follow the job somebody is doing now.
 *
 *  THREE THINGS THIS DELIBERATELY DOES NOT DO
 *
 *  * **It does not leave the machine.** This is a record of what one person
 *    looks at all day, which is exactly the sort of thing nobody should have
 *    to wonder about. It is `localStorage`, per signed-in person, on the till
 *    they use. Nothing is sent anywhere, and clearing the browser clears it.
 *
 *  * **It does not promote a page somebody merely looked at.** Below
 *    `A_HABIT` a screen is a visit, not a habit, and a rail that reorders
 *    itself after one click is a rail nobody trusts.
 *
 *  * **It does not rank pages this person cannot open.** The caller hands in
 *    the paths the rail is actually drawing, which are already filtered by
 *    the capability matrix — so a screen taken away from somebody stops being
 *    offered here the moment it stops being offered there.
 */
import { readStored, writeStored } from "./storage";

/** How long before a habit counts for half as much. Three weeks: long enough
 *  that a holiday does not wipe somebody's rail, short enough that the month
 *  they spent on stock takes does not follow them into the summer. */
const HALF_LIFE_DAYS = 21;

/** What separates a habit from a look.
 *
 *  Measured against the DECAYED score, so this is a bar in today's money
 *  rather than a lifetime total. Two and a half rather than three on purpose:
 *  a visit starts losing value the moment it happens, so at a bar of exactly
 *  three a page opened three times yesterday would have dropped off the rail
 *  by this morning. At two and a half, three visits put a page up and it
 *  holds its place for about five days without another one — which is what
 *  somebody means when they say they use a screen.
 */
const A_HABIT = 2.5;

/** How many places there are at the top. Three, because the value of this is
 *  that the eye finds them without reading, and a list long enough to read
 *  is just the sidebar again. */
const ROOM = 3;

/** One screen, and what opening it has been worth.
 *
 *  `at` is when the score was last brought up to date, NOT when the page was
 *  last opened — they are the same moment, because the score is only ever
 *  written on a visit. Keeping one timestamp rather than a list of them is
 *  what makes this a few hundred bytes instead of a log. */
interface Use { score: number; at: number }

type Habits = Record<string, Use>;

const DAY = 86_400_000;

function key(who: number): string { return `rail_use_${who}`; }

function read(who: number): Habits {
  try {
    const raw = readStored(key(who));
    if (!raw) return {};
    const got = JSON.parse(raw);
    if (!got || typeof got !== "object" || Array.isArray(got)) return {};
    return got as Habits;
  } catch {
    // A corrupt record is not worth an error at a counter. The rail falls
    // back to its ordinary order and starts learning again.
    return {};
  }
}

/** What a score is worth now, rather than when it was written.
 *
 *  The decay is applied on READING rather than on a sweep, so nothing has to
 *  run in the background and a machine left off for a week comes back with
 *  the right answer rather than a frozen one.
 */
function worth(use: Use, now: number): number {
  const days = Math.max(0, (now - (use.at || 0)) / DAY);
  const score = Number(use.score) || 0;
  return score * Math.pow(0.5, days / HALF_LIFE_DAYS);
}

/** Somebody opened a screen the rail draws. */
export function opened(who: number, path: string, now = Date.now()): void {
  if (!who || !path) return;
  const all = read(who);
  const was = all[path];
  all[path] = { score: (was ? worth(was, now) : 0) + 1, at: now };
  try {
    writeStored(key(who), JSON.stringify(all));
  } catch { /* private mode: the rail just never learns anything */ }
}

/** The screens that have earned a place at the top, best first.
 *
 *  `drawn` is the rail's own list of paths, so this can never offer a screen
 *  the rail itself would not. Ties break on the path, so two pages used
 *  exactly alike come out in the same order on every render rather than
 *  swapping places at random.
 */
export function mostUsed(who: number, drawn: string[],
                         now = Date.now()): string[] {
  if (!who || !drawn.length) return [];
  const on = new Set(drawn);
  return Object.entries(read(who))
    .filter(([path]) => on.has(path))
    .map(([path, use]) => [path, worth(use, now)] as const)
    .filter(([, score]) => score >= A_HABIT)
    .sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0]))
    .slice(0, ROOM)
    .map(([path]) => path);
}

/** Forget what this person opens. Here so that signing out of a shared till,
 *  or a person asking, has one place to go rather than a key spelled out at
 *  the call site. */
export function forgetWhatIsUsed(who: number): void {
  if (!who) return;
  writeStored(key(who), null);
}
