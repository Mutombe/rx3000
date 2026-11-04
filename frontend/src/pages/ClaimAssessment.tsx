/** What the funders paid against what was asked, and why they differ.
 *
 *  TWO QUESTIONS ON ONE SCREEN, IN THE ORDER THEY ARE WORTH ASKING.
 *
 *  "Are they paying us correctly" comes first, because it is the one worth
 *  money and the one nobody can answer by reading. Seven hundred lines short
 *  by a few cents each is not seven hundred problems; it is one tariff
 *  disagreement, worth one telephone call. A pharmacy that reads the lines
 *  spends a week confirming what a sentence would have said.
 *
 *  "Did they pay this script correctly" comes second, and is the detail
 *  somebody opens when they are querying one script and need the figures.
 *
 *  NOTHING HERE DECIDES ANYTHING. A tariff disagreement may be the funder
 *  being wrong or the pharmacy pricing above an agreement it signed. The
 *  screen says which it looks like and what it is worth; the person who knows
 *  the agreement decides.
 */
import { useCallback, useEffect, useState } from "react";
import { CheckCircle, Lightning, Scales } from "@phosphor-icons/react";
import { inCurrency } from "../money";
import { api, errorText, fmtDate } from "../api";
import { EntityLink } from "../components/Filters";
import CurrencySwitch from "../components/CurrencySwitch";
import PageHead from "../components/PageHead";
import Pager, { windowOf } from "../components/Pager";
import { Highlights } from "../components/record";
import RowLink from "../components/RowLink";
import Select from "../components/Select";
import { Figure, TableSkeleton, useFillRows }
  from "../components/Skeleton";
import Th from "../components/Th";
import { useToast } from "../components/Toast";

interface Finding {
  kind: "tariff" | "levy" | "reason";
  scheme: string;
  scheme_id: number;
  said: string;
  fix: string;
  lines: number;
  lost: number;
  /** A finding's worth is a sum, so it carries the currency it is a sum of. */
  currency: string;
}

interface Short {
  line_id: number;
  claim_id: number;
  claim_number: string;
  scheme: string;
  scheme_id: number;
  currency: string;
  patient: string;
  patient_id: number;
  service_date: string | null;
  claimed: number;
  paid: number;
  short: number;
  short_percent: number;
  reason: string;
}

interface Assessment {
  findings: Finding[];
  total: number;
  shown: number;
  /** The shortfall, for ONE currency — the chosen one, or all of them when
   *  none is chosen, in which case the screen names them rather than adding
   *  them. `by_currency` is what it names them from. */
  lost: number;
  currency: string;
  currencies: string[];
  by_currency: Record<string, { lines: number; lost: number }>;
  lines: Short[];
}

const WINDOWS: [string, string][] = [
  ["90", "Last 3 months"], ["180", "Last 6 months"],
  ["270", "Last 9 months"], ["365", "Last year"],
];

