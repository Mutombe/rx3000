/** Governed data table.
 *
 *  One component owns how every list in RX5000 behaves: how much of a value is
 *  shown before it is clamped, how many rows appear at once, how the set is
 *  sorted and filtered, and where a row goes when you click it. Screens declare
 *  columns; they do not re-implement table mechanics.
 */
import { ReactNode, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import Select from "./Select";
import Pagination, { SIZES as PAGE_SIZES } from "./Pagination";
import { readStored, writeStored } from "../storage";
import { CaretDown, CaretUp, CaretUpDown, DownloadSimple } from "@phosphor-icons/react";
import { TableSkeleton, type CellShape } from "./Skeleton";
import BulkBar, { SelectAll, SelectRow } from "./BulkBar";
import { exportRows } from "../exportRows";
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

/** How wide each column should be when it does not say.
 *
 *  Fixed layout is what makes a long value clip instead of stretching the table,
 *  but it divides the width equally between unsized columns, which made a
 *  product name the same 95px as a quantity.
 *
 *  Pinning the numeric columns in pixels and giving the name a percentage was the
 *  next attempt and over-subscribed the table: 5 numeric columns at 116px plus a
 *  34% name left 52px for the two columns in between, so "Sched." and "Barcode"
 *  rendered 25px wide. Absolute widths mixed with percentages cannot be reasoned
 *  about without knowing the table's width.
 *
 *  So every unsized column gets a share of one hundred percent, weighted by what
 *  it holds. Nothing can collapse, the total always adds up, and the identifier
 *  still dominates.
 */
const WEIGHT = { first: 3, text: 1.7, center: 1, right: 1.15, actions: 1.4 };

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

/** What each kind of column needs to be readable at all.
 *
 *  Shares alone are not enough. Eight columns sharing 956px gave every money
 *  column 90px, which clipped "$5,665,724.50" and cut the row actions in half —
 *  the layout held its shape by hiding the data, which is not the point.
 *
 *  So a table also declares the width below which it stops squeezing and starts
 *  scrolling. `.dt-scroll` already scrolls; it simply never had anything to
 *  scroll, because a fixed-layout table at width:100% cannot exceed its box. The
 *  scroll belongs to the table's container, never to the page. */
/* Measured against real rows rather than guessed generously.
   These were 200/130/96/136/180, which summed past the width of the box on
   tables whose widest actual value was far smaller, so the table declared a
   minimum it did not need and the container scrolled. A column that is
   occasionally too narrow shows an ellipsis and its full value on hover, which
   costs a hover; a table that always scrolls sideways costs every row. */
/* `actions: 96` was measured against the tables that had rows at the time, and
   the batches table had no expired batch in it, so its "Write off" column was
   never seen. With real stock in the database it needs 113 and clipped by 17px.
   128 fits a single worded action with its padding; a cell with two of them is
   widened further by the `--actions-w` buckets in the stylesheet. */
const MINIMUM = { first: 150, text: 96, center: 72, right: 84, actions: 128 };

function kindOf<T>(c: Column<T>, firstText: Column<T> | undefined, many: boolean) {
  if (isActions(c)) return "actions" as const;
  if (c === firstText && many) return "first" as const;
  if (c.align === "right") return "right" as const;
  if (c.align === "center") return "center" as const;
  return "text" as const;
}

function widthFor<T>(c: Column<T>, columns: Column<T>[]): string | undefined {
  const unsized = columns.filter((x) => !x.width);
  if (!unsized.includes(c)) return undefined;
  const firstText = unsized.find((x) => x.align !== "right" && x.align !== "center");

  // Buttons are given pixels, not a share.
  //
  // A share and a minimum are two different promises, and they were being made
  // separately: the actions column was declared to need 180px and then handed
  // 1.4/12.4 of the table, which came to 133px, so the minimum was stated,
  // agreed with, and never actually applied to the column it described. Text
  // survives being squeezed below its ideal width; a button just loses its
  // label. So this one column is sized absolutely and the remaining width is
  // shared out among the columns that can absorb it.
    // Two icon buttons are 30px each with a gap, and the cell adds its own
  // padding: 72px left them overflowing by a couple of pixels, which is enough
  // for a hit target to clip against the next column.
  if (isActions(c)) return `${MINIMUM.actions}px`;

  const flexible = unsized.filter((x) => !isActions(x));
  const fixed = unsized.length - flexible.length;
  const weigh = (x: Column<T>) => WEIGHT[kindOf(x, firstText, unsized.length > 2)];
  const total = flexible.reduce((sum, x) => sum + weigh(x), 0);
  if (!total) return undefined;
  // The share is of what is left once the button columns have taken theirs.
  return `calc((100% - ${fixed * MINIMUM.actions}px) * ${(weigh(c) / total).toFixed(4)})`;
}

/** The width at which the table stops squeezing and the container scrolls. */
export function minimumTableWidth<T>(columns: Column<T>[]): number {
  const unsized = columns.filter((x) => !x.width);
  const firstText = unsized.find((x) => x.align !== "right" && x.align !== "center");
  return columns.reduce((sum, c) => sum
    + (c.width ?? MINIMUM[kindOf(c, firstText, unsized.length > 2)]), 0);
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

function defaultValue<T>(row: T, key: string) {
  const v = (row as any)[key];
  return v === null || v === undefined ? "" : v;
}

export default function DataTable<T>({
  columns, rows, rowKey, rowHref, rowClass, onRowClick, empty = "Nothing to show",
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
    const col = columns.find((c) => c.key === sort.key);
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
  }, [rows, sort, columns, server]);

  const pageCount = server ? server.pages : Math.max(1, Math.ceil(sorted.length / pageSize));
  const current = server ? server.page : Math.min(page, pageCount);
  // The server already sliced this page. Slicing again would hide rows the
  // server deliberately sent.
  const view = server ? sorted : sorted.slice((current - 1) * pageSize, current * pageSize);

  const sums = useMemo(() => {
    if (!totals) return {};
    const out: Record<string, number> = {};
    columns.forEach((c) => {
      if (c.total) out[c.key] = sorted.reduce((s, r) => s + (c.total!(r) || 0), 0);
    });
    return out;
  }, [sorted, columns, totals]);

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
          <button className="ghost small" onClick={cycleDensity} title={`Row height: ${density}`}>
            {density === "compact" ? "▤" : density === "comfortable" ? "▥" : "▦"}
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
        <TableSkeleton cols={columns.length} rows={10}
                       headers={columns.map((c) => c.header)}
                       rowHeight={density === "compact" ? 44
                                  : density === "comfortable" ? 59 : 72}
                       shapes={columns.map(shapeOf)} />
      ) : (
      <div className={`dt-scroll${loading ? " is-refreshing" : ""}`}>
        <table
          className={`dt dt-${density}`}
          style={{ minWidth: minimumTableWidth(columns) }}
        >
          <thead>
            <tr>
              {selecting && (
                <SelectAll checked={picked.allChosen} onChange={picked.all} />
              )}
              {columns.map((c) => (
                <th
                  key={c.key}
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
                  style={{ width: c.width ?? widthFor(c, columns) }}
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
                      columns.map((c) => ({
                        header: c.header,
                        value: (row: T) => (c.value
                          ? c.value(row)
                          : defaultValue(row, c.key)),
                      })),
                      exportName || (select && select.noun) || "rows");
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
