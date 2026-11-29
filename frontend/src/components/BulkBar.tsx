/** The bar that appears when rows are ticked.
 *
 *  Fixed to the bottom of the screen rather than above the table, because the
 *  row somebody ticks last is as likely to be at the bottom of a long list as
 *  the top, and an action bar that has scrolled off is an action nobody takes.
 *
 *  It says the count and what will happen to it, in that order, because "12
 *  deliveries" is what the operator is checking before they press anything. A
 *  bulk action is the one place where pressing the wrong thing is expensive by
 *  definition: it is the same mistake, multiplied.
 */
import { createContext, useContext, useState, type ReactNode } from "react";
import { X } from "@phosphor-icons/react";

/** The plural the bar prints, which was `noun + "s"` and said "25 pharmacys".
 *
 *  Three nouns in this product end in a consonant and a y, three in a ch, and
 *  one is two words. Adding an s to any of them produces a word that is not
 *  one, in the largest text on a bar whose whole job is to be read before
 *  something irreversible happens. A count somebody mistrusts is a count they
 *  recount by hand.
 *
 *  Only the last word changes, so "stock category" becomes "stock categories"
 *  rather than "stocks category". These are the English rules that are worth
 *  having; the irregulars (person, batch of mice) are not nouns any table in
 *  this product is keyed by, and a page needing one can say so in its noun.
 */
function plural(noun: string): string {
  const words = noun.trim().split(" ");
  const last = words[words.length - 1];
  const many = /[^aeiou]y$/.test(last) ? `${last.slice(0, -1)}ies`
    : /(s|x|z|ch|sh)$/.test(last) ? `${last}es`
    : `${last}s`;
  return [...words.slice(0, -1), many].join(" ");
}

/** Which action in this bar is running, if any.
 *
 *  ONE AT A TIME, AND THE REASON IS THE ROWS. Every action in a bar acts on
 *  the SAME ticked rows. Retire pressed while Restore is still going is two
 *  opposite writes racing over one list, and the row order decides which one
 *  wins. So the bar carries what is running and everything else in it goes
 *  quiet until that finishes.
 */
const Running = createContext<{
  running: string;
  setRunning: (what: string) => void;
}>({ running: "", setRunning: () => undefined });

/** For an action button: what is running in this bar, and how to claim it. */
export function useBarRunning() {
  return useContext(Running);
}

export default function BulkBar({
  count, noun, onClear, children,
}: {
  count: number;
  /** What is selected — "delivery", "repeat", "line". Pluralised here. */
  noun: string;
  onClear: () => void;
  /** The actions. Buttons, in the order somebody would reach for them. */
  children: ReactNode;
}) {
  const [running, setRunning] = useState("");
  if (!count) return null;
  return (
    <div className="bulk-bar" role="region" aria-label="Selected rows">
      <span className="bulk-count">
        <b>{count.toLocaleString()}</b> {count === 1 ? noun.trim() : plural(noun)}{" "}
        selected
      </span>
      <Running.Provider value={{ running, setRunning }}>
        <div className="bulk-actions">{children}</div>
      </Running.Provider>
      <button className="btn ghost sm" onClick={onClear} title="Clear selection"
              disabled={!!running}>
        <X size={13} weight="bold" />
      </button>
    </div>
  );
}

/** The header tick that takes the whole page, and the per-row one. */
export function SelectAll(
  { checked, onChange, width }: {
    checked: boolean; onChange: () => void;
    /** THE WIDTH THE TABLE HAS COUNTED THIS COLUMN AS.
     *
     *  `DataTable` sets its table to the exact sum of its columns, because a
     *  specified column width is only honoured under `table-layout: fixed`
     *  when the specified widths add up to the table's own width. This column
     *  was the one that did not state one: it was counted as 44px and
     *  rendered at 55, and those eleven pixels were taken back out of the
     *  columns beside it. */
    width?: number;
  },
) {
  return (
    <th className="bulk-tick" style={width ? { width } : undefined}>
      <input type="checkbox" checked={checked} onChange={onChange}
             aria-label="Select every row on this page" />
    </th>
  );
}

export function SelectRow(
  { checked, onChange }: { checked: boolean; onChange: () => void },
) {
  return (
    <td className="bulk-tick"
        // The tick must not also open the row. Two destinations in one cell,
        // and the one somebody meant is almost never the navigation.
        onClick={(e) => e.stopPropagation()}>
      <input type="checkbox" checked={checked} onChange={onChange}
             aria-label="Select this row" />
    </td>
  );
}
