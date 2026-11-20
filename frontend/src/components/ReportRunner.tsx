/** One screen that runs every report.
 *
 *  The system we are replacing has roughly a hundred and twenty reports spread
 *  across four applications, and every one of them was built as its own window.
 *  That is why theirs are inconsistent: the date control sits somewhere
 *  different on each, some export to Excel and some only print, and a person who
 *  has learned one report has learned exactly one report.
 *
 *  Here the report describes itself — its parameters, its columns, the type of
 *  each column, and this renders whatever it is told. Learning one report
 *  teaches you all of them, and adding the hundredth costs nothing on the front
 *  end at all.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, fmtDate, money, errorText  } from "../api";
import { useSession } from "../session";
import { useDownloads } from "../downloads";
import { printDocument } from "../document";
import { letterhead } from "../letterhead";
import { TableSkeleton } from "./Skeleton";
import { useToast } from "./Toast";
import Pagination from "./Pagination";
import Checkbox from "./Checkbox";
import Select from "./Select";
import IconButton from "./IconButton";
import {
  ArrowLeft,
  ArrowRight,
  ChartBar,
  Table,
} from "@phosphor-icons/react";
import ReportChart from "./ReportChart";
import BusyButton from "./BusyButton";
import DateField from "./DateField";
import { contextFor } from "../reportModules";
import InfoHint from "./InfoHint";
import { badgeOf, isOutcomeColumn } from "../verdict";

export interface ParamDef {
  key: string; label: string; kind: string;
  required: boolean; default: unknown; help: string;
}
export interface ReportDef {
  key: string; title: string; module: string; purpose: string;
  step_up: boolean; params: ParamDef[];
}
interface ColumnDef {
  key: string; header: string; kind: string; align: string; total: boolean;
}
interface RunResult {
  key: string; title: string; purpose: string;
  columns: ColumnDef[];
  rows: Record<string, any>[];
  totals: Record<string, number>;
  page: number; per_page: number; total: number; pages: number;
  /** Where this report's rows actually are, when the period asked for has
   *  none. Null when there is nothing to add: a report with no bounded
   *  period, or one with no rows anywhere, where empty is the whole truth. */
  elsewhere: Elsewhere | null;
  /** The same totals over the stretch before this one and the same stretch a
   *  year ago. Asked for separately, because it is two more runs of the same
   *  query and the table should not wait behind it. Null where there is
   *  nothing honest to say: no bounded period, or no column that totals. */
  comparison: Comparison | null;
  generated_at: string;
}
interface Comparison {
  span_days: number;
  periods: Record<"now" | "before" | "year_ago", [string, string]>;
  columns: {
    key: string; header: string; kind: string;
    now: number | null;
    before: number | null; before_change: number | null; before_percent: number | null;
    year_ago: number | null; year_ago_change: number | null; year_ago_percent: number | null;
  }[];
}
interface Elsewhere {
  found: number;
  /** The most recent date any of those rows carries. Null where the report
   *  has no date column at all -- one row per supplier cannot be dated, and
   *  counting them without claiming a date is the honest half of the answer. */
  latest: string | null;
  from: string; to: string; widened_by: number;
}

/** Format by declared type, so a figure looks the same here, in the
 *  spreadsheet and on paper. */
/** Money if any charted column is money, otherwise plain numbers, so the axis
 *  and the total under it are written the way the report writes them. */
function moneyKind(columns: { kind: string }[]): string {
  return columns.some((c) => c.kind === "money") ? "money" : "number";
}

/** What an empty cell says, in the terms of the column it sits in.
 *
 *  A report prints columns the server names, so there is no field-specific
 *  wording to reach for here. There is the KIND, though, and that is enough to
 *  stop one word standing for every kind of absence: an unrecorded amount and
 *  an unmeasured rate are not the same fact and should not read the same. The
 *  dash this replaced made them identical, and identical to "not applicable"
 *  as well, which on a printed report reads as a redaction.
 */
const ABSENT: Record<string, string> = {
  money: "not recorded",
  percent: "not measured",
  number: "not counted",
  date: "no date",
};

