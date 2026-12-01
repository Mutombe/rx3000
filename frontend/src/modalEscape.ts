/** Escape shuts the dialog on top, and only the dialog on top.
 *
 *  WHY THIS IS A MODULE AND NOT FOUR LINES IN `ModalClose`
 *
 *  `ModalClose` claimed for a long time that "Escape and a press on the
 *  backdrop still shut the dialog, and they were already there". The backdrop
 *  was. Escape was not: about a dozen dialogs had written their own key
 *  handler and the other fifty had nothing.
 *
 *  The obvious fix — a `keydown` listener inside `ModalClose` — is wrong, and
 *  wrong in a way that only shows up on the screens that are hardest to test.
 *  THREE THINGS HAVE TO BE TRUE AT ONCE:
 *
 *  1. DIALOGS NEST. "Make these codes yours" opens from the dosage book; a
 *     just-in-time patient opens from the till. With a listener each, one
 *     keypress reaches all of them, and because document listeners run in the
 *     order they were added the OUTER one goes first — so Escape would shut
 *     the dialog underneath and leave the one on top floating over nothing.
 *
 *     A stack fixes that. The last dialog to mount is the only one the key
 *     reaches, which is what every window manager does and what anybody
 *     pressing the key means.
 *
 *  2. THINGS INSIDE A DIALOG ALSO WANT ESCAPE. A row menu, a print menu, a
 *     suggestion list, a date panel, a pinned tooltip. Every one of those
 *     registers its own handler WHEN IT OPENS, which is always after the
 *     dialog mounted — so a plain bubble-phase listener here would fire
 *     before them and shut the whole dialog while somebody was closing a
 *     dropdown inside it. That is a worse bug than the one being fixed,
 *     because it loses a half-typed form instead of just not working.
 *
 *     So this listens in the CAPTURE phase — seeing the key before anything
 *     else — and then DECIDES A TICK LATER. By the time the timeout runs, the
 *     whole dispatch is over and every other handler has had its say. Whether
 *     the key was spent is then simply readable.
 *
 *  3. "SPENT" HAS TO MEAN ONE THING. It means `e.preventDefault()`, which is
 *     already the convention `hooks/useHotkeys` is written against — "an
 *     Escape something closer already used is spent". `stopPropagation` is
 *     NOT that signal and cannot be: it leaves nothing on the event to read,
 *     and a capture-phase listener has already run by the time it is called.
 *     qa/escape-shuts-one-thing.py holds every Escape handler to the rule.
 *
 *  WHAT A PRESS DOES, THEN, IN ORDER
 *
 *     keydown fires
 *     this notices it, writes down which dialog is on top, and does nothing
 *     every other handler runs: menus, lists, pickers, hotkeys
 *     if one of them called preventDefault, the key is spent
 *     a tick later: if it was not spent, the top dialog shuts
 *
 *  The tick is a `setTimeout(0)` and not a microtask on purpose. Microtasks
 *  drain between event listeners — the stack is empty between them — so a
 *  microtask would run before the next handler and decide too early.
 */
import { useEffect, useRef } from "react";

interface Shuttable {
  shut: () => void;
  /** The dialog this belongs to, where it can be found. See `inFront`. */
  within?: () => Element | null;
}

/** The open dialogs, innermost last. Module scope because there is one
 *  keyboard, so there is one stack. */
const stack: Shuttable[] = [];

