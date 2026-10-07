/** Escape takes back one step, whatever the last step was.
 *
 *  WHAT THIS IS FOR
 *
 *  Somebody three dialogs deep wants out of the one they are looking at, not
 *  out of all three and not out of the screen behind them. Escape is the key
 *  every piece of software on the counter uses for that, and in this one it
 *  worked in three components out of seventy-five: a dispenser pressing it got
 *  nothing, learned it does nothing, and stopped pressing it.
 *
 *  WHY THIS IS ONE FILE AND NOT SEVENTY-TWO EDITS
 *
 *  Every dialog here already closes when its backdrop is clicked — ninety-nine
 *  of the hundred and one in the codebase. That is a real, uniform affordance
 *  already in the markup, and it means the topmost dialog can be closed without
 *  each one being taught to listen for a key. A component that needs something
 *  other than its own backdrop's behaviour registers with `holdEscape` and is
 *  asked first.
 *
 *  WHAT IT DOES NOT DO
 *
 *  Backspace. Browsers dropped it as a back key years ago because it is the
 *  delete key in every text field, and a dispenser halfway through a patient's
 *  name who taps it one time too many should lose a letter and not the screen.
 *
 *  It also does not act when something else already has. A component that calls
 *  `preventDefault` on the keystroke has answered it, and this stays out of the
 *  way: closing its dialog and then the one underneath on a single press is the
 *  bug this file exists to prevent, not a feature of it.
 */

/** A layer that wants to be asked before anything else is closed. */
interface Held {
  id: number;
  close: () => void;
  /** For the guard and for anybody reading a stack trace. */
  what: string;
}

let next = 1;
const held: Held[] = [];

/** Register a layer. The returned function takes it off the stack again.
 *
 *  Used where closing is not simply dismissing: an edit that has to be
 *  abandoned deliberately, a wizard that should step back rather than close.
 */
export function holdEscape(close: () => void, what = "a layer"): () => void {
  const entry: Held = { id: next, what, close };
  next += 1;
  held.push(entry);
  return () => {
    const at = held.findIndex((h) => h.id === entry.id);
    if (at >= 0) held.splice(at, 1);
  };
}

/** Whether the keystroke belongs to something that is already using it.
 *
 *  A native select with its list down, an input mid-composition on an IME, a
 *  dialog element the browser closes itself. Escape means something to all
 *  three before it means "go back".
 */
function somebodyElseIsUsingIt(e: KeyboardEvent): boolean {
  if (e.defaultPrevented) return true;
  // A composition is a half-typed character. Escape cancels it, and the
  // keystroke never belonged to us.
  if (e.isComposing) return true;
  const el = document.activeElement as HTMLElement | null;
  if (!el) return false;
  // A native <dialog> closes itself on Escape; closing something else as well
  // would take two steps back on one press.
  if (el.closest("dialog[open]")) return true;
  return false;
}

/** The dialog on top, which is the last one the page put in the document.
 *
 *  Stacking order rather than source order would be more correct and is not
 *  worth the measurement here: these are appended as they open and removed as
 *  they close, so the last one in the document is the last one opened.
 */
function topmostBackdrop(): HTMLElement | null {
  const all = document.querySelectorAll<HTMLElement>(".modal-backdrop");
  for (let i = all.length - 1; i >= 0; i -= 1) {
    const el = all[i];
    // Something rendered but hidden is not on top of anything.
    if (el.offsetParent !== null || el.getClientRects().length) return el;
  }
  return null;
}

/** Whether the keystroke is happening inside something being typed into.
 *
 *  THE DANGEROUS CASE, FOUND BY DRIVING IT. With a medicine search part typed
 *  and its list showing, Escape left the screen entirely: the list is not a
 *  dialog, has no backdrop, and did not announce itself as expanded, so the
 *  last rule — step back a screen — was the one that matched. A dispenser four
 *  fields into a script would have lost all four to a keystroke they pressed
 *  to close a drop-down.
 *
 *  So a field being typed into stops the screen changing. The first press
 *  belongs to whatever the field is doing; only a press with nothing focused
 *  steps back.
 */
function isTyping(): boolean {
  const el = document.activeElement as HTMLElement | null;
  if (!el || el === document.body) return false;
  if (el.isContentEditable) return true;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
}


/** Anything else open that should close before the screen changes.
 *
 *  A drawer, a popover menu, a drop-down list. These are not dialogs and do
 *  not have a backdrop, but they are still a step somebody took and still the
 *  step they want back.
 */
function topmostPopover(): HTMLElement | null {
  const open = document.querySelectorAll<HTMLElement>(
    "[aria-expanded=\"true\"]");
  for (let i = open.length - 1; i >= 0; i -= 1) {
    const el = open[i];
    if (el.offsetParent !== null || el.getClientRects().length) return el;
  }
  return null;
}

/** Start listening. Called once, from the application shell. */
export function watchEscape(goBack: () => void): () => void {
  function onKey(e: KeyboardEvent) {
    if (e.key !== "Escape") return;
    if (somebodyElseIsUsingIt(e)) return;

    // 1. A layer that asked to be consulted.
    if (held.length) {
      const top = held[held.length - 1];
      e.preventDefault();
      top.close();
      return;
    }

    // 2. The dialog on top, closed the way clicking its backdrop closes it.
    //    A dispatched click reaches React the same way a real one does, so
    //    whatever that dialog does when dismissed is what happens here.
    const backdrop = topmostBackdrop();
    if (backdrop) {
      e.preventDefault();
      backdrop.dispatchEvent(
        new MouseEvent("click", { bubbles: true, cancelable: true }));
      return;
    }

    // 3. A menu or a drawer.
    const popover = topmostPopover();
    if (popover) {
      e.preventDefault();
      popover.dispatchEvent(
        new MouseEvent("click", { bubbles: true, cancelable: true }));
      return;
    }

    // 4. A FIELD BEING TYPED INTO KEEPS THE KEYSTROKE AND THE SCREEN. Letting
    //    go of the field is itself a step back, and it is as far as one press
    //    should take somebody who is mid-sentence. A second press, with
    //    nothing focused, leaves the screen.
    if (isTyping()) {
      e.preventDefault();
      (document.activeElement as HTMLElement).blur();
      return;
    }

    // 5. NOTHING IS OPEN AND NOTHING IS BEING TYPED, so the step back is the
    //    screen itself. Only where there is somewhere to go back to: Escape on
    //    the first screen of a session should do nothing rather than leave the
    //    application.
    if (window.history.length > 1) {
      e.preventDefault();
      goBack();
    }
  }

  window.addEventListener("keydown", onKey);
  return () => window.removeEventListener("keydown", onKey);
}
