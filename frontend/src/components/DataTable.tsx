/** Governed data table.
 *
 *  One component owns how every list in RX5000 behaves: how much of a value is
 *  shown before it is clamped, how many rows appear at once, how the set is
 *  sorted and filtered, and where a row goes when you click it. Screens declare
 *  columns; they do not re-implement table mechanics.
 */
import { ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState }
  from "react";
import { useNavigate } from "react-router-dom";
import Select from "./Select";
import Pagination, { SIZES as PAGE_SIZES } from "./Pagination";
import { readStored, writeStored } from "../storage";
import { ArrowsOutLineHorizontal, CaretDown, CaretUp, CaretUpDown,
         DownloadSimple, List, Rows, SquaresFour }
  from "@phosphor-icons/react";
import { TableSkeleton, type CellShape } from "./Skeleton";
import BulkBar, { SelectAll, SelectRow } from "./BulkBar";
import { exportRows } from "../exportRows";
import { useDownloads } from "../downloads";
import { useSelection, type RowKey } from "../hooks/useSelection";
import JitValue from "./JitValue";
import { useFacts, type Change } from "../editable";

export interface Column<T> {
  key: string;
  header: string;
  /** Cell content. Falls back to the raw field value when omitted. */
  render?: (row: T) => ReactNode;
  /** Value used for sorting and for the plain-text search index. */
  value?: (row: T) => string | number;
  align?: "left" | "right" | "center";
  sortable?: boolean;
  /** Clamp the cell to this many characters, full text on hover. Rarely needed
   *  now: cells clip to the column width by default, which is better than a
   *  character count because it cuts where the column actually ends. */
  truncate?: number;
  /** Let this column wrap and grow instead of clipping to one line. For the
   *  occasional column that genuinely holds a sentence. */
  wrap?: boolean;
  width?: number;
  /** WHAT THIS CELL IS SHAPED LIKE BEFORE IT HAS A VALUE.
   *
   *  Used only for the first paint, and worth stating because a skeleton is
   *  either exact or pointless: a right-aligned figure ghosted as a
   *  left-aligned bar slides across its column when it lands, and a cell with
   *  a quieter second line ghosted as one line lifts the whole table.
   *
   *  Left out, it is inferred — a right-aligned column is a figure, a column
   *  of buttons is buttons, everything else is text — which is right often
   *  enough that most columns need not say. Say it for the two the inference
   *  cannot see: a cell that holds a badge, and a cell that holds two lines.
   *  See `CellShape`. */
  shape?: CellShape;
  /** Column total shown in the footer when `totals` is on. */
  total?: (row: T) => number;
  totalRender?: (sum: number) => ReactNode;
  /** DOUBLE-CLICK A CELL IN THIS COLUMN TO CORRECT IT.
   *
   *  Needs the table's `editable`, which says what kind of record a row is.
   *  The field defaults to the column's own `key`, because that is already the
   *  name the default renderer reads the value by, so a plain column opts in
   *  with `edit: true` and says nothing twice. Where the column shows one
   *  thing and edits another — a scheme's NAME against its id — name the field
   *  and where the editable value comes from.
   *
   *  NOT ON THE COLUMN A ROW IS OPENED BY.
   *
   *  A double-click starts with a single click, and a single click on a row in
   *  these tables opens the record, so an editable cell has to swallow it. On
   *  the product name — the thing everybody clicks to open a product — that
   *  trades a door everybody uses for an editor nobody asked for there. Edit
   *  the name on its own page, where it is the heading; edit the price, the
   *  shelf and the reorder level here, in the list where you are comparing
   *  them, which is the whole reason to want it in a table at all. */
  edit?: true | {
    field?: string;
    value?: (row: T) => string | number | null;
  };
}

type Density = "compact" | "comfortable" | "spacious";
const DENSITIES: Density[] = ["compact", "comfortable", "spacious"];


/** Clamp a long value and keep the whole thing available on hover. */
export function Truncate({ text, at = 40 }: { text: string; at?: number }) {
  if (!text) return <span className="muted">None</span>;
  if (text.length <= at) return <>{text}</>;
  return <span title={text}>{text.slice(0, at - 1).trimEnd()}…</span>;
}

/** A column of buttons rather than a value.
 *
 *  These were being squeezed like any other narrow column, and buttons do not
 *  squeeze: "Hand over 2" came out as a black stub, "Bill patient" rendered as
 *  "ent", and a row of two actions had its second one sliced off at the table
 *  edge. A cell holding controls needs the width its controls actually take, so
 *  it is measured differently from a cell holding text.
 */
function isActions<T>(c: Column<T>): boolean {
  return c.key === "actions" || (!c.header && c.align === "right");
}

/** What a column ghosts as, when it has not said.
 *
 *  Inferred from the two things a column already states for other reasons —
 *  whether it is a column of controls, and which way its contents are aligned
 *  — so the common cases cost nothing. A column whose real cells hold a badge
 *  or two stacked lines has to say so, because nothing else on the column
 *  reveals it.
 */
function shapeOf<T>(c: Column<T>): CellShape {
  if (c.shape) return c.shape;
  if (isActions(c)) return "actions";
  if (c.align === "right") return "money";
  if (c.align === "center") return "badge";
  return "text";
}

/* ============================ COLUMN WIDTHS ============================
 *
 *  A COLUMN IS AS WIDE AS WHAT IS IN IT.
 *
 *  Three attempts preceded this one and each failed in a way worth keeping,
 *  because each is a reasonable idea.
 *
 *  Equal shares, which is what `table-layout: fixed` does on its own, gave a
 *  product name the same ninety-five pixels as a quantity.
 *
 *  Pixels for the narrow columns and a percentage for the wide one
 *  over-subscribed the table: five figures at 116px plus a 34% name left 52px
 *  for the two columns between them, so "Sched." rendered twenty-five pixels
 *  wide. Absolute widths mixed with percentages cannot be reasoned about
 *  without already knowing the table's width.
 *
 *  Weighted shares by KIND fixed both and then produced the thing that started
 *  this: the kind was read off the column's alignment, so the first
 *  left-aligned column was taken for the identifying name and given the
 *  largest share of the table. On the till register the first left-aligned
 *  column is the invoice number, thirteen characters long, and it was handed
 *  395px while the total it is read against was crushed to 149px at the frame.
 *  A thirteen-character code in a 395px column is not a layout; it is a
 *  quarter of the screen spent on whitespace, next to the one figure the
 *  reader came for.
 *
 *  The fault is not the weights. It is that alignment does not know what a
 *  cell holds, and the rows do. So the share is MEASURED: the header, and the
 *  values actually in front of the reader, in characters. An invoice number
 *  asks for twelve and gets twelve; a product name asks for thirty and gets
 *  thirty; a total asks for nine and is no longer the column that pays for
 *  everything else.
 *
 *  TWO NUMBERS, NOT ONE, because a share and a floor are different promises.
 *  The share decides the look when there is room. The floor decides when the
 *  table stops squeezing and the container scrolls. Previously the minimum was
 *  declared per kind and then never applied to the column it described, so the
 *  actions column was stated to need 180px and handed 133px.
 */

