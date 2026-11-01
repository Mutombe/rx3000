/** A value a table could not fit is readable on hover — on every table.
 *
 *  THE PROBLEM THIS SOLVES ONCE INSTEAD OF A HUNDRED AND FORTY TIMES.
 *
 *  Every data table in this product clips: `main td` is `nowrap` with
 *  `overflow: hidden`, which is the right bargain, because the alternative is
 *  cells wrapping into five-line towers and a register you cannot scan. But a
 *  clip is a promise that the missing part is obtainable, and that promise was
 *  only kept where somebody had remembered to write `title={…}` by hand. Nine
 *  screens use the governed `DataTable`; a hundred and forty files write their
 *  own `<table>`. So most cells in the product cut a value off and offered no
 *  way to see the rest of it — a batch number ending "…", a scheme called
 *  "Premier Service Medical Aid So", an address stopping at the street.
 *
 *  A `title` on every cell is not the fix. It puts a tooltip on the four
 *  hundred cells that fit perfectly well, so hovering anywhere in a table
 *  raises a yellow box repeating what is already on the screen, and the one
 *  cell that genuinely needed it is indistinguishable from the rest.
 *
 *  So it is MEASURED, and measured at the moment of hover:
 *
 *    - Nothing is computed until a pointer enters a cell, so a table of fifty
 *      rows costs nothing to render. Measuring on mount would be fifty forced
 *      reflows for a question nobody has asked yet.
 *    - `scrollWidth > clientWidth` is the browser's own answer to "did this
 *      overflow", so it is right at every column width, zoom level and font,
 *      and it cannot drift from the layout the way a character count does.
 *    - A cell that fits is marked as measured and left alone. Resizing the
 *      window drops those marks, because a column that was wide enough at
 *      1600px is not wide enough at 900px and the answer has to be asked
 *      again.
 *
 *  ONE LISTENER, DELEGATED FROM `main`.
 *
 *  Which is the whole point: a screen gets this by rendering a table inside
 *  the app, not by adopting a component. A hand-written `<table>` written
 *  tomorrow is covered on the day it is written, and nobody has to remember.
 *
 *  WHAT IT WILL NOT DO.
 *
 *  It never replaces a `title` that is already there. Several tables carry a
 *  deliberate one — a sentence explaining why a whole bill is the patient's, a
 *  note about who is collecting — and that is an author saying something the
 *  cell does not say, which beats this reading the text back. It also leaves
 *  `.wrap` cells alone, since those are prose that is fully visible by
 *  construction.
 */

/** Marked on a cell once measured, so the work happens at most once per cell
 *  per layout. "yes" also draws the help cursor; see styles.css. */
const MARK = "data-clipped";

/** A pointer is inside this cell. Only used to avoid re-measuring while the
 *  pointer wanders between a cell's own children. */
let inside: HTMLElement | null = null;

/** Does this element show less than it holds?
 *
 *  One pixel of slack, because sub-pixel text metrics make an exactly-fitting
 *  cell report a `scrollWidth` a fraction larger than its `clientWidth` and
 *  every cell in the table would claim to be clipped.
 */
function overflows(el: Element): boolean {
  return el.scrollWidth - el.clientWidth > 1;
}

/** The full text of a cell, tidied the way a tooltip wants it.
 *
 *  `innerText` rather than `textContent`: the stacked-lines shape puts the
 *  identifier and its metadata in separate divs, and `textContent` runs them
 *  together into "INV261000031Walk-in". `innerText` respects the line breaks
 *  the layout actually produces, which is what somebody reading the tooltip
 *  is looking at.
 */
function fullText(cell: HTMLElement): string {
  return (cell.innerText || cell.textContent || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .join("\n");
}

function measure(cell: HTMLElement) {
  if (cell.hasAttribute(MARK)) return;
  // An author's own title wins, always. It says something the cell does not.
  if (cell.getAttribute("title")) { cell.setAttribute(MARK, "told"); return; }
  if (cell.classList.contains("wrap")) { cell.setAttribute(MARK, "prose"); return; }

  // The cell itself, or any single element inside it — the second line of a
  // two-line cell overflows on its own while the `td` around it does not.
  const clipped = overflows(cell)
    || Array.from(cell.querySelectorAll<HTMLElement>("*")).some(
      (child) => child.children.length === 0 && overflows(child));
  if (!clipped) { cell.setAttribute(MARK, "fits"); return; }

  const text = fullText(cell);
  if (!text) { cell.setAttribute(MARK, "fits"); return; }
  cell.setAttribute("title", text);
  cell.setAttribute(MARK, "yes");
}

/** Forget every measurement. The answers depend on the column widths, and
 *  those change with the window, the sidebar and the density control. */
function forget() {
  document.querySelectorAll(`[${MARK}]`).forEach((cell) => {
    if (cell.getAttribute(MARK) === "yes") cell.removeAttribute("title");
    if (cell.getAttribute(MARK) !== "told") cell.removeAttribute(MARK);
  });
}

let started = false;

/** Call once, from the app shell. Safe to call again; it only installs once. */
export function watchClippedCells() {
  if (started || typeof document === "undefined") return;
  started = true;

  // `pointerover` and not `mouseenter`: one listener on the document can only
  // be had from an event that bubbles, and this has to cover tables that do
  // not exist yet.
  document.addEventListener("pointerover", (event) => {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const cell = target.closest("td");
    if (!cell || cell === inside) return;
    inside = cell as HTMLElement;
    measure(inside);
  }, { passive: true });

  document.addEventListener("pointerout", (event) => {
    const target = event.target;
    if (target instanceof Element && target.closest("td") === inside) {
      inside = null;
    }
  }, { passive: true });

  let settling = 0;
  window.addEventListener("resize", () => {
    window.clearTimeout(settling);
    // Debounced, because a drag of the window edge fires this continuously and
    // dropping four hundred attributes per frame is worse than the problem.
    settling = window.setTimeout(() => { inside = null; forget(); }, 200);
  }, { passive: true });
}
