/** Arrow keys and Enter over the matches a search box is offering.
 *
 *  WHY THIS EXISTS
 *
 *  The dispensing lane asks three questions in a row — who is it for, who
 *  wrote it, what is it — and every one of them answered the same way: the
 *  box took typing and the matches under it took a CLICK. So a dispenser
 *  could type a surname with both hands and then had to let go of the
 *  keyboard, find the mouse, aim at a row eighteen pixels tall, and come back
 *  to the keyboard for the next field. Three times per script, before a single
 *  medicine is on it.
 *
 *  The medicine cell inside the table had arrows and Enter already
 *  (`CellMedicineSearch`), which is how we know the gesture is right: nobody
 *  clicks that list either. This is the same behaviour, made shareable, so
 *  that the patient lane, the prescriber lane, the medicine lane and the till
 *  all agree about what the down arrow does.
 *
 *  WHAT IT DELIBERATELY DOES NOT DO
 *
 *  It does not own the Enter key. `keys` returns FALSE when there is nothing
 *  under the cursor to accept, so the caller's own handling still runs: a
 *  scanner's Enter after a barcode, and — the point of the whole chain —
 *  Enter on an empty medicine box, which is what finishes the script. A hook
 *  that swallowed every Enter would have made the end of the flow unreachable.
 *
 *  It also does not scroll. These lists are at most eight rows and sit under
 *  the box that produced them; a list long enough to need scrolling into view
 *  is a list that should have been narrowed by typing one more letter.
 */
import { useEffect, useState } from "react";
import type { KeyboardEvent } from "react";

export interface LaneList {
  /** The row under the cursor, or -1 where there is nothing to pick. */
  at: number;
  /** Goes on the input. True means "handled, stop"; false means the caller's
   *  own key handling should run. */
  keys: (e: KeyboardEvent<HTMLElement>) => boolean;
  /** Goes on each row: the highlight, and the mouse agreeing with the
   *  keyboard rather than fighting it. */
  row: (i: number) => { className: string; onMouseEnter: () => void };
  /** Back to the top. Called when a pick empties the list. */
  reset: () => void;
}

export function useLaneList<T>(
  rows: T[],
  pick: (row: T) => void,
  /** A row that is shown but cannot be taken — a medicine already on the
   *  script. Enter over one does nothing rather than quietly taking the row
   *  below it. */
  able: (row: T) => boolean = () => true,
): LaneList {
  const [at, setAt] = useState(0);
  // A new set of matches starts at the top. Keyed on the count rather than on
  // the array, whose identity changes on every render and would reset the
  // cursor mid-keypress.
  useEffect(() => { setAt(0); }, [rows.length]);

  const here = rows.length ? Math.min(at, rows.length - 1) : -1;

  function keys(e: KeyboardEvent<HTMLElement>): boolean {
    if (!rows.length) return false;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setAt((c) => (Math.min(c, rows.length - 1) + 1) % rows.length);
      return true;
    }
    if (e.key === "ArrowUp") {
      e.preventDefault();
      setAt((c) => (Math.min(c, rows.length - 1) - 1 + rows.length) % rows.length);
      return true;
    }
    if (e.key === "Enter") {
      const row = rows[here];
      if (row === undefined || !able(row)) return false;
      e.preventDefault();
      pick(row);
      return true;
    }
    return false;
  }

  return {
    at: here,
    keys,
    row: (i: number) => ({
      className: i === here ? " is-on" : "",
      onMouseEnter: () => setAt(i),
    }),
    reset: () => setAt(0),
  };
}

export default useLaneList;