/*  AND WHY THE SHARE IS A PIXEL AND NOT A PERCENTAGE.
 *
 *  The share was written as `calc((100% - 128px) * 0.1881)`, which is the
 *  natural way to say "this column's part of what is left once the buttons
 *  have taken theirs". Chromium IGNORES it. A column width that mixes a
 *  percentage with a length inside a calc is treated as `auto` on a table laid
 *  out fixed — silently, with the declared value reported back correctly from
 *  the style attribute and the computed width coming out as the equal share.
 *
 *  Measured rather than inferred: on the till register the five columns
 *  declared 18.81 / 24.75 / 25.91 / 16.5 / 14.03 percent and every one of them
 *  rendered 214px. The same element given a plain `40%` rendered 446px.
 *
 *  So every table in this product has been laying out equal columns for as
 *  long as the weighted shares have existed, and the weights that were tuned
 *  and re-tuned above never reached a single column. A percentage cannot be
 *  used on its own either, because the button columns are owed pixels, and
 *  pixels and percentages cannot be mixed across a row without knowing the
 *  table's width.
 *
 *  So the width is known: the scroll container is measured and the columns are
 *  given resolved pixels that add up to it. That is one observer, and in
 *  exchange the widths are the widths.
 */

/** Rows read to size a column. Beyond this the answer stops moving. */
const SAMPLE = 120;

/** Characters a column of this shape is worth before any row is seen.
 *
 *  Used for an empty table and for a column whose cells are built entirely by
 *  a `render`, where there is no text here to count. */
const BLIND: Record<CellShape, number> = {
  text: 18, lines: 20, code: 12, money: 10, "money-lines": 12,
  count: 6, badge: 10, when: 14, none: 5, actions: 0,
};

/** The narrowest and widest a column of this shape may be asked for.
 *
 *  The ceiling is what stops one 173-character product name taking the table;
 *  past it the cell clips and the whole value is on the hover, which costs a
 *  hover rather than every other column. */
const BAND: Record<CellShape, [number, number]> = {
  text: [10, 30], lines: [12, 30], code: [9, 18], money: [8, 16],
  "money-lines": [10, 18], count: [5, 9], badge: [7, 16], when: [9, 18],
  none: [4, 8], actions: [0, 0],
};

/** How much of the LEFTOVER room a column of this shape should take.
 *
 *  Demand says how wide a column needs to be. It does not say what to do with
 *  the space left over when the table is wider than the sum of its demands,
 *  and that is a separate question with a different answer: a name, a medicine
 *  or an address can always use more room, while an invoice number, a date and
 *  a figure are exactly as long as they are and every pixel added to them is a
 *  pixel of whitespace between the reader and the next value.
 *
 *  Sharing the leftover by DEMAND, which is the obvious thing, inflates every
 *  column by the same factor and hands a seven-character total a hundred and
 *  fifty pixels. That is the whole difference between a dense table and a
 *  roomy one, and it is why these are two tables and not one.
 */
const STRETCH: Record<CellShape, number> = {
  text: 6, lines: 6, code: 1, money: 1.5, "money-lines": 1.5,
  count: 0.5, badge: 1, when: 1, none: 0.5, actions: 0,
};

/** Below this a column is no longer worth reading, so the table scrolls.
 *
 *  Deliberately well under the demand: these decide whether a nine-column
 *  table scrolls sideways, and a column that is occasionally too narrow shows
 *  an ellipsis, while a table that always scrolls costs every row. */
const FLOOR: Record<CellShape, number> = {
  text: 96, lines: 108, code: 92, money: 84, "money-lines": 96,
  count: 60, badge: 76, when: 92, none: 40, actions: 128,
};

/* A character of body text at `--t-base`, and the padding either side of it.
   Measured off the rendered table rather than derived from the font, because
   the cell also carries its own border and, in a sortable header, a caret. */
const CHAR = 7.15;
const PAD = 28;

/** What a column of buttons wants when the stylesheet has not said.
 *
 *  AND WHY THIS NUMBER IS NO LONGER WRITTEN ONTO THE COLUMN UNREAD.
 *
 *  It used to be, as a flat inline `width: 128px`, and the stylesheet has
 *  carried a set of buckets for exactly this since long before: `table
 *  th.actions { width: var(--actions-w, 11rem) }`, widened to 15.5rem for two
 *  buttons, 17rem where one of them is the primary action, 20.5rem for a
 *  counted one, narrowed to 4.5rem for a column of icons. An inline width beats
 *  every one of them, so all of those buckets were dead and every actions
 *  column in the product was 128px — which is where "Write off" clipped by
 *  seventeen pixels and a row of two actions lost its second one.
 *
 *  The stylesheet keeps the decision, because `:has(td.actions .act-primary)`
 *  can see what is in the cell and this cannot. What happens here is that the
 *  value it declared is READ, so the columns sharing the rest of the row know
 *  what is left — and it is read as the custom property it was declared as,
 *  never as the width the column came out at, because a table laid out fixed
 *  spreads any surplus across every column including this one, and measuring
 *  that would have this function chasing its own last answer. */
const ACTIONS_PX = 176;

/** The table's own frame, which the columns sit inside.
 *
 *  `.dt` carries a 1px border and `border-collapse: separate`, so a set of
 *  columns adding up exactly to the container makes the table two pixels wider
 *  than the box it is in and the container scrolls sideways by two pixels —
 *  which is not a visible gap, only a scrollbar that should not be there and a
 *  last column clipped against the frame.
 */
const FRAME_PX = 2;

/** The tick column, which states its width in the stylesheet (`.bulk-tick`)
 *  and must therefore be taken out of what the rest are sharing, or the
 *  columns add up to more than the table and the browser scales them all down
 *  by an amount nobody chose. */
const TICK_PX = 44;

/** How many characters this column is actually holding.
 *
 *  Only where the cell is the value. `value` is documented as the key a column
 *  SORTS and searches by, which is routinely not what the cell shows: the till
 *  register's "Taken" sorts on the ISO timestamp and renders "Yesterday
 *  08:46", so measuring the sort key made the date column the widest on the
 *  table by nine characters it never draws. A column with a `render` is sized
 *  from its shape instead, which is the thing it already declares for the
 *  skeleton and the one statement that does describe what lands.
 */
function charsIn<T>(c: Column<T>, row: T): number {
  if (c.render) return 0;
  if (c.value) {
    const v = c.value(row);
    return v === null || v === undefined ? 0 : String(v).length;
  }
  const v = (row as any)[c.key];
  if (v === null || v === undefined || typeof v === "object") return 0;
  return String(v).length;
}

