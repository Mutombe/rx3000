/** The month end: what each shop is being asked for, and the months before us.
 *
 *  WHY THIS SCREEN EXISTS
 *
 *  Targets were seven numbers for the whole pharmacy, kept in settings and
 *  rewritten in place. That is right for one shop and wrong twice over for a
 *  group: the shop taking six per cent of the trade was graded against the
 *  group's figure and failed every month it existed, and setting next month's
 *  target destroyed the record of what last month's had been.
 *
 *  So this is the month-end job, in one place. Pick a measure, say what the
 *  group is aiming at, and the split arrives already worked out from what
 *  each shop actually takes. Argue with any line of it, keep it, and every
 *  tracker grades each shop against its own promise from then on.
 *
 *  WHAT THE SPLIT IS AND IS NOT
 *
 *  It is a proposal. The arithmetic knows what each shop took and cannot
 *  know that one is being refitted in January or that another lost its
 *  anchor prescriber. Every figure is typed over, and what is saved is what
 *  a person agreed to.
 *
 *  AND THE MONTHS BEFORE THIS SOFTWARE
 *
 *  Underneath, because it is the same conversation at the same moment: a
 *  target for December is argued about by reading September, and September
 *  is in the old system. The file goes in here, is read back before anything
 *  is written, and what it loads can never be mistaken for something this
 *  software measured.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowClockwise, ArrowsSplit, CalendarBlank, CheckCircle, FileArrowUp,
  FloppyDisk, Trash, Warning,
} from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import RefreshButton from "../components/RefreshButton";
import { Figure, GhostRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import ExportButton from "../components/ExportButton";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import FileDrop from "../components/FileDrop";
import Th from "../components/Th";

interface Row {
  branch_id: number; branch: string; code: string;
  key: string; label: string; kind: string;
  value: number | null; basis: string | null;
  set_by: string | null; set_at: string | null; group: number;
}
interface Summary {
  period: string; shops: number; measures: number; planned: number;
  said: string; adds_up: boolean;
  keys: { key: string; label: string; kind: string; group: number;
          set: number; shops: number; total: number }[];
}
interface Proposal {
  period: string; key: string; label: string; kind: string; hint: string;
  divides: boolean; group: number; turnover_behind_it: number; said: string;
  branches: { branch_id: number; branch: string; code: string; took: number;
              share: number | null; proposed: number;
              current: number | null; basis: string | null }[];
}
interface Loaded {
  id: number; period: string; branch: string; turnover: number | null;
  dispensary: number | null; pos: number | null; cost: number | null;
  gross_profit: number | null; scripts: number | null;
  purchases: number | null; margin: number | null; source: string;
}

/** The next twelve months and the twelve before, which is every month anybody
 *  plans for or loads history into. */
function monthsAround(): { value: string; label: string }[] {
  const out: { value: string; label: string }[] = [];
  const now = new Date();
  for (let n = -12; n <= 2; n += 1) {
    const d = new Date(now.getFullYear(), now.getMonth() + n, 1);
    const value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    out.push({ value,
               label: d.toLocaleDateString(undefined,
                                           { month: "long", year: "numeric" }) });
  }
  return out.reverse();
}

