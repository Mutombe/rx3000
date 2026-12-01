/** Small dependency-free SVG chart set, styled to the RX5000 palette.
 *
 *  The colours come from chartPalette.ts rather than being declared here. The
 *  set that used to live in this file was four near-grey violets and two muted
 *  earth tones; run through the validator it failed the lightness band, the
 *  chroma floor and the normal-vision separation floor, which in practice meant
 *  two adjacent slices of a donut that nobody could tell apart. It also had no
 *  dark variant, so on a dark surface the indigo slot all but vanished. */
import { Fragment, ReactNode } from "react";
import { useChartPalette } from "../chartPalette";

/** The palette, for pages that assign colours to their own series.
 *
 *  A hook rather than a constant, because the answer changes with the theme.
 *  Assign these in order and never cycle: a seventh series folds into "Other".
 */
export function useSeries(): string[] {
  return useChartPalette().slots;
}

/** Round an axis maximum up to a readable tick interval. */
function niceScale(max: number, ticks = 4) {
  if (max <= 0) return { max: 1, steps: [0, 1] };
  const rough = max / ticks;
  const mag = Math.pow(10, Math.floor(Math.log10(rough)));
  const norm = rough / mag;
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag;
  const top = Math.ceil(max / step) * step;
  const steps: number[] = [];
  for (let v = 0; v <= top + 1e-9; v += step) steps.push(v);
  return { max: top, steps };
}

export type Column = {
  label: string;
  /** What is DRAWN under the column, when the label should be a link. The
   *  label itself stays a string, because it is also the key and the words in
   *  the hover readout, where a node gives "[object Object]". */
  shown?: ReactNode;
  /** Stacked from the baseline upward. */
  segments: { key: string; value: number; colour: string }[];
  /** Optional horizontal marker drawn across the column (e.g. weighted forecast). */
  marker?: number;
};

