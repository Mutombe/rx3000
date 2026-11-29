/** Ticks, a bulk bar and an export, added to a table that already exists.
 *
 *  WHY THIS AND NOT "CONVERT EVERYTHING TO DataTable"
 *
 *  `DataTable` owns ticking for the nine tables built on it. The other hundred
 *  and ten in this product are hand written: their own `<thead>`, their own
 *  row component, their own links, their own buttons in the last cell. They
 *  are hand written for reasons — a row that is also a link, a cell that holds
 *  a control, a column that spans — and rewriting a hundred and ten of them
 *  onto a generic component to gain a checkbox would be a hundred and ten
 *  chances to break a screen that works.
 *
 *  So this adds the three things a table needs and touches nothing else:
 *
 *      const pick = useRowPicker(shown, (o) => o.id, { noun: "promise",
 *                                                      columns: [...] });
 *
 *      <tr>{pick.head}<Th>Reference</Th>…</tr>
 *      <RowLink …>{pick.cell(o)}<td>…</td>…</RowLink>
 *      {pick.bar}
 *
 *  THE EXPORT IS NOT OPTIONAL AND NOT CONFIGURABLE AWAY.
 *
 *  Whatever else a list can do, the rows somebody ticked can be taken away as
 *  a spreadsheet, and WHICH rows those are is the operator's business. The
 *  whole-dataset export this product already had answers "give me the lot";
 *  it has no answer at all for "give me these eleven", which is what somebody
 *  reconciling a delivery run or chasing six accounts actually wants.
 *
 *  THE TICKS FOLLOW THE ROWS ON SCREEN. Pass the FILTERED, CURRENT page of
 *  rows. `useSelection` drops the tick for anything that leaves, which is the
 *  part every hand-rolled version forgets and the one that matters: an action
 *  reaching a row the operator can no longer see is the worst way for this to
 *  fail.
 */
import type { ReactNode } from "react";

import BulkBar, { SelectAll, SelectRow } from "../components/BulkBar";
import { BulkExport } from "../components/BulkAction";
import { useSelection, type RowKey } from "./useSelection";
import { exportRows, fieldsOf, type ExportColumn } from "../exportRows";
import { useDownloads } from "../downloads";

export interface RowPicker<T> {
  /** The header tick. Goes first in the `<tr>`. */
  head: ReactNode;
  /** This row's tick. Goes first in the row. */
  cell: (row: T) => ReactNode;
  /** The bar, which draws itself only when something is ticked. */
  bar: ReactNode;
  /** The ticked rows, for a page that wants to do its own thing with them. */
  rows: T[];
  ids: RowKey[];
  count: number;
  clear: () => void;
  /** Narrow the ticks to exactly these rows. A bulk action hands it the ones
   *  the server refused, so the bar is left holding the work that is left. */
  keepOnly: (rows: T[]) => void;
}

export function useRowPicker<T>(
  rows: T[],
  id: (row: T) => RowKey,
  options: {
    /** What one row is: "promise", "script", "driver". Pluralised by the bar. */
    noun: string;
    /** What the exported file holds.
     *
     *  Given explicitly, the header is what the column says on screen and the
     *  value is the plain fact under it, never the rendered cell, because a
     *  badge is not a thing a spreadsheet can add up.
     *
     *  Left out, every plain field on the row is taken, named from its own
     *  key. That is deliberately the DEFAULT rather than a fallback: a
     *  spreadsheet is opened to do what the screen could not, and the fields
     *  the screen left out are often the ones that question needs. */
    columns?: ExportColumn<T>[];
    /** Anything this list can do to many rows at once, beyond taking them
     *  away. Delete, message, assign — whatever the screen is for.
     *
     *  `BulkAction` is how these are written. The test for whether something
     *  belongs here is whether ONE decision honestly covers every ticked row:
     *  "submit these six claims" does, "record a movement against these six
     *  samples" does not, because each needs its own quantity. Where it does
     *  not, the row's own button stays the right place and this bar carries
     *  the export alone, which is not a gap.
     *
     *  The handles come in as an argument rather than off `pick`, because this
     *  callback runs while `useRowPicker` is still building its return value
     *  and `pick` does not exist yet. Reaching for it here throws. */
    actions?: (picked: T[], picker: {
      clear: () => void;
      /** Hand this to a `BulkAction` as `settle` and the rows the server
       *  refused are what stays ticked. */
      keepOnly: (rows: T[]) => void;
    }) => ReactNode;
  },
): RowPicker<T> {
  const picked = useSelection(rows, id);
  const { saveBlob } = useDownloads();

  return {
    head: <SelectAll checked={picked.allChosen} onChange={picked.all} />,
    cell: (row: T) => (
      <SelectRow checked={picked.has(id(row))}
                 onChange={() => picked.toggle(id(row))} />
    ),
    rows: picked.rows,
    ids: picked.ids,
    count: picked.count,
    clear: picked.clear,
    keepOnly: (rows: T[]) => picked.keepOnly(rows.map(id)),
    bar: (
      <BulkBar count={picked.count} noun={options.noun} onClear={picked.clear}>
        {options.actions
          ? options.actions(picked.rows, {
              clear: picked.clear,
              keepOnly: (rows: T[]) => picked.keepOnly(rows.map(id)),
            })
          : null}
        <BulkExport onExport={() => {
          const columns = options.columns
            ?? fieldsOf(picked.rows as Record<string, unknown>[]);
          if (exportRows(picked.rows, columns as ExportColumn<T>[],
                         options.noun,
                         // The shell saves it; an anchor click does not.
                         saveBlob)) {
            picked.clear();
          }
        }} />
      </BulkBar>
    ),
  };
}