function render(value: any, kind: string) {
  if (value === null || value === undefined || value === "") {
    return ABSENT[kind] ?? "none";
  }
  switch (kind) {
    case "money": return money(Number(value));
    case "percent": return `${Number(value).toFixed(1)}%`;
    case "number": return Number(value).toLocaleString();
    case "date": return fmtDate(String(value));
    default: return String(value);
  }
}

/** What the absence is, in the terms the person asked the question in.
 *
 *  "Nothing matched" is true of every empty report and therefore tells nobody
 *  anything. The period is what they chose and what they will change, so the
 *  period is what the sentence is about.
 */
function emptyHeading(result: RunResult, values: Record<string, string>): string {
  const from = values.date_from || values.start || values.from;
  const to = values.date_to || values.upto || values.to;
  if (from && to) {
    return `Nothing between ${fmtDate(from)} and ${fmtDate(to)}.`;
  }
  return "Nothing matched.";
}


/** How long a stretch is, said the way somebody would say it. */
function span(days: number): string {
  if (days >= 365 && days % 365 === 0) {
    const y = days / 365;
    return y === 1 ? "year" : `${y} years`;
  }
  if (days >= 7 && days % 7 === 0) {
    const w = days / 7;
    return w === 1 ? "week" : `${w} weeks`;
  }
  if (days >= 28 && days % 30 === 0) {
    const m = days / 30;
    return m === 1 ? "month" : `${m} months`;
  }
  return days === 1 ? "day" : `${days} days`;
}

/** Which way a figure went, in words.
 *
 *  NEVER AN ARROW AND NEVER A SIGNED NUMBER ON ITS OWN. "-52.2%" in a cell is
 *  read as a quantity that happens to be negative about as often as it is
 *  read as a fall, and the word is unambiguous where the sign is not. The
 *  same sentence `services/report_doc` prints, so the screen and the document
 *  cannot describe one movement two ways.
 */
function movement(change: number | null, percent: number | null, kind: string,
                  format: (v: any, kind: string) => string) {
  if (change === null || change === undefined) {
    return { text: "nothing to compare", way: "flat" as const };
  }
  if (Math.abs(change) < 0.005) return { text: "the same", way: "flat" as const };
  const size = format(Math.abs(change), kind);
  const way = change > 0 ? ("up" as const) : ("down" as const);
  // SOMETHING WHERE THERE HAD BEEN NOTHING, said as the absence rather than
  // as a rise. A percentage of nought is not a large rise, it is not a number
  // at all - and "up 10, from nothing" repeats the figure already sitting in
  // the column beside it. The same sentence the document prints.
  const text = percent === null || percent === undefined
    ? "none then"
    : `${way} ${size}, ${Math.abs(percent).toFixed(1)}%`;
  return { text, way };
}

/** The same figures over the stretch before, and a year before that.
 *
 *  A FIGURE WITH NOTHING BESIDE IT IS A NUMBER, NOT A MEASUREMENT. $952 of
 *  takings is not good or bad, rising or falling, ordinary or alarming, and
 *  the reader used to supply that by running the report again for last month
 *  by hand - every time, on every report. Not a target: there is no table of
 *  them and nobody has set any, and a figure this software invented and showed
 *  as an expectation is one a pharmacy could make a decision against.
 */
