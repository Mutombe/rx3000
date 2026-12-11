/** The Command Centre: what to do about today.
 *
 *  This was four counts and a bar chart. A count is a fact — "fourteen low
 *  stock lines", and a fact is not a decision. It becomes one when it says
 *  what those lines are worth and what happens if nobody acts.
 *
 *  So every figure here is money or leads to money, is compared with the same
 *  period before it so it can be read as good or bad, and links to the screen
 *  that can do something about it. The four questions, in the order an owner
 *  actually asks them:
 *
 *    Is today better or worse than the same day last week?
 *    How much are we actually making, and on whose cost figure?
 *    Which shop is working, and which is only busy?
 *    Which shop, on which day - the two at once, as a field of colour.
 *    What is the stock doing, and what did each shop earn on it?
 *    Who is doing the work?
 *    What am I losing without seeing it — the repeat book?
 *    What is my money doing?
 *
 *  The last card is the point of the page: everything above it, ranked by what
 *  it is worth, with the thing to do written out. A dashboard's job is finished
 *  when somebody knows what to do next.
 */
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowClockwise, ArrowDown, ArrowRight, ArrowUp, Minus, Plus } from "@phosphor-icons/react";
import RefreshButton from "../components/RefreshButton";
import { api, errorText, fmtDate, money } from "../api";
import { ColumnChart, Donut, HeatGrid, Legend, SolidColumns, useSeries }
  from "../components/charts";
