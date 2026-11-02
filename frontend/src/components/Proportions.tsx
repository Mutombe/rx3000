/** The proportions a table's columns are read in.
 *
 *  WHY A TABLE NEEDS TOLD AT ALL. Every table in this product is
 *  `table-layout: fixed` — styles.css does that to all of them, so that a cell
 *  can clip against a known width instead of stretching the column. Fixed
 *  layout divides the table EQUALLY between columns that do not state a width,
 *  and equal is not the same as symmetrical: it gives a three-character
 *  quantity exactly as much room as a medicine's full name, and the name is
 *  the one that gets cut off. Of the two hundred and fifty-four hand-written
 *  tables in this front end, two hundred and twenty state nothing, so this is
 *  the shape nearly all of them are in.
 *
 *  WHAT IS ODD IS THAT THE ANSWER WAS ALREADY WRITTEN DOWN. Seventy-eight of
 *  those tables pass a list of per-column widths in character units to the
 *  skeleton that stands in front of them while they load — `["3ch", "22ch",
 *  "14ch", …]` — which is somebody's estimate of how much each column holds.
 *  That estimate never reached the table. So the reader saw a ghost in one
 *  shape, and then the data in another, which is the settling-down movement
 *  the complaint describes, and it was never a timing problem.
 *
 *  So one array now feeds both: the skeleton draws its bars from it and the
 *  real table takes this `<colgroup>` from it.
 *
 *  AS PERCENTAGES, NOT AS THE CHARACTER WIDTHS THEMSELVES. A list of absolute
 *  widths either falls short of the table and leaves a ragged gap at the right
 *  edge, or overruns it and is silently rescaled by the browser in a way that
 *  no longer matches the skeleton. Shared out as percentages of their own
 *  total, the columns keep their relative sizes at every window width, which
 *  is what makes the same screen the same shape on a laptop and on the
 *  dispensary's monitor.
 */

/** FURNITURE, WHICH IS NOT SHARED OUT.
 *
 *  Two columns on these tables are not proportional to anything: the row of
 *  ticks down the left and the row of buttons down the right. They measure
 *  what they measure, the stylesheet already says so — `.bulk-tick { width:
 *  4rem }` and `th.actions { width: 11rem }` — and a share of the table would
 *  override that from the `<col>`, which takes precedence over a cell's own
 *  width under fixed layout. So a width written in `rem` or `px` is passed
 *  through untouched and taken off the top; the columns in character units
 *  share out what is left.
 */
function fixed(width: string | number): string | null {
  if (typeof width === "number") return null;
  return /(rem|em|px)\s*$/.test(width.trim()) ? width.trim() : null;
}

/** A character count from `"22ch"` or `180`, or nothing. */
function characters(width: string | number): number | null {
  if (typeof width === "number") return width / 8;   // px, at the body font
  const value = parseFloat(width);
  if (!Number.isFinite(value) || value <= 0) return null;
  if (width.trim().endsWith("ch")) return value;
  return null;   // a percentage is how full a ghost bar is, not a column width
}

/** Whether a list of widths describes columns rather than ghost bars.
 *
 *  Both kinds are passed to `TableSkeleton` under the same name. A list in
 *  character units is an estimate of content — "this column holds about
 *  twenty-two characters" — and can be shared out across a table. A list of
 *  percentages means "draw the bar at seventy per cent of its cell" and says
 *  nothing at all about how wide the cell should be, so using one as column
 *  widths would make every table 70/60/60/60 and call it a proportion.
 */
export function areColumnWidths(widths?: (string | number)[]): boolean {
  return !!widths?.length
    && widths.every((w) => fixed(w) !== null || characters(w) !== null);
}

/** What each column should be given, or nothing if these are bar fills. */
export function shareOut(widths: (string | number)[]): string[] | null {
  const furniture = widths.map(fixed);
  const counts = widths.map((w, i) => (furniture[i] ? 0 : characters(w)));
  if (counts.some((c) => c === null)) return null;
  const total = (counts as number[]).reduce((a, b) => a + b, 0);
  if (total <= 0) return null;
  // What the proportional columns have between them: the table, less the
  // furniture. Written as a calc so it holds at every window width without
  // anybody measuring anything.
  const taken = furniture.filter(Boolean).join(" + ");
  const room = taken ? `(100% - (${taken}))` : "100%";
  return widths.map((_, i) => {
    if (furniture[i]) return furniture[i] as string;
    const share = ((counts as number[])[i] / total).toFixed(4);
    return taken ? `calc(${room} * ${share})` : `${(Number(share) * 100).toFixed(2)}%`;
  });
}

export default function Proportions({ widths }: {
  /** One width per column, in character units, in column order. */
  widths: (string | number)[];
}) {
  const shares = shareOut(widths);
  if (!shares) return null;
  return (
    <colgroup>
      {shares.map((share, i) => <col key={i} style={{ width: share }} />)}
    </colgroup>
  );
}
