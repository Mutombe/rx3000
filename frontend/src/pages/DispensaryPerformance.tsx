/** The dispensary's month, graded, drawn and read back in words.
 *
 *  WHERE THIS CAME FROM
 *
 *  A workbook Care Xpress keep by hand: four sheets, rebuilt every month from
 *  a pile of daily exports. A Data sheet of one row per period, a Monthly
 *  Trend sheet dividing everything by calendar days, a Dispensary Revenue
 *  Centre sheet putting three monthly averages above the current month's
 *  individual days, and a Summary sheet with five written findings. This is
 *  those four sheets, computed rather than typed.
 *
 *  WHY IT IS ONE SCREEN AND NOT SEVEN REPORTS
 *
 *  The reason the workbook exists is that its reader needs the day, the month
 *  and the three months before it in one view: a Tuesday taking 420 is good or
 *  bad depending entirely on what a Tuesday normally takes. Split across seven
 *  catalogue entries that comparison is a person's job again, which is the
 *  work this is meant to remove.
 *
 *  WHAT IT WILL NOT DO
 *
 *  Draw a nought where there is no measurement. A day that did not trade has
 *  no margin, a month imported from the old till system has no dispensary
 *  split, and a claim in ZWG does not add to one in USD. Each of those is said
 *  in words where the figure would have gone. See
 *  `services/dispensary_performance`, which withholds them rather than
 *  rounding them to zero on the way out.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ArrowClockwise, Target } from "@phosphor-icons/react";
import { api, errorText, fmtDate, money } from "../api";
import DateField from "../components/DateField";
import ExportButton from "../components/ExportButton";
import PageHead from "../components/PageHead";
import TheDaysWork from "../components/TheDaysWork";
import InfoHint from "../components/InfoHint";
import Select from "../components/Select";
import { Block, Figure } from "../components/Skeleton";
import { ColumnChart, Donut, Legend, LineChart, useSeries } from "../components/charts";
import { rateTone } from "../tone";
import { useToast } from "../components/Toast";

type Claimed = Record<string, number>;

type Day = {
  day: string; weekday: string;
  dispensary: number; dispensary_cost: number; pos: number; pos_cost: number;
  turnover: number; cost: number; gross_profit: number;
  gp_pct: number | null; rx_gp_pct: number | null; pos_gp_pct: number | null;
  value_per_script: number | null; dispensary_share: number | null;
  scripts: number; lines: number; pos_transactions: number;
  purchases: number; receipts: number; ibt_value: number; ibts: number;
  claims: number; claimed: Claimed; levies: number;
  split_known: boolean; linked_lines: number; sale_lines: number;
};

type Period = Day & {
  month: string; label: string; days: number; traded: number;
  partial: boolean; levies_recorded: boolean;
  per_day: Record<string, number> & { claimed?: Claimed };
};

type Grade = {
  key: string; label: string; kind: "money" | "percent" | "number";
  actual: number | null; target: number | null; pct?: number | null;
  ceiling: boolean; status: "ok" | "below" | "over" | "unknown" | "untargeted";
  said: string; hint: string;
};

type Dispenser = {
  id: number | null; name: string; days: number; scripts: number;
  items: number; gross: number; profit: number;
  scripts_per_day: number | null; items_per_script: number | null;
  gross_per_script: number | null; margin: number | null; share: number | null;
};

type Centre = {
  split_known: boolean; period: string; day: string;
  dispensary: number | null; scripts: number | null;
  value_per_script: number | null; rx_gp_pct: number | null;
  levies: number | null; share: number | null; against: number | null;
  traded?: boolean; kind: "average" | "day" | "total";
};

type TargetRow = {
  key: string; label: string; kind: "money" | "percent" | "number";
  value: number; seed: number; hint: string; ceiling?: boolean;
  set_here: boolean;
};

type Performance = {
  month: string; month_label: string; branch_id: number | null;
  days_in_month: number; days_reported: number; days_traded: number;
  latest_day: string; latest: Day | null;
  mtd: Period; mtd_per_day: Record<string, number> & { claimed?: Claimed };
  targets: TargetRow[]; scorecard: Grade[]; month_progress: number | null;
  daily: Day[]; months: Period[]; dispensers: Dispenser[];
  revenue_centre: { rows: Centre[]; compared_with: string;
                    weekday: { days: number; dispensary: number; scripts: number;
                               value_per_script: number | null;
                               against: number | null } | null };
  findings: string[];
};

/** The dispenser panel's own answer: the range it covers, who worked it, and
 *  their rows.
 *
 *  `who` is every dispenser over the range and not everybody on the staff
 *  list, so a name missing from the picker is itself the answer to "did she
 *  dispense anything last week". */
