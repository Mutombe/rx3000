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
import { useLayoutEffect, useRef, useState } from "react";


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

/** A length in `rem`, `em` or `px`, in pixels. */
function pixels(said: string, rem: number): number {
  const value = parseFloat(said);
  if (!Number.isFinite(value)) return 0;
  if (/px\s*$/.test(said)) return value;
  return value * rem;          // rem and em alike: these sit on the body font
}

/** What each column should be given, or nothing if these are bar fills.
 *
 *  AND WHY IT NEEDS THE TABLE'S WIDTH.
 *
 *  This returned `calc((100% - (11rem)) * 0.2069)` — the obvious way to say
 *  "this column's share of what is left once the furniture has taken its
 *  pixels", and the reason the comment above could claim the proportions hold
 *  at every window width without anybody measuring anything.
 *
 *  CHROMIUM IGNORES IT. A column width that mixes a percentage with a length
 *  inside a calc is treated as `auto` on a table laid out fixed, silently,
 *  with the declared value reported back correctly from the style attribute
 *  and the used width coming out as the equal share this whole file exists to
 *  prevent. Measured: the patients table declared 12/24/14/14/12/16 character
 *  columns and rendered six columns of exactly 140px; the will-call table
 *  rendered three of exactly 133px. The pure-percentage branch below — the one
 *  taken when a table has no tick column and no buttons — has always worked,
 *  which is why this was never obvious: the tables it was tested on were the
 *  ones without furniture.
 *
 *  So the share is resolved here, in pixels, against the width the table
 *  actually has. `room` is that width; with none, the old strings are returned
 *  unchanged, which is what is drawn for the one frame before the measurement
 *  lands.
 */
/** The widest a heading may force its column to be.
 *
 *  A backstop, not a design: a heading somebody writes as a sentence must not
 *  be allowed to take the table. */
const HEADING_CEILING = 260;

/** One canvas, reused, for measuring text without laying it out. */
let slate: CanvasRenderingContext2D | null = null;

/** How wide each heading's own contents are, in pixels.
 *
 *  MEASURED OFF THE TEXT, NOT OFF THE CELL, and this is the whole of it.
 *
 *  The obvious reading is the header cell's `scrollWidth`, which is documented
 *  as the content's width and is exactly that — until the cell is WIDER than
 *  its content, when it is the cell. `.dt thead th` is `overflow: hidden`, so
 *  every roomy column reported its own width as the width its heading needed,
 *  that became the floor, the floor became the share, and the share became the
 *  next floor. Measured: the payables invoice column went 188 → 1173px and its
 *  table from 1084 to 4730 in three passes. A measurement that is a function of
 *  its own last answer is not a measurement.
 *
 *  Text measured on a canvas has no box and no layout, so it is the same number
 *  every time it is asked. Icons are added at their own width, which is set by
 *  the icon and not by the column.
 */
function headingWidths(table: Element): number[] {
  const head = table.querySelector("thead tr");
  if (!head) return [];
  if (!slate) slate = document.createElement("canvas").getContext("2d");
  return [...head.children].map((th) => {
    const css = getComputedStyle(th);
    const pad = (parseFloat(css.paddingLeft) || 0)
      + (parseFloat(css.paddingRight) || 0);
    let text = 0;
    if (slate) {
      slate.font = `${css.fontWeight} ${css.fontSize} ${css.fontFamily}`;
      const said = (th as HTMLElement).innerText.trim();
      text = slate.measureText(said).width
        /* Letter-spacing is not in the canvas font shorthand and these
           headings are tracked out, so it is added per character. */
        + (parseFloat(css.letterSpacing) || 0) * said.length;
    }
    /* Anything drawn rather than written — a column icon, a sort caret — at
       the size the icon itself declares, plus the gap beside it. */
    let drawn = 0;
    th.querySelectorAll("svg").forEach((icon) => {
      drawn += icon.getBoundingClientRect().width + 4;
    });
    return Math.min(HEADING_CEILING, Math.ceil(pad + text + drawn + 2));
  });
}

