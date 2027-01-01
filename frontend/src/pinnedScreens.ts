/** The screens one person has pinned to the top of their rail.
 *
 *  WHY THIS EXISTS BESIDE "MOST USED"
 *
 *  `mostUsed.ts` already lifts what somebody keeps opening, and it does it
 *  without being asked: nobody configures it, and it settles rather than
 *  reshuffling under the cursor. That is the right default and it is not the
 *  same thing as pinning.
 *
 *  A habit is what you did last week. A pin is what you have decided. The
 *  two come apart exactly where it matters: the locum covering Saturday
 *  opens Dispensary forty times and Stock Take once, and Stock Take is the
 *  thing they are there to finish. A list that can only be earned cannot be
 *  told that.
 *
 *  Asked for as "we need a pinning functionality for our table in the
 *  sidebar, so that we can be able to pin a tab at the very top".
 *
 *  ON THE USER, AND ONLY THE USER
 *
 *  "it should be user centric, if a user pins, it shouldnt affect another
 *  user or branch or pharmacy, its on the user level."
 *
 *  So it is keyed by the signed-in user's id, in this browser, exactly as
 *  `mostUsed` is - and for the same reason that one gives: two dispensers
 *  sharing a till are two different people, and a rail that reordered itself
 *  when a colleague signed in would be worse than one that never moved.
 *
 *  Not on the server. A pin is a preference about a screen, not a fact about
 *  the pharmacy, and putting it in the database would make it something an
 *  administrator can set for somebody else - which is the thing the request
 *  rules out. The cost is that it does not follow a person to another
 *  machine, which is the same trade `mostUsed` and the dock's own size
 *  already make.
 *
 *  ORDER IS THE ORDER THEY PINNED IN, oldest first, so a rail somebody has
 *  arranged stays arranged. A newly pinned screen goes to the end of the
 *  pinned group rather than the top of it: arriving above the one you pinned
 *  yesterday would move the thing your hand has already learnt.
 */
import { readStored, writeStored } from "./storage";

function key(who: number): string { return `rail_pins_${who}`; }

/** Everything this person has pinned, in the order they pinned it. */
export function pinned(who: number): string[] {
  if (!who) return [];
  try {
    const raw = readStored(key(who));
    if (!raw) return [];
    const got = JSON.parse(raw);
    return Array.isArray(got) ? got.filter((x) => typeof x === "string") : [];
  } catch {
    // A corrupt record is not worth an error at a counter: the rail simply
    // has nothing pinned and can be pinned again.
    return [];
  }
}

/** Pin it, or take the pin out. Returns the list as it now stands, so the
 *  caller can put it straight into state without reading back. */
export function togglePin(who: number, path: string): string[] {
  if (!who || !path) return pinned(who);
  const now = pinned(who);
  const next = now.includes(path)
    ? now.filter((p) => p !== path)
    : [...now, path];
  try { writeStored(key(who), JSON.stringify(next)); } catch { /* private */ }
  return next;
}

export function isPinned(who: number, path: string): boolean {
  return pinned(who).includes(path);
}
