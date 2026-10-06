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
import { api, errorText, fmtDate } from "../api";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import { Highlights } from "../components/record";
import RowLink from "../components/RowLink";
import Select from "../components/Select";
import { Figure, TableSkeleton } from "../components/Skeleton";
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
}

interface Short {
  line_id: number;
  claim_id: number;
  claim_number: string;
  scheme: string;
  currency: string;
  patient: string;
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
  lost: number;
  lines: Short[];
}

function inCurrency(code: string, n: number): string {
  const amount = n.toLocaleString("en-ZW", { minimumFractionDigits: 2,
                                             maximumFractionDigits: 2 });
  return code === "USD" ? `US$${amount}` : `${code} ${amount}`;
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

  const load = useCallback(() => {
    setData(null);
    setFailed(false);
    api.get<Assessment>(`/api/claiming/assessment?days=${days}`)
      .then(setData)
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The short payments could not be read."));
      });
  }, [days, toast]);
  useEffect(load, [load]);

  const currency = data?.lines[0]?.currency ?? "USD";

  return (
    <>
      <PageHead
        title="What was paid short"
        sub="Where a funder paid less than was claimed, and the few reasons behind most of it"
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

      {data === null && !failed && (
        <div className="card">
          <TableSkeleton cols={8} rows={6}
            headers={["Claim", "Scheme", "Patient", "When", "Claimed", "Paid",
                      "Short", "Reason given"]} />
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

      {data && data.total > 0 && (
        <div className="card">
          <Highlights items={[
            { label: "Short payments",
              value: <Figure ready w="5ch">{data.total}</Figure>,
              hint: "lines paid under" },
            { label: "Held back", tone: "bad",
              value: <Figure ready w="10ch">{inCurrency(currency, data.lost)}</Figure>,
              hint: "across those lines" },
            { label: "Reasons behind it",
              value: <Figure ready w="4ch">{data.findings.length}</Figure>,
              hint: data.findings.length
                ? "worth one conversation each" : "no pattern found" },
          ]} />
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
            <b>{inCurrency(currency, f.lost)}</b>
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
              {data.lines.map((l) => (
                <RowLink key={l.line_id} to={`/claims/${l.claim_id}`}>
                  <td className="mono">
                    <EntityLink kind="claim" id={l.claim_id}>
                      {l.claim_number}
                    </EntityLink>
                  </td>
                  <td>{l.scheme}</td>
                  <td className="clip">{l.patient}</td>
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
                  <td className="clip-2">
                    {l.reason || <span className="muted">none given</span>}
                  </td>
                </RowLink>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