function nextMonth(): string {
  const d = new Date();
  const n = new Date(d.getFullYear(), d.getMonth() + 1, 1);
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}`;
}

/** What a figure means, by the measure it belongs to. A percentage drawn as
 *  money is the one mistake on this screen nobody would catch. */
/** "2026-12" as a person says it. A period code is a key for a URL, not
 *  something anybody reads off a heading. */
function monthName(period: string): string {
  const [y, m] = (period || "").split("-");
  const names = ["January", "February", "March", "April", "May", "June",
                 "July", "August", "September", "October", "November",
                 "December"];
  const at = Number(m) - 1;
  return names[at] ? `${names[at]} ${y}` : period;
}

function asFigure(kind: string, value: number | null): string {
  if (value === null) return "Not set";
  if (kind === "money") return money(value);
  if (kind === "percent") return `${value}%`;
  return String(value);
}

export default function Targets() {
  const toast = useToast();
  const months = useRef(monthsAround()).current;
  const [period, setPeriod] = useState(nextMonth());
  const [summary, setSummary] = useState<Summary | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [error, setError] = useState("");
  const [spinning, setSpinning] = useState(false);

  const [measure, setMeasure] = useState("turnover_month");
  const [groupFigure, setGroupFigure] = useState("");
  const [plan, setPlan] = useState<Proposal | null>(null);
  const [draft, setDraft] = useState<Record<number, string>>({});
  const [saving, setSaving] = useState(false);

  const [loaded, setLoaded] = useState<Loaded[]>([]);
  const [reading, setReading] = useState(false);
  const [chosen, setChosen] = useState<File | null>(null);

  const load = useCallback(() => {
    setSpinning(true);
    Promise.allSettled([
      api.get<{ summary: Summary; rows: Row[] }>(
        `/api/insight/targets?period=${period}`)
        .then((d) => { setSummary(d.summary); setRows(d.rows); }),
      api.get<{ months: Loaded[] }>("/api/insight/history")
        .then((d) => setLoaded(d.months)),
    ]).then((out) => {
      const fell = out.find((r) => r.status === "rejected");
      setError(fell ? errorText((fell as PromiseRejectedResult).reason,
                                "This month could not be read.") : "");
      window.setTimeout(() => setSpinning(false), 300);
    });
  }, [period]);
  useEffect(() => { load(); }, [load]);

  function propose() {
    const total = groupFigure.trim() ? Number(groupFigure) : undefined;
    api.get<Proposal>(`/api/insight/targets/propose?key=${measure}`
      + `&period=${period}`
      + (total !== undefined && Number.isFinite(total) ? `&total=${total}` : ""))
      .then((p) => {
        setPlan(p);
        setGroupFigure(String(p.group));
        const next: Record<number, string> = {};
        p.branches.forEach((b) => { next[b.branch_id] = b.proposed.toFixed(2); });
        setDraft(next);
      })
      .catch((e) => toast.error(errorText(e, "That split could not be worked out.")));
  }

  function keep(basis: "shared" | "typed") {
    if (!plan) return;
    setSaving(true);
    const values: Record<number, number> = {};
    Object.entries(draft).forEach(([id, text]) => {
      const n = Number(text);
      if (text.trim() !== "" && Number.isFinite(n)) values[Number(id)] = n;
    });
    api.post("/api/insight/targets", {
      period, key: measure, values, group: Number(groupFigure) || undefined,
      basis,
    })
      .then(() => {
        toast.ok(`${plan.label} is set for every shop for ${period}.`);
        setPlan(null); setDraft({}); load();
      })
      .catch((e) => toast.error(errorText(e, "Those targets were not saved.")))
      .finally(() => setSaving(false));
  }

  function carry() {
    api.post("/api/insight/targets/carry", { period, key: measure })
      .then(() => { toast.ok("Last month's figures are kept for this one."); load(); })
      .catch((e) => toast.error(errorText(e, "Nothing could be carried forward.")));
  }

  function upload(write: boolean) {
    if (!chosen) { toast.warn("Choose the file from the old system first."); return; }
    const body = new FormData();
    body.append("file", chosen);
    setReading(true);
    api.post<Record<string, unknown>>(
      write ? "/api/insight/history/load" : "/api/insight/history/preview", body)
      .then((said) => {
        if (write) {
          toast.ok(String(said.said || "Loaded."));
          load();
          return;
        }
        const ignored = (said.ignored as string[]) || [];
        const got = (said.rows as unknown[]) || [];
        toast.ok(`${got.length} month(s) read from that file: `
          + `${(said.months as string[]).join(", ")}.`
          + (ignored.length
            ? ` ${ignored.length} column(s) were not understood and will be `
              + `left out: ${ignored.join(", ")}.`
            : "")
          + " Press Load to write them.");
      })
      .catch((e) => toast.error(errorText(e, "That file could not be read.")))
      .finally(() => setReading(false));
  }

  function forget(row: Loaded) {
    api.delete(`/api/insight/history/${row.id}`)
      .then(() => { toast.ok(`${row.period} dropped.`); load(); })
      .catch((e) => toast.error(errorText(e, "That month was not dropped.")));
  }

  const byBranch = new Map<number, Row[]>();
  rows.forEach((r) => {
    byBranch.set(r.branch_id, [...(byBranch.get(r.branch_id) || []), r]);
  });
  const measures = summary?.keys || [];

  return (
    <>
      <PageHead
        title="Targets and Month End"
        hint="What each shop is being asked for, and the months before us"
        also={
          <>
            <Select value={period} onChange={setPeriod} options={months} />
            <ExportButton dataset="branch-targets" params={{ month: period }}
                          title="Every shop's target this month, as a file" />
            <RefreshButton onRefresh={load}
                           what="this month's targets" />
          </>
        }
      />

      {error && <div className="alert error">{error}</div>}

      {/* WHETHER THIS MONTH HAS BEEN PLANNED AT ALL, said in words before any
          table. A screen of numbers cannot say "nobody has done this yet",
          and that is the commonest state of all at month end. */}
      <div className="card">
        <div className="card-head">
          <div>
            {/* "2026-12" is a key. Nobody says a period code out loud. */}
            <h3><CalendarBlank size={17} /> {monthName(period)}</h3>
            <span className="muted small">
              <Figure ready={!!summary} w="40ch">{summary?.said}</Figure>
            </span>
          </div>
          {summary && !summary.adds_up && (
            <span className="badge warn">
              <Warning size={13} weight="fill" /> The shops do not add up to the group
            </span>
          )}
        </div>
      </div>

      {/* ------------------------------------------------ the split itself */}
      <div className="card">
        <div className="card-head">
          <div>
            <h3><ArrowsSplit size={17} /> Share a figure out</h3>
            <span className="muted small">
              Say what the group is aiming at. The split arrives worked out
              from what each shop actually takes, and every line of it is
              yours to type over.
            </span>
          </div>
        </div>
        <div className="toolbar">
          <Select value={measure}
                  onChange={(v) => { setMeasure(v); setPlan(null); setGroupFigure(""); }}
                  options={measures.length
                    ? measures.map((m) => ({ value: m.key, label: m.label }))
                    : [{ value: "turnover_month", label: "Turnover (month)" }]} />
          <input inputMode="decimal"
                 style={{ maxWidth: "12rem" }}
                 aria-label="What the group is aiming at"
                 placeholder="The group's figure"
                 value={groupFigure}
                 onChange={(e) => setGroupFigure(e.target.value)} />
          {/* THE ACTIONS GO TO THE FAR END, which is this page's own
              convention and was missing on this one rail. The load rail at
              the foot of the page already pushes its two buttons over with
              exactly this span; here the Select, the figure and the two
              actions all crowded the left and left a third of the rail
              empty, so the pair read as unfinished rather than as the end
              of the row.

              NOT done as a rule on every rail in the product: measured, that
              would move the buttons on 12 rails across 11 other screens
              nobody asked about. */}
          <span className="spacer" />
          <button className="btn primary" onClick={propose}>
            <ArrowsSplit size={15} weight="bold" /> Work out the split
          </button>
          <button className="btn secondary" onClick={carry}
                  title="Keep last month's figures for this one">
            Carry last month forward
          </button>
        </div>

        {plan && (
          <>
            <p className="muted small" style={{ marginTop: 0 }}>{plan.said}</p>
            <table className="dt">
              <thead>
                <tr>
                  <Th>Branch</Th>
                  <Th className="num">Took</Th>
                  <Th className="num">Share</Th>
                  <Th className="num">Set now</Th>
                  <Th className="num">{plan.label}</Th>
                </tr>
              </thead>
              <tbody>
                {plan.branches.map((b) => (
                  <tr key={b.branch_id}>
                    <td><b>{b.branch}</b> <span className="muted">{b.code}</span></td>
                    <td className="num">{money(b.took)}</td>
                    <td className="num">
                      {b.share === null
                        ? <span className="muted">Not divided</span>
                        : b.share === 0
                          ? <span className="muted">No trade behind it</span>
                          : `${Math.round(b.share * 100)}%`}
                    </td>
                    <td className="num">
                      {b.current === null
                        ? <span className="muted">Not set</span>
                        : asFigure(plan.kind, b.current)}
                    </td>
                    <td className="num">
                      <input className="cell-input is-num" inputMode="decimal"
                             aria-label={`${plan.label} for ${b.branch}`}
                             value={draft[b.branch_id] ?? ""}
                             onChange={(e) => setDraft({ ...draft,
                               [b.branch_id]: e.target.value })} />
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={4}><b>The shops together</b></td>
                  <td className="num">
                    <b>{asFigure(plan.kind, Object.values(draft)
                      .reduce((n, t) => n + (Number(t) || 0), 0))}</b>
                    {/* THE CHECK NOBODY DOES BY HAND. Eight typed figures
                        that no longer add up to the group's is exactly what
                        happens when two of them are adjusted and the rest
                        are left, and it is invisible unless something adds
                        them up in front of you. */}
                    {plan.divides && (
                      <div className="muted small">
                        against {asFigure(plan.kind, plan.group)} for the group
                      </div>
                    )}
                  </td>
                </tr>
              </tfoot>
            </table>
            <div className="toolbar">
              <button className="btn primary" disabled={saving}
                      onClick={() => keep("shared")}>
                <FloppyDisk size={15} weight="bold" /> Keep these figures
              </button>
              <button className="btn secondary" onClick={() => setPlan(null)}>
                Leave it
              </button>
            </div>
          </>
        )}
      </div>

      {/* ---------------------------------------------- what is set already */}
      <div className="card">
        <div className="card-head">
          <div>
            <h3><CheckCircle size={17} /> What every shop is aiming at</h3>
            <span className="muted small">
              A shop showing the group's own figure has no target of its own,
              and is being graded against a number that was never about it.
            </span>
          </div>
        </div>
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr>
                <Th>Branch</Th>
                {measures.map((m) => <Th key={m.key} className="num">{m.label}</Th>)}
              </tr>
            </thead>
            {!summary ? (
              <GhostRows cols={1 + measures.length} rows={3} />
            ) : (
              <tbody>
                {[...byBranch.entries()].map(([id, mine]) => (
                  <tr key={id}>
                    <td><b>{mine[0]?.branch}</b></td>
                    {measures.map((m) => {
                      const held = mine.find((r) => r.key === m.key);
                      return (
                        <td key={m.key} className="num">
                          {held && held.value !== null
                            ? <>
                                {asFigure(m.kind, held.value)}
                                <div className="muted small">
                                  {held.basis === "shared" ? "Share of the group"
                                    : held.basis === "carried" ? "Carried forward"
                                      : "Typed for this shop"}
                                </div>
                              </>
                            /* TWO LINES, NOT ONE LONG ONE. "Not set ·
                               graded on $40,000" is 27 characters in a
                               column one of eight, so every cell in the
                               table truncated to "Not set · graded on
                               $40,0…" and the table grew a scrollbar. The
                               shape is the same as the set case above it:
                               the figure, and under it where it came from. */
                            : <>
                                <span className="muted">Not set</span>
                                <div className="muted small">
                                  graded on {asFigure(m.kind, m.group)}
                                </div>
                              </>}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
      </div>

      {/* ------------------------------------- the months before this software */}
      <div className="card">
        <div className="card-head">
          <div>
            <h3><FileArrowUp size={17} /> Months from the old system</h3>
            <span className="muted small">
              Headline figures for months this software did not measure. They
              draw beside a measured month and are never mixed with one:
              nothing here reconciles to a till, because no till here rang it
              up.
            </span>
          </div>
          <ExportButton dataset="historic-months"
                        title="Every loaded month as a file" />
        </div>
        {/* THE HOUSE FILE FIELD, not the browser's.
         *
         * This was a bare `<input type="file">`, whose own component's notes
         * describe exactly what is wrong with it: a grey button reading "No
         * file chosen" that cannot be styled, says nothing about what it
         * accepts, and gives nowhere to drop the export somebody has just
         * pulled out of the old system. Every other file on this product
         * goes through `FileDrop`; this one was the exception and looked it.
         */}
        <FileDrop accept=".csv,.xlsx,.xlsm,.txt"
                  label="The monthly export from the old system"
                  hint="One row a month, or one row a month per shop."
                  raw
                  onFile={(_text, _name, picked) => setChosen(picked || null)} />
        <div className="toolbar">
          <span className="muted small">
            {chosen
              ? <>Ready to read <b>{chosen.name}</b>.</>
              : "Nothing chosen yet."}
          </span>
          <span className="spacer" />
          <button className="btn secondary" disabled={reading || !chosen}
                  onClick={() => upload(false)}>
            Read it first
          </button>
          <button className="btn primary" disabled={reading || !chosen}
                  onClick={() => upload(true)}>
            <FileArrowUp size={15} weight="bold" /> Load
          </button>
        </div>
        <p className="muted small">
          A column headed Month, Period or Date says which month each row is;
          it can hold &ldquo;September 2026&rdquo;, &ldquo;2026-09&rdquo; or
          &ldquo;30/09/2026&rdquo;. Turnover, dispensary, front shop, cost,
          gross profit, scripts and purchases are read under whatever they are
          called. Anything not understood is named back rather than dropped
          quietly.
        </p>
        {loaded.length > 0 && (
          <table className="dt">
            <thead>
              <tr>
                <Th>Month</Th><Th>Branch</Th>
                <Th className="num">Turnover</Th>
                <Th className="num">Dispensary</Th>
                <Th className="num">Front shop</Th>
                <Th className="num">Gross profit</Th>
                <Th className="num">Scripts</Th>
                <Th>From</Th>
                <th style={{ width: "3rem" }} />
              </tr>
            </thead>
            <tbody>
              {loaded.map((r) => (
                <tr key={r.id}>
                  <td><b>{r.period}</b></td>
                  <td>{r.branch}</td>
                  {([r.turnover, r.dispensary, r.pos, r.gross_profit] as (number | null)[])
                    .map((v, i) => (
                      <td key={i} className="num">
                        {v === null
                          ? <span className="muted">The file did not say</span>
                          : money(v)}
                      </td>
                    ))}
                  <td className="num">
                    {r.scripts === null
                      ? <span className="muted">The file did not say</span>
                      : r.scripts.toLocaleString()}
                  </td>
                  <td className="muted small">{r.source}</td>
                  <td>
                    <button type="button" className="btn ghost sm"
                            aria-label={`Drop ${r.period}`}
                            onClick={() => forget(r)}>
                      <Trash size={13} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