/** The widest a column of this shape is ever worth, in pixels. */
function ceilingOf<T>(c: Column<T>): number {
  return Math.round(BAND[shapeOf(c)][1] * CHAR) + PAD;
}

/** The width this column's HEADING alone needs, in pixels.
 *
 *  A COLUMN MAY BE TOO NARROW FOR ITS CONTENTS. IT MAY NOT BE TOO NARROW FOR
 *  ITS NAME. A clipped value is a value somebody can widen the window to
 *  read, or hover; a clipped heading is a column nobody can identify, so
 *  there is nothing to decide to widen. Measured on the inventory: a column
 *  headed "Schedule" came out "SCHE..." because the squeeze below shares the
 *  shortfall out in proportion and had no idea a heading was in there.
 *
 *  The same rule the PDF exports follow - see `report_doc.measure_columns`,
 *  which lifts every column to its longest header word for exactly this
 *  reason and in almost these words. */
function headPx<T>(c: Column<T>): number {
  const chars = (c.header?.length ?? 0) + (c.sortable === false ? 0 : 2);
  return Math.round(chars * CHAR) + PAD;
}

/** The width this column is asking for, in pixels. */
function demandOf<T>(c: Column<T>, rows: T[]): number {
  if (isActions(c)) return ACTIONS_PX;
  const shape = shapeOf(c);
  const [lo, hi] = BAND[shape];

  const lengths: number[] = [];
  const n = Math.min(rows.length, SAMPLE);
  for (let i = 0; i < n; i++) {
    const len = charsIn(c, rows[i]);
    if (len) lengths.push(len);
  }

  /* THE NINETIETH FOR WORDS, THE LONGEST FOR FIGURES.
     One freak value — a patient recorded with their whole address in the
     surname — would otherwise set the width of a column of ordinary names for
     every row under it, and the freak still shows in full on hover.

     THAT DEFENCE DOES NOT EXIST FOR A NUMBER. A clipped name is visibly
     clipped and can be hovered; a clipped price reads as a smaller price. On
     the inventory at 720px wide this column showed "$189..." and "$110..." on
     the two products that cost over a hundred dollars — every figure in the
     table correct except the two that mattered, and nothing on screen saying
     so. A figure is either right or it is not shown.

     It costs almost nothing: `BAND` caps money at 16 characters and a count
     at 9, so the longest is a few pixels past the ninetieth, not a column
     that swallows the table. */
  const figures = shape === "money" || shape === "money-lines"
    || shape === "count";
  let body = BLIND[shape];
  if (lengths.length) {
    lengths.sort((a, b) => a - b);
    body = figures
      ? lengths[lengths.length - 1]
      : lengths[Math.min(lengths.length - 1,
                         Math.floor(lengths.length * 0.9))];
  }

  /* The header is a value too: a column headed "Prescriber" cannot be narrower
     than the word, or the heading clips and the reader cannot tell what they
     are looking at. Two characters for the sort caret where there is one. */
  const head = (c.header?.length ?? 0) + (c.sortable === false ? 0 : 2);
  const want = Math.max(head, body);

  /* THE CAP MAY NOT CUT THE HEADING. `hi` exists to stop one wordy column
     taking the table, and it was applied to the header as well - so a column
     headed "Schedule" in an 8-character band came out "SCHE...", which is not
     a column heading, it is a column nobody can name. Same rule as the PDF
     exports: a header may wrap between its words, never be cut inside one.
     The body still obeys the cap; only the heading is allowed past it. */
  const capped = Math.min(hi, Math.max(lo, want));
  const least = Math.max(lo, head);
  return Math.round(Math.max(capped, least) * CHAR) + PAD;
}

export interface Widths {
  /** WHAT THE COLUMNS ADD UP TO, including the tick column and the frame.
   *
   *  THE TABLE HAS TO BE SET TO THIS, and that is not tidiness. Under
   *  `table-layout: fixed` a specified column width is a REQUEST, not an
   *  instruction: where the specified widths do not add up to the table's own
   *  width the browser distributes the difference across the columns, and it
   *  does not do so in the proportions this file worked out.
   *
   *  Measured on the inventory at 860px: the product column was given 186px
   *  and rendered at 295, taking the 109 it gained out of the five columns
   *  beside it - which is why a price column sized for "$189.00" came out
   *  showing "$189...". Every floor in this file was computed correctly and
   *  then scaled away by a browser quietly disagreeing about the total.
   *
   *  Set the table to the sum and there is no difference to distribute. */
  total: number;
  /** Per column key, the width in pixels. */
  of: Record<string, number | undefined>;
  /** What the table declares as its minimum before the container scrolls. */
  least: number;
}

/** Share the table out among its columns, in proportion to what they hold.
 *
 *  `room` is the width the table has to play with, measured off the scroll
 *  container. Before the first measurement it is zero and the floor is used,
 *  which is the narrowest the table is ever drawn and so never a jump outward.
 */