/** What the stylesheet has declared for each column of buttons, in pixels.
 *
 *  Zero where it has said nothing, and zero for every column that is not a
 *  column of buttons, so the list reads as "leave this one alone".
 *
 *  Read as the custom property it was declared as, never as the width the
 *  column came out at: a table laid out fixed spreads any surplus across every
 *  column including this one, so measuring the drawn width would have this
 *  chasing its own last answer, which is the fault documented on
 *  `headingWidths`.
 */
function buttonColumns(table: Element, rem: number): number[] {
  const head = table.querySelector("thead tr");
  if (!head) return [];
  return [...head.children].map((th) => {
    if (!th.classList.contains("actions")) return 0;
    const said = getComputedStyle(th).getPropertyValue("--actions-w").trim();
    return said ? Math.round(pixels(said, rem)) : 0;
  });
}

/** Raise the columns that cannot hold their own heading, and pay for it.
 *
 *  A HEADING THAT IS CUT OFF IS A DIFFERENT FAULT FROM A VALUE THAT IS.
 *
 *  A clipped value still has its whole self on the hover and the reader knows
 *  what kind of thing they are looking at, because the column says so. A
 *  clipped HEADING takes that away: the dispensing history declared four
 *  characters for its quantity column and drew "Y" with an icon beside it, on
 *  the column somebody is reading to find out how many were handed over. The
 *  claims table drew "CLAIMS" as "CLAIM". Neither is recoverable by hovering
 *  the thing you cannot identify.
 *
 *  The room comes from the columns that have the most to spare above their own
 *  heading, in proportion, so one narrow column does not come out of one
 *  neighbour. Where there is nothing to spare, every column keeps its heading
 *  and the table clips its values instead, which is the right way round.
 */
function fitTheHeadings(
  given: number[], floors: number[], furniture: (string | null)[],
): void {
  const movable = given.map((w, i) => !furniture[i] && floors[i] > 0);
  let owed = 0;
  for (let i = 0; i < given.length; i++) {
    if (movable[i] && given[i] < floors[i]) owed += floors[i] - given[i];
  }
  if (owed <= 0) return;

  const spare = given.map((w, i) =>
    (movable[i] && w > floors[i] ? w - floors[i] : 0));
  const pot = spare.reduce((a, b) => a + b, 0);
  const taking = Math.min(owed, pot);
  if (pot > 0) {
    for (let i = 0; i < given.length; i++) {
      if (spare[i] > 0) given[i] -= (taking * spare[i]) / pot;
    }
  }
  /* Short of what was owed, every column still gets its heading: the table is
     over-subscribed either way, and a table that scrolls with readable headings
     beats one that fits and cannot be read. */
  for (let i = 0; i < given.length; i++) {
    if (movable[i] && given[i] < floors[i]) given[i] = floors[i];
  }
}

export function shareOut(
  widths: (string | number)[], room = 0, rem = 16, floors: number[] = [],
): string[] | null {
  const furniture = widths.map(fixed);
  const counts = widths.map((w, i) => (furniture[i] ? 0 : characters(w)));
  if (counts.some((c) => c === null)) return null;
  const total = (counts as number[]).reduce((a, b) => a + b, 0);
  if (total <= 0) return null;

  const taken = furniture.filter(Boolean).join(" + ");
  if (!taken) {
    /* Nothing fixed to take off the top, so a plain percentage says it all and
       the browser resolves it at every width on its own. That is one fewer
       thing depending on a measurement, so it is kept.
       The headings are still owed their floor, and it is paid in the same
       currency: a floor in pixels is a share of the width the table has. */
    const share = (counts as number[]).map((c) => c / total);
    if (room > 0 && floors.length === widths.length) {
      const px = share.map((f) => f * room);
      fitTheHeadings(px, floors, furniture);
      const sum = px.reduce((a, b) => a + b, 0);
      if (sum > 0) return px.map((w) => `${((w / sum) * 100).toFixed(2)}%`);
    }
    return share.map((f) => `${(f * 100).toFixed(2)}%`);
  }

  if (!room) {
    return widths.map((_, i) => furniture[i]
      ?? `calc((100% - (${taken})) * ${((counts as number[])[i] / total).toFixed(4)})`);
  }

  /* The furniture keeps the width it declared — a plain length on a `<col>` is
     honoured — so it is that same declared length that is taken off the top,
     and the two can never disagree. Two pixels for the table's own frame. */
  const spoken = furniture.reduce(
    (sum, said) => sum + (said ? pixels(said, rem) : 0), 0);
  const space = Math.max(0, room - 2 - spoken);
  const want = widths.map((_, i) => (space * (counts as number[])[i]) / total);
  fitTheHeadings(want, floors, furniture);
  const given = want.map((w) => Math.floor(w));
  /* The leftover pixels go to the columns with the largest fractions, so the
     columns add up to the table exactly. An unaccounted pixel is one the
     browser hands to a column of its own choosing. */
  let over = Math.round(space) - given.reduce((a, b) => a + b, 0);
  const order = want
    .map((w, i) => [w - Math.floor(w), i] as const)
    .filter(([, i]) => !furniture[i])
    .sort((a, b) => b[0] - a[0]);
  for (let k = 0; over > 0 && order.length; k++, over--) {
    given[order[k % order.length][1]] += 1;
  }
  return widths.map((_, i) => furniture[i] ?? `${given[i]}px`);
}

