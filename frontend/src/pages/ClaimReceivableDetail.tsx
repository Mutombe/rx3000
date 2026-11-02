/** One funder's claims, behind the figure on the receivables screen.
 *
 *  WHY THIS EXISTS
 *
 *  The receivables screen says a funder owes 1,235.80 across a hundred and
 *  thirty scripts. Without this page that figure is something to believe
 *  rather than something to check — and a pharmacist ringing that funder needs
 *  the script numbers, not the total.
 *
 *  EVERY NARROWING ON SCREEN IS A NARROWING IN THE DOWNLOAD
 *
 *  The window, the currency, the standing and the order are all parameters on
 *  both. A sheet that quietly ignores what is on screen hands somebody three
 *  hundred rows when they asked for the forty past ninety days, and they find
 *  out after sending it to the funder. The filename says which filters were in
 *  force and so does the first page of the sheet.
 *
 *  AND THE TOTALS ARE OVER THE FILTER, NOT THE PAGE
 *
 *  Fifty rows of three hundred with a total describing the fifty is a figure
 *  somebody quotes to a funder and then cannot defend.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, DownloadSimple } from "@phosphor-icons/react";
import { Link, useParams } from "react-router-dom";

import { api, errorText, fmtDate } from "../api";
import CurrencySwitch from "../components/CurrencySwitch";
import { EntityLink } from "../components/Filters";
import Pager from "../components/Pager";
import RecordPage from "../components/RecordPage";
import Select from "../components/Select";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { Highlights } from "../components/record";
import Th from "../components/Th";
import { useToast } from "../components/Toast";
import { TracingEdge, useDownloads } from "../downloads";
import { inCurrency } from "../money";

interface Row {
  claim_id: number;
  claim_number: string;
  script: string;
  patient: string;
  patient_id: number | null;
  member: string;
  raised_on: string;
  age_days: number;
  bucket: string;
  currency: string;
  claimed: number;
  paid: number;
  outstanding: number;
  standing: string;
  says: string;
  queried_at: string | null;
}

interface Detail {
  scheme_id: number;
  scheme: string;
  as_at: string;
  days: number;
  currency: string;
  currencies: string[];
  status: string;
  statuses: { key: string; says: string }[];
  sort: string;
  sorts: string[];
  page: number;
  pages: number;
  per_page: number;
  total: number;
  claimed: number;
  paid: number;
  outstanding: number;
  oldest_days: number;
  claims: Row[];
}

const WINDOWS: [string, string][] = [
  ["30", "The last 30 days"],
  ["90", "The last 90 days"],
  ["180", "The last 6 months"],
  ["365", "The last year"],
  ["730", "The last two years"],
];

/** How the list is ordered, said the way somebody asks for it. */
const SORTS: Record<string, string> = {
  oldest: "Oldest first",
  newest: "Newest first",
  biggest: "Largest owed first",
  smallest: "Smallest owed first",
  patient: "By patient",
  script: "By script number",
};

/** What the standing means on a row, and what colour it earns. */
const TONE: Record<string, string> = {
  unpaid: "danger", part_paid: "warn", settled: "ok", refused: "muted",
};