export function columnWidths<T>(
  columns: Column<T>[], rows: T[], tick: boolean, room: number,
  buttonPx: Record<string, number>,
): Widths {
  const of: Record<string, number | undefined> = {};

  /* A column that states its own width is honoured and taken out of the pot,
     both here and in the floor, because it is the one column whose width is
     not this function's business. */
  const unsized = columns.filter((c) => !c.width);
  const buttons = unsized.filter(isActions);
  const flexible = unsized.filter((c) => !isActions(c));

  let spoken = tick ? TICK_PX : 0;
  for (const c of columns) if (c.width) spoken += c.width;
  for (const c of buttons) {
    const px = buttonPx[c.key] ?? ACTIONS_PX;
    of[c.key] = px;
    spoken += px;
  }

  const demand = new Map<Column<T>, number>();
  for (const c of flexible) demand.set(c, demandOf(c, rows));

  /* THE NARROWEST THIS TABLE CAN HONESTLY BE DRAWN.
     `FLOOR` says how narrow a column of each shape is still worth reading,
     and the heading says how narrow it can be and still be identified. The
     floor is the larger, capped by what the column actually wants - a column
     whose contents are narrower than its name does not get the name's width
     twice. Without the heading in here, `least` claimed a table fitted at a
     width where its own headings did not, and the narrowing above believed
     it. */
  /* THE NARROWEST THIS TABLE CAN HONESTLY BE DRAWN, and `honestly` is doing
     the work. THE SAME RULE THE SQUEEZE BELOW USES, deliberately: `least` is
     what `DataTable` drops columns against, so if it claims a width the
     squeeze cannot actually honour, the narrowing stops one column too early
     and the squeeze then clips whatever it has to. That is exactly what
     happened - the inventory fitted five columns into 720px by `least`, and
     then showed "$189..." and "SCHED..." because the squeeze could not.

       a figure  its full demand. It cannot be shortened: see the squeeze.
       a word    its heading, or what it wants if that is less. The body can
                 be clipped and hovered; the heading cannot. */
  let least = spoken;
  for (const c of flexible) {
    const wants = demand.get(c) ?? 0;
    const shape = shapeOf(c);
    const figure = shape === "money" || shape === "money-lines"
      || shape === "count";
    least += figure ? wants : Math.min(wants, Math.max(FLOOR[shape], headPx(c)));
  }
  /* The frame is part of what the table declares it needs, so that the width
     it says it cannot go below is the same number its columns add up to. */
  least = Math.round(least) + FRAME_PX;

  const space = Math.max(room, least) - FRAME_PX - spoken;
  const total = flexible.reduce((sum, c) => sum + (demand.get(c) ?? 0), 0);
  if (!total || space <= 0) {
    for (const c of flexible) of[c.key] = undefined;
    // No widths to honour, so no total to hold the table to.
    return { of, least, total: 0 };
  }

  /* SQUEEZED AND ROOMY ARE TWO DIFFERENT SUMS.
     Below the sum of the demands every column gives up the same proportion,
     because there is nothing else to be fair about. Above it the leftover is
     handed out by STRETCH instead, so the room goes to the columns that can
     read better for having it. */
  let given: number[];
  if (space < total) {
    given = flexible.map((c) => (space * (demand.get(c) ?? 0)) / total);
    /* NOBODY GOES UNDER THEIR OWN NAME.
       The proportional share above is the fair answer to "there is not enough
       room", and it is fair about the wrong thing: it treats a heading as
       just more text to shorten. Every column is lifted back to its heading
       (or to what it wanted, if that is less), and the difference is taken
       from whichever columns still have room above theirs, in proportion to
       how much room they have - never from one donor, which on a table where
       three columns all needed lifting left the third short.
       Where the headings genuinely do not fit the table at all, nothing is
       changed: that is what the column-dropping in `DataTable` is for, and
       pretending here would only move the damage. */
    /* A FIGURE IS NOT SQUEEZED AT ALL; A WORD IS SQUEEZED TO ITS HEADING.
       The first version of this protected every column's heading and nothing
       else, which left "$189.00" clipped to "$189..." in a column sized for
       "$18.00" - the heading fitted perfectly and the two prices over a
       hundred dollars did not. A clipped word can be hovered and is visibly
       clipped; a clipped price reads as a smaller price and says nothing.
       So a money or count column is held at its full demand - which, since
       the change in `demandOf`, is its LONGEST value rather than its
       ninetieth - and the shortfall comes off the columns that can carry it,
       which are the ones holding words. */
    const names = flexible.map((c) => {
      const wants = demand.get(c) ?? 0;
      const shape = shapeOf(c);
      const figure = shape === "money" || shape === "money-lines"
        || shape === "count";
      return figure ? wants : Math.min(headPx(c), wants);
    });
    if (names.reduce((a, b) => a + b, 0) <= space) {
      const need = given.map((w, i) => Math.max(w, names[i]));
      const over = need.reduce((a, b) => a + b, 0) - space;
      if (over > 0.5) {
        const slackOf = need.map((w, i) => w - names[i]);
        const spare = slackOf.reduce((a, b) => a + b, 0);
        if (spare > 0) {
          for (let i = 0; i < need.length; i++) {
            need[i] -= over * (slackOf[i] / spare);
          }
        }
      }
      given = need;
    }
  } else {
    given = flexible.map((c) => demand.get(c) ?? 0);
    let slack = space - total;
    /* Water-fill: a column stops growing at the widest its contents are ever
       worth, and what it would have taken goes round again to the columns that
       have not stopped. Three passes is enough for ten columns; the loop ends
       on its own when nothing is left or nothing is still growing. */
    for (let pass = 0; pass < 6 && slack > 0.5; pass++) {
      const headroom = flexible
        .map((c, i) => Math.max(0, ceilingOf(c) - given[i]));
      const weight = flexible
        .map((c, i) => (headroom[i] > 0 ? STRETCH[shapeOf(c)] : 0));
      const sum = weight.reduce((a, b) => a + b, 0);
      if (!sum) break;
      let used = 0;
      flexible.forEach((_, i) => {
        const take = Math.min(headroom[i], (slack * weight[i]) / sum);
        given[i] += take;
        used += take;
      });
      slack -= used;
      if (used < 0.5) break;
    }
    /* EVERY COLUMN AT ITS CEILING AND ROOM STILL LEFT, which is five columns
       on a wide screen. The table is `width: 100%` and cannot be narrower than
       its box, so the remainder is spread evenly rather than left to the
       browser, which gives it all to the last column — and the last column is
       the money, against the right frame, which is the one place a reader must
       not have to hunt. */
    if (slack > 0.5) {
      const each = slack / flexible.length;
      flexible.forEach((_, i) => { given[i] += each; });
    }
  }

  /* Floor every column and hand the leftover pixels to the columns with the
     largest fractions, so the widths add up to the table exactly. A pixel
     unaccounted for is a pixel the browser gives to whichever column it likes. */
  const want = given;
  given = want.map((w) => Math.floor(w));
  let over = space - given.reduce((a, b) => a + b, 0);
  const order = want
    .map((w, i) => [w - Math.floor(w), i] as const)
    .sort((a, b) => b[0] - a[0]);
  for (let k = 0; over > 0; k++, over--) given[order[k % order.length][1]] += 1;

  flexible.forEach((c, i) => { of[c.key] = given[i]; });

  /* What every column was actually given, plus the parts that were spoken
     for before the sharing started. The frame is in here because the table's
     own border is inside its width under `border-box`. */
  const across = Math.round(
    spoken + given.reduce((a, b) => a + b, 0)) + FRAME_PX;
  return { of, least, total: across };
}

function defaultValue<T>(row: T, key: string) {
  const v = (row as any)[key];
  return v === null || v === undefined ? "" : v;
}