export default function Proportions({ widths }: {
  /** One width per column, in character units, in column order. */
  widths: (string | number)[];
}) {
  /* THE COLGROUP MEASURES THE TABLE IT IS IN.
     A `<colgroup>` has no box of its own, so the ref is used only to reach the
     table above it, which is the element whose width the shares are of. */
  const group = useRef<HTMLTableColElement | null>(null);
  const [room, setRoom] = useState(0);
  const [rem, setRem] = useState(16);
  /* What each heading needs to be readable, in pixels, read off the drawn
     header. `scrollWidth` is the content's own width whatever the column was
     given, so this does not move when the shares below change it. */
  const [floors, setFloors] = useState<number[]>([]);
  /* What the stylesheet says each column of buttons is worth, where it says
     anything. See `buttonColumns`. */
  const [buttons, setButtons] = useState<number[]>([]);
  useLayoutEffect(() => {
    const table = group.current?.closest("table");
    if (!table) return;
    const read = () => {
      /* THE BOX THE TABLE IS IN, NOT THE TABLE.
         Measuring the table is measuring this function's own last answer: a
         table whose columns over-subscribe by four pixels is four pixels wide,
         and sharing THAT out keeps it four pixels wide for ever. The container
         is the fixed quantity. Where a table declares a min-width larger than
         its box — which is how a crowded table is made to scroll inside its
         card rather than starve — that floor is the width to share, because it
         is the width the table will actually be drawn at. */
      const box = table.parentElement;
      const floor = parseFloat(getComputedStyle(table).minWidth) || 0;
      setRoom(Math.round(Math.max(box ? box.clientWidth : 0, floor)));
      const onePoint = parseFloat(
        getComputedStyle(document.documentElement).fontSize) || 16;
      setRem(onePoint);
      setFloors((was) => {
        const need = headingWidths(table);
        return was.length === need.length && was.every((w, i) => w === need[i])
          ? was : need;
      });
      setButtons((was) => {
        const said = buttonColumns(table, onePoint);
        return was.length === said.length && was.every((w, i) => w === said[i])
          ? was : said;
      });
    };
    read();
    const watch = new ResizeObserver(read);
    watch.observe(table);
    return () => watch.disconnect();
  }, []);

  /* A COLUMN OF BUTTONS IS THE STYLESHEET'S TO SIZE, NOT THE LIST'S.
     These lists are written beside the table and say how much each column
     HOLDS, which for a column of controls is a guess about how wide a button
     comes out — and the stylesheet already knows, because `:has(td.actions
     button + button)` can see how many buttons are in the cell and this list
     cannot. The dispensing history said 6rem for a cell holding two of them
     and clipped the second by fourteen pixels. Where the stylesheet has
     declared a bucket and it is wider than the list's guess, it wins. */
  const used = widths.map((w, i) => {
    const bucket = buttons[i] ?? 0;
    if (!bucket) return w;
    const said = typeof w === "string" ? fixed(w) : null;
    const asked = said ? pixels(said, rem) : 0;
    return bucket > asked ? `${bucket}px` : w;
  });
  const shares = shareOut(used, room, rem, floors);
  if (!shares) return null;
  return (
    <colgroup ref={group}>
      {shares.map((share, i) => <col key={i} style={{ width: share }} />)}
    </colgroup>
  );
}
