/** A button in the bulk bar that does one thing to every ticked row.
 *
 *  WHY A COMPONENT AND NOT A BUTTON ON EACH PAGE
 *
 *  Because the button is the easy half. The hard half is what the screen does
 *  while nine writes are going, and what it says when the server refuses the
 *  fourth of them, and which rows are still ticked afterwards. Every page that
 *  hand-rolled that got a different answer, and the two that got furthest
 *  (`Recall.textEveryone`, `DeferredClaims.submitAll`) each solved it once and
 *  could not lend it to anybody.
 *
 *  So the page states what one row needs and what the words are, and this owns
 *  the rest: the question put once, the rows attempted one at a time, the
 *  count on the button while it goes, the refusals named, and the ticks left
 *  holding exactly the rows that still need somebody.
 *
 *  WHAT A PAGE SHOULD NOT PUT IN HERE
 *
 *  An action that needs a different answer per row. "Record a movement" takes
 *  a quantity and a witness for each sample, and twenty five of those is a
 *  form, not a bulk action. The test is whether one decision honestly covers
 *  every ticked row; where it does not, the row's own button is the right
 *  place and this bar should offer the export alone.
 */
import type { ReactNode } from "react";

import { DownloadSimple } from "@phosphor-icons/react";

import { useBarRunning } from "./BulkBar";
import { useBulkWork, type BulkPlan } from "../hooks/useBulkWork";

export default function BulkAction<T>({
  rows, label, icon, tone, plan,
}: {
  /** The ticked rows, straight from the picker. */
  rows: T[];
  /** The verb, in the words the page uses elsewhere: "Submit", "Retire". */
  label: string;
  icon?: ReactNode;
  /** `danger` for one that takes something away. */
  tone?: "danger";
  plan: BulkPlan<T>;
}) {
  const bar = useBarRunning();
  const bulk = useBulkWork();
  const mine = bar.running === label;

  async function press() {
    // Another action in this bar has the rows. See the note in BulkBar.
    if (bar.running) return;
    bar.setRunning(label);
    try {
      await bulk.run(rows, plan);
    } finally {
      bar.setRunning("");
    }
  }

  return (
    <button type="button"
            className={`btn sm${tone === "danger" ? " danger" : ""}`}
            disabled={!!bar.running}
            onClick={press}>
      {icon}
      {/* The count while it runs, not a spinner. Nine writes take a few
          seconds on a mobile connection and "4 of 9" is the only thing that
          tells somebody it is working rather than stuck. */}
      {mine && bulk.progress ? bulk.progress : label}
    </button>
  );
}

/** The export, which every bar has and no page configures.
 *
 *  Here rather than inline in `useRowPicker` for one reason: it has to go
 *  quiet while a bulk action is running, and only something inside the bar can
 *  know that. Downloading the ticked rows halfway through retiring them
 *  produces a spreadsheet of a state that never existed.
 */
export function BulkExport({ onExport }: { onExport: () => void }) {
  const bar = useBarRunning();
  return (
    <button type="button" className="btn ghost sm" disabled={!!bar.running}
            onClick={onExport}>
      <DownloadSimple size={14} weight="bold" /> Export
    </button>
  );
}