export default function DataTable<T>({
  columns: allColumns, rows, rowKey, rowHref, rowClass, onRowClick,
  empty = "Nothing to show",
  toolbar, totals = false, initialSort, pageSize: initialPageSize = 25, dense, server,
  loading = false, select, exportName, editable,
}: {
  /** True until the first answer lands.
   *
   *  Without it this table renders its empty state while the request is still
   *  in flight, so a screen that is working says "Nothing to show", which on
   *  a slow connection is indistinguishable from a pharmacy with no records,
   *  and is the first thing a new customer sees. Nine screens share this
   *  component, so they shared the fault.
   *
   *  Only the first paint ghosts. A refetch keeps the rows that are already
   *  there and dims them, because blanking a populated table on a filter
   *  change reads as the page breaking rather than as progress. */
  loading?: boolean;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  /** Row click navigates here. This is what makes every row a record. */
  rowHref?: (row: T) => string;
  /** Extra classes for a row, for the optimistic states the stylesheet
   *  already draws: `row-creating`, `row-saving`, `row-removing`.
   *
   *  `useOptimisticList` and its `rowClass` have emitted those since they were
   *  written, and every screen using them renders its own `<tr>`. A list on
   *  this table had no way to say a row was being written, so the one screen
   *  that needed it was about to invent a second way of saying it - which is
   *  the exact thing the note beside those rules in the stylesheet warns
   *  about. One hook, one vocabulary. */
  rowClass?: (row: T) => string;
  onRowClick?: (row: T) => void;
  empty?: ReactNode;
  /** Filter controls rendered above the table. */
  toolbar?: ReactNode;
  /** TICKING ROWS AND DOING ONE THING TO ALL OF THEM.
   *
   *  Opt in, because most tables in this product are a list to read rather
   *  than a list to act on, and a tick box with no action behind it is
   *  decoration that costs a column.
   *
   *  `id` says which number identifies a row for the hook that holds the
   *  ticks; `noun` is what the bar calls them ("3 deliveries selected");
   *  `actions` is what can be done, given the ids. The component owns the
   *  column, the header tick, the bar and the dropping of ticks for rows that
   *  leave the list — which is the part every hand-rolled version forgets,
   *  and the one that matters, because an action reaching a row the operator
   *  can no longer see is the worst way for this to fail. */
  select?: false | {
    id?: (row: T) => RowKey;
    noun?: string;
    actions?: (ids: RowKey[], clear: () => void, rows: T[]) => ReactNode;
  };
  /** What the exported file is called. Defaults to the table's noun. */
  exportName?: string;
  /** WHAT KIND OF RECORD A ROW IS, SO ITS CELLS CAN BE CORRECTED.
   *
   *  One declaration for the table; the columns that may be edited say so
   *  individually with `edit`. The server decides the rest — the label, the
   *  control, the choices, and whether this person may change that field at
   *  all — so a table cannot offer an edit that is going to be refused, and a
   *  permission is not restated here where it would drift. See `editable.ts`.
   *
   *  `onSaved` is for what the table cannot work out: a changed cost price
   *  moves the margin column beside it, and only the caller knows that. The
   *  edited cell itself updates without it. */
  editable?: {
    /** "product", "patient", "supplier", "prescriber". */
    entity: string;
    /** Which record a row is. Defaults to `rowKey`. */
    id?: (row: T) => number | string;
    onSaved?: (row: T, field: string) => void;
  };
  totals?: boolean;
  initialSort?: { key: string; dir: "asc" | "desc" };
  pageSize?: number;
  dense?: boolean;
  /** Server-side paging.
   *
   *  When present, `rows` is one page that the server has already sliced, and
   *  this table must not slice it again — otherwise the inner pager reports
   *  "Page 1 of 1" over fifty rows while thousands exist, which is a second
   *  pager contradicting the first. Passing this switches the footer to the
   *  server's numbers and hands the controls back to the caller.
   *
   *  Sorting also changes meaning here: sorting one page of a large set sorts
   *  the wrong thing, so column sort is disabled unless `onSort` is supplied to
   *  re-query the server. Silently sorting fifty of five thousand rows would be
   *  a lie the user cannot see.
   */
  server?: {
    total: number;
    page: number;
    pages: number;
    per_page: number;
    showing_from: number;
    showing_to: number;
    onPage: (page: number) => void;
    onPerPage?: (size: number) => void;
    onSort?: (key: string, dir: "asc" | "desc") => void;
  };
}) {
  const navigate = useNavigate();
  const [sort, setSort] = useState(initialSort ?? null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(initialPageSize);
  const { saveBlob } = useDownloads();
  const [density, setDensity] = useState<Density>(() => {
    if (dense) return "compact";
    try { return (readStored("density") as Density) || "comfortable"; }
    catch { return "comfortable"; }
  });

  function cycleDensity() {
    const next = DENSITIES[(DENSITIES.indexOf(density) + 1) % DENSITIES.length];
    setDensity(next);
    writeStored("density", next);
  }

  // Any change to the underlying set can shrink the page count — go back to
  // page one rather than stranding the user on a page that no longer exists.
  useEffect(() => { if (!server) setPage(1); }, [rows.length, pageSize, server]);

  const sorted = useMemo(() => {
    // The server has already ordered this page; re-sorting it here would
    // only shuffle the rows in hand.
    if (server || !sort) return rows;
    const col = allColumns.find((c) => c.key === sort.key);
    if (!col) return rows;
    const read = (r: T) => (col.value ? col.value(r) : defaultValue(r, col.key));
    return [...rows].sort((a, b) => {
      const x = read(a), y = read(b);
      if (typeof x === "number" && typeof y === "number") {
        return sort.dir === "asc" ? x - y : y - x;
      }
      const cmp = String(x).localeCompare(String(y), undefined, { numeric: true });
      return sort.dir === "asc" ? cmp : -cmp;
    });
    // `allColumns`, NOT the narrowed set: a sort set on a column that a
    // narrow window has since hidden still has to sort by it.
  }, [rows, sort, allColumns, server]);

  const pageCount = server ? server.pages : Math.max(1, Math.ceil(sorted.length / pageSize));
  const current = server ? server.page : Math.min(page, pageCount);
  // The server already sliced this page. Slicing again would hide rows the
  // server deliberately sent.
  const view = server ? sorted : sorted.slice((current - 1) * pageSize, current * pageSize);

  const sums = useMemo(() => {
    if (!totals) return {};
    const out: Record<string, number> = {};
    // Every column's total is worked out, including the ones a narrow window
    // is not showing: the footer renders only what is on screen, and a sum
    // that appears when the window widens must not have to be recomputed.
    allColumns.forEach((c) => {
      if (c.total) out[c.key] = sorted.reduce((s, r) => s + (c.total!(r) || 0), 0);
    });
    return out;
  }, [sorted, allColumns, totals]);

  // A column is only really sortable if sorting it would sort the whole set.
  // On a server-paged table without `onSort`, it would reorder the fifty rows
  // in hand and present the result as "sorted by price" — visibly plausible and
  // completely wrong. Better to offer no sort than a false one.
  const canSort = (col: Column<T>) => !!col.sortable && (!server || !!server.onSort);

  function toggleSort(col: Column<T>) {
    if (!canSort(col)) return;
    const next: { key: string; dir: "asc" | "desc" } =
      sort?.key === col.key
        ? { key: col.key, dir: sort.dir === "asc" ? "desc" : "asc" }
        : { key: col.key, dir: "asc" };
    setSort(next);
    // Let the server re-query; sorting in the browser would only touch this page.
    if (server?.onSort) server.onSort(next.key, next.dir);
  }

  function open(row: T) {
    if (onRowClick) return onRowClick(row);
    // An empty href is a row that is not a link yet - a record being written
    // and not yet given an id by the server. Navigating to "" would take the
    // page to the root, which is a strange answer to clicking a row.
    if (rowHref) {
      const to = rowHref(row);
      if (to) navigate(to);
    }
  }

  // Held against the rows on screen, so a filter or a page turn drops the
  // ticks for anything that left. `useSelection` does that, and doing it here
  // rather than in nine pages is the whole reason this lives in the component.
  // TICKING IS ON UNLESS A TABLE TURNS IT OFF.
  //
  // It used to be opt in, on the argument that most tables are a list to read
  // rather than a list to act on and a tick with nothing behind it is a wasted
  // column. That argument was wrong about one thing: there is ALWAYS something
  // behind it. Whatever else a list can or cannot do, the rows somebody ticked
  // can be taken away as a spreadsheet, and which rows those are is the
  // operator's business rather than the endpoint's.
  //
  // So nine tables had ticks and the rest did not, for no reason anybody using
  // them could see. `select={false}` is for the few places where a row is not
  // a thing — a two line summary, a breakdown that is really a paragraph.
  const selecting = select !== false;
  // A table that does not name an id is ticked by its own row key, which it
  // already has to provide and which is already unique.
  const idOf = (select && select.id) || ((row: T) => Number(rowKey(row)));
  const picked = useSelection(view, idOf);
  /* HOW WIDE THE TABLE ACTUALLY IS, which the widths have to be resolved
     against because a percentage cannot be mixed with the pixels the button
     columns are owed. One observer on the container that already scrolls. */
  const scroll = useRef<HTMLDivElement | null>(null);
  const [room, setRoom] = useState(0);
  /* What the stylesheet has declared for each column of buttons, by column
     key. Read, not measured: see ACTIONS_PX. */
  const [buttonPx, setButtonPx] = useState<Record<string, number>>({});
  useLayoutEffect(() => {
    const box = scroll.current;
    if (!box) return;
    const read = () => {
      setRoom(box.clientWidth);
      const rem = parseFloat(
        getComputedStyle(document.documentElement).fontSize) || 16;
      const asPx = (said: string, fallback: number) => {
        const t = said.trim();
        if (t.endsWith("rem")) return parseFloat(t) * rem;
        if (t.endsWith("px")) return parseFloat(t);
        return fallback;
      };
      const found: Record<string, number> = {};
      box.querySelectorAll<HTMLElement>("thead th.actions").forEach((th) => {
        const key = th.dataset.col;
        if (key) {
          found[key] = Math.round(asPx(
            getComputedStyle(th).getPropertyValue("--actions-w"), ACTIONS_PX));
        }
      });
      /* Replaced only when it has actually changed, or every resize would
         hand the memo below a new object and redraw the table for nothing. */
      setButtonPx((was) => {
        const same = Object.keys(found).length === Object.keys(was).length
          && Object.keys(found).every((k) => was[k] === found[k]);
        return same ? was : found;
      });
    };
    read();
    const watch = new ResizeObserver(read);
    watch.observe(box);
    return () => watch.disconnect();
    // Re-attached when the skeleton gives way to the real table, which is when
    // the container the observer needs first exists.
  }, [loading, rows.length === 0]);
  /* WIDTHS ARE READ OFF THE ROWS, so they are recomputed when the rows change
     and not on every keystroke in the search box. Measured against the whole
     fetched set rather than the visible page, so turning over does not shift
     the columns under the reader's eye. See `columnWidths`. */
  /* WHAT A NARROW WINDOW ACTUALLY SHOWS.
   *
   *  `columnWidths` returns `least`: the narrowest this table can be drawn
   *  and still be read. Below that it used to scroll sideways, and on the
   *  inventory at 430px that meant the table wanted 476 pixels more than it
   *  had - five columns living off the right-hand edge behind a gesture
   *  nothing on screen mentions. Sideways scrolling inside a page that
   *  scrolls downwards is the one people do not find.
   *
   *  So the columns that do not fit come off, from the right, and the table
   *  SAYS SO with a control to put them back. Three rules make it safe:
   *
   *  - the first column never goes. It is what the row IS, and a row with no
   *    identity is not a shorter row, it is an anonymous one.
   *  - a column of buttons never goes. The actions are the point of the row.
   *  - it stops at two columns. Below that there is nothing left to read and
   *    scrolling is the better answer.
   *
   *  Written from the right rather than from a priority on each column,
   *  because every table in this product is already written most-important
   *  first - that is how anyone writes one - and a `priority` on a hundred
   *  column lists is a hundred places to get it wrong. See `least-ui-most-
   *  abstraction`: if the system can work it out, it works it out.
   *
   *  `showAll` overrules it, because this is a prediction about what somebody
   *  wants to see and not a rule about what they may. See `a-hold-is-a-
   *  prediction-not-a-rule`. */
  const [showAll, setShowAll] = useState(false);
  const { columns, dropped } = useMemo(() => {
    const full = { columns: allColumns, dropped: [] as Column<T>[] };
    // `room` is 0 until the container has been measured once. Narrowing on an
    // unmeasured table would drop columns on the first paint and put them
    // back a frame later, which is worse than either answer.
    if (showAll || room <= 0) return full;
    const keep = allColumns.slice();
    const gone: Column<T>[] = [];
    // The last droppable column is the rightmost that is neither the first
    // nor a column of buttons.
    const droppable = () => {
      for (let i = keep.length - 1; i >= 1; i--) {
        if (!isActions(keep[i])) return i;
      }
      return -1;
    };
    while (keep.length > 2) {
      const { least } = columnWidths(keep, rows, selecting, 0, buttonPx);
      if (least <= room) break;
      const i = droppable();
      if (i < 0) break;
      gone.unshift(keep[i]);
      keep.splice(i, 1);
    }
    return gone.length ? { columns: keep, dropped: gone } : full;
  }, [allColumns, rows, selecting, room, buttonPx, showAll]);

  const widths = useMemo(
    () => columnWidths(columns, rows, selecting, room, buttonPx),
    [columns, rows, selecting, room, buttonPx]);
  const clickable = Boolean(rowHref || onRowClick);

  // WHAT HAS BEEN CORRECTED SINCE THE LIST WAS FETCHED.
  //
  // Held per row rather than per cell, as the fields the server says it kept.
  // A refetch drops the lot, because the rows that arrive are better than
  // anything remembered here.
  // Asked once for the table, not once per cell, and only where a table says
  // its rows are records of a kind. See `editable.ts`.
  const facts = useFacts(editable?.entity);
  const [kept, setKept] = useState<Record<string, Record<string, unknown>>>({});
  useEffect(() => {
    // Guarded against an already empty set, so a caller that recomputes `rows`
    // on every render — `rows={all.filter(...)}` written inline, which is most
    // of them — does not set state in a loop through here.
    setKept((k) => (Object.keys(k).length ? {} : k));
  }, [rows]);

  /** The record and field behind one cell, or nothing if it is not editable.
   *
   *  Nothing is also the answer while the server has not said yet, and for a
   *  field this person may not change. Both of those have to be known HERE
   *  rather than inside the cell, because an editable cell swallows the click
   *  that would open the row and one that is not editable must not: an
   *  assistant looking at a price they may not move would get a cell that
   *  neither edits nor opens, which is a dead patch in the middle of a list.
   */
  function changeFor(c: Column<T>, row: T): Change | undefined {
    if (!editable || !c.edit) return undefined;
    const spec = c.edit === true ? {} : c.edit;
    const field = spec.field ?? c.key;
    if (!facts || !facts.facts[field] || facts.facts[field].refuse) {
      return undefined;
    }
    const value = spec.value ? spec.value(row) : defaultValue(row, field);
    return {
      entity: editable.entity,
      id: editable.id ? editable.id(row) : rowKey(row),
      field,
      value: value as string | number | null,
      onSaved: (saved) => {
        setKept((k) => ({
          ...k,
          [String(rowKey(row))]: { ...k[String(rowKey(row))], [field]: saved },
        }));
        editable.onSaved?.(row, field);
      },
    };
  }

  return (
    <div className="card datatable">
      <div className="dt-toolbar">
        <div className="dt-filters">{toolbar}</div>
        <div className="dt-tools">
          <span className="muted dt-count">
            {sorted.length} record{sorted.length === 1 ? "" : "s"}
          </span>
          {/* WHAT THE WINDOW IS TOO NARROW TO SHOW, IN WORDS.
              Not a dash and not silence: the columns are off the screen
              either way, and the difference between this and the sideways
              scroll it replaces is that this one is visible and reversible.
              Named, so somebody looking for the price can see that the price
              is what is missing rather than wondering what else there is.
              See `never-a-dash-for-missing-data`. */}
          {dropped.length > 0 && (
            <button type="button" className="btn ghost sm dt-dropped"
                    onClick={() => setShowAll(true)}
                    title={"The window is too narrow for every column. "
                           + "Show them all and scroll sideways instead."}>
              <ArrowsOutLineHorizontal size={14} />
              {" "}
              {dropped.length === 1
                ? `${dropped[0].header} is hidden`
                : `${dropped.length} columns hidden: `
                  + dropped.map((c) => c.header).join(", ")}
            </button>
          )}
          {showAll && (
            <button type="button" className="btn ghost sm"
                    onClick={() => setShowAll(false)}
                    title="Fit the columns to the window again.">
              Fit to the window
            </button>
          )}
          {/* ROW HEIGHT, DRAWN. These were the characters ▤ ▥ ▦, which are
              three different glyphs only in a font that has all three - and in
              the one this product sets they render as near-identical grey
              squares, so the control looked like it was not changing. An icon
              per density says which one you are on by looking. */}
          <button type="button" className="icon-btn"
                  onClick={cycleDensity}
                  title={`Row height: ${density}. Click for the next one.`}
                  aria-label={`Row height: ${density}. Click for the next one.`}>
            {density === "compact" ? <Rows size={15} />
             : density === "comfortable" ? <List size={15} />
             : <SquaresFour size={15} />}
          </button>
        </div>
      </div>

      {/* The first paint, with the real column widths so nothing jumps when the
          rows arrive. A refetch falls through to the dim below instead. */}
      {loading && sorted.length === 0 ? (
        // The row height follows the density the reader has chosen, because
        // that is what sets it on the real table. A fixed ghost row was 39px
        // against real rows of 49 to 84, so every one of these tables lifted
        // when its data arrived.
        // AND THE REAL COLUMN NAMES, NOT GREY BARS WHERE THEY GO.
        //
        // The screen declared them eight lines above this, they are the same
        // on every visit, and a reader waiting on a slow answer could not see
        // what they were waiting for. Every `DataTable` in the product goes
        // through here, so this is the one place it needed saying.
        // AND EACH COLUMN GHOSTED AS WHAT IT ACTUALLY HOLDS.
        //
        // This used to pass `widths`, every unsized column at a flat 70%, so
        // a quantity ghosted as wide as a product name, every figure ghosted
        // at the wrong end of its column, and a two-line cell ghosted as one
        // line and lifted the table when it landed. The shapes are declared
        // on the columns a few lines from the rows they describe, so there is
        // no second array to keep in step. See `CellShape`.
        /* NO `rowHeight`, DELIBERATELY. It used to pass 44, 59 or 72 by
           density - the three numbers that predate `--dt-row-h` - so every
           screen built on DataTable ghosted its rows at a height no real
           row has had since. Stock drew a 59px skeleton over a 51px table.

           Unset, `TableSkeleton` takes the token, which is the same number
           the real rows are laid out on. Density still changes what a row
           CONTAINS and how much air is around the text; it no longer
           disagrees with the table underneath about how tall a row is. */
        <TableSkeleton cols={columns.length} rows={10}
                       headers={columns.map((c) => c.header)}
                       shapes={columns.map(shapeOf)} />
      ) : (
      <div ref={scroll}
           className={`dt-scroll${loading ? " is-refreshing" : ""}`}>
        <table
          className={`dt dt-${density}`}
          /* `width` AS WELL AS `minWidth`, and see `Widths.total` for why: a
             specified column width is only honoured when the specified widths
             add up to the table's width, and until this was set they did not.
             Falls back to the stylesheet's `100%` before the first
             measurement, which is the only time there is nothing to hold. */
          style={{
            /* `minWidth` ONLY WHEN THE TABLE GENUINELY CANNOT FIT.
               It used to be set always, and the stylesheet reads it as a
               signal: `.dt-scroll:not(:has(> table[style*="min-width"])) 
               td.actions { position: static }` turns the pinned actions
               column OFF on tables that fit. Setting it unconditionally
               turned the pinning back on everywhere - and a sticky cell
               contributes its offset to the container's scroll extent, so
               every table grew an 8px scrollbar with nothing to scroll. That
               comment is in the stylesheet, written the last time this
               happened. The signal has to stay true. */
            minWidth: widths.least > room ? widths.least : undefined,
            width: widths.total || undefined,
          }}
        >
          <thead>
            <tr>
              {selecting && (
                <SelectAll checked={picked.allChosen} onChange={picked.all}
                           width={TICK_PX} />
              )}
              {columns.map((c) => (
                <th
                  key={c.key}
                  data-col={c.key}
                  // `actions` is stated, not inferred from alignment. The class
                  // is what pins the column to the right edge and what sizes it;
                  // deriving it from `align === "right"` labelled a button column
                  // as numeric, so neither rule ever reached it.
                  className={`${c.align === "right" ? "num" : ""}${isActions(c) ? " actions" : ""}${canSort(c) ? " sortable" : ""}`}
                  // Fixed layout divides the table equally between columns that
                  // do not state a width, which left a product name the same 95px
                  // as a quantity. Numbers and dates have a natural size and text
                  // does not, so the narrow ones are pinned and the text columns
                  // share what is left — the opposite of equal, and the right way
                  // round.
                  style={{ width: c.width ?? widths.of[c.key] }}
                  onClick={() => toggleSort(c)}
                  aria-sort={sort?.key === c.key ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}
                >
                  {c.header}
                  {canSort(c) && (
                    <span className="dt-sort">
                      {sort?.key === c.key
                        ? (sort.dir === "asc" ? <CaretUp size={10} weight="bold" /> : <CaretDown size={10} weight="bold" />)
                        : <CaretUpDown size={10} />}
                    </span>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {view.map((given) => {
              // THE ROW AS IT IS NOW, WHICH IS NOT ALWAYS THE ROW AS IT CAME.
              //
              // A cell corrected in place has a value the fetched list does
              // not know about yet. Carrying it as the row's own field rather
              // than as text over the one cell means the column renders it
              // the way it renders everything else — money as money, a date
              // as a date — and means a column DERIVED from the changed one
              // moves with it, so correcting a cost price updates the margin
              // beside it without the caller arranging anything.
              const patch = kept[String(rowKey(given))];
              const row = patch ? { ...given, ...patch } : given;
              return (
              <tr
                key={rowKey(row)}
                className={[clickable ? "row-click" : "",
                            rowClass?.(row) ?? ""].filter(Boolean).join(" ") || undefined}
                onClick={clickable ? () => open(row) : undefined}
              >
                {selecting && (
                  <SelectRow checked={picked.has(idOf(row))}
                             onChange={() => picked.toggle(idOf(row))} />
                )}
                {columns.map((c) => {
                  const change = changeFor(c, row);
                  const raw = c.render
                    ? c.render(row)
                    : c.truncate
                      ? <Truncate text={String(defaultValue(row, c.key))} at={c.truncate} />
                      : String(defaultValue(row, c.key));
                  // Clipping is the default, not something a column has to ask
                  // for. A guard that must be remembered per column is absent
                  // from the columns nobody thought about, and those are the
                  // ones a 173-character product name lands in.
                  //
                  // The title carries the whole value, so nothing is lost, only
                  // deferred to a hover. It is only set where the text is known
                  // here; a custom `render` may return elements, and stringifying
                  // those would put "[object Object]" in a tooltip.
                  const plain = c.value
                    ? String(c.value(row))
                    : (!c.render ? String(defaultValue(row, c.key)) : "");
                  const numeric = c.align === "right";
                  const shown = c.wrap || numeric
                    ? raw
                    : <span className="clip" title={plain || undefined}>{raw}</span>;
                  return (
                    <td key={c.key} className={`${numeric ? "num" : c.align === "center" ? "center" : ""}${isActions(c) ? " actions" : ""}`.trim()}
                        // AN EDITABLE CELL IS NOT A DOOR.
                        //
                        // A double-click opens with a single click, and a
                        // single click on one of these rows navigates, so
                        // without this the record page arrives before the
                        // second click lands and the editor never opens. The
                        // rest of the row still opens it. See `Column.edit`
                        // for why the column people click to open is not one
                        // of these.
                        onClick={change ? (e) => e.stopPropagation() : undefined}>
                      {change
                        ? <JitValue cell change={change}>{shown}</JitValue>
                        : shown}
                    </td>
                  );
                })}
              </tr>
              );
            })}
          </tbody>
          {totals && view.length > 0 && (
            <tfoot>
              <tr>
                {columns.map((c, i) => (
                  <td key={c.key} className={`${c.align === "right" ? "num" : ""}${isActions(c) ? " actions" : ""}`.trim()}>
                    {c.total !== undefined && sums[c.key] !== undefined
                      ? (c.totalRender ? c.totalRender(sums[c.key]) : sums[c.key].toLocaleString("en-ZA"))
                      : i === 0 ? "Total" : ""}
                  </td>
                ))}
              </tr>
            </tfoot>
          )}
        </table>
      </div>
      )}

      {/* Said only once it is known to be true. */}
      {sorted.length === 0 && !loading && <div className="empty">{empty}</div>}

      {/* The bar appears when something is ticked and not before. A bulk
          action that lives in a menu is one nobody finds, and tick boxes with
          nothing visible to do are decoration. */}
      {selecting && (
        <BulkBar count={picked.count} noun={(select && select.noun) || "row"}
                 onClear={picked.clear}>
          {/* The table's own actions first, because they are what this list is
              for; the export last, because it is what EVERY list is for and a
              constant in the same place is one nobody has to look for. */}
          {select && select.actions
            ? select.actions(picked.ids, picked.clear, picked.rows)
            : null}
          <button type="button" className="btn ghost sm"
                  onClick={() => {
                    const n = exportRows(
                      picked.rows,
                      // EVERY COLUMN, not the ones a narrow window happens to
                      // be showing. A file is not a screen: it has no width
                      // to run out of, and somebody who exported from a small
                      // window must not get a smaller file for it.
                      allColumns.map((c) => ({
                        header: c.header,
                        value: (row: T) => (c.value
                          ? c.value(row)
                          : defaultValue(row, c.key)),
                      })),
                      exportName || (select && select.noun) || "rows",
                      // THE SHELL SAVES IT. Without this the ticked-rows
                      // export was a dead button in the desktop app.
                      saveBlob);
                    if (n) picked.clear();
                  }}>
            <DownloadSimple size={14} weight="bold" /> Export
          </button>
        </BulkBar>
      )}

      {/* Server-paged: always shown, even on a single page, because the count is
          the thing that confirms nothing is hidden. Client-paged: only when
          there is more than one page, since the row count is already visible.

          THE PRODUCT'S PAGER, NOT A SECOND ONE.

          This was thirty lines of its own markup — `.dt-pager`, its own page
          sizes, one step in each direction and a caption — sitting alongside
          `Pagination`, which does the same job with numbered pages and the two
          ends of the list. So a register built on this component was paged by
          controls that neither looked nor behaved like the ones on a register
          built by hand, and improving either left the other behind. There is
          one now, and it is the better one. */}
      {(server || sorted.length > pageSize) && (
        <Pagination
          noun={(select && select.noun) || "records"}
          meta={server ? {
            total: server.total, page: server.page, pages: server.pages,
            per_page: server.per_page,
            showing_from: server.showing_from, showing_to: server.showing_to,
          } : {
            // The same numbers, worked out from the slice this component made
            // itself. Stated here rather than left to the pager, so the pager
            // never has to know which kind of table it is reporting on.
            total: sorted.length, page: current, pages: pageCount,
            per_page: pageSize,
            showing_from: sorted.length ? (current - 1) * pageSize + 1 : 0,
            showing_to: Math.min(current * pageSize, sorted.length),
          }}
          onPage={(to) => (server ? server.onPage(to) : setPage(to))}
          onPerPage={(size) => (server
            ? server.onPerPage?.(size)
            : setPageSize(size))}
          sizes={PAGE_SIZES}
        />
      )}
    </div>
  );
}
