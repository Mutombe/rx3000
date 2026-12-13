/** Enter goes to the next field; the arrows go where you point.
 *
 *  Asked for across the whole product, not for one screen: "if i put the
 *  text and then press enter it should automatically go to the next
 *  fields... and the focus fields that can change with controls top,
 *  right, left, bottom keys should work to move from one field to the
 *  other in a very flexible cross directional movement".
 *
 *  ONE LISTENER AT THE ROOT, NOT THIRTY-FOUR HANDLERS.
 *
 *  Thirty-four files already handle Enter for their own reasons - the
 *  dispensary's capture chain, the code dialog, the scanner, the cell
 *  editors. Adding a thirty-fifth rule to each of them is how two
 *  behaviours come to disagree about what Enter does on one screen. This
 *  listens once, in the capture phase's shadow, and stands aside wherever
 *  anybody has already answered.
 *
 *  WHAT MAKES IT STAND ASIDE, in the order it checks:
 *
 *    defaultPrevented   somebody has handled this key. `preventDefault`
 *                       is the signal in this product and
 *                       `stopPropagation` is not - see the note on
 *                       Escape in the dialog layer.
 *    a modifier         Ctrl, Alt or Meta with a key is a shortcut, and
 *                       shortcuts are not navigation.
 *    a textarea         Enter is a new line there, and up and down move
 *                       through the lines somebody is writing.
 *    a button, a link   Enter is a press. Taking that over would make
 *                       every form unsubmittable from the keyboard.
 *    an open list       a Select, a combobox or a menu owns its arrows
 *                       while it is open; that is how one is chosen.
 *    a caret with room  in a text box, Left and Right move the caret
 *                       until it has nowhere left to go. Only at the end
 *                       of the text does Right mean "the next field".
 *
 *  WHAT IT WILL NOT DO
 *
 *  Submit. Enter on the LAST field of a form does nothing here and is
 *  left to the form, because a key that silently saves is a key that
 *  silently saves the wrong thing.
 */
import { useEffect } from "react";

/** Fields, in the order the document has them. Hidden ones are not
 *  fields: a control inside a closed section cannot be typed into, and
 *  landing on one looks like the key did nothing. */
const FIELD = [
  "input:not([type=hidden]):not([disabled]):not([readonly])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[contenteditable='true']",
  // The product's own Select renders a button as its trigger; it is a
  // field to anybody filling a form in, whatever it is made of.
  ".sel-trigger:not([disabled])",
].join(",");

function visible(el: Element): boolean {
  const box = (el as HTMLElement).getBoundingClientRect();
  if (box.width === 0 && box.height === 0) return false;
  const style = getComputedStyle(el as HTMLElement);
  return style.visibility !== "hidden" && style.display !== "none";
}

/** The fields of the form, dialog or page the cursor is in - never the
 *  whole document when a dialog is open. A dialog is a conversation and
 *  Enter must not walk out of it into the page behind. */
function fieldsAround(from: HTMLElement): HTMLElement[] {
  const scope = from.closest("[role=dialog], .modal, form")
    ?? document.body;
  return [...scope.querySelectorAll<HTMLElement>(FIELD)].filter(visible);
}

function isTypable(el: HTMLElement): boolean {
  if (el.tagName === "TEXTAREA") return true;
  if (el.tagName !== "INPUT") return false;
  return !["checkbox", "radio", "button", "submit", "range", "color", "file"]
    .includes((el as HTMLInputElement).type);
}

/** Has the caret room to move that way inside this box? */
function caretCanMove(el: HTMLElement, back: boolean): boolean {
  const input = el as HTMLInputElement;
  if (!isTypable(el) || typeof input.selectionStart !== "number") return false;
  const at = input.selectionStart ?? 0;
  const to = input.selectionEnd ?? at;
  if (at !== to) return true;                       // a selection: let it be
  return back ? at > 0 : at < (input.value ?? "").length;
}

/** The nearest field in a direction, by where things actually are on the
 *  screen. Geometry rather than document order, because "the field to the
 *  right" means the one the eye would go to - and a form laid out in two
 *  columns has a document order that says nothing about either. */
function nearest(from: HTMLElement, all: HTMLElement[],
                 dir: "up" | "down" | "left" | "right"): HTMLElement | null {
  const a = from.getBoundingClientRect();
  const ax = a.left + a.width / 2, ay = a.top + a.height / 2;
  let best: HTMLElement | null = null;
  let score = Infinity;
  for (const el of all) {
    if (el === from) continue;
    const b = el.getBoundingClientRect();
    const bx = b.left + b.width / 2, by = b.top + b.height / 2;
    const dx = bx - ax, dy = by - ay;
    // Must genuinely lie that way, with a little tolerance so a control
    // one pixel higher than its neighbour still counts as beside it.
    const EDGE = 4;
    if (dir === "right" && dx <= EDGE) continue;
    if (dir === "left" && dx >= -EDGE) continue;
    if (dir === "down" && dy <= EDGE) continue;
    if (dir === "up" && dy >= -EDGE) continue;
    // Distance along the way you asked for, plus a heavy penalty for
    // drifting off that line: pressing Down should find the field under
    // this one, not a nearer one off to the side.
    const along = dir === "left" || dir === "right" ? Math.abs(dx) : Math.abs(dy);
    const off = dir === "left" || dir === "right" ? Math.abs(dy) : Math.abs(dx);
    const how = along + off * 3;
    if (how < score) { score = how; best = el; }
  }
  return best;
}

function land(el: HTMLElement | null | undefined): boolean {
  if (!el) return false;
  el.focus();
  const input = el as HTMLInputElement;
  // Arriving in a box selects what is there, so typing replaces it. That
  // is what a counter expects of a field it has just been sent to.
  if (isTypable(el) && typeof input.select === "function") {
    try { input.select(); } catch { /* not a kind that selects */ }
  }
  return true;
}

export function useFieldFlow(): void {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey) return;
      const from = document.activeElement as HTMLElement | null;
      if (!from || !(from instanceof HTMLElement)) return;
      if (!from.matches(FIELD)) return;

      // A list that is open owns its arrows and its Enter.
      if (from.closest("[aria-expanded='true'], [role=listbox], [role=menu]")) return;
      if (from.getAttribute("aria-expanded") === "true") return;
      // And anything that has said this key is its own.
      if (from.dataset.ownKeys !== undefined) return;

      const tag = from.tagName;
      const fields = fieldsAround(from);
      const at = fields.indexOf(from);
      if (at < 0) return;

      if (e.key === "Enter") {
        if (tag === "TEXTAREA") return;              // a new line
        if (e.shiftKey) return;
        const next = fields[at + 1];
        // The LAST field submits, which is the form's business, not ours.
        if (!next) return;
        if (land(next)) e.preventDefault();
        return;
      }

      const dir = e.key === "ArrowUp" ? "up" : e.key === "ArrowDown" ? "down"
        : e.key === "ArrowLeft" ? "left" : e.key === "ArrowRight" ? "right" : null;
      if (!dir) return;
      if (tag === "TEXTAREA") return;                // the caret reads lines
      // A number box uses Up and Down to step its value; leave it alone.
      if (from instanceof HTMLInputElement && from.type === "number"
          && (dir === "up" || dir === "down")) return;
      // A caret with somewhere to go goes there first.
      if ((dir === "left" || dir === "right")
          && caretCanMove(from, dir === "left")) return;

      if (land(nearest(from, fields, dir))) e.preventDefault();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
}