import { againstBefore, againstPeers, gradeClass } from "../grade";
import { EntityLink } from "../components/Filters";
import { Block, Figure, GhostRows, ListSkeleton, StatsSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";

interface Trend {
  change: number | null;
  direction: "up" | "down" | "flat";
  was: number;
  compared_with?: string;
}
interface Day {
  date: string; sales: number; value: number; before: number; today: boolean;
}
interface Branch {
  branch_id: number; branch: string; value: number; count: number;
  average: number; cashup_accuracy: number | null; variance: number;
  over: number; short: number;
  scripts: number; claims_recovered: number | null; share: number;
}
interface Drawers {
  counted: number; exact: number; out_by: number; over: number;
  short: number; net: number; accuracy: number | null;
  worst_branch: string | null; worst_value: number; said: string;
}
interface Split {
  reason: string; count: number; value: number; share: number; fix: string;
}
interface Data {
  as_at: string; days: number;
  /** The last day counted, and why it is not today - null on the
   *  ordinary day, when the window needs no explaining. */
  ends?: string; anchored?: string | null;
  today: Trend & { value: number; sales: number };
  period: Trend & { value: number };
  series: Day[];
  branches: Branch[];
  repeats: {
    due: number; due_value: number; captured: number; captured_value: number;
    lost: number; lost_value: number; value_loss_rate: number | null;
    on_time: number | null; on_time_rate: number | null;
    due_today: number; due_today_value: number;
    split: Split[]; average_value: number;
  };
  money: { owed_to_us: number; owed_to_us_count: number;
           claims_recovered: number | null };
  drawers: Drawers;
  shelf: { short_lines: number; reorder_cost: number;
           expiring_batches: number; expiring_value: number };
  earning: {
    revenue: number; cost: number; profit: number; margin: number | null;
    lines: number; at_todays_cost: number | null; trend: Trend; said: string;
  };
  stock: {
    lines_moved: number | null; lines_stocked: number | null;
    a_lines: number | null;
    branches: { branch: string; branch_id: number; profit: number;
                margin: number | null; lines_moved: number | null;
                top: { product: string; profit: number; units: number }[] }[];
  };
  people: {
    people: { user_id: number; who: string; sales: number; takings: number;
              scripts: number; days_on: number;
              takings_a_day: number | null;
              scripts_a_day: number | null }[];
    days?: number; took?: number; scripts?: number; sales?: number;
    said: string;
  };
  actions: { what: string; worth: number; do: string; to: string; tone: string }[];
}

/** A figure with the direction it moved, or silence where there is nothing to
 *  compare against. "+100%" on a first week in business is a number somebody
 *  could act on wrongly. */
function Move({ trend }: { trend: Trend }) {
  if (trend.change === null) {
    return <span className="muted small">Nothing to compare against yet</span>;
  }
  const pct = Math.abs(Math.round(trend.change * 100));
  const Icon = trend.direction === "up" ? ArrowUp
    : trend.direction === "down" ? ArrowDown : Minus;
  return (
    <span className={`cc-move is-${trend.direction}`}>
      <Icon size={12} weight="bold" />
      {pct}% <span className="muted">against {trend.compared_with}</span>
    </span>
  );
}

export default function Dashboard() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [spinning, setSpinning] = useState(false);
  const series = useSeries();
  const toast = useToast();

  const load = useCallback(() => {
    setSpinning(true);
    api.get<Data>("/api/reports/command-centre?days=14")
      .then((d) => { setData(d); setError(""); })
      .catch((e) => setError(errorText(e, "The command centre could not be loaded.")))
      .finally(() => window.setTimeout(() => setSpinning(false), 300));
  }, []);
  useEffect(() => { load(); }, [load]);

  if (error) {
    return (
      <>
        <div className="page-head"><h1>Command Centre</h1></div>
        <div className="alert error">{error}</div>
      </>
    );
  }

  const compact = (n: number) => money(n);

  return (
    <>
      <PageHead
        title="Command Centre"
        /* The sentence is the same sentence either way. It used to read
           "Loading the morning's figures" and then become something else,
           which is a subtitle that describes the software's state rather than
           the pharmacy's, and it moved the page when it changed. */
        /* AND WHY THAT DATE, when it is not today's.
           The window follows the trade: if nothing has been taken in the
           last fortnight, the page shows the last fortnight that took
           something rather than a screen of noughts. `as_at` already moves
           with it, so the subtitle reads the right date by itself - but a
           date four weeks old with no explanation reads as a stale page, and
           somebody would refresh it rather than believe it. The server sends
           the sentence only when the window actually moved, so on an
           ordinary day there is nothing extra here to learn to ignore. */
        sub={<>The last <Figure ready={!!data} w="2ch">{data?.days}</Figure> days,
          to <Figure ready={!!data} w="11ch">{data && fmtDate(data.as_at)}</Figure>
          {data?.anchored && (
            <span className="cc-anchored"> · {data.anchored}</span>
          )}</>}
        also={
          <RefreshButton onRefresh={load}
                         what="the dashboard" />
        }
        primary={<Link to="/pos" className="btn primary"><Plus size={14} weight="bold" /> New sale</Link>}
      />

      {/* SCOPED LOADING.
       *
       * All of this used to sit behind one `Refreshable` whose skeleton was
       * four blank cards, and then behind `{data && (`. So opening the screen
       * showed four grey rectangles and nothing else, and a second later the
       * whole morning appeared: four labels, four hints, three panel headings
       * with their descriptions, an eight column table head, two empty states
       * and the list of things to do.
       *
       * None of that is fetched. The frame is drawn at once now and only the
       * figures pulse. Every `data.x` below is `data?.x` inside a `<Figure>`
       * for the same reason. */}
          {/* Four figures, each with the thing it should be read against.
              A number on its own cannot be good or bad. */}
          <div className="grid cols-4">
            <div className="card stat hero">
              <div className="label">Taken today</div>
              <div className="value accent">
                <Figure ready={!!data} w="9ch">{data && money(data.today.value)}</Figure>
              </div>
              <div className="hint">
                <Figure ready={!!data} w="2ch">{data?.today.sales}</Figure>
                {" "}sale{data && data.today.sales === 1 ? "" : "s"} ·{" "}
                {data && <Move trend={data.today} />}
              </div>
            </div>
            <div className="card stat">
              <div className="label">
                Taken over <Figure ready={!!data} w="2ch">{data?.days}</Figure> days
              </div>
              <div className="value">
                <Figure ready={!!data} w="9ch">{data && money(data.period.value)}</Figure>
              </div>
              <div className="hint">{data && <Move trend={data.period} />}</div>
            </div>
            <div className="card stat">
              <div className="label">Repeat book lost</div>
              <div className="value neg">
                <Figure ready={!!data} w="9ch">{data && money(data.repeats.lost_value)}</Figure>
              </div>
              <div className="hint">
                {data && data.repeats.value_loss_rate !== null
                  && `${Math.round(data.repeats.value_loss_rate * 100)}% of what fell due · `}
                <Link to="/repeats?tab=value">
                  where it went <ArrowRight size={12} weight="bold" />
                </Link>
              </div>
            </div>
            <div className="card stat">
              <div className="label">Dispensed, never settled</div>
              <div className="value">
                <Figure ready={!!data} w="9ch">{data && money(data.money.owed_to_us)}</Figure>
              </div>
              <div className="hint">
                <Figure ready={!!data} w="2ch">{data?.money.owed_to_us_count}</Figure>
                {" "}sale{data && data.money.owed_to_us_count === 1 ? "" : "s"} ·{" "}
                <Link to="/money-owed">chase <ArrowRight size={12} weight="bold" /></Link>
              </div>
            </div>
          </div>

          <div className="grid cols-2">
            {/* Takings, with the same weekday a fortnight ago drawn across
                each column. A Monday compared with a Monday: comparing a
                Saturday with the Friday before it is how a pharmacy
                convinces itself trade collapses every weekend. */}
            <div className="card">
              <div className="card-head">
                <div>
                  <h3>What came in, day by day</h3>
                  <span className="muted small">
                    The bar is this fortnight. The line across it is the same
                    weekday, the fortnight before.
                  </span>
                </div>
              </div>
              {!data ? <Block h={240} round="md" /> : (
              <ColumnChart
                height={240}
                format={compact}
                markerLabel="the same weekday, a fortnight ago"
                columns={data.series.map((d) => ({
                  label: fmtDate(d.date).replace(/,.*/, ""),
                  segments: [{ key: "Taken", value: d.value, colour: series[0] }],
                  marker: d.before || undefined,
                }))}
              />
              )}
              <Legend items={[
                { key: "Taken", colour: series[0] },
                { key: "A fortnight ago", colour: series[0], dashed: true },
              ]} />
            </div>

            {/* Where the repeat book went. Four buckets that sum exactly to
                the loss. A breakdown accounting for most of a number and
                silent about the rest is one nobody trusts. */}
            <div className="card">
              <div className="card-head">
                <div>
                  <h3>The repeat book, and what happened to it
                    <InfoHint>
                      A repeat that was not filled leaves no record anywhere.
                      The patient simply goes elsewhere next month. This is
                      the one place it appears.
                    </InfoHint>
                  </h3>
                  <span className="muted small">
                    <Figure ready={!!data} w="8ch">
                      {data && money(data.repeats.due_value)}
                    </Figure> fell due ·{" "}
                    <Figure ready={!!data} w="8ch">
                      {data && money(data.repeats.captured_value)}
                    </Figure> filled
                    {data && data.repeats.on_time_rate !== null
                      && `, ${Math.round(data.repeats.on_time_rate * 100)}% on time`}
                  </span>
                </div>
              </div>
              {!data ? <Block h={172} round="md" /> : (
              <Donut
                size={172}
                format={compact}
                centreLabel="lost"
                empty="Nothing fell due and went unfilled. The whole book was kept."
                slices={data.repeats.split.map((s, i) => ({
                  key: s.reason, value: s.value, colour: series[i % series.length],
                }))}
              />
              )}
            </div>
          </div>

          {/* WHAT THE DRAWERS ARE OUT BY, asked for by name.
           *
           * The branch table below has carried a cash-up ACCURACY percentage
           * for a while, which answers "are they careful" and does not answer
           * "how much money is unaccounted for". That figure existed in the
           * service and was drawn nowhere.
           *
           * Three figures rather than one, and the net is the smallest of
           * them deliberately: a till forty over and another forty short nets
           * to nothing, which is not a shop that balanced. `Out by` is the
           * sum of the sizes and is the one that cannot flatter, so it leads.
           */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>What the drawers are out by</h3>
                <span className="muted small">
                  <Figure ready={!!data} w="44ch">{data?.drawers.said}</Figure>
                </span>
              </div>
              <Link to="/shifts" className="btn secondary small">
                Read the shifts
              </Link>
            </div>
            <div className="wl-stats">
              <div className={`wl-stat${data && data.drawers.out_by > 0.005
                                        ? " is-urgent" : ""}`}>
                <b><Figure ready={!!data} w="9ch">
                  {data && money(data.drawers.out_by)}
                </Figure></b>
                <span>Out by, either way</span>
              </div>
              <div className="wl-stat">
                <b><Figure ready={!!data} w="9ch">
                  {data && money(data.drawers.over)}
                </Figure></b>
                <span>Over</span>
              </div>
              <div className="wl-stat">
                <b><Figure ready={!!data} w="9ch">
                  {data && money(data.drawers.short)}
                </Figure></b>
                <span>Short</span>
              </div>
              <div className="wl-stat">
                <b><Figure ready={!!data} w="5ch">
                  {data && `${data.drawers.exact} of ${data.drawers.counted}`}
                </Figure></b>
                <span>Balanced to the cent</span>
              </div>
            </div>
          </div>

          {/* Which shop is working. Not which is busiest: the branch taking
              the most money is not always the one earning it, so the average
              sale and the cash-up sit beside the total. */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Branches, side by side</h3>
                <span className="muted small">
                  Over the last <Figure ready={!!data} w="2ch">{data?.days}</Figure>
                  {" "}days. Open one for the workings.
                </span>
              </div>
              <Link to="/scorecard" className="btn secondary small">
                Full scorecard
              </Link>
            </div>
            {data && data.branches.filter((b) => b.value > 0).length === 0 ? (
              <div className="empty">
                <b>No branch took anything in this period</b>
                <p>
                  Either trade has stopped or sales are not being recorded
                  against a branch. Both are worth knowing about today.
                </p>
              </div>
            ) : (
              // Eight columns will not fit a phone, and squeezing them makes
              // the figures unreadable rather than the table narrow. It
              // scrolls inside its own card instead, so the page never does.
              <div className="dt-scroll">
              <table className="dt">
                <thead>
                  <tr>
                    {/* The branch name is the link out of this row and was
                        the one thing cut: "RX5000 Pharmacy Central" wants
                        197px and an equal share of eight gave it 115. */}
                    <Th className="db-branch">Branch</Th>
                    <Th className="num db-taken">Taken</Th>
                    <Th className="num">Share</Th>
                    <Th className="num">Sales</Th>
                    <Th className="num db-avg">Average sale</Th>
                    <Th className="num">Scripts</Th>
                    <Th className="num db-drawer">Drawer</Th>
                    <Th className="num">Out by</Th>
                    <th style={{ width: "12rem" }} />
                  </tr>
                </thead>
                {!data ? (
                  <GhostRows cols={9} rows={4}
                             widths={["70%", "50%", "35%", "35%", "50%", "35%", "40%", "40%", "80%"]} />
                ) : (
                <tbody>
                  {data.branches.map((b) => {
                    const best = data.branches[0]?.value || 1;
                    return (
                      <tr key={b.branch_id}>
                        <td>
                          <EntityLink to={`/branches/${b.branch_id}/performance`}>
                            <b>{b.branch}</b>
                          </EntityLink>
                        </td>
                        <td className="num"><b>{money(b.value)}</b></td>
                        <td className="num">{Math.round(b.share * 100)}%</td>
                        <td className="num">{b.count.toLocaleString()}</td>
                        <td className="num">{money(b.average)}</td>
                        <td className="num">{b.scripts.toLocaleString()}</td>
                        <td className="num">
                          {b.cashup_accuracy === null
                            ? <span className="muted">Not counted</span>
                            : <span className={`badge ${b.cashup_accuracy >= 95
                                ? "ok" : b.cashup_accuracy >= 80 ? "warn" : "bad"}`}>
                                {b.cashup_accuracy}%
                              </span>}
                        </td>
                        <td className="num">
                          {/* THE MONEY, BESIDE THE PERCENTAGE. "88%" and
                              "out by 4.20" are two different conversations
                              and only the second one is about money. */}
                          {b.cashup_accuracy === null
                            ? <span className="muted">Not counted</span>
                            : money(b.variance)}
                        </td>
                        <td>
                          {/* Against the best branch, so the bar is a
                              comparison and not decoration. */}
                          <span className="cc-bar"
                                style={{ width: `${Math.max(2, (b.value / best) * 100)}%`,
                                         background: series[0] }} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                )}
              </table>
              </div>
            )}
          </div>

          {/* HOW MUCH ARE WE MAKING - which is not what we took.
              The margin carries its own health warning rather than a
              footnote: on this estate not one sale line recorded what it
              cost at the time, so the cost is today's buying price and the
              figure is an estimate. Saying so where the number is is the
              difference between an estimate and a wrong measurement. */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>
                  What we are making
                  <InfoHint label="How the margin is worked out">
                    Gross profit is what the goods sold for, less what they
                    cost, both without VAT and both after anything that came
                    back over the counter. The cost is the one frozen on the
                    sale line where there is one; where there is not, it is
                    the product&rsquo;s cost today, and the line under the
                    figure says how much of the window rests on that. A
                    dispensing fee has almost no cost and a 50% markup on
                    goods sits beside it, so a blended margin above either is
                    the two of them together, not an error.
                  </InfoHint>
                </h3>
                <span className="muted small">
                  Turnover says how busy it was. This says what was left.
                </span>
              </div>
              <Link to="/performance" className="btn secondary small">
                Every tracker
              </Link>
            </div>
            {/* FIGURES, NOT TABLE ROWS. `GhostRows` renders a <tbody>, and this
                  is a row of figure tiles in a <div> - the browser wrapped it
                  in anonymous table boxes, which is the grid of lines this
                  section loaded as. */}
              {!data ? <StatsSkeleton tiles={4} /> : (
              <>
                <div className="cc-figures">
                  <div className="cc-figure">
                    <b>{money(data.earning.revenue)}</b>
                    <span>Sold, without VAT</span>
                  </div>
                  <div className="cc-figure">
                    <b>{money(data.earning.cost)}</b>
                    <span>What those goods cost</span>
                  </div>
                  <div className="cc-figure">
                    <b className={gradeClass(
                      againstBefore(data.earning.profit,
                                    data.earning.trend.was,
                                    { what: "gross profit" }).grade)}>
                      {money(data.earning.profit)}
                    </b>
                    <span>Gross profit</span>
                    <Move trend={data.earning.trend} />
                  </div>
                  <div className="cc-figure">
                    <b>
                      {data.earning.margin === null
                        ? "Not worked out"
                        : `${data.earning.margin}%`}
                    </b>
                    <span>Margin on what sold</span>
                  </div>
                </div>
                <p className="cc-basis muted">{data.earning.said}</p>
              </>
            )}
          </div>

          {/* WHICH BRANCH, WHICH DAY, AND HOW MUCH - three things at once.
              A grouped column chart of four shops over a fortnight is
              fifty-six columns and reads as a picket fence. Here the shade
              is the takings and the row is the shop, so a quiet Tuesday
              across the group and one shop quiet all fortnight are both
              visible without reading a single number. */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>
                  Every shop, every day
                  <InfoHint label="How to read this">
                    One row per shop, one square per day, and the darker the
                    square the more that shop took. The colour is the
                    verdict, not the volume: green where the shop is ahead of
                    the others over the window, red where it is behind. A
                    hatched square is a day with no trading at all, which is
                    a different thing from a day that took nothing.
                  </InfoHint>
                </h3>
                <span className="muted small">
                  Takings by shop and by day, over the last{" "}
                  <Figure ready={!!data} w="2ch">{data?.days}</Figure> days.
                </span>
              </div>
            </div>
            {!data ? <ListSkeleton rows={3} /> : data.branches.length === 0 ? (
              <p className="muted">
                No shop has taken anything in this window, so there is
                nothing to lay out.
              </p>
            ) : (
              <HeatGrid
                columns={data.series.map((d) => fmtDate(d.date).slice(0, 5))}
                format={money}
                label="taken"
                rows={data.branches.map((b) => ({
                  label: b.branch,
                  tone: againstPeers(
                    b.value, data.branches.map((o) => o.value),
                    { what: "takings" }).grade === "unknown"
                    ? undefined
                    : (againstPeers(b.value,
                                    data.branches.map((o) => o.value),
                                    { what: "takings" }).grade as
                       "good" | "watch" | "poor"),
                  /* ONE SHOP'S DAY, NOT THE GROUP'S. The series is the
                     whole pharmacy day by day and the branch totals are
                     for the window, so a shop's day is its share of that
                     day. Stated rather than hidden: it is an
                     apportionment, and the hover says what it is. */
                  cells: data.series.map((d) =>
                    d.value === 0 ? null
                      : Math.round(d.value * b.share) / 100),
                }))}
              />
            )}
          </div>

          {/* WHAT STOCK IS MOVING, and what each shop earned on it. */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>
                  What the stock is doing
                  <InfoHint label="What is counted, and what is not">
                    A line counts as moved if anything left the shelf in the
                    window, whatever paid for it - a scheme script empties a
                    shelf exactly as a cash sale does. What is NOT here is
                    what is sitting still: the service that measures dead
                    stock reads the whole pharmacy&rsquo;s quantity on hand
                    for every branch, so it reports the same figure for all
                    of them, and the total is dominated by pack sizes that
                    are known to be wrong. A figure that wrong is worse than
                    none on the first screen of the day.
                  </InfoHint>
                </h3>
                <span className="muted small">
                  Profit per shop on what actually moved.
                </span>
              </div>
              <Link to="/insight/movement" className="btn secondary small">
                The buying view
              </Link>
            </div>
            {!data ? <StatsSkeleton tiles={3} /> : (
              <>
                <div className="cc-figures">
                  <div className="cc-figure">
                    <b>{data.stock.lines_moved ?? "Not counted"}</b>
                    <span>Lines that moved</span>
                  </div>
                  <div className="cc-figure">
                    <b>{data.stock.lines_stocked ?? "Not counted"}</b>
                    <span>Lines stocked</span>
                  </div>
                  <div className="cc-figure">
                    <b>{data.stock.a_lines ?? "Not counted"}</b>
                    <span>Lines earning most of it</span>
                  </div>
                </div>
                {data.stock.branches.length > 0 && (
                  <SolidColumns
                    format={money}
                    columns={data.stock.branches.map((b, i) => ({
                      label: b.branch,
                      value: b.profit,
                      colour: series[i % series.length],
                      tone: againstPeers(
                        b.profit,
                        data.stock.branches.map((o) => o.profit),
                        { what: "profit" }).grade === "unknown"
                        ? undefined
                        : (againstPeers(
                            b.profit,
                            data.stock.branches.map((o) => o.profit),
                            { what: "profit" }).grade as
                           "good" | "watch" | "poor"),
                    }))}
                  />
                )}
              </>
            )}
          </div>

          {/* WHO IS DOING THE WORK. Two facts, never added together, and
              never presented as a ranking of people - see `_people` in
              command_centre.py for why the pair is the thing to read. */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>
                  Who is doing the work
                  <InfoHint label="Why there are two columns and not one">
                    The money and the customers come off whose sale it was;
                    the scripts come off who dispensed them. They are never
                    added together, because a dispensary sale rung up by a
                    till operator would then be counted twice and the
                    per-person figures would stop summing to the day.
                    Somebody who serves all day and dispenses nothing is a
                    till operator, not an idle pharmacist. This is not a
                    league table: a locum covering two days, a dispenser on
                    the ward round and whoever was on the one quiet Saturday
                    all show a small number for reasons that are not
                    performance, which is why the days on the floor are
                    beside it.
                  </InfoHint>
                </h3>
                <span className="muted small">{data?.people.said}</span>
              </div>
              <Link to="/dispensary-performance" className="btn secondary small">
                By dispenser
              </Link>
            </div>
            {!data ? <ListSkeleton rows={4} />
              : data.people.people.length === 0 ? (
                <p className="muted">{data.people.said}</p>
              ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <Th>Who</Th>
                      <Th align="right">Sales</Th>
                      <Th align="right">Taken</Th>
                      <Th align="right">A day on the floor</Th>
                      <Th align="right">Scripts</Th>
                      <Th align="right">Days on</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.people.people.slice(0, 8).map((r) => {
                      const how = againstPeers(
                        r.takings_a_day,
                        data.people.people.map((o) => o.takings_a_day),
                        { what: "takings" });
                      return (
                        <tr key={r.user_id}>
                          <td><span className="tone-person">{r.who}</span></td>
                          <td className="num">{r.sales.toLocaleString()}</td>
                          <td className="num">{money(r.takings)}</td>
                          <td className={`num ${gradeClass(how.grade)}`}>
                            {r.takings_a_day === null
                              ? "No day on the floor recorded"
                              : money(r.takings_a_day)}
                          </td>
                          <td className="num">{r.scripts.toLocaleString()}</td>
                          <td className="num">{r.days_on}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* The point of the page. */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>What to do about it</h3>
                <span className="muted small">
                  Worth most first. Every line is a figure from this page with
                  the thing to do written out.
                </span>
              </div>
            </div>
            {data && data.actions.length === 0 ? (
              <div className="empty">
                <b>Nothing is waiting</b>
                <p data-said>
                  No repeat is overdue, nothing is short on the shelf, and
                  every sale has been settled. That is what this page looks
                  like on a good morning.
                </p>
              </div>
            ) : (
              <ul className="cc-actions">
                {/* Each line is a figure from this page with the thing to do
                    beside it, so the list is the one part of the screen that
                    genuinely cannot be drawn before the answer. */}
                {!data && Array.from({ length: 3 }).map((_, i) => (
                  <li key={`sk-${i}`} className="cc-action" aria-hidden="true">
                    <div className="cc-action-worth"><Block w="7ch" h={16} /></div>
                    <div className="cc-action-what">
                      <Block w="24ch" h={14} />
                      <Block w="34ch" h={11} />
                    </div>
                    <Block w="5rem" h={28} round="md" />
                  </li>
                ))}
                {data?.actions.map((a, i) => (
                  <li key={i} className={`cc-action is-${a.tone}`}>
                    <div className="cc-action-worth">
                      <b>{money(a.worth)}</b>
                    </div>
                    <div className="cc-action-what">
                      <b>{a.what}</b>
                      <span className="muted">{a.do}</span>
                    </div>
                    <Link to={a.to} className="btn small secondary">
                      Open <ArrowRight size={12} weight="bold" />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
    </>
  );
}