function MeasuredAgainst({ comparison, format }: {
  comparison: Comparison;
  format: (v: any, kind: string) => string;
}) {
  const stretch = span(comparison.span_days);
  const many = /^\d/.test(stretch);
  const said = (w: "before" | "year_ago") => {
    const p = comparison.periods?.[w];
    return p ? `${fmtDate(p[0])} to ${fmtDate(p[1])}` : "";
  };
  return (
    <section className="rr-against">
      <h4>Measured against</h4>
      <p className="muted">
        {[said("before"), said("year_ago")].filter(Boolean).join("; and ")}
      </p>
      <table className="rr-table">
        <thead>
          <tr>
            <th />
            <th className="st-amount">{many ? "These " : "This "}{stretch}</th>
            <th className="st-amount">The {stretch} before</th>
            <th className="st-amount">A year earlier</th>
          </tr>
        </thead>
        <tbody>
          {comparison.columns.map((c) => {
            const b = movement(c.before_change, c.before_percent, c.kind, format);
            const y = movement(c.year_ago_change, c.year_ago_percent, c.kind, format);
            return (
              <tr key={c.key}>
                <td>{c.header}</td>
                <td className="st-amount"><strong>{format(c.now, c.kind)}</strong></td>
                <td className={`st-amount rr-moved is-${b.way}`}>{b.text}</td>
                <td className={`st-amount rr-moved is-${y.way}`}>{y.text}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

export default function ReportRunner({
  report, onBack,
}: { report: ReportDef; onBack: () => void }) {
  const toast = useToast();
  const { fetchFile } = useDownloads();
  const navigate = useNavigate();
  const session = useSession();
  /** What this report's module is, in the words its own documents use. */
  const place = contextFor(report.module);
  /* The shops this person may be shown. `may_switch` is what head office and
     a relief pharmacist get; `branch` is the one shop everybody else works
     in, and offering it is still worth it - it puts the shop's name on the
     printed report, which is what somebody filing it needs. */
  const shops = session.me?.may_switch?.length
    ? session.me.may_switch
    : (session.me?.branch ? [session.me.branch] : []);
  const [values, setValues] = useState<Record<string, string>>({});
  const [options, setOptions] = useState<Record<string, { value: any; label: string }[]>>({});
  const [result, setResult] = useState<RunResult | null>(null);
  /** The same totals over the stretch before and a year back. Held apart from
   *  `result` because it arrives after it: see `run`. */
  const [against, setAgainst] = useState<Comparison | null>(null);
  const [page, setPage] = useState(1);
  const [view, setView] = useState<"table" | "chart">("table");
  const [sort, setSort] = useState("");
  const [desc, setDesc] = useState(false);
  const [running, setRunning] = useState(false);

  // Seed from the report's own defaults so it runs on open rather than making
  // the operator fill a form before seeing anything.
  useEffect(() => {
    const seed: Record<string, string> = {};
    report.params.forEach((p) => {
      if (p.default !== null && p.default !== undefined) seed[p.key] = String(p.default);
    });
    setValues(seed);
    setResult(null);
    setPage(1);
  }, [report.key]);

  const query = useMemo(() => {
    const q = new URLSearchParams();
    Object.entries(values).forEach(([k, v]) => { if (v !== "") q.set(k, v); });
    return q;
  }, [values]);

  /** Move the period to where the rows are.
   *
   *  The dates come from the server, which found them. Setting them here
   *  rather than running a different query keeps one rule: what the screen
   *  shows is always what its own controls say it shows, so the next export
   *  and the next print agree with it.
   */
  function showPeriod(where: Elsewhere) {
    const lo = ["date_from", "start", "from"]
      .find((k) => report.params.some((p) => p.key === k));
    const hi = ["date_to", "upto", "to"]
      .find((k) => report.params.some((p) => p.key === k));
    if (!lo || !hi) return;
    setPage(1);
    setValues((v) => ({ ...v, [lo]: where.from, [hi]: where.to }));
  }

  const run = useCallback(async () => {
    setRunning(true);
    try {
      const q = new URLSearchParams(query);
      q.set("page", String(page));
      q.set("per_page", "100");
      if (sort) { q.set("sort", sort); q.set("desc", String(desc)); }
      const answer = await api.get<RunResult>(`/api/reports/run/${report.key}?${q}`);
      setResult(answer);
      /* THE COMPARISON COMES SECOND, ON PURPOSE.
       *
       * It is two more runs of the same query, and a table that waits behind
       * them is a table that got slower for everybody to give context to the
       * people who scroll down. So the rows land at the speed they always
       * did and the panel fills in behind them. A failure here is swallowed:
       * context must never cost somebody the report. */
      setAgainst(null);
      if (answer.rows.length) {
        const c = new URLSearchParams(query);
        c.set("page", "1"); c.set("per_page", "1"); c.set("compare", "1");
        api.get<RunResult>(`/api/reports/run/${report.key}?${c}`)
          .then((more) => setAgainst(more.comparison ?? null))
          .catch(() => setAgainst(null));
      }
    } catch (e: any) {
      toast.error(errorText(e, "That report could not be run."));
      setResult(null);
    } finally {
      setRunning(false);
    }
  }, [report.key, query, page, sort, desc, toast]);

  useEffect(() => { run(); }, [run]);

  // Selects whose options come from the database.
  useEffect(() => {
    report.params.filter((p) => p.kind === "select").forEach((p) => {
      if (p.key === "branch_id" && !options[p.key]) {
        api.get<any[]>("/api/branches")
          .then((rows) => setOptions((o) => ({
            ...o,
            [p.key]: [{ value: "", label: "All branches" },
                      ...rows.map((b) => ({ value: b.id, label: b.name }))],
          })))
          // Deliberately silent: these fill an optional branch filter that
          // defaults to every branch, so a failure narrows nothing.
          .catch(() => {});
      }
    });
  }, [report.key]);

  /** Take this report away as a file.
   *
   *  PDF WAS BUILT AND COULD NOT BE ASKED FOR. The server has produced a
   *  proper document for the whole catalogue - letterhead, the purpose
   *  sentence, the figures it is about, a chart of them and the table with its
   *  totals - and this screen offered CSV and Excel only, so the one of the
   *  three that is a document rather than data was unreachable. Two rows of a
   *  spreadsheet are not what gets attached to a funder's email.
   */
  async function exportAs(format: "xlsx" | "csv" | "pdf") {
    const q = new URLSearchParams(query);
    q.set("format", format);
    if (sort) { q.set("sort", sort); q.set("desc", String(desc)); }
    try {
      // Fetched rather than navigated to. A plain link cannot carry the
      // Authorization header, and the alternative — putting the token in the
      // query string — writes it into every access log and browser history it
      // passes through. So the file is fetched, turned into a blob, and handed
      // to a synthetic link.
      await fetchFile(`/api/reports/export/${report.key}?${q}`,
                      "The report",
                      `${report.key}.${format}`);
    } catch (e: any) {
      toast.error(errorText(e, "That export could not be produced."));
    }
  }

  /** Print the report as a document, not as a photograph of this screen.
   *
   *  `window.print()` put the browser's own header, the navigation and a page
   *  break through the middle of a table onto paper, and a pharmacy handing
   *  that to an accountant is handing over a screenshot. This is the same
   *  figures on a letterhead, with the parameters it was run under stated —
   *  because a report whose date range is not printed on it is a report nobody
   *  can check a month later.
   *
   *  Every row, not the visible page. A printed report that silently stops at
   *  a hundred lines is worse than one that refuses to print.
   */
  async function printReport() {
    if (!result) return;
    setRunning(true);
    try {
      const q = new URLSearchParams(query);
      q.set("page", "1");
      // The server caps this; asking for more than it allows returns what it
      // allows, and `truncated` below says so rather than hiding it.
      q.set("per_page", "2000");
      if (sort) { q.set("sort", sort); q.set("desc", String(desc)); }
      const full = await api.get<RunResult>(`/api/reports/run/${report.key}?${q}`);
      const head = await letterhead();

      /* The parameters, written the way a person would say them. A document
         that prints "failures_only false" has put a variable on paper. A date
         goes on as a date, a switch that is off is simply not mentioned, and a
         switch that is on says what it did. */
      const stated = report.params
        .map((param) => {
          const raw = values[param.key] ?? "";
          if (raw === "" || raw === "false") return null;
          if (param.kind === "bool") return { label: param.label, value: "Yes" };
          if (param.kind === "date") return { label: param.label, value: fmtDate(raw) };
          return { label: param.label, value: raw };
        })
        .filter(Boolean) as { label: string; value: string }[];

      const truncated = full.rows.length < full.total;

      printDocument(head, {
        kind: report.title,
        meta: [
          ...stated,
          { label: "Rows", value: full.total.toLocaleString() },
          { label: "Run", value: new Date(full.generated_at).toLocaleString() },
        ],
        columns: full.columns.map((c) => ({
          key: c.key,
          label: c.header,
          numeric: c.align === "right" || c.kind === "money" || c.kind === "number",
        })),
        rows: full.rows.map((row) => Object.fromEntries(
          full.columns.map((c) => [c.key, render(row[c.key], c.kind)]))),
        totals: full.columns.some((c) => c.total)
          ? Object.fromEntries(full.columns.map((c, i) => [
              c.key,
              i === 0 ? `Total (${full.total.toLocaleString()})`
                      : c.total ? render(full.totals[c.key], c.kind) : "",
            ]))
          : undefined,
        note: [report.purpose,
               truncated
                 ? `Showing the first ${full.rows.length.toLocaleString()} of `
                   + `${full.total.toLocaleString()} rows. Export to a spreadsheet `
                   + `for the whole set.`
                 : ""].filter(Boolean).join(" "),
      });
    } catch (e) {
      toast.error(errorText(e, "That report could not be printed."));
    } finally {
      setRunning(false);
    }
  }

  function toggleSort(key: string) {
    if (sort === key) setDesc((d) => !d);
    else { setSort(key); setDesc(true); }
    setPage(1);
  }

  return (
    <div className="card">
      <div className="rr-head">
        <div>
          <button className="btn ghost small" onClick={onBack}><ArrowLeft size={13} weight="bold" /> All reports</button>
          {/* WHICH PART OF THE PHARMACY THIS IS ABOUT, before the title says
              what it is. The same two words the printed document puts above
              its own heading, so a report read on screen and the same report
              printed and handed to somebody announce themselves identically -
              and so a report opened by a link from another screen says where
              it has come from rather than appearing out of nowhere. */}
          <div className="rr-kicker">{place.kicker}</div>
          {/* BEHIND THE ICON, NOT UNDER THE HEADING.
              Two paragraphs stood here on every visit: what the report
              answers, and what its figures are drawn from. Both are worth
              reading once and are furniture by the third time somebody opens
              the report - and a manager who runs the same four reports every
              morning reads them a thousand times. The name of the report is
              what they came for; the rest is one hover away. */}
          <h3 className="rr-title">
            {report.title}
            {(report.purpose || place.drawn) && (
              <InfoHint>
                {report.purpose}
                {report.purpose && place.drawn ? " " : ""}
                {place.drawn}
              </InfoHint>
            )}
          </h3>
        </div>
        <div className="rr-actions">
          <BusyButton className="secondary small" onClick={() => exportAs("csv")} disabled={!result}>
            CSV
          </BusyButton>
          <BusyButton className="secondary small" onClick={() => exportAs("pdf")} disabled={!result}>
            PDF
          </BusyButton>
          <BusyButton className="small" onClick={() => exportAs("xlsx")} disabled={!result}>
            Excel
          </BusyButton>
          <IconButton action="print" onClick={printReport} disabled={!result} />
        </div>
      </div>

      {/* READING A FIGURE AND DOING SOMETHING ABOUT IT ARE ONE STEP APART.
          A report answers a question and then leaves the reader at a dead
          end: the shelf that is not moving, the claim nobody answered, the
          till that is short. The screen where that is acted on is a known
          fact about the module, so it is offered here rather than found
          through the navigation. */}
      {place.screen && (
        <button className="btn ghost small rr-togo"
                onClick={() => navigate(place.screen!.to)}>
          {place.screen.label} <ArrowRight size={13} weight="bold" />
        </button>
      )}

      {report.params.length > 0 && (
        <div className="rr-params">
          {report.params.map((p) => (
            <label key={p.key} className="rr-param">
              <span>{p.label}</span>
              {p.kind === "date" ? (
                <DateField
value={values[p.key] ?? ""}
                  onChange={(e) => { setValues((v) => ({ ...v, [p.key]: e.target.value })); setPage(1); }}
                />
              ) : p.kind === "select" ? (
                <Select
                  value={String(values[p.key])}
                  onChange={(__value) => { setValues((v) => ({ ...v, [p.key]: __value })); setPage(1); }}
                  options={[...(options[p.key] ?? [{ value: "", label: "All" }]).map((o) => ({ value: String(String(o.value)), label: o.label }))]}
                />
              ) : p.kind === "branch" ? (
                /* THE SHOPS THIS PERSON MAY SEE, and no others.
                   Read off the session rather than fetched, because it is the
                   same list the branch picker in the header offers and it is
                   already narrowed: a report must never put a shop in a
                   dropdown that the server will then refuse to show. Without
                   this arm the parameter fell through to the plain text input
                   below and a person had to type a branch ID NUMBER, which
                   nothing on any screen tells them. */
                <Select
                  value={String(values[p.key] ?? "")}
                  onChange={(__value) => {
                    setValues((v) => ({ ...v, [p.key]: __value }));
                    setPage(1);
                  }}
                  options={[
                    { value: "", label: shops.length > 1
                        ? "Every shop you can see" : "This shop" },
                    ...shops.map((b) => ({ value: String(b.id),
                                           label: b.name || b.code })),
                  ]}
                />
              ) : p.kind === "bool" ? (
                <Checkbox
                  checked={values[p.key] === "true"}
                  onChange={(v) => setValues((cur) => ({ ...cur, [p.key]: String(v) }))}
                />
              ) : (
                <input
                  value={values[p.key] ?? ""}
                  onChange={(e) => { setValues((v) => ({ ...v, [p.key]: e.target.value })); setPage(1); }}
                  placeholder={p.help}
                />
              )}
            </label>
          ))}
        </div>
      )}

      {/* SCOPED LOADING.
          The two-way switch is not a result. It is written here, it reads the
          same for every report in the catalogue, and it used to be inside the
          `result` arm, so it vanished on every parameter change and came back a
          moment later, moving the table under the cursor each time. It is out
          here now, and it can be set before the first run lands.

          The column heads stay ghosted below, and that is deliberate: a report
          describes its own columns, so this file genuinely does not know them
          until the server answers, and inventing names would be worse than a
          grey bar. */}
      <div className="view-switch" role="tablist" aria-label="How to read this report">
        {(["table", "chart"] as const).map((v) => (
          <button
            key={v}
            role="tab"
            aria-selected={view === v}
            className={view === v ? "on" : ""}
            onClick={() => setView(v)}
          >
            {v === "table" ? <Table size={14} weight="bold" /> : <ChartBar size={14} weight="bold" />}
            {v === "table" ? "Table" : "Chart"}
          </button>
        ))}
      </div>

      {!result ? (
        <TableSkeleton cols={report.params.length ? 6 : 5} rows={8} />
      ) : result.total === 0 ? (
        /* AN EMPTY REPORT THAT ANSWERS, RATHER THAN ONE THAT ASKS.
           This read "Nothing matched. Try a wider date range." -- which hands
           the work back to the person who came here for an answer. Of the
           ninety-six reports in the catalogue, twenty-four open empty on their
           own defaults, every one because the default period is this month to
           date and their last activity was the month before. An empty screen
           cannot tell a quiet month from a broken report, and that difference
           is the whole question.

           The server now looks, so the screen says where the rows are and
           offers to go there. Nothing here is guessed: `elsewhere` is null
           whenever there is nothing to say. */
        <div className="empty">
          {emptyHeading(result, values)}
          {result.elsewhere && (
            <>
              {" "}
              {result.elsewhere.found.toLocaleString()}
              {result.elsewhere.found === 1 ? " row sits" : " rows sit"} within{" "}
              {result.elsewhere.widened_by} days either side
              {result.elsewhere.latest
                && `, the most recent on ${fmtDate(result.elsewhere.latest)}`}.
              <div className="rr-empty-go">
                <button type="button" className="btn ghost small"
                        onClick={() => showPeriod(result.elsewhere!)}>
                  Show me that period
                </button>
              </div>
            </>
          )}
        </div>
      ) : (
        <>
          {against && against.columns.length > 0 && (
            <MeasuredAgainst
              comparison={against}
              format={(v, kind) => render(v, kind) as string}
            />
          )}

          {view === "chart" && (
            <ReportChart
              columns={result.columns}
              rows={result.rows}
              format={(n) => render(n, moneyKind(result.columns)) as string}
            />
          )}

          <div className="rr-scroll" hidden={view === "chart"}>
            <table className="rr-table">
              <thead>
                <tr>
                  {result.columns.map((c) => (
                    <th
                      key={c.key}
                      className={`${c.align === "right" ? "st-amount" : ""} is-sortable${
                        sort === c.key ? " is-sorted" : ""}`}
                      onClick={() => toggleSort(c.key)}
                    >
                      {c.header}
                      {sort === c.key && <span className="rr-arrow">{desc ? "▾" : "▴"}</span>}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.rows.map((row, i) => {
                  // Where the report says this row leads. A report that names a
                  // product and then makes you go and search for it has answered
                  // half a question.
                  const to = row._drill as string | undefined;
                  return (
                    <tr
                      key={i}
                      className={to ? "is-drillable" : undefined}
                      onClick={to ? () => navigate(to) : undefined}
                      // Reachable without a mouse, since a row is now an action.
                      tabIndex={to ? 0 : undefined}
                      role={to ? "link" : undefined}
                      onKeyDown={to ? (e) => {
                        // A key pressed inside a control belongs to that
                        // control. This row holds only rendered cells today,
                        // so there is nothing here to break - and the row in
                        // the dispensary console, which is the same pattern
                        // with cell editors inside it, ate every space a
                        // dispenser typed into the directions field for the
                        // life of the product. The rule goes on both, not on
                        // the one that was reported.
                        if (e.target !== e.currentTarget) return;
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          navigate(to);
                        }
                      } : undefined}
                    >
                      {result.columns.map((c) => {
                        const said = render(row[c.key], c.kind);
                        /* AN OUTCOME WEARS ITS OUTCOME. Every report that
                           has a status column was printing it as plain text,
                           so a page of forty claims gave no clue which ones
                           had been refused until each was read. The badge
                           carries the word as well as the colour - and a
                           shape mark besides - because red against green is
                           the pair a deuteranope cannot separate.
                           Only where the column is ABOUT outcomes, decided
                           by `isOutcomeColumn` on the column's name, never by
                           what the values happen to look like. */
                        const outcome = isOutcomeColumn(c.key, c.header)
                          && !!said && c.kind !== "money" && c.kind !== "number";
                        return (
                          <td key={c.key}
                              className={c.align === "right" ? "st-amount mono" : ""}>
                            {outcome
                              ? <span className={`badge ${badgeOf(String(row[c.key]))}`}>
                                  {said}
                                </span>
                              : said}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
              {/* Always shown, even when no column is totalled. The row count
                  is the footer's first job and a statement has no meaningful
                  column sum. Dropping the footer with the totals took the
                  count away with it and left the reader unable to see how much
                  had matched. */}
              {(
                <tfoot>
                  <tr>
                    {result.columns.map((c, i) => (
                      <td key={c.key} className={c.align === "right" ? "st-amount mono" : ""}>
                        {/* The footer totals every row the report matched, not
                            the hundred on this page. A footer that silently
                            totals the page is the most misleading thing a
                            report can do. */}
                        {i === 0 ? `Total (${result.total.toLocaleString()})`
                          : c.total ? render(result.totals[c.key], c.kind) : ""}
                      </td>
                    ))}
                  </tr>
                </tfoot>
              )}
            </table>
          </div>

          {result.pages > 1 && (
            <Pagination
              meta={{
                total: result.total, page: result.page, pages: result.pages,
                per_page: result.per_page,
                showing_from: (result.page - 1) * result.per_page + 1,
                showing_to: Math.min(result.page * result.per_page, result.total),
              }}
              onPage={setPage}
              noun="rows"
            />
          )}
        </>
      )}
      {running && result && <div className="rr-running">Refreshing…</div>}
    </div>
  );
}
