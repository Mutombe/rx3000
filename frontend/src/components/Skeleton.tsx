/** Skeletons: an honest ghost of the screen that is coming.
 *
 *  The rule that makes these worth having is accuracy, not decoration: a
 *  skeleton must reserve the *exact* footprint of the content it stands in for,
 *  so that when data arrives nothing moves. If swapping in the real thing shifts
 *  a single row, the skeleton was wrong and is a bug — not a cosmetic one, since
 *  a page that jumps under a cursor is a page that gets mis-clicked.
 *
 *  Hence one primitive and a set of composed shapes that mirror the real
 *  components, rather than a generic spinner. A table skeleton takes the same
 *  column count; a list takes the same row count; a stat row takes the same
 *  number of tiles.
 *
 *  Two things these deliberately do NOT do:
 *
 *  * They do not appear on refetch. Changing a filter, a date range or a page
 *    keeps the previous results on screen while the next set loads. A skeleton
 *    that flashes between two sets of data is worse than no skeleton — it reads
 *    as the page breaking. `<Refreshable>` below is what handles that case.
 *
 *  * They do not stack more than one motion. One slow pulse, everywhere, so
 *    loading always looks like one system rather than a patchwork.
 */
import { ReactNode, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { pageNameFor } from "./Layout";
import Breadcrumbs, { Crumb } from "./Breadcrumbs";
import Proportions, { areColumnWidths } from "./Proportions";

interface BlockProps {
  /** CSS width — "100%", "8ch", 120. */
  w?: string | number;
  h?: string | number;
  /** Pills for avatars and dots; otherwise the radius matches the real element. */
  round?: "sm" | "md" | "pill";
  className?: string;
}

/** The only primitive. Everything else is composed from it. */
export function Block({ w = "100%", h = 14, round = "sm", className = "" }: BlockProps) {
  return (
    <span
      className={`sk sk-${round} ${className}`.trim()}
      style={{ width: typeof w === "number" ? `${w}px` : w,
               height: typeof h === "number" ? `${h}px` : h }}
      aria-hidden="true"
    />
  );
}

/** WHAT A CELL OF THIS COLUMN IS SHAPED LIKE BEFORE IT HAS A VALUE.
 *
 *  The thing a hand-typed `widths` array could not say. A ghost row used to be
 *  drawn as a line of identical bars at 80% of each column, which gets the
 *  table's outline right and every cell inside it wrong: a right-aligned total
 *  ghosted as a left-aligned bar and then jumped to the other end of its
 *  column when the figure arrived, a badge ghosted as a line of text and then
 *  became a pill two pixels taller, and a two-line cell ghosted as one line so
 *  the whole table lifted.
 *
 *  Which is the difference between a skeleton and a placeholder. A placeholder
 *  says "something is coming". A skeleton says "THIS is coming", and is only
 *  worth drawing if the thing that arrives lands exactly where the ghost was.
 *
 *  Named by what the cell HOLDS rather than by how it looks, so the answer is
 *  obvious at a call site and stays right if the styling moves: a column of
 *  invoice numbers is `code` whatever the monospace font ends up being.
 */
export type CellShape =
  /** A name, a description, a place — the wide default. */
  | "text"
  /** An invoice number, a batch, a barcode: a known length, left aligned. */
  | "code"
  /** A figure, right aligned, so the ghost ends where the digits will. */
  | "money"
  /** A small integer — a quantity, a count of lines. */
  | "count"
  /** A pill. Taller and rounder than a line of text, which is why it needs
   *  saying: a pill ghosted as text moves the row when it lands. */
  | "badge"
  /** A date, or a date and a time. */
  | "when"
  /** A value with a quieter second line under it, which is the commonest
   *  shape in this product's tables and the one that most often made them
   *  lift. */
  | "lines"
  /** A figure with a quieter line under it: a total with what the scheme
   *  covered, a balance with what has already been paid. Right aligned, like
   *  the figure it stands in for. */
  | "money-lines"
  /** Buttons. Ghosted as the controls they are, not as a bar of text. */
  | "actions"
  /** Nothing is drawn. For a tick column, or a column that is empty on most
   *  rows and would read as a lie if it were ghosted full. */
  | "none";

/** How each shape is drawn: a width, a height, how round, which end of the
 *  cell it sits at, and whether a second line goes underneath. */
const SHAPES: Record<CellShape, {
  w: string; h?: number; round?: "sm" | "md" | "pill";
  at?: "left" | "right"; under?: string;
}> = {
  text:    { w: "72%" },
  code:    { w: "9ch" },
  money:   { w: "6ch", at: "right" },
  count:   { w: "3ch", at: "right" },
  badge:   { w: "8ch", h: 18, round: "pill" },
  when:    { w: "11ch" },
  lines:   { w: "68%", under: "45%" },
  "money-lines": { w: "6ch", under: "9ch", at: "right" },
  actions: { w: "7ch", h: 24, round: "md" },
  none:    { w: "0" },
};

/** A table that will have `cols` columns and `rows` rows. Match both to the real
 *  table or the swap will shift the page. */
/** The height of one table row, everywhere in the product.
 *
 *  THE SOURCE OF TRUTH IS CSS - `--dt-row-h` in styles.css, which is what
 *  both the real rows and these skeletons are actually laid out on. This
 *  constant exists only for the arithmetic below, which has to decide how
 *  many ghost rows reach the fold before anything has been rendered to
 *  measure. The two are checked against each other by
 *  qa/a-skeleton-row-is-as-tall-as-a-real-row.mjs, so they cannot drift.
 *
 *  Measured off Dispensing history, the busiest table here: 24 of its
 *  25 rows are 45px. An earlier reading of 72 was taken from the wrong
 *  table and made every list in the product a third taller. */
export const DT_ROW_H = 45;

export function TableSkeleton({ cols, rows, pageSize, widths, secondLine,
                               shapes, head = true, rowHeight, headers,
                               className }: {
  cols: number;
  /** Whatever the real table also carries, where that changes its width.
   *
   *  `dt-widest` declares a floor of 94rem and scrolls inside its card, so a
   *  ghost without it was drawn at the width of the card and the table that
   *  replaced it was half again as wide. The columns lined up and the table
   *  did not. */
  className?: string;
  /** The REAL column names, when the caller knows them.
   *
   *  It nearly always does: a table declares its headings a few lines below
   *  the skeleton that stands in for it, and they are the same on every visit.
   *  Ghosting them meant a reader waiting on a slow answer could not even see
   *  what they were waiting for, which is the one thing the screen could have
   *  told them for free.
   *
   *  Given, the head is drawn for real and only the rows pulse. Omitted, the
   *  old grey head is drawn, because a few tables really are shaped by their
   *  answer and inventing names for those would be worse. */
  headers?: string[];
  /** How tall a ghost row is. Normally left alone.
   *
   *  IT DEFAULTED TO 41px AND THE REAL ROWS ARE 72. Thirty-five callers then
   *  hand-set it to twenty different numbers between 38 and 84 - two of them
   *  on the same page - and not one of them matched the table it stood in
   *  for. So every table in the product grew or shrank the moment its answer
   *  arrived, by a different amount on each screen, which is precisely the
   *  movement a skeleton is there to prevent.
   *
   *  Unset, it is `--dt-row-h`: the one token the real rows are laid out on,
   *  read from CSS rather than copied here. Pass a number only for a table
   *  that genuinely is not on the common rhythm, and say why. */
  /** How many placeholder rows, when the caller knows the answer cannot be
   *  longer than that.
   *
   *  LEFT OUT, IT MEASURES. Every skeleton in this product asked for five or
   *  six, because five or six looks right in a screenshot — and these lists
   *  come back with fifty, so the page grew under the reader the moment the
   *  answer landed. That is the exact surprise a placeholder exists to
   *  prevent, caused by the placeholder.
   *
   *  Omitted therefore means "as many as reach the bottom of the window from
   *  where this is standing", measured from its own position so no caller has
   *  to pass a ref or add a wrapper. A number means the caller is certain —
   *  one row per currency, three suggestions, a fixed set of settings — and
   *  that certainty belongs at the call site. */
  rows?: number;
  /** How many rows this list shows at a time, where it is paged.
   *
   *  A paged list knows its page size before it has a single row, so fifty
   *  placeholders are not a guess — they are the answer. Measured on the
   *  patients list, filling only the window left a 1,831px jump: the
   *  placeholder covered the screen and the document still doubled below the
   *  fold, so the scrollbar leapt under the reader's hand.
   *
   *  Given, this wins over the measurement, and the page does not move at all
   *  when the answer lands. */
  pageSize?: number;
  /** Per-column widths, so a narrow numeric column does not ghost as a wide one. */
  widths?: (string | number)[];
  /** What one real row of this table measures, in pixels.
   *
   *  A bare ghost row is 39px and almost no real row is: badges, a second line,
   *  a row of buttons and an avatar all make the real thing taller, and by
   *  wildly different amounts from one table to the next. Guessed at, every
   *  table lifts when its data lands.
   *
   *  So it is passed in rather than assumed, taken from what the table actually
   *  measures, and qa/no-empty-flash.mjs holds each page's answers back and
   *  compares the two. A hard number that a test checks is worth more than a
   *  clever one that drifts unnoticed. */
  rowHeight?: number;
  /** Zero-based columns whose real cells carry a second, quieter line beneath
   *  the first — a script number with "repeat" under it, a patient with their
   *  prescriber. Without these the ghost rows are shorter than the real ones
   *  and the whole table lifts when the data lands, which is the one thing a
   *  skeleton exists to prevent. */
  secondLine?: number[];
  /** ONE SHAPE PER COLUMN, WHICH BEATS EVERY GUESS BELOW IT.
   *
   *  Given, it replaces `widths` and `secondLine` entirely: the width, the
   *  height, the roundness, which end of the cell the ghost sits at and
   *  whether there is a line underneath all come from the shape, so a caller
   *  states the kind of thing a column holds once instead of maintaining three
   *  parallel arrays that drift apart.
   *
   *  `DataTable` derives this from its own column definitions, so every table
   *  built on it gets an accurate skeleton without anybody typing one. A
   *  hand-written table passes its own.
   */
  shapes?: CellShape[];
  /** Some tables are headerless: a log of icons and text, for instance. */
  head?: boolean;
}) {
  const under = new Set(secondLine ?? []);
  /** The ghost for one cell of column `c`. */
  // WHETHER `widths` DESCRIBES THE COLUMNS OR THE BARS, which it has always
  // been used for both of. A list in character units — `["3ch", "22ch", …]` —
  // is an estimate of what each column holds, and the table it stands in front
  // of is entitled to the same proportions, or the reader watches the shape
  // change at the moment the data lands. A list of percentages means "draw
  // this bar at seventy per cent of its cell" and says nothing about the
  // column, so it is left exactly as it was.
  const columnar = areColumnWidths(widths);
  const ghost = (c: number) => {
    const shape = shapes?.[c];
    if (!shape) {
      // No shape given: the old behaviour, which is a bar at the stated width
      // and a second line where the caller listed one. Where the widths have
      // been taken up by the columns instead, the bar is a share of the cell
      // it is now correctly sized for, rather than the same figure twice.
      return (
        <>
          <Block w={columnar ? "72%" : (widths?.[c] ?? "80%")} />
          {under.has(c) && <Block w="55%" h={10} className="sk-under" />}
        </>
      );
    }
    const spec = SHAPES[shape];
    if (shape === "none") return null;
    return (
      <div className={`sk-cell${spec.at === "right" ? " sk-cell-right" : ""}`}>
        <Block w={spec.w} h={spec.h} round={spec.round} />
        {spec.under && <Block w={spec.under} h={10} className="sk-under" />}
      </div>
    );
  };
  // WHERE THIS IS STANDING, AND HOW MUCH ROOM IS LEFT BELOW IT.
  //
  // Measured on the element itself rather than from a ref the caller passes,
  // because there are seventy-odd of these calls and sixty are a bare tag
  // with no wrapper to hang a ref on. A component that has to be adopted at
  // every call site does not get adopted.
  const self = useRef<HTMLTableElement | null>(null);
  const [filled, setFilled] = useState(12);
  useEffect(() => {
    if (rows !== undefined) return;   // the caller is certain; believe them
    const measure = () => {
      const top = self.current?.getBoundingClientRect().top ?? 0;
      // A little past the fold rather than exactly to it: a row half off the
      // screen reads as a list that continues, which is what a long one does.
      // `rowHeight` is normally unset, because the row height lives in CSS.
      // The estimate still needs a number, and it is the same number.
      const tall = rowHeight ?? DT_ROW_H;
      const room = window.innerHeight - top + tall * 2;
      setFilled(Math.max(4, Math.min(60,
        Math.ceil(room / Math.max(18, tall)))));
    };
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [rows, rowHeight]);
  // A page size is knowledge; the measurement is an estimate. Knowledge wins,
  // capped so a 250-per-page setting does not draw a quarter of a megabyte of
  // placeholder nobody will scroll to.
  const drawn = rows ?? (pageSize ? Math.min(pageSize, 60) : filled);

  return (
    <table className={`dt sk-table${className ? ` ${className}` : ""}`}
           aria-busy="true" ref={self}>
      {columnar && <Proportions widths={widths!} />}
      {head && (
        <thead>
          <tr>
            {Array.from({ length: cols }).map((_, i) => (
              <th key={i}
                  className={SHAPES[shapes?.[i] ?? "text"].at === "right"
                             ? "num" : undefined}>
                {headers?.[i] !== undefined
                  ? headers[i]
                  : <Block w={columnar ? "60%" : (widths?.[i] ?? "60%")} h={12} />}
              </th>
            ))}
          </tr>
        </thead>
      )}
      <tbody>
        {Array.from({ length: drawn }).map((_, r) => (
          <tr key={r} style={rowHeight ? { height: `${rowHeight}px` } : undefined}>
            {Array.from({ length: cols }).map((_, c) => (
              <td key={c}
                  className={SHAPES[shapes?.[c] ?? "text"].at === "right"
                             ? "num" : undefined}>
                {ghost(c)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** One figure that has not arrived yet, and nothing else.
 *
 *  THIS IS THE WHOLE OF SCOPED LOADING, IN ONE COMPONENT.
 *
 *  A stat card is a label, a figure and a hint. Two of those three are written
 *  in the source and are true before the request is sent: "Lines waiting" is
 *  going to say "Lines waiting" whatever the server answers. Ghosting the card
 *  ghosts all three, so opening a screen shows a grid of grey rectangles that
 *  say nothing, and then the words arrive as if they had been fetched. They
 *  had not. They were always there and were being withheld.
 *
 *  So the label stays, the hint stays, the card stays, and the figure alone
 *  pulses. `height: 1em` means the block is the size of the type it stands in,
 *  so the same component is right inside a 26px stat value and a 13px table
 *  cell without being told which it is.
 *
 *  `w` is the width of the number that is coming, in `ch`, so the block is the
 *  size of its answer rather than a generic bar. Give it the widest plausible
 *  value: a queue depth is 3ch, a money figure 8ch. Too narrow and the card
 *  twitches when the figure lands, which is the one thing a skeleton exists to
 *  prevent.
 */
export function Figure({ ready, w = "3ch", children }: {
  /** True once the value below is real. */
  ready: boolean;
  w?: string | number;
  children: ReactNode;
}) {
  if (ready) return <>{children}</>;
  return <Block w={w} h="1em" className="sk-val" />;
}

/** Ghost rows for a table that has already drawn its own head.
 *
 *  `TableSkeleton` draws a head of grey blocks, which is right when the table
 *  itself is not on the screen yet and wrong the moment it is: column headings
 *  are written in the source, like every other label, and a table that knows
 *  it has a Patient column knows it before the patients arrive. This goes
 *  inside the real `<table>`, under the real `<thead>`, so the reader can read
 *  what is coming while it comes.
 */
/** The ghost ROWS on their own, for a table that already has a `<tbody>`.
 *
 *  WHY THIS EXISTS. `GhostRows` brings its own `<tbody>` and
 *  `TableSkeleton` brings a whole `<table>`. Both were being dropped
 *  INSIDE an existing `<tbody>` - a tbody within a tbody, a table within a
 *  tbody - and neither is valid. The browser does not refuse it: it builds
 *  anonymous table boxes around the stray element, which is why those
 *  screens loaded as a grid of lines and boxes instead of skeletons.
 *  Reported in those words from the dispensary.
 *
 *  So a caller that already has the table has something to reach for. The
 *  three differ only in what they wrap the rows in, and the rows
 *  themselves are written once, here.
 */
export function GhostTableRows({ cols, rows = 6, widths, secondLine,
                                 rowHeight }: {
  cols: number;
  rows?: number;
  widths?: (string | number)[];
  secondLine?: number[];
  rowHeight?: number;
}) {
  const under = new Set(secondLine ?? []);
  return (
    <>
      {Array.from({ length: rows }).map((_, r) => (
        <tr key={r}
            style={rowHeight ? { height: `${rowHeight}px` }
                             : { height: "var(--dt-row-h)" }}>
          {Array.from({ length: cols }).map((_, c) => (
            <td key={c}>
              <Block w={widths?.[c] ?? "80%"} />
              {under.has(c) && <Block w="55%" h={10} className="sk-under" />}
            </td>
          ))}
        </tr>
      ))}
    </>
  );
}

export function GhostRows({ cols, rows = 6, widths, secondLine, rowHeight }: {
  cols: number;
  rows?: number;
  widths?: (string | number)[];
  secondLine?: number[];
  rowHeight?: number;
}) {
  const under = new Set(secondLine ?? []);
  return (
    <tbody aria-busy="true">
      {Array.from({ length: rows }).map((_, r) => (
        /* THE HEIGHT OF A REAL ROW, WITHOUT BEING TOLD.
         *
         * A skeleton row is a promise about how much room the answer is
         * going to need. 157 of these are rendered across the product and
         * six of them were ever passed a `rowHeight`, so the other 151 drew
         * short rows and the page jumped by a third of its height the moment
         * the data arrived - every heading, button and total below the table
         * moving at once, which is the thing a skeleton exists to prevent.
         *
         * So the default is no longer "whatever the content happens to be".
         * It is `--dt-row-h`, the same token every real table row is laid out
         * on, read from CSS rather than repeated here - one number, in one
         * place, for the loading state and the loaded state alike.
         *
         * An explicit `rowHeight` still wins, for the handful of tables that
         * genuinely are not on the common rhythm. */
        <tr key={r}
            style={rowHeight ? { height: `${rowHeight}px` }
                             : { height: "var(--dt-row-h)" }}>
          {Array.from({ length: cols }).map((_, c) => (
            <td key={c}>
              <Block w={widths?.[c] ?? "80%"} />
              {under.has(c) && <Block w="55%" h={10} className="sk-under" />}
            </td>
          ))}
        </tr>
      ))}
    </tbody>
  );
}

export function StatsSkeleton({ tiles = 4, labels }: {
  tiles?: number;
  /** The REAL tile labels. "Owed to suppliers" is going to say "Owed to
   *  suppliers" whatever the server answers, so it is drawn, and only the
   *  figure under it pulses. `tiles` is ignored when these are given: the
   *  number of tiles is the number of labels, which is one fewer thing that
   *  can be told wrong. */
  labels?: string[];
}) {
  const n = labels?.length ?? tiles;
  return (
    <div className="sk-stats" aria-busy="true">
      {Array.from({ length: n }).map((_, i) => (
        <div key={i} className="card sk-stat">
          {labels?.[i] !== undefined
            ? <div className="label">{labels[i]}</div>
            : <Block w="45%" h={11} />}
          <Block w="70%" h={26} />
        </div>
      ))}
    </div>
  );
}

export function ListSkeleton({ rows = 5, avatar = false }: {
  rows?: number;
  avatar?: boolean;
}) {
  return (
    <ul className="sk-list" aria-busy="true">
      {Array.from({ length: rows }).map((_, i) => (
        <li key={i}>
          {avatar && <Block w={32} h={32} round="pill" />}
          <span className="sk-list-lines">
            <Block w="40%" />
            <Block w="65%" h={11} />
          </span>
        </li>
      ))}
    </ul>
  );
}

export function FormSkeleton({ fields = 5 }: { fields?: number }) {
  return (
    <div className="sk-form" aria-busy="true">
      {Array.from({ length: fields }).map((_, i) => (
        <label key={i}>
          <Block w="30%" h={11} />
          <Block h={38} round="md" />
        </label>
      ))}
    </div>
  );
}

/** Keeps the previous results on screen while the next set loads.
 *
 *  This is the component that stops a filter change from blanking the table.
 *  A skeleton is shown only when there is genuinely nothing to display yet —
 *  the first paint, and after that a refetch merely dims what is already
 *  there. Blanking a populated table to re-show it a moment later reads as the
 *  page breaking, not as progress.
 */
export function Refreshable({
  loading,
  hasData,
  skeleton,
  children,
}: {
  loading: boolean;
  hasData: boolean;
  skeleton: ReactNode;
  children: ReactNode;
}) {
  if (loading && !hasData) return <>{skeleton}</>;
  return (
    /* Named, so it can be spaced. This div is a page block on most screens —
       it wraps the table — and it declared no bottom margin, so anything that
       appeared after it sat flush on it: on Licences, the branch register that
       opens when you click a branch landed on the table with no air at all.
       Every other page block carries the page's rhythm; this one had no way to
       be told about it. */
    <div className={`refreshable${loading ? " is-refreshing" : ""}`}
         aria-busy={loading}>
      {children}
    </div>
  );
}

/** The two states an optimistic row can be in.
 *
 *  A row that does not exist on the server yet must not be actionable — it has
 *  no id to act on, so `pending` also marks it non-interactive rather than
 *  merely faded.
 */
/* `RowState` used to sit here — a "Creating…/Saving…" pill for an optimistic
 * layer nothing had been wired to. `useOptimisticList` marks the row itself
 * now, which is better: a five-row save shows five quiet bars rather than five
 * spinners with five labels, and a list of those is a list nobody can read. */

/** The stand-in for a record that has not arrived yet.
 *
 *  Loading here is *scoped*: only the parts that depend on the fetch are
 *  ghosted. Everything the page already knows before the request is sent — the
 *  breadcrumb trail, the record type, the tab labels, the card headings — is
 *  rendered for real, immediately.
 *
 *  This matters beyond looking tidy. The trail is derived from the route, not
 *  from the response, so ghosting it withholds information the app already has
 *  and makes the page feel slower than it is. It also leaves the reader unable
 *  to navigate away while they wait, which is precisely when they most want to:
 *  a record that is slow to load is the one you are most likely to have opened
 *  by mistake. Real crumbs stay clickable throughout.
 *
 *  Only three things are genuinely unknown before the response: the record's
 *  name, its subtitle, and the contents of its cards. Those, and nothing else,
 *  are what pulse.
 */
export function DetailSkeleton({
  trail,
  eyebrow,
  tabs,
  cards = 1,
  avatar = false,
  table,
}: {
  /** The real trail. Rendered as working links, not ghosted. */
  trail?: Crumb[];
  /** The record type — "Patient", "Contact". Known from the route. */
  eyebrow?: string;
  /** Real tab labels, shown inert until the record they describe exists. */
  tabs?: string[];
  cards?: number;
  /** Records fronted by a person or product carry one; documents do not. */
  avatar?: boolean;
  /** Columns of the first table inside the body, if there is one. */
  table?: number;
}) {
  return (
    <>
      {trail && <Breadcrumbs trail={trail} />}
      <div className="page-head">
        <div className="record-title">
          {avatar && <Block w={44} h={44} round="pill" />}
          <div style={{ display: "grid", gap: "var(--s2)" }}>
            {eyebrow && <div className="eyebrow">{eyebrow}</div>}
            {/* The name and subtitle are the only unknowns in this header. */}
            <Block w="20ch" h={26} />
            <Block w="30ch" h={12} />
          </div>
        </div>
      </div>
      {tabs && tabs.length > 0 && (
        // The real strip with the real labels. Inert, because there is nothing
        // yet to switch between, but readable, so the reader learns what this
        // record offers while it arrives.
        <div className="pill-tabs sk-tabs" aria-hidden="true">
          {tabs.map((t) => (
            <span key={t} className="sk-tab">{t}</span>
          ))}
        </div>
      )}
      <div aria-busy="true">
        {Array.from({ length: cards }).map((_, i) => (
          <section key={i} className="card sk-card">
            <Block w="14ch" h={14} />
            {i === 0 && table ? (
              <TableSkeleton cols={table} rows={4} />
            ) : (
              <>
                <Block w="100%" />
                <Block w="82%" />
                <Block w="60%" />
              </>
            )}
          </section>
        ))}
      </div>
    </>
  );
}

/** The stand-in while a page's code and data arrive.
 *
 *  THE HEADING IS NOT A LOADING STATE.
 *
 *  This drew two grey blocks where the title and subtitle go, which made the
 *  one thing on the screen that was never in doubt — the name of the page you
 *  just clicked — arrive as a skeleton. A page's title is static: it does not
 *  depend on the code, the data or the network, and it is already written down
 *  in the rail's own table.
 *
 *  So the name is real from the first frame. It is the same string the rail
 *  highlights, so clicking "Suppliers" puts the word Suppliers on the page
 *  immediately and the only thing that pulses is the part nobody can know yet.
 *
 *  The subtitle is not here, because it is not in the rail and inventing a
 *  grey bar for it would be the same fault one line down. Its line is held
 *  open so the page does not jump when the real sentence arrives.
 */
export function PageSkeleton() {
  const { pathname } = useLocation();
  const name = pageNameFor(pathname);
  return (
    <div className="page" aria-busy="true">
      <header className="page-head">
        {/* The same wrapper the real head uses, so the title lands in the
            same place and at the same size and nothing moves when the page
            takes over. */}
        <div className="page-head-said">
          {name
            ? <h1>{name}</h1>
            /* A route the rail does not carry — a record page reached by a
               link. Nothing is claimed rather than a name being guessed. */
            : <Block w="22ch" h={26} />}
          {/* The subtitle's line, held open and empty. */}
          <div className="sub sk-sub" />
        </div>
      </header>
      <TableSkeleton cols={6} rows={6} />
    </div>
  );
}

/**
 * How many placeholder rows it takes to reach the bottom of the screen.
 *
 * WHY THIS IS MEASURED RATHER THAN CHOSEN
 *
 * Every skeleton in this product asked for five or six rows, because five or
 * six looks right in a screenshot. A list that comes back with fifty rows then
 * triples the height of the page the moment it lands, and the reader who was
 * looking at the top half gets a block of data dropped on them — the thing a
 * skeleton exists to prevent, caused by the skeleton.
 *
 * So the count comes from the space: from where the list starts to the bottom
 * of the window, divided by what one real row of THIS table measures. A short
 * answer still shrinks the page, which cannot be helped and is the harmless
 * direction — nobody is surprised by a screen getting quieter.
 */
export function useFillRows(rowHeight: number, most = 40, exactly?: number) {
  // WHEN THE COUNT IS ALREADY KNOWN, USE IT. A paged list has a page size
  // before it has any data: fifty rows are coming, so fifty placeholders are
  // honest and the page does not move at all when they arrive. Measured on the
  // payments-to-match screen, filling only the viewport left a 3,564px jump —
  // the skeleton covered the screen and the document still quadrupled.
  //
  // The space measurement below is for the lists that are NOT paged, where
  // nobody can know the length until the answer lands.
  const anchor = useRef<HTMLDivElement | null>(null);
  const [rows, setRows] = useState(8);

  useEffect(() => {
    if (exactly !== undefined) {
      setRows(Math.max(1, Math.min(most, exactly)));
      return;
    }
    const measure = () => {
      const top = anchor.current?.getBoundingClientRect().top ?? 0;
      // A little past the fold rather than exactly to it: a row half on
      // screen reads as a list that continues, which is what a long one does.
      const space = window.innerHeight - top + rowHeight * 2;
      setRows(Math.max(4, Math.min(most, Math.ceil(space / Math.max(18, rowHeight)))));
    };
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [rowHeight, most, exactly]);

  return { anchor, rows };
}

/**
 * A placeholder for a list of cards, which is what several screens actually
 * draw.
 *
 * WHAT WAS WRONG BEFORE. The payments-to-match screen and the before-sending
 * screen render a `<section className="card">` per row — an amount, a quieter
 * line of detail, a link — and both put a four column TABLE skeleton in front
 * of it. Not a close shape: a different one. The page spent its wait showing a
 * grid and then replaced it with a stack, so the skeleton told the reader
 * nothing true about what was coming.
 *
 * `lines` is how many quiet lines each card carries under its first, because
 * that is what makes one of these tall or short.
 */
export function CardListSkeleton({ rows = 6, lines = 1, head = true }: {
  rows?: number;
  lines?: number;
  /** Whether each card opens with a bold figure and a link, as these do. */
  head?: boolean;
}) {
  return (
    <div className="sk-cards" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => (
        <section className="card sk-card" key={i}>
          {head && (
            <div className="sk-card-head">
              {/* The figure, which is the first thing on every one of these
                  and the widest short thing on the row. */}
              <span className="sk sk-amount" />
              <span className="sk sk-detail" />
              <span className="sk sk-link" />
            </div>
          )}
          {Array.from({ length: lines }, (_, j) => (
            <span className="sk sk-line" key={j} />
          ))}
        </section>
      ))}
    </div>
  );
}
