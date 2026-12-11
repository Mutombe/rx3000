/** What somebody had typed when they walked away from a long form.
 *
 *  WHAT THIS IS FOR
 *
 *    "we should have drafts in long forms like new product adding and in
 *     forms like stock receiving form, so when the user fills some stuff in
 *     the fields, and closes the modal or goes to another page, they should
 *     be able to come back and the unsaved information will be in the
 *     fields as draft"
 *
 *  The dispensary has had this since `scriptDraft` was written, and every
 *  argument in that file applies here unchanged:
 *
 *    a prompt on the way out - "save, discard, cancel" - is a toll gate on
 *    the most-used exit in the building, asking a question whose answer is
 *    almost always "I am coming straight back".
 *
 *    keeping it asks nothing. The form is as they left it when they return.
 *
 *  So this is the same net, generalised, rather than a second mechanism with
 *  its own rules. `scriptDraft` keeps its own file because what it stores is
 *  a basket with its own shape and its own exclusions; this is for a plain
 *  bag of form fields.
 *
 *  THE FOUR RULES, ALL INHERITED AND NONE OF THEM INCIDENTAL
 *
 *  1. `sessionStorage`, so a draft dies with the tab and NEVER crosses a
 *     till that two people share.
 *  2. Stamped with the user, so a handover at the same tab does not hand
 *     over a half-typed form.
 *  3. Stamped with a time, so yesterday's abandoned typing is not waiting
 *     in the morning.
 *  4. An empty form clears the draft rather than storing a nothing, so
 *     saving or cancelling leaves no ghost to restore.
 *
 *  AND ONE THAT IS NEW HERE
 *
 *  5. NOTHING THAT IS AN ATTESTATION, A PRICE SOMEBODY AUTHORISED, OR A
 *     COUNT. `scriptDraft` refuses to restore compliance ticks because
 *     "restoring a tick would put words in a pharmacist's mouth about a
 *     check they may never have done". The same reasoning reaches further
 *     on these forms: a quantity received is a statement about what was in
 *     the carton, and a price behind a code is one somebody was authorised
 *     for. `skip` is how a caller says which fields are those, and it is
 *     not optional thinking - see the callers.
 */
import { useCallback, useEffect, useRef } from "react";

const PREFIX = "rx5000_draft_";
/** A shift. Long enough for lunch and a fire drill, short enough that nobody
 *  comes back to a delivery whose van left yesterday. */
const KEEP_MS = 8 * 60 * 60 * 1000;
const VERSION = 1;

interface Held<T> {
  v: number;
  savedAt: number;
  userId: number | null;
  form: Partial<T>;
}

function key(name: string): string {
  return PREFIX + name;
}

/** What was left in this form, if it is still this person's and still today. */
export function readFormDraft<T>(name: string,
                                 userId: number | null): Partial<T> | null {
  let raw: string | null = null;
  try {
    raw = sessionStorage.getItem(key(name));
  } catch {
    return null;                     // private mode; nothing was ever written
  }
  if (!raw) return null;
  try {
    const held = JSON.parse(raw) as Held<T>;
    if (held?.v !== VERSION) return null;
    if (held.userId !== userId) return null;
    if (!held.savedAt || Date.now() - held.savedAt > KEEP_MS) {
      clearFormDraft(name);
      return null;
    }
    if (!held.form || typeof held.form !== "object") return null;
    return held.form;
  } catch {
    // Half-written, or from an older shape. It is a convenience and not a
    // record: a draft that cannot be read is dropped, not reported.
    clearFormDraft(name);
    return null;
  }
}

export function clearFormDraft(name: string): void {
  try { sessionStorage.removeItem(key(name)); } catch { /* private mode */ }
}

/** Whether anything in here is worth coming back to.
 *
 *  A form carries defaults - a category, a VAT rate, a pack of one - and a
 *  draft of nothing but defaults is a draft of nothing. Restoring one would
 *  put "you have unsaved work" in front of somebody who opened a form and
 *  closed it, which teaches people to ignore the message.
 */
function worthKeeping<T extends object>(form: Partial<T>,
                                        empty: T): boolean {
  return Object.entries(form).some(([field, value]) => {
    const was = (empty as Record<string, unknown>)[field];
    if (value === was) return false;
    if (value === "" || value === null || value === undefined) return false;
    if (typeof value === "number" && value === 0 && !was) return false;
    return true;
  });
}

/** Keep a form's fields between visits.
 *
 *  `form` is written on every change, which is cheap: `sessionStorage` is
 *  synchronous and these are small objects. Debouncing it would mean the
 *  last keystrokes before somebody navigates away are the ones lost, which
 *  is exactly the typing they would miss.
 *
 *  Returns `restore`, which the caller applies when it opens, and `clear`,
 *  which it calls on a successful save.
 */
export function useFormDraft<T extends object>({
  name, userId, form, empty, skip = [], active = true,
}: {
  /** What this form is called in storage. One per form, not per screen. */
  name: string;
  userId: number | null;
  form: T;
  /** The form's own blank state, so defaults do not count as typing. */
  empty: T;
  /** Fields that must never come back. See rule 5. */
  skip?: (keyof T)[];
  /** Whether the form is open. A closed form writes nothing, so navigating
   *  away does not overwrite what was kept with a blank. */
  active?: boolean;
}): { restore: () => Partial<T> | null; clear: () => void } {
  // Held in a ref so the effect below does not need them as dependencies:
  // `skip` is almost always a fresh array literal at the call site, and as
  // a dependency it would re-run this on every render.
  const held = useRef({ skip, empty, userId });
  held.current = { skip, empty, userId };

  useEffect(() => {
    if (!active) return;
    const { skip: leave, empty: blank, userId: who } = held.current;
    const keep: Partial<T> = {};
    for (const [field, value] of Object.entries(form)) {
      if ((leave as string[]).includes(field)) continue;
      keep[field as keyof T] = value as T[keyof T];
    }
    try {
      if (!worthKeeping(keep, blank)) {
        sessionStorage.removeItem(key(name));
        return;
      }
      sessionStorage.setItem(key(name), JSON.stringify(
        { v: VERSION, savedAt: Date.now(), userId: who, form: keep }));
    } catch {
      /* private mode, or the quota. Losing the net is not worth an error. */
    }
  }, [name, form, active]);

  const restore = useCallback(
    () => readFormDraft<T>(name, held.current.userId), [name]);
  const clear = useCallback(() => clearFormDraft(name), [name]);
  return { restore, clear };
}
