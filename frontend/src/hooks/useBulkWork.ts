/** One thing done to many rows, which is not the same job as doing it once.
 *
 *  `useRowWork` covers the button ON a row. This covers the button in the bulk
 *  bar, and the difference is not the loop. It is what happens when the server
 *  says no to the fourth of nine.
 *
 *  WHY IT DOES NOT STOP AT THE FIRST REFUSAL
 *
 *  Every refusal in this product is a specific one. A supplier cannot be
 *  retired while they are owed money. A period cannot be closed with a shift
 *  still open. A claim cannot be sent while the switch is down. These are
 *  per-row facts, so of nine ticked rows it is normal for seven to go and two
 *  to be refused for two different reasons.
 *
 *  A loop that stops at the first refusal leaves the operator with seven rows
 *  in an unknown state and no idea whether the remaining five would have
 *  worked. So every row is attempted, the refusals are counted and NAMED, and
 *  the ones that were refused stay ticked afterwards while the ones that
 *  landed let go. The bar then holds exactly the work that is left, which is
 *  the thing somebody actually wants to see at the end.
 *
 *  SERIALLY, AND THAT IS DELIBERATE
 *
 *  Twenty-five writes fired at once land on one FastAPI process, against one
 *  tenant, in an order nobody chose. They contend on the same rows, and the
 *  audit trail they leave is in no order a person can follow. One at a time is
 *  slower by a second and is the only version whose record reads like what the
 *  operator did.
 *
 *  ONE QUESTION, NOT TWENTY-FIVE
 *
 *  `ask` is put once, before anything is written, and a `field` on it is
 *  collected once and handed to every row. That is what makes "write these six
 *  off" a single decision with a single stated reason, rather than six dialogs
 *  somebody clicks through without reading.
 */
import { useCallback, useState } from "react";

import { errorText } from "../api";
import { useAsk, type Ask } from "../components/Confirm";
import { useToast } from "../components/Toast";

export interface BulkPlan<T> {
  /** Put once, before anything is written. The words belong to the page,
   *  because only the page knows what is at stake. Omitted where nothing is:
   *  a confirmation on a harmless act is one people learn to click through. */
  ask?: Ask;
  /** The work, for one row. The second argument is what `ask` collected, so a
   *  reason typed once reaches every row. */
  each: (row: T, said: string) => Promise<unknown>;
  /** What to call a row in the message. A reference, a name, a code: whatever
   *  somebody would use to go and find it. */
  name: (row: T) => string;
  /** Said when every one of them landed. */
  ok: (done: number) => string;
  /** What did not happen to the refused ones, as a verb phrase:
   *  "could not be sent", "are still owed money". */
  refused: string;
  /** Only when at least one landed. This is the reload. */
  after?: (done: number) => void;
  /** Given the rows the server refused, so the ticks can narrow to them.
   *  `pick.keepOnly` is almost always the right answer. */
  settle?: (refused: T[]) => void;
}

export interface BulkWork {
  /** True while a run is going, so the bar can refuse a second one. */
  busy: boolean;
  /** "3 of 9", for the button to say instead of its label. */
  progress: string;
  run: <T>(rows: T[], plan: BulkPlan<T>) => Promise<void>;
}

/** The first few by name, then a count, because a toast naming twenty five
 *  suppliers is one nobody reads to the end of. */
function naming(names: string[]): string {
  const real = names.filter((n) => n && n.trim());
  if (!real.length) return "";
  if (real.length <= 3) return `: ${real.join(", ")}.`;
  return `: ${real.slice(0, 3).join(", ")} and ${real.length - 3} more.`;
}

export function useBulkWork(): BulkWork {
  const [progress, setProgress] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const ask = useAsk();

  const run = useCallback(async <T,>(
    rows: T[], plan: BulkPlan<T>,
  ): Promise<void> => {
    if (busy || !rows.length) return;

    let said = "";
    if (plan.ask) {
      const answer = await ask(plan.ask);
      if (!answer.ok) return;
      said = answer.value;
    }

    setBusy(true);
    setProgress(`0 of ${rows.length}`);
    const refusedRows: T[] = [];
    const refusedNames: string[] = [];
    // The server's own words for the first refusal. Where every row is refused
    // for the same reason, which is the common case, that reason is the whole
    // answer and a count of failures is not.
    let firstReason = "";
    let done = 0;
    try {
      for (const row of rows) {
        try {
          await plan.each(row, said);
          done += 1;
        } catch (e) {
          refusedRows.push(row);
          refusedNames.push(plan.name(row));
          if (!firstReason) firstReason = errorText(e, "");
        }
        setProgress(`${done + refusedRows.length} of ${rows.length}`);
      }
    } finally {
      setBusy(false);
      setProgress("");
    }

    if (!done) {
      // Nothing landed. The reason is the message, not the arithmetic.
      toast.error(firstReason
        || `Nothing ${plan.refused}. Nothing has changed.`);
    } else if (refusedRows.length) {
      // NOT "and they stay ticked". The bar behind this toast has already
      // narrowed to those rows and says so in its own count, and a sentence
      // repeating what the screen is showing is one more clause between the
      // operator and the names, which are the part they need. Several pages
      // also end `refused` with a clause of their own, and "are still owed
      // money and stay on the list and stay ticked" is what that produced.
      toast.warn(`${plan.ok(done)} ${refusedRows.length} `
        + `${plan.refused}${naming(refusedNames)}`);
    } else {
      toast.ok(plan.ok(done));
    }

    plan.settle?.(refusedRows);
    if (done) plan.after?.(done);
  }, [ask, busy, toast]);

  return { busy, progress, run };
}

export default useBulkWork;
