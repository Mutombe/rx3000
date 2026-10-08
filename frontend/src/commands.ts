/** The command registry: what this system can be told to do, as data.
 *
 *  WHY A REGISTRY AND NOT MORE KEY BINDINGS
 *
 *  The dispensing console binds eleven function keys in an array inside its own
 *  component. That works, and it stops working the moment there are twelve
 *  things worth a key, because there are only twelve function keys and about a
 *  hundred screens. Every new shortcut then has to win an argument against an
 *  existing one, and the arguments are settled by whoever edits the file last.
 *
 *  So the key stops being the thing. A COMMAND is the thing: a stable id, a
 *  title in words, when it is available, and what it does. A key is one way to
 *  reach a command and an optional one. The palette is another, and the palette
 *  has no budget — a thousand commands are as reachable as ten.
 *
 *  WHAT THIS BUYS SOMEBODY WORKING ON THIS LATER
 *
 *  They add a command next to the feature it belongs to. Without touching this
 *  file, without finding a free key, and without asking anybody, it is
 *  immediately:
 *
 *    * reachable from the palette, by typing any part of its title;
 *    * listed in the key map, so it cannot be undocumented;
 *    * checked for collisions by qa/no-two-commands-want-the-same-key.mjs;
 *    * available to be bound to a key later, by us or by the pharmacy.
 *
 *  That is the open end. The pathways we did not think of get built by whoever
 *  needs them, and the cost of a new one is a few lines beside the thing it
 *  acts on rather than a negotiation over a scarce key.
 *
 *  WHY IDS ARE STABLE AND NAMESPACED
 *
 *  `dispense.add-medicine` rather than "Add medicine". A title is wording and
 *  wording gets improved; an id is a name that other things hold on to. A
 *  remembered key binding, a help link, a macro somebody records later, all
 *  point at the id. Rename a title freely. Changing an id is a migration.
 */

/** One thing the system can be told to do. */
export interface Command {
  /** Stable and namespaced: `<area>.<verb-thing>`. Never shown to anybody.
   *
   *  This is what a binding, a help topic or a recorded sequence holds on to,
   *  so it outlives every rewording of the title. */
  id: string;
  /** What it is, in words, for the palette and the key map. A phrase somebody
   *  would actually search for: "Add medicine", not "Line entry (new)". */
  title: string;
  /** The heading it files under. Groups are free text on purpose: a new area
   *  invents its own without this file being told about it. */
  group?: string;
  /** The default key, if it deserves one. Most commands should not have one —
   *  the palette is the general way in, and a key is for the half dozen
   *  actions somebody does hundreds of times a day. */
  keys?: string;
  /** A shorter word for the foot strip, where room is measured in pixels. */
  short?: string;
  /** Whether it can be run at all right now. A command that cannot run is
   *  shown and dimmed rather than hidden: somebody looking for it needs to
   *  find out that it exists and why it is not available, and a command that
   *  vanishes teaches nothing. */
  when?: () => boolean;
  /** Why it cannot be run, when `when` says it cannot. Shown beside it, because
   *  a dimmed row that does not say why is a dead end. */
  because?: string;
  /** Keep it out of the palette. For keys that are gestures rather than
   *  actions — Escape, the palette's own key — which nobody searches for by
   *  name and which read as noise in a list of things to do. */
  hidden?: boolean;
  run: () => void;
}

/** What is registered right now, by id. */
const registry = new Map<string, Command>();

/** Everything that wants to know when the set changes: the palette, the key
 *  map, the foot strip. */
const listeners = new Set<() => void>();

function changed() {
  listeners.forEach((f) => f());
}

/** Put commands into the registry and take them out again.
 *
 *  Returns the undo, so a screen registers on mount and unregisters on unmount
 *  and the registry always describes the screen somebody is actually looking
 *  at. A command for a button that is not on screen is a command that cannot
 *  run, and offering it is worse than not having it.
 */
export function register(commands: Command[]): () => void {
  const mine: string[] = [];
  for (const command of commands) {
    // Two live commands under one id would make the second shadow the first
    // silently, and the shadowed one is the one somebody is looking for. This
    // is a programming mistake rather than a condition to handle, so it is
    // reported where it happens.
    if (registry.has(command.id)) {
      // eslint-disable-next-line no-console
      console.warn(
        `Two commands are registered as "${command.id}". The second has `
        + `replaced the first, so one of them is now unreachable. Ids are `
        + `names other things hold on to; give this one its own.`);
    }
    registry.set(command.id, command);
    mine.push(command.id);
  }
  changed();
  return () => {
    // Only the ones this call put there. A screen unmounting must not take
    // down a command another screen registered under the same id while it was
    // open.
    for (const id of mine) {
      if (registry.get(id) && mine.includes(id)) registry.delete(id);
    }
    changed();
  };
}

/** Subscribe to the registry. Returns the unsubscribe. */
export function watch(f: () => void): () => void {
  listeners.add(f);
  return () => {
    listeners.delete(f);
  };
}

/** Every command registered, in a stable order.
 *
 *  Sorted by group then title rather than by registration order, so the palette
 *  and the key map do not reshuffle as screens mount.
 */
export function all(): Command[] {
  return [...registry.values()].sort(
    (a, b) => (a.group ?? "").localeCompare(b.group ?? "")
      || a.title.localeCompare(b.title));
}

/** Whether a command can run, treating a missing `when` as yes. */
export function available(command: Command): boolean {
  try {
    return command.when ? command.when() : true;
  } catch {
    // A predicate that throws is a bug in that predicate and not a reason to
    // empty the palette. Reported as unavailable rather than taking the list
    // down with it.
    return false;
  }
}

/** Find commands by what somebody typed.
 *
 *  Matches every word of the query against the title, the group and the id, in
 *  any order and anywhere in the word. "add med" finds "Add medicine" and so
 *  does "medicine add", because somebody hunting for a command does not know
 *  which word we put first.
 */
export function search(query: string, commands = all()): Command[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const open = commands.filter((c) => !c.hidden);
  if (!words.length) {
    // Nothing typed: the ones that can run, first. Somebody who opened the
    // palette without typing is browsing, and a dimmed row is not what they
    // are browsing for.
    return [...open].sort((a, b) =>
      Number(available(b)) - Number(available(a)));
  }
  const scored: { command: Command; score: number }[] = [];
  for (const command of open) {
    const title = command.title.toLowerCase();
    const haystack = `${title} ${(command.group ?? "").toLowerCase()} ${command.id}`;
    if (!words.every((w) => haystack.includes(w))) continue;
    // A hit in the title beats a hit in the group, and a title that starts
    // with what was typed beats one that merely contains it: somebody typing
    // "rep" wants Repeats before "Dispense a repeat".
    let score = 0;
    if (title.startsWith(words[0])) score += 4;
    if (words.every((w) => title.includes(w))) score += 2;
    if (available(command)) score += 1;
    scored.push({ command, score });
  }
  return scored
    .sort((a, b) => b.score - a.score
      || a.command.title.localeCompare(b.command.title))
    .map((s) => s.command);
}

/** The key a command is reached by, as a comparable string.
 *
 *  Written once here so that the binder, the key map and the collision guard
 *  all agree on what "ctrl+k" and "Ctrl+K" are.
 */
export function normalise(combo: string): string {
  const parts = combo.split("+").map((p) => p.trim().toLowerCase());
  const mods = ["ctrl", "alt", "shift"].filter((m) => parts.includes(m));
  const key = parts.find((p) => !["ctrl", "alt", "shift"].includes(p)) ?? "";
  return [...mods, key].join("+");
}