type Team = {
  since: string; until: string; days: number; user_id: number | null;
  /** The hours as the SERVER understood them, not as they were asked for.
   *  Blank means the whole day, which is also what a time it could not read
   *  comes back as - so the panel states what it is actually showing rather
   *  than what somebody typed. */
  from_time?: string; to_time?: string;
  who: { id: number | null; name: string }[];
  rows: Dispenser[]; shown: number; of: number;
};

/** Every hour of the clock, for the two time pickers.
 *
 *  ON THE HOUR AND NOT TO THE MINUTE, deliberately. The question behind "a
 *  time filter" is a shift or a rush - the morning, the afternoon, the late
 *  one - and a manager picking 08:00 does not want to page past 08:01. The
 *  API takes HH:MM and will honour any minute, so nothing is lost by the
 *  picker being the short list.
 *
 *  NOT `<input type="time">`: that is a fourth native widget drawn
 *  differently by Chrome, Firefox and a Windows WebView, which is the whole
 *  reason `DateField` exists. */
const HOURS: { value: string; label: string }[] =
  Array.from({ length: 24 }, (_, h) => {
    const at = `${String(h).padStart(2, "0")}:00`;
    return { value: at, label: at };
  });

/** The last day of a `YYYY-MM`, so the panel has an end to ask for before
 *  the month's own figures have arrived. Day nought of the next month,
 *  which is how you get a month's length without a table of them. */
function lastDayOf(month: string): string {
  const [year, mon] = month.split("-").map(Number);
  if (!year || !mon) return "";
  return new Date(Date.UTC(year, mon, 0)).toISOString().slice(0, 10);
}

/** A percentage, or the reason there is not one.
 *
 *  Never a dash: a margin that was not measured and a margin of nought are
 *  different answers, and the screen has to be able to tell them apart out
 *  loud. See `never-a-dash-for-missing-data`.
 */
function pct(value: number | null | undefined, missing = "Not measured") {
  if (value === null || value === undefined) {
    return <span className="muted">{missing}</span>;
  }
  return <>{value.toFixed(1)}%</>;
}

function num(value: number | null | undefined, places = 1,
             missing = "Not measured") {
  if (value === null || value === undefined) {
    return <span className="muted">{missing}</span>;
  }
  return <>{value.toFixed(places)}</>;
}

function cash(value: number | null | undefined, missing = "Not measured") {
  if (value === null || value === undefined) {
    return <span className="muted">{missing}</span>;
  }
  return <>{money(value)}</>;
}

/** The months offered in the picker: this one and the two years behind it. */
function monthOptions(): { value: string; label: string }[] {
  const out: { value: string; label: string }[] = [];
  const now = new Date();
  for (let back = 0; back < 24; back += 1) {
    const d = new Date(now.getFullYear(), now.getMonth() - back, 1);
    const value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    out.push({ value, label: d.toLocaleString(undefined,
      { month: "long", year: "numeric" }) });
  }
  return out;
}

/** What a scorecard verdict is worth as colour. Red is reserved. */
function gradeTone(g: Grade) {
  if (g.status === "unknown" || g.status === "untargeted") return "muted";
  if (g.status === "over") return "danger";
  if (g.status === "ok") return "ok";
  return rateTone(g.pct ?? null, 100, 25);
}