export default function ClaimReceivableDetail() {
  const { id } = useParams();
  const [data, setData] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [days, setDays] = useState("365");
  const [currency, setCurrency] = useState("");
  const [status, setStatus] = useState("outstanding");
  const [sort, setSort] = useState("oldest");
  const [page, setPage] = useState(1);
  const [taking, setTaking] = useState(false);
  const { fetchFile } = useDownloads();
  const toast = useToast();

  /** The filters, in one place, so the screen and the download cannot differ. */
  const narrowing = useCallback(() => {
    const q = new URLSearchParams({ days, sort });
    if (currency) q.set("currency", currency);
    if (status) q.set("status", status);
    return q;
  }, [days, sort, currency, status]);

  const load = useCallback(() => {
    setData(null);
    setError("");
    const q = narrowing();
    q.set("page", String(page));
    api.get<Detail>(`/api/claiming/receivables/${id}?${q}`)
      .then((d) => {
        setData(d);
        if (d.page !== page) setPage(d.page);
      })
      .catch((e) => setError(errorText(e, "That funder could not be opened.")));
  }, [id, page, narrowing]);
  useEffect(load, [load]);

  async function take() {
    if (!data) return;
    setTaking(true);
    try {
      await fetchFile(
        `/api/claiming/receivables/${id}/sheet?${narrowing()}`,
        `${data.scheme}, what is owed`,
        `${data.scheme.toLowerCase().replace(/\W+/g, "-")}-owed.xlsx`);
    } finally {
      setTaking(false);
    }
  }

  return (
    <RecordPage
      trail={[{ label: "Claims", to: "/claim-receivables" },
              { label: data?.scheme ?? "Funder" }]}
      eyebrow="What this funder owes"
      title={data?.scheme ?? "Loading"}
      subtitle={data && `As at ${fmtDate(data.as_at)}`}
      error={error}
      loading={!data}
      actions={
        <>
          <Link className="btn ghost" to="/claim-receivables">
            <ArrowLeft size={14} weight="bold" /> All funders
          </Link>
          {/* The download carries the filters on screen, which is why it sits
              beside them rather than in a menu. */}
          <button className={`btn secondary${taking ? " is-fetching" : ""}`}
                  onClick={take} disabled={!data || taking}
                  title="These rows, as a spreadsheet, under these filters">
            <DownloadSimple size={14} weight="bold" /> Take these rows
            {taking && <TracingEdge />}
          </button>
        </>
      }
      meta={data ? [
        { label: "Claims", value: data.total.toLocaleString() },
        { label: "Oldest",
          value: data.oldest_days
            ? `${data.oldest_days} days`
            : "Nothing is outstanding" },
        { label: "Showing",
          value: (data.statuses.find((s) => s.key === data.status)?.says
                  ?? "Every standing") },
      ] : undefined}
    >
      <div className="card">
        <Highlights items={[
          { label: "Claimed",
            value: <Figure ready={!!data} w="10ch">
              {data && inCurrency(data.currencies[0] || "USD", data.claimed)}
            </Figure>,
            hint: "under these filters" },
          { label: "Paid back", tone: data ? "ok" : undefined,
            value: <Figure ready={!!data} w="10ch">
              {data && inCurrency(data.currencies[0] || "USD", data.paid)}
            </Figure>,
            hint: data && data.claimed
              ? `${Math.round((data.paid / data.claimed) * 100)}% of it`
              : "of what was asked" },
          { label: "Still owed",
            tone: data?.outstanding ? "bad" : undefined,
            value: <Figure ready={!!data} w="10ch">
              {data && inCurrency(data.currencies[0] || "USD", data.outstanding)}
            </Figure>,
            hint: "by this funder" },
        ]} />
      </div>

      {/* EVERY NARROWING IN ONE PLACE, and the same set the download uses. */}
      <div className="toolbar">
        <Select value={days} onChange={(v) => { setDays(v); setPage(1); }}
                options={WINDOWS.map(([value, label]) => ({ value, label }))} />
        <Select value={status} onChange={(v) => { setStatus(v); setPage(1); }}
                options={[
                  { value: "", label: "Every standing" },
                  { value: "outstanding", label: "Anything still owed" },
                  ...(data?.statuses ?? []).map((s) => ({
                    value: s.key, label: s.says })),
                ]} />
        <Select value={sort} onChange={(v) => { setSort(v); setPage(1); }}
                options={Object.entries(SORTS).map(([value, label]) => ({
                  value, label }))} />
        {data && data.currencies.length > 1 && (
          <CurrencySwitch currencies={data.currencies} value={currency}
                          onChange={(c) => { setCurrency(c); setPage(1); }} />
        )}
      </div>

      {!data && !error && (
        <div className="card">
          <TableSkeleton cols={10} pageSize={50} rowHeight={38}
            headers={["Script", "Claim", "Patient", "Member", "Raised", "Age",
                      "Claimed", "Paid", "Owed", "Standing"]} />
        </div>
      )}

      {data && data.total === 0 && (
        <div className="card">
          <h2>Nothing matches</h2>
          <p className="muted">
            No claim for {data.scheme} in this window has that standing. Widen
            the window or choose another standing above.
          </p>
        </div>
      )}

      {data && data.total > 0 && (
        <div className="card">
          <table className="dt">
            <thead>
              <tr>
                <Th>Script</Th>
                <Th>Claim</Th>
                <Th>Patient</Th>
                <Th>Member</Th>
                <Th>Raised</Th>
                <Th className="num">Age</Th>
                <Th className="num rule-before">Claimed</Th>
                <Th className="num">Paid</Th>
                <Th className="num">Owed</Th>
                <Th>Standing</Th>
              </tr>
            </thead>
            <tbody>
              {data.claims.map((r) => (
                <tr key={r.claim_id}>
                  <td className="mono">{r.script}</td>
                  <td>
                    <EntityLink kind="claim" id={r.claim_id}>
                      {r.claim_number}
                    </EntityLink>
                  </td>
                  <td>
                    {r.patient_id ? (
                      <EntityLink kind="patient" id={r.patient_id}>
                        <span className="clip">{r.patient}</span>
                      </EntityLink>
                    ) : <span className="muted">not on file</span>}
                  </td>
                  <td className="mono">
                    {r.member || <span className="muted">none given</span>}
                  </td>
                  <td className="nowrap">{fmtDate(r.raised_on)}</td>
                  <td className="num">
                    {r.age_days} <span className="muted">d</span>
                  </td>
                  {/* The boundary between what the row IS and what it is
                      WORTH, which is where the eye needs to land. */}
                  <td className="num rule-before">
                    {inCurrency(r.currency, r.claimed)}
                  </td>
                  <td className="num">{inCurrency(r.currency, r.paid)}</td>
                  <td className="num">
                    <b>{inCurrency(r.currency, r.outstanding)}</b>
                  </td>
                  <td>
                    <span className={`badge ${TONE[r.standing] || ""}`}>
                      {r.says}
                    </span>
                    {r.queried_at && (
                      <div className="muted small">
                        asked about {fmtDate(r.queried_at)}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager page={data.page} pageCount={data.pages}
                 from={(data.page - 1) * data.per_page + 1}
                 to={Math.min(data.page * data.per_page, data.total)}
                 total={data.total} perPage={data.per_page} noun="claims"
                 onPage={setPage} />
        </div>
      )}
    </RecordPage>
  );
}