/** The dialog in front: the most deeply nested one, and failing that the one
 *  registered last.
 *
 *  WHY THIS IS NOT JUST `stack[stack.length - 1]`
 *
 *  It was, and it was wrong in one case that a browser found: two dialogs
 *  mounted in the SAME commit, one nested inside the other. Effects run in
 *  the order fibers complete - depth first, left to right - so the order
 *  dialogs register in is the order their X's appear in the markup, not the
 *  order they are stacked on the screen. With the X written first, as it is
 *  everywhere in this product today, those two agree. With the X written
 *  AFTER the nested dialog they do not, and Escape shut the OUTER dialog
 *  while the inner one was still sitting on top of it. Measured, not
 *  reasoned about: qa/escape-shuts-one-thing.react.mjs printed `last-outer`.
 *
 *  That could have been a note telling people where to put the X. A note is
 *  a rule nobody is holding anybody to, so the DOM is asked instead: if one
 *  candidate dialog contains another, the contained one is in front, however
 *  they registered. Dialogs that are not nested in each other - the normal
 *  case, two siblings - contain nothing of each other's, and fall through to
 *  registration order, which for them is the order they opened in.
 */
function inFront(): Shuttable | undefined {
  if (stack.length < 2) return stack[stack.length - 1];

  const known = stack
    .map((entry) => ({ entry, el: entry.within?.() ?? null }))
    .filter((row) => !row.el || row.el.isConnected);

  let best = known[known.length - 1];
  for (const row of known) {
    if (!row.el || !best.el || row === best) continue;
    // Strictly inside the current best: more in front than it is.
    if (best.el !== row.el && best.el.contains(row.el)) best = row;
  }
  return best?.entry;
}

function onKey(e: KeyboardEvent) {
  if (e.key !== "Escape") return;
  const top = inFront();
  if (!top) return;
  /* DECIDED AFTER THE DISPATCH, NOT DURING IT. See 2 and 3 above: everything
     else runs first, and `defaultPrevented` is the answer. */
  setTimeout(() => {
    if (e.defaultPrevented) return;
    /* And still the one in front. A handler that opened or closed something
       during the dispatch has moved the stack under us, and shutting a
       dialog that is no longer in front is the nesting bug again in a
       quieter form. */
    if (inFront() !== top) return;
    top.shut();
  }, 0);
}

/** Put this dialog on top for as long as it is mounted.
 *
 *  `enabled` is for a dialog that must not be left by accident — a count
 *  being committed, a signature half drawn. The X and the backdrop are still
 *  there; only the key is withheld, and the caller says so deliberately
 *  rather than by omission.
 */
export function useEscapeShuts(
  shut: () => void,
  enabled = true,
  within?: () => Element | null,
): void {
  /* READ THROUGH A REF, and the effect does not depend on it. `onClose` is
     nearly always an inline arrow, so it is a new function on every render:
     an effect keyed on it would pop this dialog off the stack and push it
     back on top at each one, which is harmless alone and wrong the moment a
     second dialog is open above it. */
  const latest = useRef(shut);
  latest.current = shut;

  useEffect(() => {
    if (!enabled) return;
    const entry: Shuttable = { shut: () => latest.current(), within };
    stack.push(entry);
    if (stack.length === 1) document.addEventListener("keydown", onKey, true);
    return () => {
      const at = stack.indexOf(entry);
      if (at >= 0) stack.splice(at, 1);
      if (stack.length === 0) {
        document.removeEventListener("keydown", onKey, true);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled]);
}

/* ------------------------------------------------------------ for the guard
 *
 * The mechanism above is exercised for real in a browser, with real keydown
 * events and real listener orderings, by qa/escape-shuts-one-thing.mjs. These
 * two are what that harness drives it through; nothing in the product uses
 * them, and they are here rather than in the test so the thing tested is the
 * thing that ships.
 */

/** Open a dialog without React. Returns the function that closes it. */
export function pushDialog(shut: () => void,
                           within?: () => Element | null): () => void {
  const entry: Shuttable = { shut, within };
  stack.push(entry);
  if (stack.length === 1) document.addEventListener("keydown", onKey, true);
  return () => {
    const at = stack.indexOf(entry);
    if (at >= 0) stack.splice(at, 1);
    if (stack.length === 0) {
      document.removeEventListener("keydown", onKey, true);
    }
  };
}

/** How many dialogs are open. */
export function openDialogs(): number {
  return stack.length;
}