export default function DispensaryPerformance() {
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState<Performance | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState("");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const series = useSeries();
  const toast = useToast();

  /* WHO DISPENSED IT, OVER WHICH DAYS, AND WHETHER IT IS ONE PERSON.
     Asked for from the counter: "we need a time filter and user[pharmacist
     filter], in the dispensary perfomance page."

     Only the one panel takes them, deliberately. Everything else on this
     screen is a calendar month compared with the three months before it and
     divided by its own calendar days, and a range of eleven days has no
     month to compare against and no per-day division that means anything.
     Every figure in the dispenser table is already per-person, so the range
     belongs there. */
  const [team, setTeam] = useState<Team | null>(null);
  const [teamFailed, setTeamFailed] = useState("");
  /** Null means the range is still following the month above it. It stops
   *  following the moment somebody moves either end, and starts again when
   *  the month is changed - a range left pointing at October while the
   *  screen says November is the kind of disagreement nobody notices. */
  const [range, setRange] = useState<{ from: string; to: string } | null>(null);
  const [who, setWho] = useState("");
  /** The stretch of the clock within each of those days. Both blank is the
   *  whole day, and one on its own is open at the other end - "from 18:00"
   *  being a sensible thing to ask about an evening. */
  const [fromTime, setFromTime] = useState("");
  const [toTime, setToTime] = useState("");

  const month = params.get("month") || "";
  const setMonth = (value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set("month", value); else next.delete("month");
    setParams(next, { replace: true });
    setRange(null);
    setWho("");
    setFromTime("");
    setToTime("");
  };

  const load = useCallback(() => {
    setLoading(true);
    setFailed("");
    const query = month ? `?month=${encodeURIComponent(month)}` : "";
    api.get<Performance>(`/api/reports/dispensary-performance${query}`)
      .then(setData)
      .catch((e) => setFailed(errorText(e, "The month could not be worked out.")))
      .finally(() => setLoading(false));
  }, [month]);

  useEffect(() => { load(); }, [load]);

  /* The days the dispenser panel is asking about. The month's first day to
     the last day it has figures for, until somebody says otherwise. */
  const monthFrom = data ? `${data.month}-01` : "";
  const monthTo = data
    ? (data.latest_day || lastDayOf(data.month)) : "";
  const from = range?.from ?? monthFrom;
  const to = range?.to ?? monthTo;

  useEffect(() => {
    if (!from || !to) return;
    let stale = false;
    setTeamFailed("");
    const query = `since=${encodeURIComponent(from)}`
      + `&until=${encodeURIComponent(to)}`
      + (who ? `&user_id=${encodeURIComponent(who)}` : "")
      + (fromTime ? `&from_time=${encodeURIComponent(fromTime)}` : "")
      + (toTime ? `&to_time=${encodeURIComponent(toTime)}` : "");
    api.get<Team>(`/api/reports/dispensary-performance/dispensers?${query}`)
      .then((a) => { if (!stale) setTeam(a); })
      .catch((e) => {
        if (stale) return;
        // NOT AN EMPTY TABLE. A panel that draws no rows after a failed
        // request says nobody dispensed anything that fortnight, which is
        // a thing somebody would act on.
        setTeam(null);
        setTeamFailed(errorText(e, "Those days could not be worked out."));
      });
    return () => { stale = true; };
  }, [from, to, who, fromTime, toTime]);

  const dispensary = series[0];
  const front = series[1];
  const third = series[2];

  /* ---------------------------------------------------------- the charts */

  const traded = useMemo(
    () => (data?.daily ?? []).filter((d) => d.day <= (data?.latest_day || "")),
    [data]);

  const turnoverColumns = useMemo(() => traded.map((d) => ({
    label: String(Number(d.day.slice(8, 10))),
    segments: d.split_known
      ? [{ key: "Dispensary", value: d.dispensary, colour: dispensary },
         { key: "Front shop", value: d.pos, colour: front }]
      // A DAY THAT CANNOT BE SPLIT IS DRAWN WHOLE rather than as all front
      // shop, which is what the arithmetic would otherwise claim.
      : [{ key: "Turnover (not split)", value: d.turnover, colour: third }],
    marker: data?.targets.find((t) => t.key === "turnover_day")?.value,
  })), [traded, dispensary, front, third, data]);

  const marginPoints = useMemo(() => traded.map((d) => ({
    label: String(Number(d.day.slice(8, 10))),
    values: [d.gp_pct, d.rx_gp_pct, d.pos_gp_pct],
  })), [traded]);

  const scriptColumns = useMemo(() => traded.map((d) => ({
    label: String(Number(d.day.slice(8, 10))),
    segments: [{ key: "Scripts", value: d.scripts, colour: dispensary }],
    marker: data?.targets.find((t) => t.key === "scripts_day")?.value,
  })), [traded, dispensary, data]);

  const buyingColumns = useMemo(() => traded.map((d) => ({
    label: String(Number(d.day.slice(8, 10))),
    segments: [{ key: "Purchases", value: d.purchases, colour: third },
               { key: "Transfers out", value: d.ibt_value, colour: front }],
    marker: data?.targets.find((t) => t.key === "purchases_day")?.value,
  })), [traded, third, front, data]);

  /* --------------------------------------------------------- the targets */

  const openTargets = () => {
    const next: Record<string, string> = {};
    (data?.targets ?? []).forEach((t) => {
      next[t.key] = t.set_here ? String(t.value) : "";
    });
    setDraft(next);
    setEditing(true);
  };

  const saveTargets = () => {
    api.put("/api/reports/dispensary-performance/targets", { targets: draft })
      .then(() => { setEditing(false); toast.ok("The targets are saved."); load(); })
      .catch((e) => toast.error(errorText(e, "The targets could not be saved.")));
  };

  const mtd = data?.mtd;
  const perDay = data?.mtd_per_day;
  const monthTarget = data?.targets.find((t) => t.key === "turnover_month");

  return (
    <>
      <PageHead
        title="Dispensary performance"
        hint={<>The dispensary's own month: what it took a day, over how many
          scripts and at what margin, each day against the one before it and
          each month against the three before that. Figures that were never
          measured are said in words rather than drawn as nought.</>}
        sub={data
          ? <>{data.month_label} · {data.days_traded} day
              {data.days_traded === 1 ? "" : "s"} traded of {data.days_reported}
              {data.latest_day && <> · latest {new Date(data.latest_day)
                .toLocaleDateString(undefined, { weekday: "short", day: "numeric",
                                                 month: "short" })}</>}</>
          : <>Working the month out</>}
        bring={
          <Select value={month || monthOptions()[0].value} onChange={setMonth}
                  options={monthOptions()} ariaLabel="Month" />
        }
        also={
          <>
            {/* TWO FILES, BECAUSE THIS SCREEN IS TWO TABLES. The month read
                day by day is what a bank or a board is sent; who dispensed
                what is an internal question about workload and cover. One
                button offering both as a single sheet would make whoever
                wanted the second delete most of the first. */}
            <ExportButton dataset="dispensary-day" label="The month"
                          params={{ month: month || undefined }}
                          title="Every day of this month as a file" />
            {/* THE FILE IS THE MONTH, AND SAYS SO. The dispenser panel below
                takes its own days and its own person; this does not, and a
                button that silently handed back the whole month after
                somebody had narrowed the table to a fortnight would be a
                spreadsheet nobody could tell was wrong. */}
            <ExportButton dataset="script-by-dispenser" label="By dispenser"
                          params={{ month: month || undefined }}
                          title={"Who dispensed what, as a file. The whole of "
                                 + (data?.month_label || "the month")
                                 + " and everybody - not the days or the "
                                 + "person picked on the panel below."} />
            <button type="button" className="btn secondary" onClick={openTargets}
                    disabled={!data}>
              <Target size={15} weight="bold" /> Targets
            </button>
            <button type="button" className="btn secondary" onClick={load}
                    disabled={loading}>
              <ArrowClockwise size={15} className={loading ? "spin" : ""} />
              Refresh
            </button>
          </>
        }
      />

      {failed && <div className="card neg">{failed}</div>}

      {/* THE DAY FIRST, THEN THE MONTH.
          Two different people read this screen. The one who worked
          the counter today wants to know what today came to, and
          had to get it off four other screens - so it goes at the
          top, where somebody who only wants that can stop reading.
          Everything below is the month, which is unchanged. */}
      <TheDaysWork branchId={data?.branch_id ?? null} />

      {/* SCOPED LOADING. Every label, heading and hint below is written here
          and is the same on every visit, so the frame is drawn at once and
          only the figures wait. See `scoped-loading-is-the-rule`. */}
      <div className="grid perf-tiles">
        <div className="card stat hero">
          <div className="label">Turnover this month</div>
          <div className="value accent">
            <Figure ready={!!mtd} w="7ch">{mtd && money(mtd.turnover)}</Figure>
          </div>
          <div className="hint">
            {data?.month_progress != null && monthTarget?.value
              ? <>{data.month_progress}% of {money(monthTarget.value)}</>
              : <span className="muted">No monthly target is set</span>}
          </div>
        </div>
        <div className="card stat">
          <div className="label">Turnover a day</div>
          <div className="value">
            <Figure ready={!!perDay} w="6ch">
              {perDay && money(perDay.turnover)}
            </Figure>
          </div>
          <div className="hint">over {data?.days_reported ?? 0} calendar days</div>
        </div>
        <div className="card stat">
          <div className="label">Gross profit</div>
          <div className="value">
            <Figure ready={!!mtd} w="6ch">{mtd && money(mtd.gross_profit)}</Figure>
          </div>
          <div className="hint">{mtd ? pct(mtd.gp_pct) : " "} of turnover</div>
        </div>
        <div className="card stat">
          <div className="label">Scripts</div>
          <div className="value">
            <Figure ready={!!mtd} w="4ch">{mtd?.scripts}</Figure>
          </div>
          <div className="hint">
            {perDay ? <>{perDay.scripts} a day · {mtd?.lines} lines</> : " "}
          </div>
        </div>
        <div className="card stat">
          <div className="label">Dispensary margin</div>
          <div className="value">
            <Figure ready={!!mtd} w="5ch">{mtd && pct(mtd.rx_gp_pct)}</Figure>
          </div>
          <div className="hint">
            {mtd ? <>on {money(mtd.dispensary)} of script lines</> : " "}
          </div>
        </div>
        <div className="card stat">
          <div className="label">Front-shop margin</div>
          <div className="value">
            <Figure ready={!!mtd} w="5ch">{mtd && pct(mtd.pos_gp_pct, "No sales")}</Figure>
          </div>
          <div className="hint">
            {mtd ? <>on {money(mtd.pos)} over {mtd.pos_transactions} sales</> : " "}
          </div>
        </div>
        <div className="card stat">
          <div className="label">Purchases</div>
          <div className="value">
            <Figure ready={!!mtd} w="6ch">{mtd && money(mtd.purchases)}</Figure>
          </div>
          <div className="hint">
            {mtd ? <>{mtd.receipts} receipt{mtd.receipts === 1 ? "" : "s"}
              {perDay && <> · {money(perDay.purchases)} a day</>}</> : " "}
          </div>
        </div>
        <div className="card stat">
          <div className="label">Transfers out</div>
          <div className="value">
            <Figure ready={!!mtd} w="6ch">{mtd && money(mtd.ibt_value)}</Figure>
          </div>
          <div className="hint">
            {mtd ? <>{mtd.ibts} note{mtd.ibts === 1 ? "" : "s"}, valued at cost</>
                 : " "}
          </div>
        </div>
      </div>

      <div className="grid perf-split">
        <div className="card">
          <div className="card-head">
            <h2>
              The latest day
              <InfoHint>Every line is the latest day that traded, against the
                target this pharmacy set for it. A target nobody has set is
                said so rather than graded against nought, which would mark
                every day a pass.</InfoHint>
            </h2>
            {data?.latest && <span className="muted">{new Date(data.latest.day)
              .toLocaleDateString(undefined, { weekday: "long", day: "numeric",
                                               month: "long" })}</span>}
          </div>
          <table className="dt">
            <thead>
              <tr><th>Measure</th><th className="num">Actual</th>
                  <th className="num">Target</th><th className="num">Of target</th>
                  <th>How it went</th></tr>
            </thead>
            <tbody>
              {(data?.scorecard ?? []).map((g) => (
                <tr key={g.key}>
                  <td>{g.label}<InfoHint>{g.hint}</InfoHint></td>
                  <td className="num">
                    {g.actual == null ? <span className="muted">Not recorded</span>
                      : g.kind === "money" ? money(g.actual)
                      : g.kind === "percent" ? `${g.actual.toFixed(1)}%`
                      : g.actual.toFixed(0)}
                  </td>
                  <td className="num">
                    {g.target
                      ? (g.kind === "money" ? money(g.target)
                         : g.kind === "percent" ? `${g.target.toFixed(1)}%`
                         : g.target.toFixed(0))
                      : <span className="muted">none set</span>}
                  </td>
                  <td className="num">{g.pct != null ? `${g.pct}%` : ""}</td>
                  <td className={gradeTone(g)}>{g.said}</td>
                </tr>
              ))}
              {!data && <tr><td colSpan={5} className="muted">Working it out…</td></tr>}
              {data && !data.scorecard.length && (
                <tr><td colSpan={5} className="muted">
                  Nothing has traded in {data.month_label} yet, so there is no
                  day to grade.
                </td></tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="card">
          <div className="card-head">
            <h2>Where the money came from
              <InfoHint>Month to date, split at line level: a line is
                dispensary because it was dispensed against a script, and
                front shop because it was not. A patient who collects a script
                and buys a toothbrush counts in both, which is what
                happened.</InfoHint>
            </h2>
          </div>
          {mtd && !mtd.split_known ? (
            <p className="muted">
              The sales in this month carry no link to a dispensing, so they
              cannot be split between the dispensary and the front shop. That
              is how the sales imported from the old till system arrived:
              the turnover, cost and margin above are all still measured, and
              only the division between the two is missing.
            </p>
          ) : (
            <Donut
              slices={[
                { key: "Dispensary", value: mtd?.dispensary ?? 0, colour: dispensary },
                { key: "Front shop", value: mtd?.pos ?? 0, colour: front },
              ]}
              format={(n) => money(n)}
              centreLabel="turnover"
              empty={<>Nothing has been sold in {data?.month_label ?? "this month"} yet.</>}
            />
          )}
        </div>
      </div>

      <div className="grid perf-charts">
        <div className="card">
          <div className="card-head"><h2>Turnover a day</h2></div>
          <Legend items={[
            { key: "Dispensary", colour: dispensary },
            { key: "Front shop", colour: front },
            { key: "Daily target", colour: third, dashed: true },
          ]} />
          <ColumnChart columns={turnoverColumns} format={(n) => money(n)}
                       markerLabel="target" height={240} />
        </div>

        <div className="card">
          <div className="card-head">
            <h2>Margin a day
              <InfoHint>A day that sold nothing in one of the two has no margin
                for it, so the line breaks rather than falling to nought and
                inventing a collapse.</InfoHint>
            </h2>
          </div>
          <Legend items={[
            { key: "Whole shop", colour: dispensary },
            { key: "Dispensary", colour: front },
            { key: "Front shop", colour: third },
          ]} />
          <LineChart points={marginPoints} height={240}
                     series={[{ key: "Whole shop", colour: dispensary },
                              { key: "Dispensary", colour: front },
                              { key: "Front shop", colour: third }]}
                     target={data?.targets.find((t) => t.key === "gp_pct")?.value}
                     targetLabel="The dashed rule is the whole-shop gross profit target."
                     format={(n) => `${Math.round(n)}%`} />
        </div>

        <div className="card">
          <div className="card-head"><h2>Scripts a day</h2></div>
          <ColumnChart columns={scriptColumns} format={(n) => n.toFixed(0)}
                       markerLabel="target" height={200} />
        </div>

        <div className="card">
          <div className="card-head">
            <h2>Buying and transfers
              <InfoHint>Goods received at what the receipt says they cost, and
                stock sent to another branch valued at cost. A transfer is
                movement rather than trade: no branch invoices another.</InfoHint>
            </h2>
          </div>
          <Legend items={[
            { key: "Purchases", colour: third },
            { key: "Transfers out", colour: front },
            { key: "Daily ceiling", colour: dispensary, dashed: true },
          ]} />
          <ColumnChart columns={buyingColumns} format={(n) => money(n)}
                       markerLabel="ceiling" height={200} />
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>The dispensary on its own
            <InfoHint>Three monthly daily averages, then this month's days one
              by one, so a Tuesday can be read against what a day normally
              takes. The last column compares each row with
              {data?.revenue_centre.compared_with
                ? ` ${data.revenue_centre.compared_with}`
                : " the last month that could be measured"}.</InfoHint>
          </h2>
          {data?.revenue_centre.weekday && (
            <span className="muted">
              Weekdays only: {money(data.revenue_centre.weekday.dispensary)} a day
              over {data.revenue_centre.weekday.days} day
              {data.revenue_centre.weekday.days === 1 ? "" : "s"}
              {data.revenue_centre.weekday.against != null
                && <> · {data.revenue_centre.weekday.against > 0 ? "+" : ""}
                     {data.revenue_centre.weekday.against}% on normal</>}
            </span>
          )}
        </div>
        <table className="dt">
          <thead>
            <tr>
              <th>Period</th><th>Day</th>
              <th className="num">Dispensary</th><th className="num">Scripts</th>
              <th className="num">Value a script</th><th className="num">Margin</th>
              <th className="num">Share of turnover</th>
              <th className="num">Against normal</th>
            </tr>
          </thead>
          <tbody>
            {(data?.revenue_centre.rows ?? []).map((r) => (
              <tr key={`${r.kind}-${r.period}`}
                  className={r.kind === "total" ? "row-total"
                             : r.kind === "average" ? "row-quiet" : undefined}>
                <td>{r.kind === "total" ? <b>{r.period}</b> : r.period}</td>
                <td>{r.day}</td>
                <td className="num">
                  {!r.split_known
                    ? <span className="muted">Not split</span>
                    : cash(r.dispensary)}
                </td>
                <td className="num">{r.scripts ?? 0}</td>
                <td className="num">{cash(r.value_per_script, "No scripts")}</td>
                <td className="num">{pct(r.rx_gp_pct)}</td>
                <td className="num">{pct(r.share)}</td>
                <td className="num">
                  {r.against == null
                    ? <span className="muted">
                        {r.traded === false ? "Did not trade" : "Not comparable"}
                      </span>
                    : <span className={r.against >= 0 ? "ok" : "warn"}>
                        {r.against > 0 ? "+" : ""}{r.against}%
                      </span>}
                </td>
              </tr>
            ))}
            {!data && <tr><td colSpan={8} className="muted">Working it out…</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="grid perf-split">
        <div className="card">
          <div className="card-head">
            <h2>Month against month
              <InfoHint>Divided by calendar days, because a 28-day month
                against a 31-day one is not a ten per cent decline. Margins are
                recomputed from the totals and never averaged: the average of
                thirty daily margins gives the quietest day the same weight as
                the busiest.</InfoHint>
            </h2>
          </div>
          <table className="dt">
            <thead>
              <tr><th>Month</th><th className="num">Days</th>
                  <th className="num">Turnover a day</th>
                  <th className="num">Dispensary a day</th>
                  <th className="num">Scripts a day</th>
                  <th className="num">Margin</th></tr>
            </thead>
            <tbody>
              {(data?.months ?? []).map((m) => (
                <tr key={m.month}>
                  <td>{m.label}{m.partial && <span className="muted"> · part month</span>}</td>
                  <td className="num">{m.days}</td>
                  <td className="num">{money(m.per_day.turnover ?? 0)}</td>
                  <td className="num">
                    {m.split_known ? money(m.per_day.dispensary ?? 0)
                                   : <span className="muted">Not split</span>}
                  </td>
                  <td className="num">{m.per_day.scripts ?? 0}</td>
                  <td className="num">{pct(m.gp_pct)}</td>
                </tr>
              ))}
              {!data && <tr><td colSpan={6} className="muted">Working it out…</td></tr>}
            </tbody>
          </table>
        </div>

        <div className="card">
          <div className="card-head">
            <h2>What it reads as
              <InfoHint>Every sentence is worked out from the table beside it
                and names the figures it came from, so it can be checked. A
                finding with nothing behind it is left out rather than
                softened into something that sounds like analysis.</InfoHint>
            </h2>
          </div>
          {data && !data.findings.length && (
            <p className="muted">
              There is not enough history yet to say how this month compares.
            </p>
          )}
          <ol className="findings">
            {(data?.findings ?? []).map((f) => <li key={f}>{f}</li>)}
          </ol>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>Who dispensed it
            <InfoHint>
              <p>
                From the dispensings themselves. Value is the share of each
                sale the dispensed lines account for, so it agrees with the
                till.
              </p>
              <p>
                This panel takes its own days, and only this one. Everything
                else on the screen is a calendar month set against the three
                before it; eleven days have no month to be compared with.
              </p>
              <p>
                <b>Share stays the share of everybody.</b> Narrowing to one
                dispenser says what portion of the dispensary&apos;s work over
                these days was theirs — not 100%, which is what a filter
                pushed into the sums would have said.
              </p>
            </InfoHint>
          </h2>
          {/* THE RANGE AND THE PERSON, OVER THE TABLE THEY NARROW. In the
              card head rather than the page head, because a filter beside
              the screen's title reads as something that changes every panel
              under it, and this one changes one. */}
          <div className="dt-filters">
            <span className="filter-range">
              <DateField value={from} title="From"
                         ariaLabel="Dispensers from"
                         onChange={(e) => setRange({ from: e.target.value,
                                                     to })} />
              <span className="muted">to</span>
              <DateField value={to} title="To" ariaLabel="Dispensers to"
                         onChange={(e) => setRange({ from,
                                                     to: e.target.value })} />
            </span>
            {/* THE HOURS WITHIN EACH OF THOSE DAYS. Asked for as "time
                filters of the day": the question behind it is which shift,
                and a dispensary's answer to "who was on when it was busy"
                is not in a figure for the whole day. */}
            <span className="filter-range">
              <Select value={fromTime} onChange={setFromTime}
                      ariaLabel="From what time of day"
                      placeholder="From any time"
                      options={[{ value: "", label: "From any time" },
                                ...HOURS]} />
              <span className="muted">to</span>
              <Select value={toTime} onChange={setToTime}
                      ariaLabel="To what time of day"
                      placeholder="to any time"
                      options={[{ value: "", label: "to any time" },
                                ...HOURS]} />
            </span>
            <span className="filter-dim">
              <Select value={who} onChange={setWho}
                      ariaLabel="Dispenser"
                      placeholder="Dispenser: everyone"
                      options={[
                        { value: "", label: "Dispenser: everyone" },
                        ...(team?.who ?? data?.dispensers ?? [])
                          .filter((d) => d.id != null)
                          .map((d) => ({ value: String(d.id),
                                         label: d.name })),
                      ]} />
            </span>
            {(range || who || fromTime || toTime) && (
              <button className="ghost small filter-clear"
                      onClick={() => { setRange(null); setWho("");
                                       setFromTime(""); setToTime(""); }}>
                Back to {data?.month_label || "the month"}
              </button>
            )}
            {/* WHAT IS ACTUALLY BEING COUNTED, in words, from what the
                SERVER understood - not from what is in the pickers. A time
                it could not read comes back blank, and the panel then says
                the whole day, which is what it is really showing.

                A SKELETON RATHER THAN THE WORDS "Working it out…", which
                was a second loading language on a screen full of the
                first one. */}
            <span className="muted dt-count">
              {team
                ? `${team.days} day${team.days === 1 ? "" : "s"}`
                  + (team.from_time || team.to_time
                      ? ` · ${team.from_time || "00:00"} to `
                        + `${team.to_time || "23:59"}`
                      : "")
                  + (who ? ` · 1 of ${team.of}` : "")
                : <Block w={76} h={12} className="sk-sm" />}
            </span>
          </div>
        </div>
        {teamFailed && <div className="alert error">{teamFailed}</div>}
        <table className="dt">
          <thead>
            <tr><th>Dispenser</th><th className="num">Days</th>
                <th className="num">Scripts</th><th className="num">Items</th>
                <th className="num">Scripts a day</th>
                <th className="num">Items a script</th>
                <th className="num">Value</th><th className="num">Value a script</th>
                <th className="num">Margin</th><th className="num">Share</th></tr>
          </thead>
          <tbody>
            {(team?.rows ?? data?.dispensers ?? []).map((d) => (
              <tr key={`${d.id}-${d.name}`}>
                <td>{d.name}</td>
                <td className="num">{d.days}</td>
                <td className="num">{d.scripts}</td>
                <td className="num">{d.items}</td>
                <td className="num">{num(d.scripts_per_day)}</td>
                <td className="num">{num(d.items_per_script)}</td>
                <td className="num">{money(d.gross)}</td>
                <td className="num">{cash(d.gross_per_script, "No scripts")}</td>
                <td className="num">{pct(d.margin)}</td>
                <td className="num">{pct(d.share)}</td>
              </tr>
            ))}
            {/* WHAT AN EMPTY TABLE MEANS DEPENDS ON WHAT WAS ASKED, and the
                three cases are different answers. A failed read says
                nothing here at all - the alert above has said it. */}
            {!teamFailed && team && !team.rows.length && (
              <tr><td colSpan={10} className="muted">
                {team.of > 0 && who
                  ? <>That dispenser handled nothing between{" "}
                      {fmtDate(team.since)} and {fmtDate(team.until)}, though{" "}
                      {team.of} other{team.of === 1 ? "" : "s"} did.</>
                  : <>Nothing was dispensed between {fmtDate(team.since)} and{" "}
                      {fmtDate(team.until)}.</>}
              </td></tr>
            )}
            {!teamFailed && !team && data && !data.dispensers.length && (
              <tr><td colSpan={10} className="muted">
                Nothing was dispensed in {data.month_label}.
              </td></tr>
            )}
            {!teamFailed && !team && !data
             && <tr><td colSpan={10} className="muted">Working it out…</td></tr>}
          </tbody>
        </table>
      </div>

      {mtd && mtd.claims > 0 && (
        <div className="card">
          <div className="card-head">
            <h2>Claimed from schemes
              <InfoHint>Kept per currency and never added together: a claim
                converts at its fund code's currency and the sale does not, so
                one sum across them would be a figure of nothing.</InfoHint>
            </h2>
          </div>
          <p>
            {mtd.claims} claim{mtd.claims === 1 ? "" : "s"} were raised in{" "}
            {data?.month_label}
            {Object.keys(mtd.claimed).length > 0 && <>, asking{" "}
              {Object.entries(mtd.claimed).map(([currency, value], i, all) => (
                <span key={currency}>
                  <b>{value.toLocaleString(undefined,
                    { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</b>
                  {" "}{currency === "unstated" ? "in claims with no currency on them"
                        : currency}
                  {i < all.length - 2 ? ", " : i === all.length - 2 ? " and " : ""}
                </span>
              ))}</>}.
            {!mtd.levies_recorded && (
              <> No patient levy has been recorded against any of them, so what
                 patients paid at the counter on a scheme script is not known
                 from these.</>
            )}
          </p>
        </div>
      )}

      {editing && (
        <div className="modal-backdrop" role="dialog" aria-modal="true"
             aria-label="Targets">
          <div className="modal">
            {/* The rule about an empty box is worth knowing once and is
                  furniture every time after, so it sits on the heading it
                  explains rather than above the first field. See
                  qa/a-panel-does-not-explain-itself-out-loud. */}
              <h2>
                What this pharmacy is grading itself against
                <InfoHint>
                  Leave a box empty and that measure is not graded at all: the
                  scorecard says no target is set, rather than marking every
                  day a pass against nought.
                </InfoHint>
              </h2>
            {(data?.targets ?? []).map((t) => (
                <div className="field" key={t.key}>
                  <label htmlFor={`target-${t.key}`}>
                    {t.label}
                    {t.ceiling && <span className="muted"> · a ceiling</span>}
                  </label>
                  <input id={`target-${t.key}`} type="number" step="0.01"
                         value={draft[t.key] ?? ""}
                         placeholder={String(t.seed)}
                         onChange={(e) => setDraft({ ...draft,
                                                     [t.key]: e.target.value })} />
                  <p className="hint">
                    {t.hint}
                    {!t.set_here && <> Nobody here has set this one; {t.seed} is
                      being used until somebody does.</>}
                  </p>
                </div>
              ))}
            <div className="modal-actions">
              <button type="button" className="btn secondary"
                      onClick={() => setEditing(false)}>Cancel</button>
              <button type="button" className="btn primary"
                      onClick={saveTargets}>Save the targets</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