export default function ClaimAssessment() {
  const toast = useToast();
  const [data, setData] = useState<Assessment | null>(null);
  const [days, setDays] = useState("270");
  const [failed, setFailed] = useState(false);
  /** Which page of the short payments, and how many to a page. */
  const [currency, setCurrency] = useState("");
  /** Enough ghost rows to reach the bottom of the window. A row of this table
   *  measures 44px with its two line reason cell. Six of them in front of a
   *  fifty row page is what drops a block of data on somebody. */
  const waiting = useFillRows(44);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(50);

  const load = useCallback(() => {
    setData(null);
    setFailed(false);
    setPage(1);
    api.get<Assessment>(`/api/claiming/assessment?days=${days}`
      + (currency ? `&currency=${currency}` : ""))
      .then(setData)
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The short payments could not be read."));
      });
    // `currency` belongs here: without it the switch changes the state and
    // nothing refetches, so the control moves and the screen does not.
  }, [days, toast, currency]);
  useEffect(load, [load]);

  /** The currency the figures on screen belong to.
   *
   *  This used to be `lines[0].currency` — the first line's currency, put as a
   *  label on a total summed across every currency. A pharmacy with USD and
   *  ZWG short payments read a figure that was neither, under the name of
   *  whichever sorted first. Now: the chosen one, or the only one there is,
   *  and where there are two and neither is chosen the figures are not shown
   *  as one total at all. */
  const only = data?.currencies.length === 1 ? data.currencies[0] : "";
  const shownCurrency = currency || only;
  const shown = windowOf(data?.lines ?? [], page, perPage);

  return (
    <>
      <PageHead
        title="What was paid short"
        hint="Where a funder paid less than was claimed, and the few reasons behind most of it"
        count={data ? data.total : undefined}
        also={
          <Select value={days} onChange={setDays} ariaLabel="Window"
                  options={WINDOWS.map(([value, label]) => ({ value, label }))} />
        } />

      {failed && (
        <div className="alert error">
          The short payments could not be read.{" "}
          <button className="linkish" onClick={load}>Try again</button>.
        </div>
      )}



      {data && data.total === 0 && (
        <div className="card cc-clear">
          <CheckCircle size={20} weight="fill" />
          <div>
            <b>Nothing was paid short.</b>
            <div className="muted">
              Every payment matched what was claimed for it, to the cent.
            </div>
          </div>
        </div>
      )}

      {/* SCOPED: THE LABELS ARE KNOWN, ONLY THE FIGURES WAIT.
          This strip used to be hidden entirely until the answer arrived, so a
          slow request showed an empty page and then three numbers appeared
          out of nothing. "Short payments", "Held back" and "Reasons behind it"
          are written here, in this file, and are the same on every visit —
          there is no reason for a reader not to know what they are waiting
          for while they wait for it. */}
      {(data === null || data.total > 0) && (
        <div className="card">
          <Highlights items={[
            { label: "Short payments",
              value: <Figure ready={!!data} w="5ch">{data?.total}</Figure>,
              hint: "lines paid under" },
            { label: "Held back", tone: data ? "bad" : undefined,
              value: <Figure ready={!!data} w="10ch">
                {data && (shownCurrency
                  ? inCurrency(shownCurrency, data.lost)
                  // TWO CURRENCIES AND NEITHER CHOSEN. Adding them is the one
                  // thing this must not do, so it names them instead and the
                  // switch above picks one.
                  : data.currencies.map((c) =>
                      inCurrency(c, data.by_currency[c]?.lost ?? 0))
                      .join("  and  "))}</Figure>,
              hint: shownCurrency ? "across those lines"
                : "two currencies, never added" },
            { label: "Reasons behind it",
              value: <Figure ready={!!data} w="4ch">{data?.findings.length}</Figure>,
              hint: !data ? "reading the remittances"
                : data.findings.length ? "worth one conversation each"
                : "no pattern found" },
          ]} />
        </div>
      )}

      {/* WHICH MONEY. Drawn only when there is more than one, because a
          pharmacy claiming solely in USD should not be asked to choose. */}
      {data && data.currencies.length > 1 && (
        <div className="toolbar">
          <CurrencySwitch currencies={data.currencies} value={currency}
                          onChange={setCurrency}
                          counts={Object.fromEntries(
                            data.currencies.map((c) =>
                              [c, data.by_currency[c]?.lines ?? 0]))} />
        </div>
      )}

      {/* The table's own frame and headings are drawn at once too: a reader
          waiting on a slow answer can at least see what the answer will be
          shaped like. */}
      {data === null && !failed && (
        <div className="card" ref={waiting.anchor}>
          <TableSkeleton cols={8} rows={waiting.rows} rowHeight={44}
            widths={["10ch", "16ch", "16ch", "12ch", "10ch", "10ch", "11ch",
                     "28ch"]}
            headers={["Claim", "Scheme", "Patient", "When", "Claimed", "Paid",
                      "Short", "Reason given"]} />
        </div>
      )}

      {/* THE FEW THINGS WRONG, BEFORE THE MANY LINES THEY ARE WRONG ON. */}
      {data?.findings.map((f) => (
        <section key={`${f.scheme_id}-${f.kind}`} className="card ca-finding">
          <div className="ca-finding-said">
            {f.kind === "reason"
              ? <Scales size={18} weight="fill" />
              : <Lightning size={18} weight="fill" />}
            <div>
              <b>{f.said}</b>
              <div className="muted">{f.fix}</div>
            </div>
          </div>
          <div className="ca-finding-worth">
            <b>{inCurrency(f.currency || shownCurrency || "USD", f.lost)}</b>
            <span className="muted">{f.lines} lines</span>
          </div>
        </section>
      ))}

      {data && data.lines.length > 0 && (
        <div className="card">
          {data.shown < data.total && (
            <p className="muted cm-more">
              The {data.shown} largest shortfalls are shown, of {data.total}.
            </p>
          )}
          <table className="dt">
            <thead>
              <tr>
                <Th>Claim</Th><Th>Scheme</Th><Th>Patient</Th><Th>When</Th>
                <Th className="num">Claimed</Th><Th className="num">Paid</Th>
                <Th className="num">Short</Th><Th>Reason given</Th>
              </tr>
            </thead>
            <tbody>
              {shown.rows.map((l) => (
                <RowLink key={l.line_id} to={`/claims/${l.claim_id}`}>
                  <td className="mono">
                    <EntityLink kind="claim" id={l.claim_id}>
                      {l.claim_number}
                    </EntityLink>
                  </td>
                  <td>
                    <EntityLink kind="scheme" id={l.scheme_id}>
                      {l.scheme}
                    </EntityLink>
                  </td>
                  <td>
                    {/* The patient is who somebody asks about next, so the
                        name is the way to them rather than a label. */}
                    <span className="clip">
                      <EntityLink kind="patient" id={l.patient_id}>
                        {l.patient}
                      </EntityLink>
                    </span>
                  </td>
                  <td className="nowrap">
                    {l.service_date ? fmtDate(l.service_date)
                      : <span className="muted">no date</span>}
                  </td>
                  <td className="num">{inCurrency(l.currency, l.claimed)}</td>
                  <td className="num">{inCurrency(l.currency, l.paid)}</td>
                  <td className="num">
                    <b>{inCurrency(l.currency, l.short)}</b>
                    {/* The share, because it is what separates a tariff
                        disagreement from a levy at a glance — and NOT muted,
                        which in a numeric cell is a deliberate instruction to
                        stack underneath. That is right for a figure with a
                        sub-figure and wrong here: it made this one row two
                        lines tall while its neighbours were one, which is the
                        mismatch somebody sees running down a table. */}
                    <span className="ca-share"> · {l.short_percent}%</span>
                  </td>
                  <td>
                    {/* The clamp lives on a span: on the cell it stops the td
                        being a table cell and the row's rule breaks. */}
                    <span className="clip-2" title={l.reason}>
                      {l.reason || <span className="muted">none given</span>}
                    </span>
                  </td>
                </RowLink>
              ))}
            </tbody>
          </table>
          <Pager page={shown.page} pageCount={shown.pageCount}
                 from={shown.from} to={shown.to} total={shown.total}
                 perPage={perPage} noun="short payments"
                 onPage={setPage}
                 onPerPage={(n) => { setPerPage(n); setPage(1); }} />
        </div>
      )}
    </>
  );
}