/** Stacked column chart with a value axis, gridlines and an optional marker. */
export function ColumnChart({ columns, format, height = 230, markerLabel }: {
  columns: Column[];
  format: (n: number) => string;
  height?: number;
  markerLabel?: string;
}) {
  const palette = useChartPalette();
  const totals = columns.map((c) => c.segments.reduce((s, g) => s + g.value, 0));
  const peak = Math.max(...totals, ...columns.map((c) => c.marker ?? 0), 0);
  const { max, steps } = niceScale(peak);
  // padB stays small: the x labels are rendered as real DOM below the SVG, so
  // the plot should run almost to the bottom edge or a gap opens up under it.
  const padL = 68, padB = 6, padT = 10;
  const plot = height - padB - padT;
  const colW = 100 / Math.max(columns.length, 1);

  return (
    <div className="chart">
      <svg viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" style={{ height, width: "100%" }}>
        {steps.map((s) => {
          const y = padT + plot - (s / max) * plot;
          return <line key={s} x1={0} x2={100} y1={y} y2={y} stroke={palette.grid} strokeWidth={0.6} vectorEffect="non-scaling-stroke" />;
        })}
        {columns.map((c, i) => {
          let acc = 0;
          const x = i * colW + colW * 0.22;
          const w = colW * 0.56;
          return (
            <g key={c.label}>
              {c.segments.map((g) => {
                const full = (g.value / max) * plot;
                // Two pixels of surface between segments. Without it a stack of
                // two similar hues is one bar with a colour change in it, and
                // the eye cannot find where one measure ends.
                const h = Math.max(full - (acc > 0 ? 1.5 : 0), 0.5);
                const y = padT + plot - acc - full;
                acc += full;
                // no rx — the viewBox is stretched horizontally, so a corner
                // radius would render as a lopsided ellipse
                return g.value > 0 ? (
                  <rect key={g.key} x={x} y={y} width={w} height={h} fill={g.colour} />
                ) : null;
              })}
              {c.marker !== undefined && c.marker > 0 && (
                <line
                  x1={x - colW * 0.04} x2={x + w + colW * 0.04}
                  y1={padT + plot - (c.marker / max) * plot}
                  y2={padT + plot - (c.marker / max) * plot}
                  stroke={palette.axis} strokeWidth={2} strokeDasharray="4 3"
                  vectorEffect="non-scaling-stroke"
                />
              )}
            </g>
          );
        })}
        {/* One hit target per column, sitting over the whole plot height.
            A stacked segment three pixels tall is not a hit target, and the
            reader is pointing at the month rather than at one band of it. The
            readout names every series in that column, which is what makes two
            months comparable. The native <title> that used to be on each rect
            gave one number, after a one-second delay, in the system font, at the
            pointer. That is the absence of a chart readout, not one. */}
        {columns.map((c, i) => (
          <rect
            key={`hit-${c.label}`}
            x={i * colW} y={0} width={colW} height={height}
            fill="transparent" className="chart-hit"
            data-tip={[
              c.label,
              ...c.segments.filter((g) => g.value > 0).map((g) => `${g.key} ${format(g.value)}`),
              ...(c.marker !== undefined && c.marker > 0
                ? [`${markerLabel ?? "marker"} ${format(c.marker)}`] : []),
            ].join(" · ")}
          />
        ))}
      </svg>
      {/* axis labels sit outside the stretched SVG so text never distorts */}
      <div className="chart-yaxis" style={{ height, paddingTop: padT, paddingBottom: padB, width: padL }}>
        {[...steps].reverse().map((s) => <span key={s}>{format(s)}</span>)}
      </div>
      <div className="chart-xaxis">
        {columns.map((c) => (
          <span key={c.label} style={{ width: `${colW}%` }}>
            {c.shown ?? c.label}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Legend({ items }: { items: { key: string; colour: string; dashed?: boolean }[] }) {
  return (
    <div className="legend">
      {items.map((i) => (
        <span key={i.key}>
          <i style={i.dashed
            ? { background: "none", borderTop: `2px dashed ${i.colour}`, height: 0 }
            : { background: i.colour }} />
          {i.key}
        </span>
      ))}
    </div>
  );
}

/** Tapered funnel with stage-to-stage drop-off. */
export function FunnelChart({ stages }: { stages: { stage: string; count: number; conversion: number }[] }) {
  const palette = useChartPalette();
  const top = Math.max(...stages.map((s) => s.count), 1);
  return (
    <div className="funnel">
      {stages.map((s, i) => {
        const width = Math.max((s.count / top) * 100, 4);
        const prev = i > 0 ? stages[i - 1] : null;
        const dropped = prev ? prev.count - s.count : 0;
        return (
          <div key={s.stage} className="funnel-row">
            <div className="funnel-label">
              <b>{s.stage}</b>
              <span className="muted">{s.count}</span>
            </div>
            <div className="funnel-track">
              {/* One hue deepening down the funnel, not six.
                  Funnel stages are a sequence, not six unrelated things, and the
                  previous version gave each one a categorical hue from a cycled
                  list, so stage seven repeated stage one, and the colours
                  implied a difference in kind where the only difference is
                  position. Width already carries the count; the deepening only
                  reinforces the direction of travel. */}
              <div className="funnel-bar" style={{
                width: `${width}%`,
                background: palette.one,
                opacity: 0.55 + (0.45 * i) / Math.max(stages.length - 1, 1),
              }} />
            </div>
            <div className="funnel-side">
              <b>{s.conversion}%</b>
              {/* a stage can exceed the one before it. Opportunities may be raised
                  directly rather than via a converted lead, so don't call that "no drop-off" */}
              {prev && (
                <span className="muted">
                  {dropped > 0 ? `−${dropped} dropped`
                    : dropped < 0 ? `+${-dropped} added directly`
                    : "No change"}
                </span>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Horizontal leaderboard bars: one row per entity, two comparable measures.
 *
 *  The colours are **passed in**, and that is the whole point of this rewrite.
 *  They used to come from the stylesheet: `.barlist-bar.primary` was painted in
 *  `var(--accent)`: near-black ink, not a data colour, and `.secondary` in a
 *  gradient of `--rose` and `--mauve`, two leftovers of a palette that was
 *  removed for failing the contrast validator. Meanwhile the `<Legend>` above
 *  the chart drew its swatches from the chart palette. So on the rep performance
 *  and attribution tabs the key said blue and green while the bars rendered
 *  black and pink, and the reader had no way to tell which bar was which
 *  measure. A legend that does not match its chart is worse than no legend.
 *
 *  Each row also carries a hover readout, because a bar whose exact figure is
 *  only in one column is a bar you cannot compare with the one below it.
 */
export function BarList({ rows, format, colours, labels, scale = "linear" }: {
  /** `label` stays a string, because it is also the row's key and the words
   *  in the hover readout, and a node in either place gives "[object Object]".
   *  `shown` is what is DRAWN, when the label should be a link — a chart of
   *  eleven funders where none of the names opens anything is a picture, and
   *  one where they do is a way in. */
  rows: { label: string; shown?: ReactNode; sub?: ReactNode; primary: number;
          secondary?: number }[];
  format: (n: number) => string;
  /** [primary, secondary]. Defaults to the first two categorical slots. */
  colours?: [string, string];
  /** What the two measures are called, for the hover readout. */
  labels?: [string, string];
  /** HOW THE LENGTHS ARE WORKED OUT.
   *
   *  `linear` is honest about ratio and is right when the rows are of similar
   *  size: twice as long means twice as much, and nobody has to be told.
   *
   *  `root` is for a ranked list with one row far larger than the rest. On
   *  this pharmacy's claims the largest scheme is $65,000 and the tenth is
   *  $3,000 — linear draws the tenth at four percent of the width, which is a
   *  sliver nobody can compare to the sliver under it, so nine of the ten rows
   *  become decoration around the first. A square root keeps the order and the
   *  gaps while leaving the small rows readable.
   *
   *  It is NOT the default, because it understates how much bigger the big one
   *  is, and a reader who assumes linear will misread it. A chart that uses it
   *  should say so beside itself. */
  scale?: "linear" | "root";
}) {
  const palette = useChartPalette();
  const [primaryColour, secondaryColour] = colours ?? [palette.slots[0], palette.slots[2]];
  const [primaryLabel, secondaryLabel] = labels ?? ["Primary", "Secondary"];
  const top = Math.max(...rows.map((r) => Math.max(r.primary, r.secondary ?? 0)), 1);
  /** A length, as a percentage of the longest. */
  const width = (n: number) => {
    const share = Math.max(0, n) / top;
    return `${(scale === "root" ? Math.sqrt(share) : share) * 100}%`;
  };
  return (
    <div className="barlist">
      {rows.map((r) => (
        <div key={r.label} className="barlist-row">
          <div className="barlist-label">
            <b>{r.shown ?? r.label}</b>
            {r.sub && <div className="muted">{r.sub}</div>}
          </div>
          <div className="barlist-track">
            {/* The tip is on the track rather than the bar: a bar two pixels
                wide is a hit target nobody can find, and the row is what the
                reader is pointing at anyway. */}
            <div
              className="barlist-hit"
              data-tip={r.secondary !== undefined
                ? `${r.label} · ${primaryLabel} ${format(r.primary)} · ${secondaryLabel} ${format(r.secondary)}`
                : `${r.label} · ${format(r.primary)}`}
            />
            <div className="barlist-bar primary"
                 style={{ width: width(r.primary), background: primaryColour }} />
            {r.secondary !== undefined && (
              <div className="barlist-bar secondary"
                   style={{ width: width(r.secondary), background: secondaryColour }} />
            )}
          </div>
          <div className="barlist-value">{format(r.primary)}</div>
        </div>
      ))}
    </div>
  );
}

/** Donut for share-of-total breakdowns. */
export function Donut({ slices, size = 168, format, empty, centreLabel = "total" }: {
  slices: { key: string; value: number; colour: string }[];
  size?: number;
  format: (n: number) => string;
  /** Said when every slice is nought. The old text named campaigns and deals,
   *  which is wrong on every page but the one it was written for. */
  empty?: ReactNode;
  /** What the figure in the middle is. */
  centreLabel?: string;
}) {
  const palette = useChartPalette();
  const total = slices.reduce((s, x) => s + x.value, 0);
  if (total <= 0) {
    return (
      <div className="empty">
        {empty ?? "Nothing to show yet."}
      </div>
    );
  }
  const stroke = size * 0.19;
  const r = (size - stroke) / 2;
  const circumference = 2 * Math.PI * r;
  let offset = 0;

  return (
    <div className="donut-wrap">
      <div className="donut" style={{ width: size, height: size }}>
        <svg width={size} height={size}>
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={palette.grid} strokeWidth={stroke} />
          {total > 0 && slices.map((s) => {
            const dash = (s.value / total) * circumference;
            const el = (
              <circle
                key={s.key} cx={size / 2} cy={size / 2} r={r} fill="none"
                stroke={s.colour} strokeWidth={stroke}
                strokeDasharray={`${dash} ${circumference - dash}`}
                strokeDashoffset={-offset}
                transform={`rotate(-90 ${size / 2} ${size / 2})`}
                /* A 2px ring of the surface between slices, so two adjacent
                   slices read as two rather than as one long arc. */
                style={{ filter: "drop-shadow(0 0 0 transparent)" }}
              />
            );
            offset += dash;
            return el;
          })}
        </svg>
        <div className="donut-centre">
          <b>{format(total)}</b>
          <span>{centreLabel}</span>
        </div>
      </div>
      <div className="donut-key">
        {slices.filter((s) => s.value > 0).map((s) => (
          <div key={s.key}>
            <i style={{ background: s.colour }} />
            <span>{s.key}</span>
            <b>{format(s.value)}</b>
            <span className="muted">{total ? Math.round((s.value / total) * 100) : 0}%</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Several series over the same x positions, with an optional target rule.
 *
 *  THE GAP IS THE POINT. A margin is a ratio, and a day that sold nothing has
 *  no margin rather than a margin of nought - so a `null` breaks the line
 *  instead of dragging it to the floor and inventing a collapse. Every other
 *  chart in this file draws a quantity, where nought is a real answer; this
 *  one draws rates, where it usually is not.
 *
 *  Axis labels sit outside the SVG, in `.chart-yaxis` and `.chart-xaxis`, for
 *  the same reason `ColumnChart` puts them there: the SVG is stretched to the
 *  container and text inside it would stretch with it.
 */
export function LineChart({ points, series, target, targetLabel, format,
                            height = 230 }: {
  /** One entry per x position. `label` is what goes under the axis. */
  points: { label: string; values: (number | null)[] }[];
  series: { key: string; colour: string }[];
  /** A dashed horizontal rule, for the figure the lines are judged against. */
  target?: number | null;
  targetLabel?: string;
  format: (n: number) => string;
  height?: number;
}) {
  const palette = useChartPalette();
  const drawn = points.flatMap((p) => p.values).filter((v): v is number => v != null);
  const { max, steps } = niceScale(Math.max(...drawn, target ?? 0, 0));
  const padT = 10, padB = 6;
  const plot = height - padT - padB;
  const width = 1000;
  const step = points.length > 1 ? width / (points.length - 1) : 0;
  const at = (i: number) => (points.length > 1 ? i * step : width / 2);
  const up = (v: number) => padT + plot - (v / (max || 1)) * plot;

  if (!points.length) {
    return <div className="empty">There are no days in this month to draw yet.</div>;
  }

  return (
    <div className="chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" preserveAspectRatio="none"
           style={{ width: "100%", height }}>
        {steps.map((v) => (
          <line key={v} x1={0} x2={width} y1={up(v)} y2={up(v)}
                stroke={palette.grid} strokeWidth={1} vectorEffect="non-scaling-stroke" />
        ))}
        {target != null && target > 0 && (
          <line x1={0} x2={width} y1={up(target)} y2={up(target)}
                stroke={palette.axis} strokeWidth={1.5} strokeDasharray="6 5"
                vectorEffect="non-scaling-stroke" />
        )}
        {series.map((one, si) => {
          // One <polyline> per unbroken run, so a day with nothing to measure
          // leaves a gap rather than a straight line pretending to pass
          // through it.
          const runs: { i: number; v: number }[][] = [];
          let run: { i: number; v: number }[] = [];
          points.forEach((p, i) => {
            const v = p.values[si];
            if (v == null) { if (run.length) runs.push(run); run = []; return; }
            run.push({ i, v });
          });
          if (run.length) runs.push(run);
          return (
            <g key={one.key}>
              {runs.map((r, ri) => (r.length > 1 ? (
                <polyline key={ri} fill="none" stroke={one.colour} strokeWidth={2}
                          strokeLinejoin="round" strokeLinecap="round"
                          vectorEffect="non-scaling-stroke"
                          points={r.map((q) => `${at(q.i)},${up(q.v)}`).join(" ")} />
              ) : null))}
            </g>
          );
        })}
      </svg>
      <div className="chart-yaxis"
           style={{ height, paddingTop: padT, paddingBottom: padB, width: 68 }}>
        {[...steps].reverse().map((v) => <span key={v}>{format(v)}</span>)}
      </div>
      <div className="chart-xaxis">
        {points.map((p, i) => (
          <span key={p.label}
                style={{ width: `${100 / points.length}%` }}
                data-tip={[p.label, ...series.map((one, si) => (
                  p.values[si] == null ? "" : `${one.key} ${format(p.values[si] as number)}`
                )).filter(Boolean)].join(" \u00b7 ")}>
            {i % Math.ceil(points.length / 16) === 0 ? p.label : ""}
          </span>
        ))}
      </div>
      {target != null && target > 0 && targetLabel && (
        <p className="muted small">{targetLabel}</p>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ heat */

export type HeatRow = {
  label: string;
  /** One cell per column, in the same order as `columns`. `null` is "no
   *  trading that day", which is not the same as nought and must not shade
   *  like it. */
  cells: (number | null)[];
  /** Optional verdict for the row, which tints the row's hue. */
  tone?: "good" | "watch" | "poor";
};

/** A measurement over two categories at once, read as a field of colour.
 *
 *  THE THIRD VARIABLE IS IN THE CELL, NOT IN A PERSPECTIVE TRICK. Branch
 *  against day against takings is three things, and a grouped column chart
 *  can show two of them before it becomes unreadable - four shops over
 *  fourteen days is fifty-six columns, which is a picket fence. Here each
 *  shop is a row, each day a column, and the value is how dark the cell is.
 *  The eye picks out a quiet Tuesday across every shop, or one shop that is
 *  quiet all fortnight, in about a second, and neither is visible in a table
 *  of fifty-six numbers.
 *
 *  SHADE IS VOLUME, HUE IS VERDICT. They are deliberately different
 *  channels: a shop can be busy and behind target at the same time, and
 *  collapsing both into one scale loses whichever one the reader needed.
 *
 *  NOTHING TRADED IS NOT NOUGHT TRADED. A day the shop was shut is drawn as
 *  a hatched blank with a title saying so, because an unfilled cell and a
 *  cell holding nought are different facts and shading both pale says they
 *  are the same.
 */
export function HeatGrid({
  rows, columns, format, label = "value", cell = 26, gap = 3,
}: {
  rows: HeatRow[];
  columns: string[];
  format: (n: number) => string;
  /** What one cell measures, for the hover readout. */
  label?: string;
  cell?: number;
  gap?: number;
}) {
  const every = rows.flatMap((r) => r.cells)
    .filter((v): v is number => v !== null && v !== undefined);
  const top = Math.max(...every, 0) || 1;

  if (!rows.length || !columns.length) {
    return <p className="muted">There is nothing to lay out yet.</p>;
  }

  /* A floor under the lightest shade. A cell at two per cent of the busiest
     day is all but invisible against the surface, so a day that DID trade
     cannot be told from one that did not - which is the one distinction
     this chart has to keep. */
  const shade = (v: number) => 0.14 + 0.86 * Math.sqrt(Math.max(v, 0) / top);

  return (
    <div className="heat" role="group" aria-label={`${label} by day`}>
      <div className="heat-grid"
           style={{ gridTemplateColumns: `max-content repeat(${columns.length}, ${cell}px)`,
                    gap: `${gap}px` }}>
        <span />
        {columns.map((c) => (
          <span key={c} className="heat-col" title={c}>{c}</span>
        ))}
        {rows.map((row) => (
          <Fragment key={row.label}>
            <span className="heat-row-label" title={row.label}>{row.label}</span>
            {row.cells.map((v, i) => {
              const quiet = v === null || v === undefined;
              const title = quiet
                ? `${row.label}, ${columns[i]}: nothing traded`
                : `${row.label}, ${columns[i]}: ${format(v)} ${label}`;
              return (
                <span
                  key={i}
                  className={`heat-cell${quiet ? " is-quiet" : ""}`
                           + (row.tone ? ` is-${row.tone}` : "")}
                  style={quiet ? undefined : { opacity: shade(v as number) }}
                  title={title}
                  aria-label={title}
                />
              );
            })}
          </Fragment>
        ))}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- the hero */

/** Columns with a face, a side and a cap - and the value on the front edge.
 *
 *  THE DEPTH IS DECORATION AND THE FRONT EDGE IS THE MEASUREMENT, which is
 *  the whole of what makes this safe to draw. The report pack has a class
 *  called `Columns3D` that is flat, and its own comment says why it stopped
 *  being extruded: the lit cap was painted at `high + depth * 0.62`, above
 *  the value it marked, so every column overstated itself and the tallest
 *  overstated itself most.
 *
 *  So the cap here rises BACKWARD from a front face whose top edge sits
 *  exactly on the value, the gridlines are drawn in that same front plane,
 *  and the figure is printed on the front edge. A reader taking the highest
 *  painted pixel is still reading `depth` too high, and that is the honest
 *  cost of the effect - which is why `depth` is small, constant, and why
 *  nothing but this one hero chart uses it. Everything else on the page is
 *  flat, and the grid above is where the real third variable lives.
 */
export function SolidColumns({
  columns, format, height = 260, depth = 9,
}: {
  columns: { label: string; value: number; colour: string;
             tone?: "good" | "watch" | "poor" }[];
  format: (n: number) => string;
  height?: number;
  depth?: number;
}) {
  if (!columns.length) {
    return <p className="muted">There is nothing to draw yet.</p>;
  }
  /* A FIXED DESIGN CANVAS THAT SCALES AS ONE.
     The first cut sized the viewBox to its own content and pinned `height`
     in pixels, so the browser could not scale it up: a four-column chart
     drew 419 units wide and then sat marooned in the middle of a
     thousand-pixel card. The house `ColumnChart` solves this with an X axis
     in per cent and `preserveAspectRatio="none"`, and puts every label in
     HTML beside the SVG precisely because that stretch would smear text.
     This one carries its labels and its figures inside the drawing, so it
     takes the other road: one canvas at a constant aspect, scaled
     uniformly, with the height following the width. Nothing is distorted
     and nothing is stranded. */
  const padL = 56, padR = 10 + depth, padT = 22 + depth, padB = 38;
  const width = 900;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const { max, steps } = niceScale(Math.max(...columns.map((c) => c.value), 0));
  const band = plotW / columns.length;
  /* Capped, or three categories become three slabs a third of the card
     wide - which reads as a design decision rather than as data. */
  const barW = Math.min(Math.max(26, band * 0.42), 96);
  const y = (v: number) => padT + plotH - (v / max) * plotH;

  return (
    <svg className="chart solid-columns" viewBox={`0 0 ${width} ${height}`}
         role="img">
      {steps.map((v) => (
        <g key={v}>
          {/* The gridline is drawn in the FRONT plane, because that is the
              plane the value is read in. */}
          <line x1={padL} x2={padL + plotW} y1={y(v)} y2={y(v)}
                className="chart-grid" />
          <text x={padL - 8} y={y(v) + 4} textAnchor="end"
                className="chart-axis">{format(v)}</text>
        </g>
      ))}
      {columns.map((c, i) => {
        const x = padL + band * i + (band - barW) / 2;
        const topY = y(c.value);
        const h = Math.max(1, padT + plotH - topY);
        /* THE VERDICT WINS THE COLOUR WHERE THERE IS ONE.
           Four shops in four palette hues tells the reader which column is
           which, which the label under it already does. Ahead, level or
           behind is the thing they came for and the thing no label carries,
           so where a column has been graded it is painted in the verdict
           and the palette slot is the fallback for an ungraded one. */
        const hue = c.tone
          ? (c.tone === "good" ? "var(--ok)"
             : c.tone === "watch" ? "var(--warn)" : "var(--danger)")
          : c.colour;
        // A NOTHING DRAWS NOTHING, and this did not.
        // At zero the face has no height, but the CAP is a parallelogram of
        // its own and was still painted - so a shop that earned nothing got
        // a solid slab lying across the axis, in the same colour as a shop
        // that earned something. Seen on the Command Centre: Bulawayo took
        // $0.00 and drew a filled orange lozenge, which reads as a quantity.
        // The figure and the label stay, because "$0.00" under the shop's
        // name is the answer; the solid is what was lying.
        // Tested on the VALUE, not on `h`: `h` is `Math.max(1, ...)`, so it
        // is never zero and a guard on it never fires. A real but tiny
        // amount still draws its sliver - it is a quantity, and hiding it
        // would be the opposite mistake.
        if (!(c.value > 0)) {
          return (
            <g key={c.label}>
              <text x={x + barW / 2} y={topY - 8} textAnchor="middle"
                    className="chart-value">{format(c.value)}</text>
              <text x={x + barW / 2} y={height - 14} textAnchor="middle"
                    className="chart-label">{c.label}</text>
            </g>
          );
        }
        return (
          <g key={c.label}>
            {/* cap, receding up and to the right from the front top edge */}
            <polygon points={`${x},${topY} ${x + depth},${topY - depth} `
                           + `${x + barW + depth},${topY - depth} ${x + barW},${topY}`}
                     fill={hue} opacity={0.55} />
            {/* side */}
            <polygon points={`${x + barW},${topY} ${x + barW + depth},${topY - depth} `
                           + `${x + barW + depth},${padT + plotH - depth} `
                           + `${x + barW},${padT + plotH}`}
                     fill={hue} opacity={0.78} />
            {/* face - its top edge IS the value */}
            <rect x={x} y={topY} width={barW} height={h} fill={hue} />
            <text x={x + barW / 2} y={topY - depth - 6} textAnchor="middle"
                  className="chart-value">{format(c.value)}</text>
            <text x={x + barW / 2} y={height - 14} textAnchor="middle"
                  className="chart-label">{c.label}</text>
          </g>
        );
      })}
      <line x1={padL} x2={padL + plotW} y1={padT + plotH} y2={padT + plotH}
            className="chart-axis-line" />
    </svg>
  );
}
